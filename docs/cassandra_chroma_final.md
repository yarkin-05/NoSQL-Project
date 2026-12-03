# DocuMind Drive — Cassandra and ChromaDB

Contribution for the final project. English technical report material; setup commands below. The original intermediate report, MongoDB and Neo4j modules remain the team's responsibility. This is not the official report template, which was not supplied.

## 1. Query-driven design

| Query | Requirements | Structure | Key / optimization |
|---|---|---|---|
| Q1 Daily activity | RF-23–26 | user_activity_log | (user_id, activity_date), timestamp DESC, activity_id DESC |
| Q2 Recent uploads/downloads/opens | RF-23–24 + intermediate 1.1.1.2 | recent_document_activity | Same partition/clustering keys; only three event types written |
| Q3 Activity across dates | RF-23–26 + intermediate 1.1.1.3 | user_activity_log | One partition per daily SELECT, merge newest day first in Python, max 31 days |
| Q4 Assistant queries and latency | RF-27, RF-33 | assistant_query_log | (user_id, query_date), query_timestamp DESC, query_id DESC |
| Q5 Store and read chunks | RF-28–30 | document_embeddings | Deterministic IDs, vector and metadata |
| Q6 Semantic retrieval | RF-31, RF-34 | document_embeddings + MongoDB | Cosine distance, owner/version/document filter, active-record validation |
| Q7 Contextual answer | RF-32–34 | ChromaDB + Cassandra + MongoDB | Top-5 qualifying hits sent to local LLM, sources returned, elapsed ms and count logged |
| Q8 Graph recommendation | RF-35 | ChromaDB + Neo4j + MongoDB | Shared document IDs; graph candidates are checked against active MongoDB ownership |

Cassandra is appropriate for chronological, write-heavy logs. Partition keys distribute data by user and UTC day; daily bucketing limits time span, not an absolute number of rows. Monitor partition size and use smaller buckets for extreme traffic. UUID clustering columns prevent collisions for simultaneous events (not a chronological tie-break guarantee). RF 1, SimpleStrategy is for a single-node classroom demonstration, not a highly available production deployment. No secondary index or ALLOW FILTERING is needed. The recent table is a deliberate denormalization: a logged batch writes the same event to both tables (additional storage/write cost). Existing historical events are not automatically backfilled; re-run a controlled migration if needed. Audit rows are append-only by design, not editable through the user client; retention policies and permissions are future production work.

```text
MongoDB User (user_id) 1 ---- N Document (document_id, user_id)
          |                           |
          |                           +---- N Chroma chunk (owner_id, document_id, version)
          +---- N Cassandra user_activity_log (document_id optional)
          +---- N Cassandra assistant_query_log (document_filter_id optional)
          +---- N Cassandra recent_document_activity (projection of activity log)
Neo4j Document nodes share document_id; graph tags link related documents.
```

### Cassandra schema and queries

Authoritative schema: `databases/cassandra.py`. Run `python -m services.audit_demo init`. The first two tables retain the intermediate schema. The third table has the same fields and types as user_activity_log. Example CQL (illustrative, replace date with the UTC date used for demo):

```sql
USE documents_app;
DESCRIBE TABLE user_activity_log;
DESCRIBE TABLE recent_document_activity;
DESCRIBE TABLE assistant_query_log;
TRACING ON;
SELECT * FROM user_activity_log WHERE user_id='aly01' AND activity_date='2026-12-02';
SELECT * FROM recent_document_activity WHERE user_id='aly01' AND activity_date='2026-12-02' LIMIT 10;
SELECT * FROM assistant_query_log WHERE user_id='aly01' AND query_date='2026-12-02' LIMIT 10;
TRACING OFF;
```

Capture the actual trace from `docker compose exec cassandra cqlsh`. Do not claim benchmark improvements without measurement. The table keys support newest-first order and timestamp range filters with full partition key. A daily SELECT is single partition; Q3 performs separate SELECTs, not an unrestricted multi-partition query. Example row: user_id=aly01, activity_date=2026-12-02, action_type=OPEN, document_id=doc001, timestamp=UTC, activity_id=random UUID. Actual IDs and dates appear in the CLI output.

### Chroma schema and RAG

