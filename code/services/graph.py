from datetime import datetime, timezone

from DocuMind.code.databases.mongodb import get_mongodb
from DocuMind.code.databases.neo4j import get_neo4j


def _read_mongo_document(user_id, document_id, include_deleted=False):
    """Load an owned MongoDB document and its user before graph operations."""
    db = get_mongodb()
    try:
        query = {'user_id': user_id, 'document_id': document_id}
        if not include_deleted:
            query['is_deleted'] = False
        document = db.documents.find_one(query)
        user = db.users.find_one({'user_id': user_id})
        if document is None:
            raise LookupError('Document was not found for this user')
        if user is None:
            raise LookupError('Document owner was not found')
        return document, user
    finally:
        db.client.close()


def _active_owned_documents(user_id, candidate_ids):
    """Discard graph candidates that are deleted or no longer owned in MongoDB."""
    if not candidate_ids:
        return set()
    db = get_mongodb()
    try:
        return set(db.documents.distinct(
            'document_id',
            {
                'user_id': user_id,
                'document_id': {'$in': candidate_ids},
                'is_deleted': False,
            },
        ))
    finally:
        db.client.close()


def index_document(user_id, document_id, tags=None):
    """Upsert one MongoDB-owned document and its tag edges into Neo4j."""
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

    upload_date = document.get('created_at')
    if isinstance(upload_date, datetime) and upload_date.tzinfo is None:
        # MongoDB may return naive UTC datetimes unless timezone awareness is enabled.
        upload_date = upload_date.replace(tzinfo=timezone.utc)

    driver = get_neo4j()
    try:
        with driver.session() as session:
            def write_graph(tx):
                # Prevent a stale graph record from transferring another owner's ID.
                existing = tx.run(
                    """
                    MATCH (d:Document {document_id: $document_id})
                    OPTIONAL MATCH (d)-[:OWNED_BY]->(owner:User)
                    RETURN collect(DISTINCT owner.user_id) AS owner_ids
                    """,
                    document_id=document_id,
                ).single()
                owner_ids = [
                    owner_id for owner_id in (existing['owner_ids'] or [])
                    if owner_id is not None
                ] if existing is not None else []
                if any(owner_id != user_id for owner_id in owner_ids):
                    raise PermissionError(
                        'document_id is already assigned to a different graph owner'
                    )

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
                    """,
                    user_id=user_id,
                    name=user['name'],
                    email=user['email'],
                    document_id=document_id,
                    title=document['title'],
                    upload_date=upload_date,
                ).consume()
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
    finally:
        driver.close()
    return document_id


def get_related_documents(user_id, document_id):
    """Return up to five active, same-owner documents ranked by tag Jaccard score."""
    _read_mongo_document(user_id, document_id)
    driver = get_neo4j()
    try:
        with driver.session() as session:
            result = session.run(
                """
                MATCH (owner:User {user_id: $user_id})<-[:OWNED_BY]-
                      (source:Document {document_id: $document_id})
                MATCH (source)-[:TAGGED_BY]->(source_tag:Tag)
                WITH owner, source,
                     collect(DISTINCT source_tag.tag_name) AS source_tags
                MATCH (owner)<-[:OWNED_BY]-
                      (candidate:Document)-[:TAGGED_BY]->(candidate_tag:Tag)
                WHERE candidate <> source
                WITH candidate, source_tags,
                     collect(DISTINCT candidate_tag.tag_name) AS candidate_tags
                WITH candidate, source_tags, candidate_tags,
                     size([tag IN source_tags
                           WHERE tag IN candidate_tags]) AS shared
                WITH candidate, shared,
                     size(source_tags) + size(candidate_tags) - shared AS union_size
                WHERE shared > 0 AND union_size > 0
                RETURN candidate.document_id AS document_id,
                       candidate.title AS title,
                       toFloat(shared) / union_size AS jaccard_score
                ORDER BY jaccard_score DESC, document_id
                """,
                user_id=user_id,
                document_id=document_id,
            )
            related = [record.data() for record in result]
    finally:
        driver.close()

    active_ids = _active_owned_documents(
        user_id, [item['document_id'] for item in related]
    )
    return [
        item for item in related if item['document_id'] in active_ids
    ][:5]


def get_two_hop_documents(user_id, document_id):
    """Traverse Document → Tag → Document and return active owned matches."""
    _read_mongo_document(user_id, document_id)
    driver = get_neo4j()
    try:
        with driver.session() as session:
            result = session.run(
                """
                MATCH (owner:User {user_id: $user_id})<-[:OWNED_BY]-
                      (source:Document {document_id: $document_id})
                MATCH (source)-[:TAGGED_BY]->(tag:Tag)<-[:TAGGED_BY]-
                      (related:Document)-[:OWNED_BY]->(owner)
                WHERE related <> source
                RETURN DISTINCT related.document_id AS document_id,
                       related.title AS title,
                       tag.tag_name AS shared_tag
                ORDER BY document_id, shared_tag
                """,
                user_id=user_id,
                document_id=document_id,
            )
            related = [record.data() for record in result]
    finally:
        driver.close()

    active_ids = _active_owned_documents(
        user_id, [item['document_id'] for item in related]
    )
    return [item for item in related if item['document_id'] in active_ids][:10]


def get_document_author(user_id, document_id):
    """Find a document's creator while verifying the caller owns the document."""
    _read_mongo_document(user_id, document_id)
    driver = get_neo4j()
    try:
        with driver.session() as session:
            result = session.run(
                """
                MATCH (author:User)-[:CREATED]->
                      (document:Document {document_id: $document_id})
                MATCH (document)-[:OWNED_BY]->(:User {user_id: $user_id})
                RETURN author.user_id AS user_id,
                       author.name AS name,
                       document.title AS title
                """,
                user_id=user_id,
                document_id=document_id,
            ).single()
            if result is None:
                raise LookupError('Document creator was not found in Neo4j')
            return result.data()
    finally:
        driver.close()


def remove_document(user_id, document_id):
    """Remove a soft-deleted document from Neo4j without deleting its user node."""
    _read_mongo_document(user_id, document_id, include_deleted=True)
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
