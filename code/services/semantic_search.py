# RF-28, RF-29, RF-30, RF-31, RF-34. MongoDB is the source of truth.
import os
from functools import lru_cache
from pathlib import Path
from hashlib import sha256
from math import isfinite
from DocuMind.code.databases.chromadb_client import get_chromadb, init_chromadb, embedding_model_name


def extract_pages(file_path):
    path = Path(file_path)
    if path.suffix.lower() == '.pdf':
        from pypdf import PdfReader
        return [(i, page.extract_text() or '') for i, page in enumerate(PdfReader(path).pages, 1)]
    if path.suffix.lower() in ('.txt', '.md'):
        return [(1, path.read_text(encoding='utf-8'))]
    raise ValueError('Unsupported file type')


def extract_text(file_path):
    # Preserve the original public interface for the documents module.
    return '\n'.join(text for _, text in extract_pages(file_path))


@lru_cache(maxsize=1)
def get_model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(embedding_model_name())


def chunk_content_budget(model, size):
    """CHUNK_SIZE is the total input length, including special tokens."""
    special = model.tokenizer.num_special_tokens_to_add(pair=False)
    if not special < size <= model.max_seq_length:
        raise ValueError('Chunk size exceeds embedding model input limit or leaves no content')
    return size - special


def chunk_pages(pages, tokenizer, size=510, overlap=50):
    """Split by actual model tokens; preserve source text and page boundaries."""
    if not 0 <= overlap < size:
        raise ValueError('Require 0 <= overlap < chunk size')
    chunks = []
    for page_number, text in pages:
        offsets = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True,
                            truncation=False, verbose=False)['offset_mapping']
        start = 0
        while start < len(offsets):
            end = min(start + size, len(offsets))
            passage = text[offsets[start][0]:offsets[end - 1][1]].strip()
            # A boundary inside a word can change its tokenization. Recheck.
            while passage and len(tokenizer.encode(passage, add_special_tokens=False)) > size:
                end -= 1
                if end <= start:
                    raise ValueError('Unable to split token window')
                passage = text[offsets[start][0]:offsets[end - 1][1]].strip()
            if passage:
                chunks.append({'text': passage, 'page_number': page_number,
                               'chunk_index': len(chunks), 'token_count': len(tokenizer.encode(passage, add_special_tokens=False))})
            if end == len(offsets):
                break
            start = max(start + 1, end - overlap)
    return chunks


def _identity(user_id, document_id=None):
    for value in (user_id,) if document_id is None else (user_id, document_id):
        if not isinstance(value, str) or not value.strip():
            raise ValueError('IDs must be non-empty strings')


def _active_documents(user_id, document_id=None):
    _identity(user_id, document_id)
    from DocuMind.code.databases.mongodb import get_mongodb
    db = get_mongodb()
    try:
        selector = {'user_id': user_id, 'is_deleted': False}
        if document_id is not None:
            selector['document_id'] = document_id
        return list(db.documents.find(selector, {'_id': 0}))
    finally:
        db.client.close()


def _version(doc):
    # Contract: versions contains current and historical version numbers.
    return max((int(v['version']) for v in doc.get('versions', [])), default=1)


def _scope(user_id, document_id=None):
    owner = {'owner_id': user_id}
    return owner if document_id is None else {'$and': [owner, {'document_id': document_id}]}


def _collection():
    return init_chromadb(get_chromadb())


