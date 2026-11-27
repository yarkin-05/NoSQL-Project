# Shared contract

- IDs: strings; globally unique document_id (UUID for real records), user_id unique. Test: aly01 / doc001. Chroma owner_id equals user_id.
- MongoDB is source of truth. Collections users and documents; field file_size_byte, not file_size_bytes. Preserve is_deleted, versions, tags and storage_path.
- Neo4j: User, Document, Tag; CREATED (User to Document), OWNED_BY (Document to User), TAGGED_BY (Document to Tag).
- Cassandra: documents_app; user_activity_log and assistant_query_log. Derive dates from UTC timestamps. Event names uppercase by agreement (PDF examples lowercase).
- Chroma: document_embeddings, cosine, all-MiniLM-L6-v2, 220 tokens / 30 overlap (choice from section 4.2; reconcile section 4.1 with team). Use identical model for queries and ingestion. Metadata: owner_id, document_id, chunk_index, page_number, file_name. Preserve page information when implementing PDF chunking; the initial extract_text only flattens text.

## Interfaces
See function signatures in services/. For upload: validate ownership, save metadata, extract text, call graph.index_document(user_id, document_id, tags), semantic_search.index_document(user_id, document_id, text, tags), log_activity(user_id, 'UPLOAD', document_id). Do not claim successful indexing if either index fails. Agree on retry/status before implementation. On delete/replacement synchronize indexes; exclude deleted documents from retrieval, even when sync fails. No circular imports: graph and semantic modules should not import documents service for ingestion.

## Shared test
Use data/sample_documents/nosql-fundamentals.md, user aly01, doc001, tags nosql/databases/rag. Calculate size from disk. Upload, inspect all stores, query 'What is RAG?', check logs. Add a second document with shared tags and a second owner for isolation tests. The included sample is newly written; retain your existing file if you already have one.
