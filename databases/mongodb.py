# Jacqueline: conexiones y operaciones MQL.
import os
from pymongo import MongoClient
from dotenv import load_dotenv
load_dotenv()


def get_mongodb():
    client = MongoClient(os.environ['MONGO_URI'], serverSelectionTimeoutMS=5000)
    return client[os.environ['MONGO_DB']]


def init_mongodb(db):
    # TODO: agregar los indices restantes del apartado 2.2 
    db.users.create_index('user_id', unique=True)
    db.documents.create_index([('user_id', 1), ('document_id', 1)], unique=True)
