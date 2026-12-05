import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace
import re
from DocuMind.code.services import activity_log as log, assistant as a
from DocuMind.code.services import semantic_search as s


class WordTokenizer:
    def __call__(self, text, **kwargs):
        return {'offset_mapping': [m.span() for m in re.finditer(r'\S+', text)]}
    def encode(self, text, **kwargs):
        words = text.split()
        return ['[CLS]', *words, '[SEP]'] if kwargs.get('add_special_tokens') else words
    def num_special_tokens_to_add(self, pair=False):
        return 2


class LocalTests(unittest.TestCase):
    def test_chunk_overlap_and_pages(self):
        chunks = s.chunk_pages([(1, 'one two three four five six'), (2, 'seven eight')], WordTokenizer(), 4, 2)
        self.assertEqual([c['text'] for c in chunks], ['one two three four', 'three four five six', 'seven eight'])
        self.assertEqual([c['page_number'] for c in chunks], [1, 1, 2])
        self.assertEqual([c['chunk_index'] for c in chunks], [0, 1, 2])

    def test_bge_512_total_and_50_overlap(self):
        tokenizer = WordTokenizer()
        model = SimpleNamespace(tokenizer=tokenizer, max_seq_length=512)
        budget = s.chunk_content_budget(model, 512)
        self.assertEqual(budget, 510)
        words = [f'w{i}' for i in range(1100)]
        chunks = s.chunk_pages([(1, ' '.join(words))], tokenizer, budget, 50)
        self.assertEqual([c['token_count'] for c in chunks], [510, 510, 180])
        for chunk in chunks:
            self.assertLessEqual(len(tokenizer.encode(chunk['text'], add_special_tokens=True)), 512)
        for first, second in zip(chunks, chunks[1:]):
            self.assertEqual(first['text'].split()[-50:], second['text'].split()[:50])
        with self.assertRaises(ValueError):
            s.chunk_content_budget(model, 513)

    def test_collection_rejects_previous_embedding_model(self):
        from DocuMind.code.databases.chromadb_client import init_chromadb
        client = Mock()
        client.list_collections.return_value = ['document_embeddings']
        client.get_collection.return_value.metadata = {'embedding_model': 'all-MiniLM-L6-v2'}
        with patch.dict('os.environ', {'CHROMA_COLLECTION': 'document_embeddings',
                    'EMBEDDING_MODEL': 'BAAI/bge-small-en-v1.5', 'CHUNK_SIZE': '512',
                    'CHUNK_OVERLAP': '50'}):
            with self.assertRaisesRegex(ValueError, 'Incompatible collection'):
                init_chromadb(client)
        client.create_collection.assert_not_called()

    def test_invalid_overlap(self):
        with self.assertRaises(ValueError): s.chunk_pages([], WordTokenizer(), 4, 4)

    @patch.object(log, '_execute')
    def test_log_types_and_denormalization(self, execute):
        for event in ('OPEN', 'DOWNLOAD', 'UPLOAD'):
            log.log_activity('aly01', event, 'doc001')
            query, params = execute.call_args.args
            self.assertIn('BEGIN BATCH', query)
            self.assertEqual(params[:7], params[7:])
            self.assertEqual(params[4], event)
        log.log_activity('aly01', 'LOGIN')
        self.assertNotIn('BATCH', execute.call_args.args[0])
        with self.assertRaises(ValueError): log.log_activity('aly01', 'OPEN')

    @patch.object(log, '_execute')
    def test_primary_key_queries(self, execute):
        for fn in (log.get_activity, log.get_recent_document_activity, log.get_assistant_history):
            fn('aly01', '2026-11-23')
            query, params = execute.call_args.args
            self.assertIn('WHERE user_id = %s AND', query)
            self.assertNotIn('ALLOW FILTERING', query)
            self.assertEqual(params[:2], ('aly01', '2026-11-23'))

    @patch.object(s, '_active_documents', return_value=[])
    @patch.object(s, '_collection')
    def test_no_access_no_chroma_query(self, collection, docs):
        self.assertEqual(s.retrieve('aly01', 'question', document_id='foreign'), [])
        collection.assert_not_called()

    @patch.object(s, '_active_documents')
    @patch.object(s, '_collection')
    @patch.object(s, 'get_model')
    def test_owner_version_distance_filter(self, model, collection, docs):
        docs.return_value = [{'document_id': 'doc001', 'versions': [{'version': 2}]}]
        model.return_value.max_seq_length = 512
        model.return_value.tokenizer = WordTokenizer()
        model.return_value.encode.return_value.tolist.return_value = [[0.1]]
        def meta(owner, version): return {'owner_id': owner, 'document_id': 'doc001', 'version': version}
        collection.return_value.query.return_value = {'ids': [['good','other','old','far']],
             'documents': [['a','b','c','d']], 'metadatas': [[meta('aly01',2),meta('other',2),meta('aly01',1),meta('aly01',2)]],
             'distances': [[0.2,0.1,0.1,0.9]]}
        self.assertEqual([h['id'] for h in s.retrieve('aly01','query',max_distance=0.65)], ['good'])
        self.assertEqual(collection.return_value.query.call_args.kwargs['where']['$and'][0], {'owner_id':'aly01'})

    @patch.object(log, 'log_activity')
    @patch.object(log, 'log_assistant_query')
    @patch.object(a, 'generate_answer')
    @patch.object(a, 'retrieve', return_value=[])
    def test_no_context_is_logged_without_llm(self, retrieve, generate, audit, activity):
        result = a.ask_assistant('aly01', 'unrelated')
        self.assertEqual(result['answer'], a.NO_CONTEXT)
        generate.assert_not_called()
        self.assertEqual(audit.call_args.args[2], 0)
        self.assertGreaterEqual(audit.call_args.args[3], 0)

    @patch.object(log, 'log_activity')
    @patch.object(log, 'log_assistant_query')
    @patch.object(a, '_recommend', return_value=[])
    @patch.object(a, 'generate_answer', return_value='Answer [1]')
    @patch.object(a, 'retrieve', return_value=[{'id':'chunk','text':'source text','document_id':'doc001'}])
    def test_rag_passes_retrieved_context_and_audits(self, retrieve, generate, graph, audit, activity):
        result = a.ask_assistant('aly01', 'question', 'doc001')
        generate.assert_called_once_with('question', retrieve.return_value)
        self.assertEqual(result['sources'][0]['source'], 1)
        self.assertEqual(audit.call_args.args[2], 1)


if __name__ == '__main__': unittest.main()
