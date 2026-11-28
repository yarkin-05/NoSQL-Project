from databases.mongodb import get_mongodb


def storage_by_type(user_id):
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
