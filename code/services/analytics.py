from DocuMind.code.databases.mongodb import get_mongodb
from DocuMind.code.services.users import require_permission


def storage_by_user(actor_user_id):
    """Aggregate active document counts and bytes for every account."""
    require_permission(actor_user_id, 'manage_users')
    db = get_mongodb()
    try:
        users = list(db.users.find({}, {'user_id': 1}))
        totals = db.documents.aggregate([
            {'$match': {'is_deleted': False}},
            {'$group': {
                '_id': '$user_id',
                'file_count': {'$sum': 1},
                'used_bytes': {'$sum': '$file_size_byte'},
            }},
        ])
        by_user = {row['_id']: row for row in totals}
        return [
            {
                'user_id': user['user_id'],
                'file_count': by_user.get(
                    user['user_id'], {}
                ).get('file_count', 0),
                'used_bytes': by_user.get(
                    user['user_id'], {}
                ).get('used_bytes', 0),
            }
            for user in users
        ]
    finally:
        db.client.close()


def storage_by_type(user_id):
    """Aggregate one user's active storage, grouped by MIME type."""
    require_permission(user_id, 'read_documents')
    pipeline = [
        {'$match': {'user_id': user_id, 'is_deleted': False}},
        {'$group': {
            '_id': '$mime_type',
            'file_count': {'$sum': 1},
            'used_bytes': {'$sum': '$file_size_byte'},
        }},
        {'$sort': {'used_bytes': -1, '_id': 1}},
    ]

    db = get_mongodb()
    try:
        return list(db.documents.aggregate(pipeline))
    finally:
        db.client.close()


def top_tags(user_id):
    """Return the five most frequent tags on one user's active documents."""
    require_permission(user_id, 'read_documents')
    pipeline = [
        {'$match': {'user_id': user_id, 'is_deleted': False}},
        {'$unwind': '$tags'},
        {'$group': {'_id': '$tags', 'usage_count': {'$sum': 1}}},
        {'$project': {'_id': 0, 'tag_name': '$_id', 'usage_count': 1}},
        {'$sort': {'usage_count': -1, 'tag_name': 1}},
        {'$limit': 5},
    ]

    db = get_mongodb()
    try:
        return list(db.documents.aggregate(pipeline))
    finally:
        db.client.close()


def quota_usage(user_id):
    """Compare active document bytes with the user's configured storage quota."""
    require_permission(user_id, 'read_documents')
    db = get_mongodb()
    try:
        user = db.users.find_one(
            {'user_id': user_id},
            {'storage_quota_bytes': 1},
        )
        if user is None:
            raise LookupError('User was not found')

        totals = list(db.documents.aggregate([
            {'$match': {'user_id': user_id, 'is_deleted': False}},
            {'$group': {'_id': None, 'used_bytes': {'$sum': '$file_size_byte'}}},
        ]))
        used_bytes = totals[0]['used_bytes'] if totals else 0
        quota_bytes = user['storage_quota_bytes']
        usage_percent = (used_bytes / quota_bytes * 100) if quota_bytes else 0
        return {
            'user_id': user_id,
            'used_bytes': used_bytes,
            'quota_bytes': quota_bytes,
            'remaining_bytes': max(quota_bytes - used_bytes, 0),
            'usage_percent': usage_percent,
        }
    finally:
        db.client.close()
