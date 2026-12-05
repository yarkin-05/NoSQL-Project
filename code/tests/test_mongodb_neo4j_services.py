import tempfile
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from DocuMind.code.services import analytics, documents, users
from pymongo.errors import DuplicateKeyError

import DocuMind.code.cli as cli
from DocuMind.code.services import graph


class FakeMongoCollection:
    """Provide the small MongoDB collection interface used by these tests."""

    def __init__(self, user=None):
        self.user = deepcopy(user)
        self.records = []
        self.insert_error = None
        self.aggregate_result = []

    def find_one(self, query, projection=None):
        if self.user and self._matches(self.user, query):
            return deepcopy(self.user)
        for record in self.records:
            if self._matches(record, query):
                return deepcopy(record)
        return None

    def find_one_and_update(self, query, update, return_document=None):
        record = None
        if self.user and self._matches(self.user, query):
            record = self.user
            delta = update.get('$inc', {}).get('storage_used_bytes', 0)
            if '$expr' in query and record['storage_used_bytes'] + delta > \
                    record['storage_quota_bytes']:
                return None
            if record['storage_used_bytes'] < -delta:
                return None
        else:
            record = next(
                (item for item in self.records if self._matches(item, query)),
                None,
            )
        if record is None:
            return None

        for field, delta in update.get('$inc', {}).items():
            record[field] = record.get(field, 0) + delta
        record.update(update.get('$set', {}))
        for field, item in update.get('$push', {}).items():
            record.setdefault(field, []).append(item)
        return deepcopy(record)

    def insert_one(self, record):
        # simulate a duplicate key error
        if self.insert_error is not None:
            raise self.insert_error
        self.records.append(deepcopy(record))
        return SimpleNamespace(inserted_id='inserted')

    def delete_one(self, query):
        matching = next(
            (item for item in self.records if self._matches(item, query)),
            None,
        )
        if matching is not None:
            self.records.remove(matching)
            return SimpleNamespace(deleted_count=1)
        return SimpleNamespace(deleted_count=0)

    def aggregate(self, pipeline):
        self.last_pipeline = pipeline
        return iter(deepcopy(self.aggregate_result))

    @staticmethod
    def _matches(record, query):
        for key, value in query.items():
            if key == '$expr':
                continue
            actual = record.get(key)
            if isinstance(value, dict) and '$gte' in value:
                if actual is None or actual < value['$gte']:
                    return False
            elif actual != value:
                return False
        return True


class FakeMongoDatabase:
    def __init__(self, user):
        self.client = MagicMock()
        self.users = FakeMongoCollection(user)
        self.documents = FakeMongoCollection()
        self.sessions = FakeMongoCollection()


