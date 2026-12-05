import mimetypes
import shutil
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

from DocuMind.code.databases.mongodb import get_mongodb
from DocuMind.code.services.users import require_permission, require_session


# Keep uploaded files inside the project, not at a caller-provided destination.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
UPLOADS_DIR = PROJECT_ROOT / 'data' / 'uploads'
SUPPORTED_EXTENSIONS = {'.pdf', '.txt', '.md'}


def _public_document(document):
    """Return document metadata without MongoDB's internal ObjectId."""
    if document is None:
        return None
    result = dict(document)
    result.pop('_id', None)
    return result


def _normalize_tags(tags):
    """Trim tags and remove duplicates while preserving their input order."""
    if not isinstance(tags, (list, tuple)):
        raise ValueError('tags must be a list of strings')
    normalized = []
    for tag in tags:
        if not isinstance(tag, str) or not tag.strip():
            raise ValueError('each tag must be a non-empty string')
        value = tag.strip()
        if value not in normalized:
            normalized.append(value)
    return normalized


def _validate_upload(file_path, title, tags, category, summary):
    """Validate metadata and accept only the document formats in the design."""
    source = Path(file_path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f'Document file does not exist: {source}')
    if source.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ValueError('Only PDF, TXT, and Markdown documents are supported')
    if not isinstance(title, str) or not title.strip():
        raise ValueError('title must be a non-empty string')
    if not isinstance(category, str) or not category.strip():
        raise ValueError('category must be a non-empty string')
    if summary is not None and not isinstance(summary, str):
        raise ValueError('summary must be a string')

    mime_type = mimetypes.guess_type(source.name)[0]
    if mime_type is None:
        mime_type = 'application/pdf' if source.suffix.lower() == '.pdf' else 'text/plain'
    return source.resolve(), title.strip(), _normalize_tags(tags), category.strip(), (
        summary.strip() if summary is not None else ''
    ), mime_type


def _destination_for(user_id, document_id, version, source):
    """Build a safe, deterministic per-document path inside the upload folder."""
    folder_id = sha256(f'{user_id}:{document_id}'.encode('utf-8')).hexdigest()
    destination = UPLOADS_DIR / folder_id / f'v{version}_{source.name}'
    destination.parent.mkdir(parents=True, exist_ok=True)
    return destination


def _change_storage_used(db, user_id, byte_delta, enforce_quota=False):
    """Update the cached usage counter, atomically checking positive quota changes."""
    now = datetime.now(timezone.utc)
    query = {'user_id': user_id}
    if enforce_quota and byte_delta > 0:
        query['$expr'] = {
            '$lte': [
                {'$add': [{'$ifNull': ['$storage_used_bytes', 0]}, byte_delta]},
                '$storage_quota_bytes',
            ]
        }
    elif byte_delta < 0:
        query['storage_used_bytes'] = {'$gte': -byte_delta}

    updated_user = db.users.find_one_and_update(
        query,
        {
            '$inc': {'storage_used_bytes': byte_delta},
            '$set': {'updated_at': now},
        },
        return_document=ReturnDocument.AFTER,
    )
    if updated_user is not None:
        return updated_user

    if db.users.find_one({'user_id': user_id}) is None:
        raise LookupError('User was not found')
    if enforce_quota and byte_delta > 0:
        raise ValueError('Upload would exceed the user storage quota')
    raise RuntimeError('Stored storage usage is inconsistent with this operation')


def _sync_graph(user_id, document):
    """Mirror an active MongoDB document and its tags into Neo4j."""
    from DocuMind.code.services.graph import index_document

    index_document(user_id, document['document_id'], document['tags'])


def _sync_document_integrations(user_id, document, activity):
    """Synchronize a committed document before reporting its write as complete."""
    from DocuMind.code.services.activity_log import log_activity
    from DocuMind.code.services.semantic_search import index_document

    document_id = document['document_id']
    integrations = (
        ('Neo4j graph indexing', lambda: _sync_graph(user_id, document)),
        ('ChromaDB vector indexing',
         lambda: index_document(user_id, document_id)),
        (f'Cassandra {activity} logging',
         lambda: log_activity(user_id, activity, document_id)),
    )
    for name, synchronize in integrations:
        try:
            synchronize()
        except Exception as error:
            raise RuntimeError(
                f"MongoDB saved document '{document_id}', but {name} failed. "
                "The write is only partially synchronized; do not repeat it "
                "with the same document ID."
            ) from error


