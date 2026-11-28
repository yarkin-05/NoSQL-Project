from datetime import datetime, timezone

import bcrypt
from pymongo.errors import DuplicateKeyError

from databases.mongodb import get_mongodb


def _public_user(user):
    user.pop('password_hash', None)
    return user


def register_user(user_id, name, email, password):
    if not all(isinstance(value, str) and value.strip()
               for value in (user_id, name, email, password)):
        raise ValueError('user_id, name, email, and password must be non-empty strings')

    now = datetime.now(timezone.utc)
    user = {
        'user_id': user_id.strip(),
        'email': email.strip().lower(),
        'password_hash': bcrypt.hashpw(
            password.encode('utf-8'), bcrypt.gensalt()
        ).decode('utf-8'),
        'name': name.strip(),
        'role': 'user',
        'preferences': {},
        'storage_quota_bytes': 104857600,
        'storage_used_bytes': 0,
        'created_at': now,
        'updated_at': now,
    }

    db = get_mongodb()
    try:
        db.users.insert_one(user)
        return _public_user(user)
    except DuplicateKeyError as error:
        raise ValueError('user_id or email is already registered') from error
    finally:
        db.client.close()


def authenticate(user_id, password):
    if not isinstance(user_id, str) or not user_id.strip() \
            or not isinstance(password, str) or not password:
        return None

    db = get_mongodb()
    try:
        user = db.users.find_one({'user_id': user_id.strip()})
        if user is None or not bcrypt.checkpw(
                password.encode('utf-8'), user['password_hash'].encode('utf-8')):
            return None
        return _public_user(user)
    finally:
        db.client.close()
