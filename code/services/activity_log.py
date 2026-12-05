# RF-23: Record each document-open event
# RF-24: Record each document-download event.
# RF-25: Record user-login events.
# RF-26: Record keyword and semantic search executions.
# RF-27: Record assistant prompts and processing metrics.
# RF-33: Measure and log each assistant request and response latency.

from datetime import datetime, timezone, date, timedelta
from uuid import uuid4
from DocuMind.code.databases.cassandra import get_cassandra

# Valid user events in the app.     
EVENTS = {'LOGIN', 'UPLOAD', 'OPEN', 'DOWNLOAD', 'UPDATE', 'DELETE',
          'KEYWORD_SEARCH', 'SEMANTIC_SEARCH', 'ASSISTANT_QUERY'}

def _validate_user_id(user_id):
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError('user_id must be a non-empty string')
    
# Helper function to connect to Cassandra,
# execute a query and close the connection.
def _execute(query, parameters, *, fetch=False):
    session = get_cassandra()
    try:
        result = session.execute(query, parameters)
        return list(result) if fetch else None
    finally:
        session.cluster.shutdown()

# Register user activity in the app.
# RF-23 to RF-26
def log_activity(user_id, action, document_id=None, detail=None):
    _validate_user_id(user_id)

    if action not in EVENTS:
        raise ValueError('Unknown activity event')

    # Validate document ID for document-related events.
    if action in ('UPLOAD', 'OPEN', 'DOWNLOAD', 'UPDATE', 'DELETE'):
        if not isinstance(document_id, str) or not document_id.strip():
            raise ValueError('document_id is required for this event')

    now = datetime.now(timezone.utc)

    values = (user_id, now.date(), now, uuid4(), action, document_id, detail)
    columns = "(user_id, activity_date, timestamp, activity_id, action_type, document_id, detail)"
    placeholders = "VALUES (%s, %s, %s, %s, %s, %s, %s)"
    insert = f"INSERT INTO documents_app.user_activity_log {columns} {placeholders}"
    if action in {'UPLOAD', 'DOWNLOAD', 'OPEN'}:
        recent = f"INSERT INTO documents_app.recent_document_activity {columns} {placeholders}"
        # Logged batch: same event ID and timestamp in both projections.
        _execute(f"BEGIN BATCH {insert}; {recent}; APPLY BATCH", values + values)
    else:
        _execute(insert, values)
    return values[3]


# RF-23 : RF-26
def get_activity(user_id, activity_date):
    _validate_user_id(user_id)

    return _execute(
        """SELECT user_id, activity_date, timestamp, activity_id,
                  action_type, document_id, detail
           FROM documents_app.user_activity_log
           WHERE user_id = %s AND activity_date = %s""",
        (user_id, activity_date),
        fetch=True,
    )

# Register assistant prompts and processing metrics.
# RF-27 and RF-33
def log_assistant_query(user_id, question, retrieved_chunks_count, execution_time_ms, document_id=None):
    _validate_user_id(user_id)

    if not isinstance(question, str) or not question.strip():
        raise ValueError('Question must be a non-empty string')
    
    if not isinstance(retrieved_chunks_count, int) or retrieved_chunks_count < 0:
        raise ValueError('retrieved_chunks_count must be a non-negative integer')

    if not isinstance(execution_time_ms, int) or execution_time_ms < 0:
        raise ValueError('execution_time_ms must be a non-negative integer')

    now = datetime.now(timezone.utc)
    _execute(
        """INSERT INTO documents_app.assistant_query_log
           (user_id, query_date, query_timestamp, query_id, prompt_text,
            retrieved_chunks_count, execution_time_ms, document_filter_id)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
        (
            user_id,
            now.date(),
            now,
            uuid4(),
            question,
            retrieved_chunks_count,
            execution_time_ms,
            document_id,
        ),
    )

# Retrieve recent document activities.
# Section 1.1.1.2
def get_recent_document_activity(user_id, activity_date, limit=10):
    if limit <= 0:
        raise ValueError('Limit must be positive')

    _validate_user_id(user_id)
    return _execute(
        """SELECT * FROM documents_app.recent_document_activity
           WHERE user_id = %s AND activity_date = %s LIMIT %s""",
        (user_id, activity_date, limit), fetch=True)

# Retrieve activity history across daily partitions.
# Section 1.1.1.3
def get_activity_history(user_id, start_date, end_date):
    _validate_user_id(user_id)

    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)

    if (end - start).days > 30:
        raise ValueError('History is limited to 31 daily partitions per request')
    if start > end:
        raise ValueError('Invalid date range')

    history = []
    current_date = end

    while current_date >= start:
        activities = get_activity(user_id, current_date)
        history.extend(activities)
        current_date -= timedelta(days=1)

    return history

# Retrieve assistant query history.
# RF-27 and RF-33
def get_assistant_history(user_id, query_date, limit=10):
    _validate_user_id(user_id)

    if limit <= 0:
        raise ValueError('Limit must be positive')

    return _execute(
        """SELECT *
           FROM documents_app.assistant_query_log
           WHERE user_id = %s AND query_date = %s
           LIMIT %s""",
        (user_id, query_date, limit),
        fetch=True
    )
