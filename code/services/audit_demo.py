"""Local trusted CLI for the Cassandra/Chroma portion. Not an authentication boundary."""
import argparse
import json
from datetime import datetime, timezone

from DocuMind.code.services import activity_log as log


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest='command', required=True)
    commands.add_parser('init')
    commands.add_parser('seed-demo')
    commands.add_parser('reindex-all', help='Rebuild vectors for all active MongoDB documents (local admin only)')
    for name in ('activity', 'recent', 'assistant-history', 'history', 'search', 'ask', 'index', 'remove-vectors'):
        cmd = commands.add_parser(name)
        cmd.add_argument('user_id')
        if name in ('activity', 'recent', 'assistant-history'):
            cmd.add_argument('--date', default=datetime.now(timezone.utc).date().isoformat())
        if name == 'history':
            cmd.add_argument('start'); cmd.add_argument('end')
        if name in ('search', 'ask'):
            cmd.add_argument('question'); cmd.add_argument('--document-id')
        if name in ('index', 'remove-vectors'):
            cmd.add_argument('document_id')
    a = p.parse_args()
    if a.command == 'init':
        from DocuMind.code.databases.cassandra import get_cassandra, init_cassandra
        from DocuMind.code.databases.chromadb_client import get_chromadb, init_chromadb
        session = get_cassandra()
        try:
            init_cassandra(session)
        finally:
            session.cluster.shutdown()
        print(init_chromadb(get_chromadb()).name)
        return
    if a.command == 'seed-demo':
        from DocuMind.code.services.seed_cassandra_chroma import seed_demo
        seed_demo(); return
    if a.command == 'reindex-all':
        from DocuMind.code.databases.mongodb import get_mongodb
        from DocuMind.code.services.semantic_search import index_document
        db = get_mongodb()
        try:
            documents = list(db.documents.find({'is_deleted': False}, {'user_id': 1, 'document_id': 1}))
        finally:
            db.client.close()
        results = []
        for doc in documents:
            try:
                results.append({'document_id': doc['document_id'], 'chunks': index_document(doc['user_id'], doc['document_id'])})
            except Exception as exc:
                results.append({'document_id': doc.get('document_id'), 'error': str(exc)})
        print(json.dumps(results, ensure_ascii=False, indent=2))
        if any('error' in row for row in results):
            raise SystemExit(1)
        return
    from DocuMind.code.services import semantic_search as vector
    from DocuMind.code.services.assistant import ask_assistant
    if a.command == 'activity': result = log.get_activity(a.user_id, a.date)
    elif a.command == 'recent': result = log.get_recent_document_activity(a.user_id, a.date)
    elif a.command == 'assistant-history': result = log.get_assistant_history(a.user_id, a.date)
    elif a.command == 'history': result = log.get_activity_history(a.user_id, a.start, a.end)
    elif a.command == 'search': result = vector.semantic_search(a.user_id, a.question, document_id=a.document_id)
    elif a.command == 'ask': result = ask_assistant(a.user_id, a.question, a.document_id)
    elif a.command == 'index': result = vector.index_document(a.user_id, a.document_id)
    else: result = vector.remove_document(a.user_id, a.document_id)
    if isinstance(result, list):
        result = [r._asdict() if hasattr(r, '_asdict') else r for r in result]
    print(json.dumps(result, default=str, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