def _document_filter(user_id, category=None, tag=None, mime_type=None,
                     include_deleted=False):
    """Build owner-scoped filters shared by document listing and search."""
    query = {'user_id': user_id}
    if not include_deleted:
        query['is_deleted'] = False
    if category is not None:
        query['category'] = category
    if tag is not None:
        query['tags'] = tag
    if mime_type is not None:
        query['mime_type'] = mime_type
    return query


def upload_document(session_token, file_path, title, tags, document_id=None,
                    category='Uncategorized', summary=''):
    """Require a login session, save the document, and synchronize its tags."""
    user = require_session(session_token)
    user_id = user['user_id']
    require_permission(user_id, 'write_documents')
    source, title, tags, category, summary, mime_type = _validate_upload(
        file_path, title, tags, category, summary
    )
    document_id = document_id or str(uuid4())
    if not isinstance(document_id, str) or not document_id.strip():
        raise ValueError('document_id must be a non-empty string')
    document_id = document_id.strip()

    now = datetime.now(timezone.utc)
    file_size = source.stat().st_size
    destination = _destination_for(user_id, document_id, 1, source)
    storage_path = destination.relative_to(PROJECT_ROOT).as_posix()
    db = get_mongodb()
    try:
        # Reserve quota before copying so concurrent uploads cannot exceed it.
        _change_storage_used(db, user_id, file_size, enforce_quota=True)
        try:
            shutil.copy2(source, destination)
        except OSError:
            _change_storage_used(db, user_id, -file_size)
            destination.unlink(missing_ok=True)
            raise

        document = {
            'document_id': document_id,
            'user_id': user_id,
            'title': title,
            'file_name': source.name,
            'file_size_byte': file_size,
            'mime_type': mime_type,
            'storage_path': storage_path,
            'category': category,
            'tags': tags,
            'summary': summary,
            'is_deleted': False,
            'versions': [{
                'version': 1,
                'storage_path': storage_path,
                'uploaded_at': now,
                'file_size_byte': file_size,
            }],
            'created_at': now,
            'updated_at': now,
        }
        try:
            db.documents.insert_one(document)
        except DuplicateKeyError as error:
            _change_storage_used(db, user_id, -file_size)
            destination.unlink(missing_ok=True)
            raise ValueError('document_id is already in use') from error
        except PyMongoError:
            _change_storage_used(db, user_id, -file_size)
            destination.unlink(missing_ok=True)
            raise
    finally:
        db.client.close()

    _sync_document_integrations(user_id, document, 'UPLOAD')
    return document


def get_document(user_id, document_id, include_deleted=False):
    """Fetch one document only when it belongs to the requesting user."""
    require_permission(user_id, 'read_documents')
    query = _document_filter(user_id, include_deleted=include_deleted)
    query['document_id'] = document_id
    db = get_mongodb()
    try:
        return _public_document(db.documents.find_one(query))
    finally:
        db.client.close()


def list_documents(user_id, category=None, tag=None, mime_type=None,
                   include_deleted=False):
    """List a user's documents, optionally filtering by category, tag, or type."""
    require_permission(user_id, 'read_documents')
    query = _document_filter(
        user_id, category, tag, mime_type, include_deleted
    )
    db = get_mongodb()
    try:
        cursor = db.documents.find(query).sort([
            ('updated_at', -1),
            ('document_id', 1),
        ])
        return [_public_document(document) for document in cursor]
    finally:
        db.client.close()


def search_documents(user_id, search_text, category=None, tag=None):
    """Search active documents by indexed title/summary text and optional filters."""
    require_permission(user_id, 'read_documents')
    if not isinstance(search_text, str) or not search_text.strip():
        raise ValueError('search_text must be a non-empty string')

    query = _document_filter(user_id, category=category, tag=tag)
    query['$text'] = {'$search': search_text.strip()}
    db = get_mongodb()
    try:
        cursor = db.documents.find(
            query, {'score': {'$meta': 'textScore'}}
        ).sort([
            ('score', {'$meta': 'textScore'}),
            ('updated_at', -1),
        ])
        return [_public_document(document) for document in cursor]
    finally:
        db.client.close()