The final design follows intermediate section 4.1: BGE-small with a 512-token model input limit and 50-token overlap (section 4.2 should be corrected from 30 to 50). The exact checkpoint is BAAI/bge-small-en-v1.5 (384 dimensions). The chunker uses its actual tokenizer and reserves two BERT special tokens, [CLS] and [SEP], leaving up to 510 content tokens and a nominal stride of 460. token_count measures content tokens. Both documents and queries use normalized embeddings from the same model without a query instruction, consistent with the intermediate example; v1.5 supports retrieval without an instruction. The model is English-oriented; Spanish retrieval quality has not been evaluated. PDFs are extracted page by page (no OCR for scanned files); TXT/MD use logical page 1. Overlap applies within a page, and the final chunk may be shorter. Metadata includes owner_id, document_id, chunk_index, page_number, file_name, version and token_count. IDs are SHA-256 over owner, document, version and chunk index. Reindexing upserts stable IDs, then deletes stale IDs. An incompatible collection is rejected rather than silently mixing embeddings. If an old MiniLM collection exists, use a new name such as document_embeddings_bge or a new CHROMA_PATH (e.g. ./data/chroma_bge) in .env and reindex every active file; do not delete old data blindly. See the migration section in README.md.

Example record (illustrative; actual embeddings are generated by the model, not fabricated):

```json
{"id":"<deterministic SHA-256>","document":"Retrieval-augmented generation retrieves context...","metadata":{"owner_id":"aly01","document_id":"doc001","chunk_index":0,"page_number":1,"file_name":"nosql-fundamentals.md","version":1,"token_count":510},"embedding":"384 real float values generated at indexing"}
```

`collection.upsert(ids=..., documents=..., embeddings=..., metadatas=...)` stores text and vectors; `collection.query(query_embeddings=..., n_results=5, where=..., include=['documents','metadatas','distances'])` returns candidates. HNSW uses cosine distance (lower is better). Similarity is 1 minus cosine distance, not a probability. The 0.65 cutoff is retained only as an initial heuristic, not a measured optimal threshold; recalibrate on labeled BGE queries because score distributions differ from MiniLM. MongoDB is authoritative for owner, active status and current version. A vector filter uses owner and document/version pairs, then the service rechecks Mongo before returning hits. Queries for foreign documents return no context; the CLI is trusted local tooling, so the real authenticated application must supply user_id. Index updates across engines are not transactional; retry failures, serialize updates to the same document and use version increments. A concurrent deletion after retrieval is not fully prevented. For large numbers of documents, optimize metadata filters and pagination; this is a small classroom implementation.

RAG flow: question → same BGE-small embedding → Chroma cosine search and Mongo validation → up to five passages → local Ollama qwen2.5:3b → answer with [n] citations and source list (file, page, chunk, document ID) → Cassandra logs prompt, chunk count, elapsed processing ms. The timer covers retrieval, generation and optional graph lookup, not the subsequent Cassandra writes. If no passage meets the threshold, return a predefined insufficient-context message without calling Ollama; log 0 chunks. LLM errors are reported, not disguised as a generated answer. Instructions to the LLM reduce but do not eliminate hallucinations; manually evaluate factual grounding and citation accuracy. Graph lookup currently warns about the teammate's pending stub. Recommendations are separate from cited RAG passages.

## 2. Setup and demo