def index_document(user_id, document_id, text=None, tags=None):
    """Index the active MongoDB file, not caller-supplied text or tags.

    Original four-argument interface remains compatible. Reading storage_path
    preserves PDF page boundaries and avoids indexing text from another file.
    """
    _identity(user_id, document_id)
    if document_id is None:
        raise ValueError('document_id required')
    docs = _active_documents(user_id, document_id)
    if len(docs) != 1:
        raise PermissionError('No active document in owner scope')
    doc = docs[0]
    model = get_model()
    size = int(os.getenv('CHUNK_SIZE', '512'))
    overlap = int(os.getenv('CHUNK_OVERLAP', '50'))
    content_budget = chunk_content_budget(model, size)
    chunks = chunk_pages(extract_pages(doc['storage_path']), model.tokenizer, content_budget, overlap)
    if not chunks:
        raise ValueError('No extractable text (scanned PDFs require OCR, not implemented)')
    version = _version(doc)
    ids = [sha256(f'{user_id}\0{document_id}\0{version}\0{c["chunk_index"]}'.encode()).hexdigest() for c in chunks]
    texts = [c['text'] for c in chunks]
    # Verify complete model input before encoding; never rely on truncation.
    if any(len(model.tokenizer.encode(t, add_special_tokens=True)) > size for t in texts):
        raise ValueError('Chunk exceeds configured total token limit')
    vectors = model.encode(texts, normalize_embeddings=True).tolist()
    metadata = [{'owner_id': user_id, 'document_id': document_id, 'version': version,
                 'file_name': doc['file_name'], 'chunk_index': c['chunk_index'],
                 'page_number': c['page_number'], 'token_count': c['token_count']} for c in chunks]
    collection = _collection()
    old = set(collection.get(where=_scope(user_id, document_id), include=[])['ids'])
    # Upsert first: repeated indexing of the same version uses deterministic IDs.
    for start in range(0, len(ids), 128):
        part = slice(start, start + 128)
        collection.upsert(ids=ids[part], documents=texts[part], embeddings=vectors[part], metadatas=metadata[part])
    stale = sorted(old - set(ids))
    if stale:
        collection.delete(ids=stale, where=_scope(user_id, document_id))
    return len(ids)


def remove_document(user_id, document_id):
    _identity(user_id, document_id)
    if document_id is None:
        raise ValueError('document_id required')
    collection = _collection()
    where = _scope(user_id, document_id)
    ids = collection.get(where=where, include=[])['ids']
    if ids:
        collection.delete(ids=ids, where=where)
    return len(ids)


def retrieve(user_id, query, limit=5, document_id=None, max_distance=None):
    """No audit side effect; used by both semantic search and RAG."""
    _identity(user_id, document_id)
    if not isinstance(query, str) or not query.strip():
        raise ValueError('Query required')
    if not 1 <= limit <= 50:
        raise ValueError('Limit must be 1..50')
    threshold = float(os.getenv('RAG_MAX_DISTANCE', '0.65')) if max_distance is None else float(max_distance)
    if not isfinite(threshold) or not 0 <= threshold <= 2:
        raise ValueError('Cosine distance threshold must be 0..2')
    active = _active_documents(user_id, document_id)
    if not active:
        return []
    pairs = [{'$and': [{'document_id': d['document_id']}, {'version': _version(d)}]} for d in active]
    where = {'$and': [{'owner_id': user_id}, pairs[0] if len(pairs) == 1 else {'$or': pairs}]}
    model = get_model()
    if len(model.tokenizer.encode(query, add_special_tokens=True)) > model.max_seq_length:
        raise ValueError('Query exceeds embedding model input limit')
    result = _collection().query(query_embeddings=model.encode([query], normalize_embeddings=True).tolist(),
                                 n_results=limit, where=where, include=['documents', 'metadatas', 'distances'])
    # Recheck the authoritative records before exposing results (e.g. soft delete).
    current = {d['document_id']: _version(d) for d in _active_documents(user_id, document_id)}
    hits = []
    for ident, text, meta, distance in zip(result['ids'][0], result['documents'][0], result['metadatas'][0], result['distances'][0]):
        if meta['owner_id'] == user_id and current.get(meta['document_id']) == meta['version'] and distance <= threshold:
            hits.append({'id': ident, 'text': text, **meta, 'distance': float(distance)})
    return sorted(hits, key=lambda hit: hit['distance'])


def semantic_search(user_id, query, limit=5, document_id=None):
    from DocuMind.code.services.activity_log import log_activity
    hits = retrieve(user_id, query, limit, document_id)
    log_activity(user_id, 'SEMANTIC_SEARCH', document_id, f'{len(hits)} chunks returned')
    return hits