def update_document(user_id, document_id, title=None, summary=None,
                    category=None, tags=None):
    """Update editable metadata and refresh graph relationships when tags change."""
    require_permission(user_id, 'write_documents')
    updates = {}
    if title is not None:
        if not isinstance(title, str) or not title.strip():
            raise ValueError('title must be a non-empty string')
        updates['title'] = title.strip()
    if summary is not None:
        if not isinstance(summary, str):
            raise ValueError('summary must be a string')
        updates['summary'] = summary.strip()
    if category is not None:
        if not isinstance(category, str) or not category.strip():
            raise ValueError('category must be a non-empty string')
        updates['category'] = category.strip()
    if tags is not None:
        updates['tags'] = _normalize_tags(tags)
    if not updates:
        raise ValueError('provide at least one document field to update')
    updates['updated_at'] = datetime.now(timezone.utc)

    db = get_mongodb()
    try:
        document = db.documents.find_one_and_update(
            _document_filter(user_id) | {'document_id': document_id},
            {'$set': updates},
            return_document=ReturnDocument.AFTER,
        )
        if document is None:
            raise LookupError('Active document was not found for this user')
    finally:
        db.client.close()

    if tags is not None or title is not None:
        _sync_graph(user_id, document)
    return _public_document(document)


def replace_document(user_id, document_id, file_path, title=None,
                     summary=None, category=None, tags=None):
    """Save a new file version while keeping prior paths in the version history."""
    require_permission(user_id, 'write_documents')
    source, _, normalized_tags, new_category, new_summary, mime_type = _validate_upload(
        file_path,
        title if title is not None else Path(file_path).stem,
        tags if tags is not None else [],
        category if category is not None else 'Uncategorized',
        summary if summary is not None else '',
    )

    db = get_mongodb()
    try:
        current = db.documents.find_one(
            _document_filter(user_id) | {'document_id': document_id}
        )
        if current is None:
            raise LookupError('Active document was not found for this user')
        # Preserve current metadata when an optional replacement field is omitted.
        new_title = title.strip() if title is not None else current['title']
        new_category = category.strip() if category is not None else current['category']
        new_summary = summary.strip() if summary is not None else current.get('summary', '')
        new_tags = normalized_tags if tags is not None else current.get('tags', [])
        versions = current.get('versions') or [{
            'version': 1,
            'storage_path': current['storage_path'],
            'file_size_byte': current['file_size_byte'],
        }]
        version_number = max(item['version'] for item in versions) + 1
        file_size = source.stat().st_size
        byte_delta = file_size - current['file_size_byte']
        destination = _destination_for(
            user_id, document_id, version_number, source
        )
        storage_path = destination.relative_to(PROJECT_ROOT).as_posix()

        # Keep the user's cached quota usage in sync with the active version.
        _change_storage_used(
            db, user_id, byte_delta, enforce_quota=byte_delta > 0
        )
        try:
            shutil.copy2(source, destination)
        except OSError:
            _change_storage_used(db, user_id, -byte_delta)
            destination.unlink(missing_ok=True)
            raise

        now = datetime.now(timezone.utc)
        updated = db.documents.find_one_and_update(
            _document_filter(user_id) | {'document_id': document_id},
            {
                '$set': {
                    'title': new_title,
                    'file_name': source.name,
                    'file_size_byte': file_size,
                    'mime_type': mime_type,
                    'storage_path': storage_path,
                    'category': new_category,
                    'tags': new_tags,
                    'summary': new_summary,
                    'updated_at': now,
                },
                '$push': {
                    'versions': {
                        'version': version_number,
                        'storage_path': storage_path,
                        'uploaded_at': now,
                        'file_size_byte': file_size,
                    }
                },
            },
            return_document=ReturnDocument.AFTER,
        )
        if updated is None:
            _change_storage_used(db, user_id, -byte_delta)
            destination.unlink(missing_ok=True)
            raise LookupError('Active document was not found for this user')
    except PyMongoError:
        # Preserve the source file/version if MongoDB reports an ambiguous write.
        raise
    finally:
        db.client.close()

    _sync_document_integrations(user_id, updated, 'UPDATE')
    return _public_document(updated)


def delete_document(user_id, document_id):
    """Soft-delete an owned document, free its active quota, and remove its graph node."""
    require_permission(user_id, 'write_documents')
    db = get_mongodb()
    try:
        deleted = db.documents.find_one_and_update(
            _document_filter(user_id) | {'document_id': document_id},
            {
                '$set': {
                    'is_deleted': True,
                    'updated_at': datetime.now(timezone.utc),
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        if deleted is None:
            raise LookupError('Active document was not found for this user')
        _change_storage_used(
            db, user_id, -deleted['file_size_byte']
        )
    finally:
        db.client.close()

    # Retain MongoDB metadata and local versions; only remove the graph projection.
    from DocuMind.code.services.graph import remove_document

    remove_document(user_id, document_id)
    return _public_document(deleted)