Python 3.11 recommended; Docker Engine + Compose, Ollama installed separately, network for initial model downloads. In repo root (WSL/Linux):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # only if .env does not exist
# Set a local Neo4j password in .env (Compose requires it even for selective startup).
docker compose up -d mongodb cassandra
docker compose ps
docker compose exec cassandra cqlsh -e 'DESCRIBE KEYSPACES'
python -m services.audit_demo init
python -m services.audit_demo seed-demo
ollama pull qwen2.5:3b
# If the Ollama service is not running, start it in another terminal: ollama serve
python -m services.audit_demo search aly01 'What is RAG?' --document-id doc001
python -m services.audit_demo ask aly01 'What is RAG?' --document-id doc001
python -m services.audit_demo activity aly01
python -m services.audit_demo recent aly01
python -m services.audit_demo assistant-history aly01
python -m services.audit_demo ask aly01 'What is in the greenhouse?' --document-id doc003
```

Cassandra can take several minutes to start; if cqlsh is not ready, check `docker compose logs cassandra` and retry the command after startup. Chroma is embedded locally; no container needed. PowerShell: `py -3.11 -m venv .venv`, `.\.venv\Scripts\Activate.ps1`, `Copy-Item .env.example .env` only for a new .env. Use the rest of the Python commands unchanged. Demo fixture loader is for a fresh local DB; does not overwrite real documents with shared IDs, does not create Mongo users/Neo4j nodes, and repeated runs append upload logs but do not duplicate chunk IDs. Successful CLI logins and document uploads now call the Cassandra audit service; uploads also index vectors in ChromaDB and graph relationships in Neo4j. Open, download, keyword-search, and soft-delete cleanup hooks remain. Do not submit .env or local database data.

## 3. Acceptance tests and actual evidence

Ten local unit tests passed in the development environment (including 512-token input/50-token overlap and incompatible model rejection); see `docs/evidence/unit-tests.txt`. Real BGE tokenizer/model, Cassandra, ChromaDB and Ollama integration are still pending. Run local tests (mocks, no engines): `python -m unittest discover -s tests -v`. Run actual integration (uses unique test IDs; removes test vectors and Mongo fixture docs, keeps Cassandra audit logs): `python -m tests.integration_cassandra_chroma`. For LLM: `RUN_LLM_TEST=1 python -m tests.integration_cassandra_chroma` (PowerShell: `$env:RUN_LLM_TEST='1'; python -m tests.integration_cassandra_chroma`). Save real console output, e.g. `python -m tests.integration_cassandra_chroma 2>&1 | tee integration-results.txt` in bash. For live tests default model/size required. In addition manually check the answer matches the cited passages; automated nonempty/citation assertions do not prove grounding.

| ID | Input / action | Expected acceptance result | Current evidence |
|---|---|---|---|
| RF-23 | Open a real document, call audit hook | OPEN in daily partition | Unit mock passed; live hook pending |
| RF-24 | Download a real document, call hook | DOWNLOAD in partition | Unit mock passed; live hook pending |
| RF-25 | Authenticate successfully, call hook | LOGIN ordered by timestamp | CLI logs after session creation; live database verification pending |
| RF-26 | Execute keyword and semantic queries | Both event types stored | Semantic hook implemented; keyword hook pending; live tests pending |
| RF-27 | Ask question, inspect assistant-history | Prompt/count/ms saved | Unit mock passed; live pending |
| RF-28 | Index sample PDF or text | Correct page, max 512 total (510 content), overlap 50 within page | Chunk unit mock passed; real tokenizer/PDF pending |
| RF-29 | Read stored vectors | 384 floats per vector | Live test pending |
| RF-30 | Inspect IDs and metadata, reindex | Same IDs, correct owner/doc/page, no duplicate | Live test pending |
| RF-31 | Ask about RAG | Relevant passages sorted by ascending cosine distance | Unit mock passed; live test pending |
| RF-32 | Ask about RAG with Ollama running | Real response with matching citations | Unit mock passed; live LLM/manual review pending |
| RF-33 | Ask and inspect history | Nonnegative duration and count match output | Unit mock passed; live test pending |
| RF-34 | Search foreign, deleted or old-version doc | Zero unauthorized passages | Mock tests passed; live test pending |
| RF-35 | Ask on doc001 and find related doc002 | Only authorized graph recommendations | Graph service implemented; live database verification pending |

Additional cases: replacement removes stale vectors and soft deletion blocks retrieval even before removal; test unknown question/no context; collect screenshots of Cassandra schema and TRACING, semantic results including distances, real LLM answer with file/page, assistant history, unauthorized retrieval, and version/delete behavior. The rubric requires actual evidence, not invented screenshots.

## 4. Course coverage and additions

Course slides: *Wide-Column Database Model* (log use case, Cassandra keys and architecture), *CQL* (keyspace, tables, INSERT/SELECT, BATCH), *Data Models* (denormalization), *ChromaDB* (collections, vector insert/query/update/delete, RAG), *Vector Databases* (embeddings, metadata, cosine, nearest neighbors), *Containers (Docker)* and *Python Virtual Environments*. Additional engineering beyond those slides: actual tokenizer offsets, deterministic IDs and version synchronization, metadata filter plus cross-engine authorization recheck, local Ollama API, relevance threshold, elapsed time, mocked unit tests and live integration tests. Use these references in the final report:

- Apache Cassandra 4.1 query-driven modeling: https://cassandra.apache.org/doc/4.1/cassandra/data_modeling/intro.html
- Cassandra tracing: https://cassandra.apache.org/doc/stable/cassandra/managing/tools/cqlsh.html
- Chroma collections and cosine configuration: https://cookbook.chromadb.dev/core/collections/
- BGE-small model card: https://huggingface.co/BAAI/bge-small-en-v1.5
- Ollama API: https://github.com/ollama/ollama/blob/main/docs/api.md

## 5. Integration checklist and conclusion

The implementation separates time-oriented audit records from semantic document retrieval. Daily partitions and a materialized recent-event access pattern reduce unnecessary filtering; vectors are indexed once per document version and reused for queries. Successful CLI logins record `LOGIN`; document uploads and replacements synchronize MongoDB metadata with Neo4j and ChromaDB and record Cassandra activity. Remaining integration work includes logging successful open, download, and keyword-search actions, plus retryable vector cleanup after soft deletion. The team should agree on the documented version semantics, synchronize the final diagrams and report, and review all real integration outputs before marking requirements passed. No claims of production readiness, measured relevance, or end-to-end success are made from mocks alone.
