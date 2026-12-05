# Alia: connection and CQL operations.
import os
from dotenv import load_dotenv
load_dotenv()


def get_cassandra():
    from cassandra.cluster import Cluster
    cluster = Cluster([os.environ['CASSANDRA_HOST']], port=int(os.environ['CASSANDRA_PORT']))
    try:
        return cluster.connect()
    except Exception:
        cluster.shutdown()
        raise

# KEYSPACE AND TABLES
# Based on section 1.4 of the project document.

def init_cassandra(session):
    session.execute("""CREATE KEYSPACE IF NOT EXISTS documents_app
                    WITH replication = {'class': 'SimpleStrategy', 'replication_factor': 1};    
    """)

    session.execute("""CREATE TABLE IF NOT EXISTS documents_app.user_activity_log (
                    user_id text,
                    activity_date date,
                    timestamp timestamp,
                    activity_id uuid,
                    action_type text,
                    document_id text,
                    detail text,
                    PRIMARY KEY ((user_id, activity_date), timestamp, activity_id)
                    ) WITH CLUSTERING ORDER BY (timestamp DESC, activity_id DESC);
    """)

    session.execute("""CREATE TABLE IF NOT EXISTS documents_app.assistant_query_log (
                    user_id text,
                    query_date date,
                    query_timestamp timestamp,
                    query_id uuid,
                    prompt_text text,
                    retrieved_chunks_count int,
                    execution_time_ms int,
                    document_filter_id text,
                    PRIMARY KEY ((user_id, query_date), query_timestamp, query_id)
                    ) WITH CLUSTERING ORDER BY (query_timestamp DESC, query_id DESC);
    """)

    # Denormalized access pattern: recent document events only.
    session.execute("""CREATE TABLE IF NOT EXISTS documents_app.recent_document_activity (
                    user_id text, activity_date date, timestamp timestamp,
                    activity_id uuid, action_type text, document_id text, detail text,
                    PRIMARY KEY ((user_id, activity_date), timestamp, activity_id)
                    ) WITH CLUSTERING ORDER BY (timestamp DESC, activity_id DESC);
    """)
