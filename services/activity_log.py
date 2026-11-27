# Alia | RF-23 a RF-27 y RF-33
from datetime import datetime, timezone
from uuid import uuid4
from databases.cassandra import get_cassandra

EVENTS = {'LOGIN', 'UPLOAD', 'OPEN', 'DOWNLOAD', 'UPDATE', 'DELETE',
          'KEYWORD_SEARCH', 'SEMANTIC_SEARCH', 'ASSISTANT_QUERY'}


def log_activity(user_id, action, document_id=None, detail=None):
    if action not in EVENTS:
        raise ValueError('Unknown activity event')
    now = datetime.now(timezone.utc)
    session = get_cassandra()
    try:
        session.execute("""INSERT INTO documents_app.user_activity_log
            (user_id, activity_date, timestamp, activity_id, action_type, document_id, detail)
            VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (user_id, now.date(), now, uuid4(), action, document_id, detail))
    finally:
        session.cluster.shutdown()


def get_activity(user_id, activity_date):
    # TODO: consultar particion (user_id, activity_date), sin ALLOW FILTERING.
    raise NotImplementedError('TODO: get_activity')


def log_assistant_query(user_id, question, retrieved_chunks_count, execution_time_ms, document_id=None):
    # TODO: INSERT en assistant_query_log, fecha UTC y UUID.
    raise NotImplementedError('TODO: log_assistant_query')
