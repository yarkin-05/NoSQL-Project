import re
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe

import bcrypt
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from DocuMind.code.databases.mongodb import get_mongodb


# These are the roles and actions enforced by the application services.
ROLE_PERMISSIONS = {
    'student': frozenset({'read_documents', 'write_documents'}),
    'read_only': frozenset({'read_documents'}),
    'admin': frozenset({'read_documents', 'write_documents', 'manage_users'}),
}
VALID_ROLES = frozenset(ROLE_PERMISSIONS)
SESSION_LIFETIME = timedelta(hours=8)


def _public_user(user):
    """Return user data without Mongo's internal ID or the password hash."""
    public = dict(user)
    public.pop('_id', None)
    public.pop('password_hash', None)
    return public


def _validate_user_id(user_id):
    """Reject missing IDs before they are used in database queries."""
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError('user_id must be a non-empty string')
    return user_id.strip()


def _validate_email(email):
    """Normalize an email address and apply a basic input check."""
    if not isinstance(email, str):
        raise ValueError('email must be a string')
    normalized = email.strip().lower()
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', normalized):
        raise ValueError('email must be a valid email address')
    return normalized


def register_user(user_id, name, email, password):
    """Create a student account with a bcrypt password hash."""
    user_id = _validate_user_id(user_id)
    if not isinstance(name, str) or not name.strip():
        raise ValueError('name must be a non-empty string')
    if not isinstance(password, str) or not password:
        raise ValueError('password must be a non-empty string')

    now = datetime.now(timezone.utc)
    user = {
        'user_id': user_id,
        'email': _validate_email(email),
        'password_hash': bcrypt.hashpw(
            password.encode('utf-8'), bcrypt.gensalt()
        ).decode('utf-8'),
        'name': name.strip(),
        'role': 'student',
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
    """Verify credentials; return no account details for invalid credentials."""
    if (not isinstance(user_id, str) or not user_id.strip()
            or not isinstance(password, str) or not password):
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


def create_session(user_id):
    """Create an expiring session and return its opaque token to the client."""
    user_id = _validate_user_id(user_id)
    token = token_urlsafe(32)
    now = datetime.now(timezone.utc)
    db = get_mongodb()
    try:
        if db.users.find_one({'user_id': user_id}, {'user_id': 1}) is None:
            raise LookupError('User was not found')
        db.sessions.insert_one({
            'token_hash': sha256(token.encode('utf-8')).hexdigest(),
            'user_id': user_id,
            'created_at': now,
            'expires_at': now + SESSION_LIFETIME,
        })
        return token
    finally:
        db.client.close()


def get_session_user(token):
    """Return the user for an active session token, or None if it is invalid."""
    if not isinstance(token, str) or not token:
        return None

    token_hash = sha256(token.encode('utf-8')).hexdigest()
    now = datetime.now(timezone.utc)
    db = get_mongodb()
    try:
        session = db.sessions.find_one({
            'token_hash': token_hash,
            'expires_at': {'$gt': now},
        })
        if session is None:
            return None
        user = db.users.find_one({'user_id': session['user_id']})
        return _public_user(user) if user is not None else None
    finally:
        db.client.close()


def require_session(token):
    """Return the logged-in user or reject an absent, invalid, or expired token."""
    user = get_session_user(token)
    if user is None:
        raise PermissionError('An active login session is required')
    return user


def revoke_session(token):
    """Invalidate a session token; return False when it was already invalid."""
    if not isinstance(token, str) or not token:
        return False

    token_hash = sha256(token.encode('utf-8')).hexdigest()
    db = get_mongodb()
    try:
        result = db.sessions.delete_one({'token_hash': token_hash})
        return result.deleted_count > 0
    finally:
        db.client.close()


def get_user(user_id):
    """Retrieve a profile without returning its password hash."""
    db = get_mongodb()
    try:
        user = db.users.find_one({'user_id': _validate_user_id(user_id)})
        return _public_user(user) if user is not None else None
    finally:
        db.client.close()


def update_profile(user_id, name=None, email=None):
    """Update a user's editable profile fields and return the saved profile."""
    user_id = _validate_user_id(user_id)
    updates = {}
    if name is not None:
        if not isinstance(name, str) or not name.strip():
            raise ValueError('name must be a non-empty string')
        updates['name'] = name.strip()
    if email is not None:
        updates['email'] = _validate_email(email)
    if not updates:
        raise ValueError('provide at least one profile field to update')

    updates['updated_at'] = datetime.now(timezone.utc)
    db = get_mongodb()
    try:
        user = db.users.find_one_and_update(
            {'user_id': user_id},
            {'$set': updates},
            return_document=ReturnDocument.AFTER,
        )
        if user is None:
            raise LookupError('User was not found')
        return _public_user(user)
    except DuplicateKeyError as error:
        raise ValueError('email is already registered') from error
    finally:
        db.client.close()


def get_preferences(user_id):
    """Read the preference object saved on a user's profile."""
    user = get_user(user_id)
    if user is None:
        raise LookupError('User was not found')
    return deepcopy(user.get('preferences', {}))


def update_preferences(user_id, preferences):
    """Replace a user's preferences with a validated dictionary."""
    user_id = _validate_user_id(user_id)
    if not isinstance(preferences, dict):
        raise ValueError('preferences must be a dictionary')

    db = get_mongodb()
    try:
        user = db.users.find_one_and_update(
            {'user_id': user_id},
            {
                '$set': {
                    'preferences': deepcopy(preferences),
                    'updated_at': datetime.now(timezone.utc),
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        if user is None:
            raise LookupError('User was not found')
        return deepcopy(user['preferences'])
    finally:
        db.client.close()


def require_permission(user_id, permission):
    """Return the profile only when its role grants the requested permission."""
    if permission not in {
            'read_documents', 'write_documents', 'manage_users'}:
        raise ValueError('unknown permission')

    user = get_user(user_id)
    if user is None:
        raise LookupError('User was not found')
    if permission not in ROLE_PERMISSIONS.get(user.get('role'), frozenset()):
        raise PermissionError(
            f"Role '{user.get('role')}' cannot perform '{permission}'"
        )
    return user


def assign_role(actor_user_id, target_user_id, role):
    """Allow an administrator to assign one of the application's known roles."""
    require_permission(actor_user_id, 'manage_users')
    target_user_id = _validate_user_id(target_user_id)
    if role not in VALID_ROLES:
        raise ValueError(f'role must be one of: {", ".join(sorted(VALID_ROLES))}')

    db = get_mongodb()
    try:
        user = db.users.find_one_and_update(
            {'user_id': target_user_id},
            {
                '$set': {
                    'role': role,
                    'updated_at': datetime.now(timezone.utc),
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        if user is None:
            raise LookupError('User was not found')
        return _public_user(user)
    finally:
        db.client.close()