class MongoServiceTests(unittest.TestCase):
    def setUp(self):
        self.user = {
            'user_id': 'aly01',
            'name': 'Aly',
            'email': 'aly@example.test',
            'role': 'student',
            'preferences': {},
            'storage_quota_bytes': 100,
            'storage_used_bytes': 0,
        }

    def test_public_user_does_not_expose_password_or_object_id(self):
        public = users._public_user({
            '_id': 'internal-id',
            'user_id': 'aly01',
            'password_hash': 'hash',
        })

        self.assertEqual(public, {'user_id': 'aly01'})

    def test_read_only_role_cannot_write_documents(self):
        with patch('services.users.get_user', return_value={
                'user_id': 'aly01', 'role': 'read_only'}):
            with self.assertRaises(PermissionError):
                users.require_permission('aly01', 'write_documents')

    def test_create_session_stores_only_a_hash_of_the_token(self):
        db = FakeMongoDatabase(self.user)
        token = 'raw-session-token'

        with (
            patch('services.users.get_mongodb', return_value=db),
            patch('services.users.token_urlsafe', return_value=token),
        ):
            created_token = users.create_session('aly01')

        self.assertEqual(created_token, token)
        self.assertEqual(db.sessions.records[0]['token_hash'],
                         sha256(token.encode('utf-8')).hexdigest())
        self.assertNotIn('token', db.sessions.records[0])

    def test_get_session_user_looks_up_active_token_and_hides_password(self):
        db = FakeMongoDatabase(self.user)
        db.sessions.find_one = MagicMock(return_value={'user_id': 'aly01'})
        token = 'raw-session-token'

        with patch('services.users.get_mongodb', return_value=db):
            user = users.get_session_user(token)

        self.assertEqual(user['user_id'], 'aly01')
        self.assertNotIn('password_hash', user)
        query = db.sessions.find_one.call_args.args[0]
        self.assertEqual(
            query['token_hash'], sha256(token.encode('utf-8')).hexdigest()
        )
        self.assertIn('$gt', query['expires_at'])

    def test_require_session_rejects_an_invalid_token(self):
        with patch('services.users.get_session_user', return_value=None):
            with self.assertRaisesRegex(PermissionError, 'login session'):
                users.require_session('invalid-token')

    def test_revoke_session_deletes_the_hashed_token(self):
        db = FakeMongoDatabase(self.user)
        db.sessions.records.append({
            'token_hash': sha256(b'raw-session-token').hexdigest(),
        })

        with patch('services.users.get_mongodb', return_value=db):
            revoked = users.revoke_session('raw-session-token')

        self.assertTrue(revoked)
        self.assertEqual(db.sessions.records, [])

    def test_upload_copies_file_saves_metadata_and_reserves_quota(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / 'starter.md'
            source.write_text('A small test note.', encoding='utf-8')
            db = FakeMongoDatabase(self.user)
            integration_order = []

            with (
                patch('services.documents.require_session',
                      return_value={'user_id': 'aly01'}),
                patch('services.documents.require_permission'),
                patch('services.documents.get_mongodb', return_value=db),
                patch(
                    'services.documents._sync_graph',
                    side_effect=lambda *args: integration_order.append('neo4j'),
                ) as sync_graph,
                patch(
                    'services.semantic_search.index_document',
                    side_effect=lambda *args: integration_order.append('chroma'),
                ) as index_document,
                patch(
                    'services.activity_log.log_activity',
                    side_effect=lambda *args: integration_order.append('cassandra'),
                ) as log_activity,
                patch.object(documents, 'PROJECT_ROOT', root),
                patch.object(documents, 'UPLOADS_DIR', root / 'data' / 'uploads'),
            ):
                saved = documents.upload_document(
                    'valid-session-token',
                    source,
                    'Starter note',
                    ['nosql', ' databases ', 'nosql'],
                    document_id='doc001',
                    category='Coursework',
                )

            stored = db.documents.records[0]
            saved_path = root / stored['storage_path']
            self.assertTrue(saved_path.is_file())
            self.assertEqual(saved['tags'], ['nosql', 'databases'])
            self.assertEqual(stored['file_size_byte'], source.stat().st_size)
            self.assertEqual(stored['versions'][0]['version'], 1)
            self.assertEqual(db.users.user['storage_used_bytes'], source.stat().st_size)
            self.assertEqual(integration_order, ['neo4j', 'chroma', 'cassandra'])
            sync_graph.assert_called_once_with('aly01', stored)
            index_document.assert_called_once_with('aly01', 'doc001')
            log_activity.assert_called_once_with('aly01', 'UPLOAD', 'doc001')
            db.client.close.assert_called_once()

    def test_upload_surfaces_chroma_failure_after_mongodb_commit(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / 'starter.md'
            source.write_text('A small test note.', encoding='utf-8')
            db = FakeMongoDatabase(self.user)

            with (
                patch('services.documents.require_session',
                      return_value={'user_id': 'aly01'}),
                patch('services.documents.require_permission'),
                patch('services.documents.get_mongodb', return_value=db),
                patch('services.documents._sync_graph'),
                patch('services.semantic_search.index_document',
                      side_effect=RuntimeError('Chroma unavailable')),
                patch('services.activity_log.log_activity') as log_activity,
                patch.object(documents, 'PROJECT_ROOT', root),
                patch.object(documents, 'UPLOADS_DIR', root / 'uploads'),
            ):
                with self.assertRaisesRegex(
                        RuntimeError, 'MongoDB saved document.*ChromaDB'):
                    documents.upload_document(
                        'valid-session-token', source, 'Starter note', [],
                        document_id='doc001'
                    )

            self.assertEqual(len(db.documents.records), 1)
            saved_path = root / db.documents.records[0]['storage_path']
            self.assertTrue(saved_path.is_file())
            log_activity.assert_not_called()

    def test_upload_surfaces_cassandra_failure_after_indexing(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / 'starter.md'
            source.write_text('A small test note.', encoding='utf-8')
            db = FakeMongoDatabase(self.user)

            with (
                patch('services.documents.require_session',
                      return_value={'user_id': 'aly01'}),
                patch('services.documents.require_permission'),
                patch('services.documents.get_mongodb', return_value=db),
                patch('services.documents._sync_graph'),
                patch('services.semantic_search.index_document') as index_document,
                patch('services.activity_log.log_activity',
                      side_effect=RuntimeError('Cassandra unavailable')),
                patch.object(documents, 'PROJECT_ROOT', root),
                patch.object(documents, 'UPLOADS_DIR', root / 'uploads'),
            ):
                with self.assertRaisesRegex(
                        RuntimeError, 'MongoDB saved document.*Cassandra'):
                    documents.upload_document(
                        'valid-session-token', source, 'Starter note', [],
                        document_id='doc001'
                    )

            self.assertEqual(len(db.documents.records), 1)
            index_document.assert_called_once_with('aly01', 'doc001')

    def test_upload_rejects_quota_overflow_without_copying_file(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / 'large.txt'
            source.write_text("This note is larger than the user's quota.", encoding='utf-8')
            db = FakeMongoDatabase({**self.user, 'storage_quota_bytes': 1})

            with (
                patch('services.documents.require_session',
                      return_value={'user_id': 'aly01'}),
                patch('services.documents.require_permission'),
                patch('services.documents.get_mongodb', return_value=db),
                patch.object(documents, 'PROJECT_ROOT', root),
                patch.object(documents, 'UPLOADS_DIR', root / 'uploads'),
            ):
                with self.assertRaisesRegex(ValueError, 'storage quota'):
                    documents.upload_document(
                        'valid-session-token', source, 'Large note', [],
                        document_id='doc001'
                    )

            self.assertEqual(db.documents.records, [])
            self.assertEqual(db.users.user['storage_used_bytes'], 0)

    def test_upload_requires_an_active_login_session(self):
        with (
            patch(
                'services.documents.require_session',
                side_effect=PermissionError('An active login session is required'),
            ),
            patch('services.documents.get_mongodb') as get_mongodb,
        ):
            with self.assertRaisesRegex(PermissionError, 'login session'):
                documents.upload_document(
                    None, 'missing.md', 'Notes', [], document_id='doc001'
                )

        get_mongodb.assert_not_called()

    def test_replace_document_keeps_prior_version_and_updates_quota(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            original = root / 'original.md'
            replacement = root / 'replacement.md'
            original.write_text('First version.', encoding='utf-8')
            replacement.write_text('A longer replacement version.', encoding='utf-8')
            db = FakeMongoDatabase(self.user)

            with (
                patch('services.documents.require_session',
                      return_value={'user_id': 'aly01'}),
                patch('services.documents.require_permission'),
                patch('services.documents.get_mongodb', return_value=db),
                patch('services.documents._sync_graph'),
                patch('services.semantic_search.index_document') as index_document,
                patch('services.activity_log.log_activity') as log_activity,
                patch.object(documents, 'PROJECT_ROOT', root),
                patch.object(documents, 'UPLOADS_DIR', root / 'uploads'),
            ):
                documents.upload_document(
                    'valid-session-token', original, 'Notes', ['nosql'],
                    document_id='doc001'
                )
                updated = documents.replace_document(
                    'aly01', 'doc001', replacement, title='Updated notes'
                )

            self.assertEqual(len(updated['versions']), 2)
            self.assertEqual(updated['versions'][0]['version'], 1)
            self.assertEqual(updated['versions'][1]['version'], 2)
            self.assertEqual(updated['title'], 'Updated notes')
            self.assertEqual(
                db.users.user['storage_used_bytes'], replacement.stat().st_size
            )
            self.assertTrue((root / updated['versions'][0]['storage_path']).is_file())
            self.assertEqual(index_document.call_count, 2)
            self.assertEqual(
                [call.args[1] for call in log_activity.call_args_list],
                ['UPLOAD', 'UPDATE'],
            )

    def test_soft_delete_retains_metadata_and_releases_active_quota(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / 'note.txt'
            source.write_text('Keep this version.', encoding='utf-8')
            db = FakeMongoDatabase(self.user)

            with (
                patch('services.documents.require_session',
                      return_value={'user_id': 'aly01'}),
                patch('services.documents.require_permission'),
                patch('services.documents.get_mongodb', return_value=db),
                patch('services.documents._sync_graph'),
                patch('services.semantic_search.index_document'),
                patch('services.activity_log.log_activity'),
                patch('services.graph.remove_document'),
                patch.object(documents, 'PROJECT_ROOT', root),
                patch.object(documents, 'UPLOADS_DIR', root / 'uploads'),
            ):
                uploaded = documents.upload_document(
                    'valid-session-token', source, 'Notes', [],
                    document_id='doc001'
                )
                deleted = documents.delete_document('aly01', 'doc001')

            self.assertTrue(deleted['is_deleted'])
            self.assertEqual(db.users.user['storage_used_bytes'], 0)
            self.assertEqual(len(db.documents.records), 1)
            self.assertTrue((root / uploaded['storage_path']).is_file())

    def test_duplicate_document_id_rolls_back_quota_and_copied_file(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / 'note.txt'
            source.write_text('Test note.', encoding='utf-8')
            db = FakeMongoDatabase(self.user)
            db.documents.insert_error = DuplicateKeyError('duplicate')

            with (
                patch('services.documents.require_session',
                      return_value={'user_id': 'aly01'}),
                patch('services.documents.require_permission'),
                patch('services.documents.get_mongodb', return_value=db),
                patch.object(documents, 'PROJECT_ROOT', root),
                patch.object(documents, 'UPLOADS_DIR', root / 'uploads'),
            ):
                with self.assertRaisesRegex(ValueError, 'document_id'):
                    documents.upload_document(
                        'valid-session-token', source, 'Test note', [],
                        document_id='doc001'
                    )

            self.assertEqual(db.users.user['storage_used_bytes'], 0)
            self.assertFalse(list((root / 'uploads').rglob('v1_note.txt')))

    def test_admin_storage_report_includes_users_with_no_active_documents(self):
        db = FakeMongoDatabase(self.user)
        db.users.find = MagicMock(return_value=[
            {'user_id': 'aly01'},
            {'user_id': 'new-user'},
        ])
        db.documents.aggregate_result = [
            {'_id': 'aly01', 'file_count': 2, 'used_bytes': 12},
        ]

        with (
            patch('services.analytics.require_permission'),
            patch('services.analytics.get_mongodb', return_value=db),
        ):
            result = analytics.storage_by_user('admin')

        self.assertEqual(result, [
            {'user_id': 'aly01', 'file_count': 2, 'used_bytes': 12},
            {'user_id': 'new-user', 'file_count': 0, 'used_bytes': 0},
        ])
        self.assertEqual(
            db.documents.last_pipeline[0],
            {'$match': {'is_deleted': False}},
        )


class GraphServiceTests(unittest.TestCase):
    def test_related_documents_filters_stale_nodes_then_returns_top_five(self):
        candidates = [
            {'document_id': f'doc{i}', 'jaccard_score': 1 - i / 10}
            for i in range(7)
        ]
        result = [MagicMock(data=MagicMock(return_value=item)) for item in candidates]
        session = MagicMock()
        session.__enter__.return_value = session
        session.run.return_value = result
        driver = MagicMock()
        driver.session.return_value = session

        with (
            patch('services.graph._read_mongo_document'),
            patch('services.graph._active_owned_documents',
                  return_value={f'doc{i}' for i in range(1, 7)}),
            patch('services.graph.get_neo4j', return_value=driver),
        ):
            related = graph.get_related_documents('aly01', 'source')

        self.assertEqual([item['document_id'] for item in related], [
            'doc1', 'doc2', 'doc3', 'doc4', 'doc5',
        ])
        cypher = session.run.call_args.args[0]
        self.assertNotIn('LIMIT 5', cypher)
        driver.close.assert_called_once()


class CLISessionTests(unittest.TestCase):
    def test_login_saves_token_without_printing_it(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            session_file = Path(temporary_directory) / '.nosql_session'
            output = StringIO()
            with (
                patch.object(cli, 'SESSION_FILE', session_file),
                patch('sys.argv', ['cli.py', 'login', '--user-id', 'aly01']),
                patch('cli.getpass', return_value='correct-password'),
                patch('cli.authenticate', return_value={
                    'user_id': 'aly01', 'name': 'Aly',
                }),
                patch('cli.create_session', return_value='private-token'),
                patch('services.activity_log.log_activity') as log_activity,
                redirect_stdout(output),
            ):
                result = cli.main()

            self.assertEqual(result, 0)
            self.assertEqual(session_file.read_text(encoding='utf-8'),
                             'private-token\n')
            self.assertNotIn('private-token', output.getvalue())
            log_activity.assert_called_once_with('aly01', 'LOGIN')

    def test_login_revokes_session_if_cassandra_logging_fails(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            session_file = Path(temporary_directory) / '.nosql_session'
            output = StringIO()
            with (
                patch.object(cli, 'SESSION_FILE', session_file),
                patch('sys.argv', ['cli.py', 'login', '--user-id', 'aly01']),
                patch('cli.getpass', return_value='correct-password'),
                patch('cli.authenticate', return_value={
                    'user_id': 'aly01', 'name': 'Aly',
                }),
                patch('cli.create_session', return_value='private-token'),
                patch('cli.revoke_session') as revoke,
                patch('services.activity_log.log_activity',
                      side_effect=OSError('Cassandra unavailable')),
                redirect_stdout(output),
            ):
                with self.assertRaisesRegex(
                        RuntimeError, 'Cassandra LOGIN logging failed'):
                    cli.main()

            revoke.assert_called_once_with('private-token')
            self.assertFalse(session_file.exists())
            self.assertNotIn('Logged in as:', output.getvalue())

    def test_logout_revokes_and_removes_local_token(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            session_file = Path(temporary_directory) / '.nosql_session'
            session_file.write_text('private-token\n', encoding='utf-8')
            output = StringIO()
            with (
                patch.object(cli, 'SESSION_FILE', session_file),
                patch('sys.argv', ['cli.py', 'logout']),
                patch('cli.revoke_session', return_value=True) as revoke,
                redirect_stdout(output),
            ):
                result = cli.main()

            self.assertEqual(result, 0)
            revoke.assert_called_once_with('private-token')
            self.assertFalse(session_file.exists())
            self.assertIn('Logged out.', output.getvalue())

    def test_cli_upload_rejects_missing_local_session(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            session_file = Path(temporary_directory) / '.nosql_session'
            output = StringIO()
            with (
                patch.object(cli, 'SESSION_FILE', session_file),
                patch('sys.argv', [
                    'cli.py', 'upload', '--file', 'sample.md',
                    '--title', 'Sample',
                ]),
                patch('cli.upload_document') as upload,
                redirect_stdout(output),
            ):
                result = cli.main()

            self.assertEqual(result, 1)
            upload.assert_not_called()
            self.assertIn('Not logged in.', output.getvalue())


if __name__ == '__main__':
    unittest.main()
