"""Optional local demo fixtures, not production account/document creation."""
from datetime import datetime, timezone
from pathlib import Path
import mimetypes
from DocuMind.code.databases.mongodb import get_mongodb
from DocuMind.code.services.semantic_search import index_document
from DocuMind.code.services.activity_log import log_activity

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = [('aly01', 'doc001', 'nosql-fundamentals.md', ['nosql', 'databases', 'rag']),
           ('aly01', 'doc002', 'retrieval-notes.md', ['nosql', 'rag']),
           ('demo_other', 'doc003', 'private-gardening.md', ['gardening'])]


def seed_demo():
    db = get_mongodb()
    try:
        for owner, ident, filename, tags in SAMPLES:
            path = ROOT / 'data' / 'sample_documents' / filename
            now = datetime.now(timezone.utc)
            selector = {'user_id': owner, 'document_id': ident}
            existing = db.documents.find_one({'document_id': ident})
            if existing and (existing['user_id'] != owner or not existing.get('demo_fixture')):
                raise ValueError(f'{ident} already exists outside the demo; refusing to overwrite')
            doc = dict(selector, title=path.stem, file_name=filename, storage_path=str(path),
                       file_size_byte=path.stat().st_size, mime_type=mimetypes.guess_type(filename)[0] or 'text/plain',
                       category='Coursework', tags=tags, summary=path.stem, is_deleted=False,
                       versions=[{'version': 1, 'storage_path': str(path)}], updated_at=now, demo_fixture=True)
            db.documents.update_one(selector, {'$set': doc, '$setOnInsert': {'created_at': now}}, upsert=True)
            count = index_document(owner, ident)
            log_activity(owner, 'UPLOAD', ident, 'Local demo fixture indexed')
            print(f'{owner}/{ident}: {count} chunks')
    finally:
        db.client.close()
