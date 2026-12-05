"""Run explicitly against local test databases: python -m tests.integration_cassandra_chroma.
Writes isolated test records; leaves Cassandra audit evidence, cleans Mongo/Chroma fixtures.
"""
import unittest
import os
from uuid import uuid4
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from DocuMind.code.services import activity_log as log, assistant
from DocuMind.code.services import semantic_search as vector
from DocuMind.code.databases.cassandra import get_cassandra, init_cassandra
from DocuMind.code.databases.mongodb import get_mongodb
from DocuMind.code.databases.chromadb_client import get_chromadb, init_chromadb


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.owner = 'integration_' + uuid4().hex
        cls.other = cls.owner + '_other'
        cls.doc = uuid4().hex
        cls.foreign = uuid4().hex
        cls.day = datetime.now(timezone.utc).date().isoformat()
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.db = get_mongodb()
        cls.addClassCleanup(cls.db.client.close)
        session = get_cassandra()
        try: init_cassandra(session)
        finally: session.cluster.shutdown()
        cls.collection = init_chromadb(get_chromadb())
        cls.addClassCleanup(cls.cleanup_vectors)
        for owner, ident in [(cls.owner, cls.doc), (cls.other, cls.foreign)]:
            path = Path(cls.tmp.name) / (ident + '.txt')
            path.write_text(('Cassandra stores chronological activity logs. Retrieval-augmented generation '
                             'retrieves relevant document passages as context for a language model. ') * 80, encoding='utf-8')
            cls.db.documents.insert_one({'user_id': owner, 'document_id': ident, 'is_deleted': False,
                'file_name': path.name, 'storage_path': str(path), 'versions': [{'version': 1, 'storage_path': str(path)}],
                'title': 'Integration note', 'tags': ['rag'], 'category':'Coursework', 'summary':'Test fixture',
                'file_size_byte':path.stat().st_size,'mime_type':'text/plain','created_at':datetime.now(timezone.utc),
                'updated_at':datetime.now(timezone.utc), 'demo_fixture':True})
            vector.index_document(owner, ident)
        print('Integration owner:', cls.owner, 'day:', cls.day, flush=True)

    @classmethod
    def cleanup_vectors(cls):
        for owner, ident in [(cls.owner, cls.doc),(cls.other, cls.foreign)]:
            try: vector.remove_document(owner, ident)
            finally: cls.db.documents.delete_one({'user_id':owner,'document_id':ident})

    def test_01_audit_RF23_26(self):
        events = ['OPEN','DOWNLOAD','LOGIN','KEYWORD_SEARCH','SEMANTIC_SEARCH']
        ids = [log.log_activity(self.owner, event, self.doc if event != 'LOGIN' else None, 'Integration fixture') for event in events]
        records = log.get_activity(self.owner, self.day)
        self.assertEqual({r.action_type for r in records if r.activity_id in ids},set(events))
        self.assertEqual([r.timestamp for r in records], sorted([r.timestamp for r in records], reverse=True))
        recent = log.get_recent_document_activity(self.owner,self.day)
        self.assertEqual({r.action_type for r in recent}, {'OPEN','DOWNLOAD'})
        print('Audit:', [r._asdict() for r in records])

    def test_02_embeddings_RF28_30(self):
        record = self.collection.get(where={'owner_id':self.owner},include=['embeddings','documents','metadatas'])
        self.assertGreater(len(record['ids']),1)
        self.assertTrue(all(len(v)==384 for v in record['embeddings']))
        model = vector.get_model()
        chunk_size = int(os.getenv('CHUNK_SIZE', '512'))
        chunk_overlap = int(os.getenv('CHUNK_OVERLAP', '50'))
        self.assertEqual(model.max_seq_length, 512)
        self.assertEqual(self.collection.metadata['embedding_model'], 'BAAI/bge-small-en-v1.5')
        self.assertEqual(self.collection.metadata['chunk_size'], chunk_size)
        self.assertEqual(self.collection.metadata['chunk_overlap'], chunk_overlap)
        budget = vector.chunk_content_budget(model, chunk_size)
        self.assertTrue(all(0 < m['token_count'] <= budget and m['page_number']==1 for m in record['metadatas']))
        self.assertTrue(all(len(model.tokenizer.encode(t, add_special_tokens=True)) <= chunk_size for t in record['documents']))
        self.assertTrue(all(m['document_id']==self.doc for m in record['metadatas']))
        count = vector.index_document(self.owner,self.doc)
        self.assertEqual(count,len(record['ids']))
        self.assertEqual(set(record['ids']),set(self.collection.get(where={'owner_id':self.owner},include=[])['ids']))
        print('Sample metadata:', record['metadatas'][0], 'dimension:', len(record['embeddings'][0]))

    def test_03_search_RF31_34(self):
        query = 'Retrieval-augmented generation retrieves relevant document passages as context for a language model.'
        hits = vector.semantic_search(self.owner,query,document_id=self.doc)
        self.assertTrue(hits)
        self.assertTrue(all(h['owner_id']==self.owner and h['document_id']==self.doc for h in hits))
        self.assertEqual([h['distance'] for h in hits], sorted(h['distance'] for h in hits))
        self.assertEqual(vector.retrieve(self.owner,query,document_id=self.foreign),[])
        self.db.documents.update_one({'user_id':self.owner,'document_id':self.doc},{'$set':{'is_deleted':True}})
        try: self.assertEqual(vector.retrieve(self.owner,query),[])
        finally: self.db.documents.update_one({'user_id':self.owner,'document_id':self.doc},{'$set':{'is_deleted':False}})
        print('Distances:', [h['distance'] for h in hits])

    def test_04_no_context_RF27_33_34(self):
        result = assistant.ask_assistant(self.owner,'What is RAG?', self.foreign)
        self.assertEqual(result['answer'],assistant.NO_CONTEXT)
        self.assertEqual(result['sources'],[])
        rows = log.get_assistant_history(self.owner,self.day)
        self.assertTrue(any(r.prompt_text=='What is RAG?' and r.retrieved_chunks_count==0 and r.execution_time_ms>=0 for r in rows))
        print('No context:',result)

    @unittest.skipUnless(os.getenv('RUN_LLM_TEST')=='1','Set RUN_LLM_TEST=1 with Ollama running')
    def test_05_llm_RF32_33(self):
        question = 'What does retrieval-augmented generation do with relevant document passages?'
        result = assistant.ask_assistant(self.owner,question,self.doc)
        self.assertTrue(result['sources'])
        self.assertTrue(result['answer'])
        self.assertIn('[1]',result['answer'])
        self.assertTrue(any(r.prompt_text==question and r.retrieved_chunks_count==len(result['sources']) for r in log.get_assistant_history(self.owner,self.day)))
        print('Inspect groundedness manually:',result)

    def test_06_replacement_and_removal(self):
        selector = {'user_id':self.owner,'document_id':self.doc}
        document = self.db.documents.find_one(selector, {'storage_path': 1})
        self.assertIsNotNone(document)
        self.db.documents.update_one(
            selector,
            {'$set': {'versions': [{
                'version': 2,
                'storage_path': document['storage_path'],
            }]}},
        )
        self.assertEqual(vector.retrieve(self.owner,'Retrieval augmented generation'),[])
        vector.index_document(self.owner,self.doc)
        records = self.collection.get(where={'owner_id':self.owner},include=['metadatas'])
        self.assertTrue(all(m['version']==2 for m in records['metadatas']))
        self.assertEqual(vector.remove_document(self.owner,self.doc),len(records['ids']))
        self.assertEqual(self.collection.get(where={'owner_id':self.owner},include=[])['ids'],[])
        self.assertTrue(self.collection.get(where={'owner_id':self.other},include=[])['ids'])


if __name__=='__main__': unittest.main(verbosity=2)
