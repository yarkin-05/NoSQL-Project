# Alia: persistencia y operaciones vectoriales.
import os
import chromadb
from dotenv import load_dotenv
load_dotenv()


def get_chromadb():
    return chromadb.PersistentClient(path=os.environ['CHROMA_PATH'])


def init_chromadb(client):
    # Los servicios enviaran embeddings explicitamente, siempre del mismo modelo.
    return client.get_or_create_collection(
        name=os.environ['CHROMA_COLLECTION'],
        embedding_function=None,
        configuration={'hnsw': {'space': 'cosine'}})
