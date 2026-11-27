# Alia | RF-28 a RF-31 y RF-34.
from pathlib import Path


def extract_text(file_path):
    path = Path(file_path)
    if path.suffix.lower() == '.pdf':
        from pypdf import PdfReader
        return '\n'.join(page.extract_text() or '' for page in PdfReader(path).pages)
    if path.suffix.lower() in ('.txt', '.md'):
        return path.read_text(encoding='utf-8')
    raise ValueError('Unsupported file type')


def index_document(user_id, document_id, text, tags):
    # TODO: tokenizer del modelo, chunks 220 tokens y overlap 30.
    # TODO: obtener file_name y version desde MongoDB; preservar page_number.
    # TODO: usar owner_id, document_id, chunk_index, page_number, file_name.
    # TODO: upsert vectores y limpiar chunks obsoletos; no mezclar modelos.
    raise NotImplementedError('TODO: semantic_search.index_document')


def semantic_search(user_id, query, limit=5, document_id=None):
    # TODO: mismo modelo; filtro owner_id y document_id opcional.
    # Validar contra MongoDB para excluir eliminados/no autorizados.
    raise NotImplementedError('TODO: semantic_search')


def remove_document(user_id, document_id):
    raise NotImplementedError('TODO: semantic_search.remove_document')
