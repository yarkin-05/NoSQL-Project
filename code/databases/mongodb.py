import os
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv()


def get_mongodb():
    client = MongoClient(os.environ['MONGO_URI'], serverSelectionTimeoutMS=5000)
    return client[os.environ['MONGO_DB']]


USER_VALIDATOR = {
    '$jsonSchema': {
        'bsonType': 'object',
        'required': [
            'user_id', 'email', 'password_hash', 'name', 'role',
            'preferences', 'storage_quota_bytes', 'storage_used_bytes',
            'created_at', 'updated_at',
        ],
        'properties': {
            'user_id': {'bsonType': 'string', 'minLength': 1},
            'email': {'bsonType': 'string', 'minLength': 3},
            'password_hash': {'bsonType': 'string', 'minLength': 1},
            'name': {'bsonType': 'string', 'minLength': 1},
            'role': {'bsonType': 'string', 'minLength': 1},
            'preferences': {'bsonType': 'object'},
            'storage_quota_bytes': {'bsonType': ['int', 'long'], 'minimum': 0},
            'storage_used_bytes': {'bsonType': ['int', 'long'], 'minimum': 0},
            'created_at': {'bsonType': 'date'},
            'updated_at': {'bsonType': 'date'},
        },
    },
}

DOCUMENT_VALIDATOR = {
    '$jsonSchema': {
        'bsonType': 'object',
        'required': [
            'document_id', 'user_id', 'title', 'file_name', 'file_size_byte',
            'mime_type', 'storage_path', 'category', 'tags', 'is_deleted',
            'versions', 'created_at', 'updated_at',
        ],
        'properties': {
            'document_id': {'bsonType': 'string', 'minLength': 1},
            'user_id': {'bsonType': 'string', 'minLength': 1},
            'title': {'bsonType': 'string', 'minLength': 1},
            'file_name': {'bsonType': 'string', 'minLength': 1},
            'file_size_byte': {'bsonType': ['int', 'long'], 'minimum': 0},
            'mime_type': {'bsonType': 'string', 'minLength': 1},
            'storage_path': {'bsonType': 'string', 'minLength': 1},
            'category': {'bsonType': 'string', 'minLength': 1},
            'tags': {'bsonType': 'array', 'items': {'bsonType': 'string'}},
            'summary': {'bsonType': 'string'},
            'is_deleted': {'bsonType': 'bool'},
            'versions': {
                'bsonType': 'array',
                'items': {
                    'bsonType': 'object',
                    'required': ['version', 'storage_path'],
                    'properties': {
                        'version': {'bsonType': ['int', 'long'], 'minimum': 1},
                        'storage_path': {'bsonType': 'string', 'minLength': 1},
                    },
                },
            },
            'created_at': {'bsonType': 'date'},
            'updated_at': {'bsonType': 'date'},
        },
    },
}

SESSION_VALIDATOR = {
    '$jsonSchema': {
        'bsonType': 'object',
        'required': ['token_hash', 'user_id', 'created_at', 'expires_at'],
        'properties': {
            'token_hash': {'bsonType': 'string', 'minLength': 1},
            'user_id': {'bsonType': 'string', 'minLength': 1},
            'created_at': {'bsonType': 'date'},
            'expires_at': {'bsonType': 'date'},
        },
    },
}


def _set_validator(db, collection_name, validator):
    if collection_name in db.list_collection_names():
        db.command({
            'collMod': collection_name,
            'validator': validator,
            'validationLevel': 'strict',
            'validationAction': 'error',
        })
    else:
        db.create_collection(
            collection_name,
            validator=validator,
            validationLevel='strict',
            validationAction='error',
        )


def init_mongodb(db):
    _set_validator(db, 'users', USER_VALIDATOR)
    _set_validator(db, 'documents', DOCUMENT_VALIDATOR)
    _set_validator(db, 'sessions', SESSION_VALIDATOR)

    db.users.create_index('user_id', unique=True)
    db.users.create_index('email', unique=True)
    db.sessions.create_index('token_hash', unique=True)
    db.sessions.create_index('expires_at', expireAfterSeconds=0)

    # document_id is globally unique across owners, as required by the shared contract.
    db.documents.create_index('document_id', unique=True)
    db.documents.create_index([('user_id', 1), ('is_deleted', 1), ('mime_type', 1)])
    db.documents.create_index([('user_id', 1), ('is_deleted', 1), ('tags', 1)])
    db.documents.create_index(
        [('title', 'text'), ('summary', 'text')],
        weights={'title': 3, 'summary': 1},
        name='document_text_search',
    )
