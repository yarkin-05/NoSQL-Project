# Persistent ChromaDB; explicit vectors, one embedding model per collection.
import os
from dotenv import load_dotenv
load_dotenv()


def get_chromadb():
    import chromadb
    return chromadb.PersistentClient(path=os.environ['CHROMA_PATH'])


def embedding_model_name():
    return os.getenv('EMBEDDING_MODEL', 'BAAI/bge-small-en-v1.5')


def init_chromadb(client):
    name = os.environ['CHROMA_COLLECTION']
    expected = {'embedding_model': embedding_model_name(), 'distance_metric': 'cosine',
                'chunk_size': int(os.getenv('CHUNK_SIZE', '512')),
                'chunk_overlap': int(os.getenv('CHUNK_OVERLAP', '50')),
                'chunk_size_includes_special_tokens': True, 'index_format': 3}
    # Never relabel an existing collection: changing model requires reindexing.
    names = [c if isinstance(c, str) else c.name for c in client.list_collections()]
    if name in names:
        collection = client.get_collection(name, embedding_function=None)
        if any((collection.metadata or {}).get(k) != v for k, v in expected.items()):
            raise ValueError('Incompatible collection; choose a new CHROMA_COLLECTION and reindex all active files')
        return collection
    return client.create_collection(name=name, embedding_function=None,
                                    metadata=expected,
                                    configuration={'hnsw': {'space': 'cosine'}})
