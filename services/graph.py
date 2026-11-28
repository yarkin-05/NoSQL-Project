from databases.mongodb import get_mongodb
from databases.neo4j import get_neo4j


def _read_mongo_document(user_id, document_id):
    db = get_mongodb()
    try:
        document = db.documents.find_one({
            'user_id': user_id,
            'document_id': document_id,
            'is_deleted': False,
        })
        user = db.users.find_one({'user_id': user_id})
        if document is None:
            raise LookupError('Active document was not found for this user')
        if user is None:
            raise LookupError('Document owner was not found')
        return document, user
    finally:
        db.client.close()


def index_document(user_id, document_id, tags):
    document, user = _read_mongo_document(user_id, document_id)
    stored_tags = document.get('tags', [])
    if not isinstance(stored_tags, list) or any(
            not isinstance(tag, str) or not tag.strip() for tag in stored_tags):
        raise ValueError('MongoDB document tags must be non-empty strings')
    if tags is not None and (
            not isinstance(tags, list)
            or any(not isinstance(tag, str) or not tag.strip() for tag in tags)
            or {tag.strip() for tag in tags} != {tag.strip() for tag in stored_tags}):
        raise ValueError('tags must match the tags stored in MongoDB')
    tag_names = sorted({tag.strip() for tag in stored_tags})

    created_at = document.get('created_at')
    upload_date = created_at.isoformat() if created_at else None
    driver = get_neo4j()
    try:
        with driver.session() as session:
            def write_graph(tx):
                tx.run(
                    """
                    MERGE (u:User {user_id: $user_id})
                    SET u.name = $name, u.email = $email
                    MERGE (d:Document {document_id: $document_id})
                    SET d.title = $title, d.upload_date = $upload_date,
                        d.created_by = $user_id
                    MERGE (u)-[:CREATED]->(d)
                    MERGE (d)-[:OWNED_BY]->(u)
                    WITH d
                    OPTIONAL MATCH (d)-[old:TAGGED_BY]->(:Tag)
                    WITH d, collect(old) AS old_edges
                    FOREACH (edge IN old_edges | DELETE edge)
                    RETURN d.document_id AS document_id
                    """,
                    user_id=user_id,
                    name=user['name'],
                    email=user['email'],
                    document_id=document_id,
                    title=document['title'],
                    upload_date=upload_date,
                ).single()
                tx.run(
                    """
                    MATCH (d:Document {document_id: $document_id})
                    UNWIND $tags AS tag_name
                    MERGE (t:Tag {tag_name: tag_name})
                    MERGE (d)-[:TAGGED_BY]->(t)
                    """,
                    document_id=document_id,
                    tags=tag_names,
                ).consume()
                tx.run(
                    'MATCH (t:Tag) WHERE NOT (t)<-[:TAGGED_BY]-() DELETE t'
                ).consume()

            session.execute_write(write_graph)
        return document_id
    finally:
        driver.close()


def get_related_documents(user_id, document_id):
    _read_mongo_document(user_id, document_id)
    driver = get_neo4j()
    try:
        with driver.session() as session:
            result = session.run(
                """
                MATCH (owner:User {user_id: $user_id})<-[:OWNED_BY]-
                      (source:Document {document_id: $document_id})
                MATCH (source)-[:TAGGED_BY]->(source_tag:Tag)
                WITH owner, source, collect(DISTINCT source_tag.tag_name) AS source_tags
                MATCH (owner)<-[:OWNED_BY]-(candidate:Document)-[:TAGGED_BY]->(candidate_tag:Tag)
                WHERE candidate <> source
                WITH candidate, source_tags,
                     collect(DISTINCT candidate_tag.tag_name) AS candidate_tags
                WITH candidate, source_tags, candidate_tags,
                     size([tag IN source_tags WHERE tag IN candidate_tags]) AS shared
                WITH candidate, shared,
                     size(source_tags) + size(candidate_tags) - shared AS union_size
                WHERE shared > 0 AND union_size > 0
                RETURN candidate.document_id AS document_id,
                       candidate.title AS title,
                       toFloat(shared) / union_size AS jaccard_score
                ORDER BY jaccard_score DESC, document_id
                LIMIT 5
                """,
                user_id=user_id,
                document_id=document_id,
            )
            related = [record.data() for record in result]
    finally:
        driver.close()

    if not related:
        return []

    db = get_mongodb()
    try:
        active_document_ids = set(db.documents.distinct(
            'document_id',
            {
                'user_id': user_id,
                'document_id': {'$in': [item['document_id'] for item in related]},
                'is_deleted': False,
            },
        ))
        return [
            item for item in related
            if item['document_id'] in active_document_ids
        ]
    finally:
        db.client.close()


def remove_document(user_id, document_id):
    driver = get_neo4j()
    try:
        with driver.session() as session:
            def delete_graph(tx):
                summary = tx.run(
                    """
                    MATCH (d:Document {document_id: $document_id})-[:OWNED_BY]->
                          (u:User {user_id: $user_id})
                    DETACH DELETE d
                    """,
                    user_id=user_id,
                    document_id=document_id,
                ).consume()
                return summary.counters.nodes_deleted > 0

            removed = session.execute_write(delete_graph)
            session.run(
                'MATCH (t:Tag) WHERE NOT (t)<-[:TAGGED_BY]-() DELETE t'
            ).consume()
            return removed
    finally:
        driver.close()
