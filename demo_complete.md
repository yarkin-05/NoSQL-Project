# Complete DocuMind Drive Demo

This walkthrough demonstrates the current MongoDB, Neo4j, Cassandra, and
ChromaDB features from the project root (`NoSQL-Project`).

## What this demo covers

- **MongoDB:** user registration, roles, login sessions, and document metadata.
- **Neo4j:** document ownership, tags, and related-document recommendations.
- **ChromaDB:** text chunking, BGE-small embeddings, and owner-scoped semantic
  search.
- **Cassandra:** activity and assistant-query history.

Successful CLI logins now write a `LOGIN` event to Cassandra. Uploads and
replacements save MongoDB metadata, synchronize Neo4j and ChromaDB, then write
`UPLOAD` or `UPDATE` to Cassandra before reporting success. Semantic searches
and assistant requests also write their activity and query records. The
`services.audit_demo` CLI is still used to run searches, ask questions, and
inspect records manually.

That local demo CLI accepts a `user_id` directly and does not authenticate a
MongoDB session. Use it only with trusted local data; do not expose it as a
public endpoint.

The text pipeline accepts PDF, TXT, and Markdown files. Image files such as
JPG and PNG are not currently supported for upload or semantic indexing.

## 1. Prepare Python and environment settings

Run the commands from the project root. If the project environment already
exists, activate it; otherwise create it and install dependencies:

```bash
python3.11 -m venv .venv311  # run only if .venv311 does not exist
source .venv311/bin/activate
pip install -r requirements.txt
```

If `.env` does not exist, create it from the example and then edit its local
settings. Do not overwrite an existing `.env`:

```bash
cp .env.example .env
```

Keep the local Neo4j password in `.env`; do not commit or share that file.

Check that `.env` has the connection settings for MongoDB, Cassandra, and
Neo4j, and the ChromaDB settings:

```text
MONGO_URI=mongodb://127.0.0.1:27017/
MONGO_DB=documents_app
CASSANDRA_HOST=127.0.0.1
CASSANDRA_PORT=9042
NEO4J_URI=bolt://127.0.0.1:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=<your-local-neo4j-password>
CHROMA_PATH=./data/chroma
CHROMA_COLLECTION=document_embeddings
EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
CHUNK_SIZE=512
CHUNK_OVERLAP=50
```

The Ollama settings (`OLLAMA_URL`, `OLLAMA_MODEL`, and `OLLAMA_TIMEOUT`) are needed for the language-model.

## 2. Start the databases and initialize their schemas

### MongoDB

If you already use the MongoDB container named `NoSQL_project`, start it:

```bash
docker start NoSQL_project
```

For a first-time setup with that container name instead, create it:

```bash
docker run --name NoSQL_project -d -p 27017:27017 mongo:7
```

### Cassandra and Neo4j

Start Cassandra and Neo4j through Compose:

```bash
docker compose up -d cassandra neo4j
docker compose ps
```

Initialize all four databases and create the initial collections, tables, and
indexes:

```bash
python main.py --init \
  --only mongodb \
  --only cassandra \
  --only neo4j \
  --only chromadb
```

Each database should print `OK`. ChromaDB is embedded in the Python process and does not need its own Docker container. 

The first embedding operation may
download the BGE-small model and can take longer than later runs.


## 3. Run the automated unit tests

The normal test discovery command runs the unit tests, which use mocks and do
not add demo records to the running databases:

```bash
python -m unittest discover -s tests -v
```

The current suite contains 30 unit tests. A separate live integration test
exists for Cassandra, MongoDB, and ChromaDB; it writes temporary records and
leaves its Cassandra audit events in the test database:

```bash
python -m tests.integration_cassandra_chroma
```


## 4. Register demo users and show their roles

New users receive the `student` role. Register a demo administrator and a
regular user. Passwords are entered at hidden prompts and therefore not part of the
commands:

```bash
python cli.py register --user-id complete_admin_01 \
  --name "Demo Admin" --email complete_admin_01@example.test

python cli.py register --user-id complete_user_01 \
  --name "Demo User" --email complete_user_01@example.test
```

For the first administrator only, promote the account in MongoDB. 

Skip this
bootstrap if an administrator already exists. 

Open `mongosh` like this:

```bash
docker exec -it NoSQL_project mongosh documents_app
```

At the `mongosh` prompt:

```javascript
db.users.updateOne(
  { user_id: "complete_admin_01" },
  { $set: { role: "admin" } }
)
// set rola as admin, ignore if admin already exists

db.users.find(
  {},
  { _id: 0, user_id: 1, name: 1, email: 1, role: 1, created_at: 1 }
).sort({ user_id: 1 }).forEach(printjson)

exit
```

The query deliberately does not display password hashes. If an ID or email
was already used, register with a different one.

## 5. Show that document upload requires login

Make sure no CLI session is active, then try an upload while logged out:

```bash
python cli.py logout

python cli.py upload \
  --file data/sample_documents/nosql-fundamentals.md \
  --title "NoSQL Fundamentals" \
  --tag nosql --tag databases --tag demo \
  --category Coursework \
  --document-id complete-doc-01
```

The upload should be rejected with a message that asks you to log in. You may
also try an incorrect password with the next command; it should print
`Invalid user ID or password.` and create no session.

```bash
python cli.py login --user-id complete_user_01
```

Run the login command again and enter the correct password. A successful login
prints `Logged in as: Demo User`. The local token is stored in
`.nosql_session`; MongoDB stores only its hash, and the session expires after
eight hours. The successful login is also recorded as a `LOGIN` event in
Cassandra. If Cassandra logging fails, the CLI reports the error and revokes
the new session rather than reporting a successful login.

## 6. Upload documents and demonstrate Neo4j

Upload the first document while logged in:

```bash
python cli.py upload \
  --file data/sample_documents/nosql-fundamentals.md \
  --title "NoSQL Fundamentals" \
  --tag nosql --tag databases --tag demo \
  --category Coursework \
  --summary "An introduction to NoSQL stores used by DocuMind Drive." \
  --document-id complete-doc-01
```

For useful graph recommendations, upload the five samples below. Their tags
overlap intentionally. If any document ID is already in MongoDB, use a new
unique ID consistently in the later queries.

```bash
python cli.py upload --file data/sample_documents/neo4j-fundamentals.md --title "Neo4j Fundamentals" --tag neo4j --tag graph-database --tag cypher --category Coursework --document-id complete-graph-01

python cli.py upload --file data/sample_documents/graph-traversal.md --title "Graph Traversal" --tag neo4j --tag graph-database --tag traversal --category Coursework --document-id complete-graph-02

python cli.py upload --file data/sample_documents/graph-recommendations.md --title "Graph-Based Recommendations" --tag graph-database --tag recommendations --tag similarity --category Coursework --document-id complete-graph-03

python cli.py upload --file data/sample_documents/cypher-query-patterns.md --title "Cypher Query Patterns" --tag neo4j --tag cypher --tag query-patterns --category Coursework --document-id complete-graph-04

python cli.py upload --file data/sample_documents/mongodb-document-metadata.md --title "MongoDB Document Metadata" --tag mongodb --tag documents --tag metadata --category Coursework --document-id complete-graph-05
```

Each upload stores metadata and a copied file in MongoDB, indexes its owner
and tags in Neo4j, indexes its text chunks in ChromaDB, and records an `UPLOAD`
event in Cassandra before printing success. If a step fails, the
error identifies the failed integration; MongoDB may already contain the
document, so do not repeat the upload with the same document ID ID to avoid duplicates. Inspect the
graph at
`http://localhost:7474` using the Neo4j username and password from `.env`.
Run this Cypher query:

```cypher
MATCH (u:User {user_id: "complete_user_01"})-[:CREATED]->(d:Document)
OPTIONAL MATCH (d)-[:TAGGED_BY]->(t:Tag)
RETURN u, d, t
ORDER BY d.document_id
```

The service methods can also be exercised directly:

```bash
python - <<'PY'
from services.graph import (
    get_document_author,
    get_related_documents,
    get_two_hop_documents,
)

user_id = "complete_user_01"
document_id = "complete-graph-01"

print("Author:", get_document_author(user_id, document_id))
print("Related:", get_related_documents(user_id, document_id))
print("Two-hop:", get_two_hop_documents(user_id, document_id))
PY
```

For the supplied tags, `complete-graph-02` and `complete-graph-04` should rank
first with Jaccard scores of 0.5, followed by `complete-graph-03` at 0.2.
`complete-graph-05` has no shared tags and should not be recommended.

## 7. Search the automatically indexed document in ChromaDB

The upload in Step 6 automatically created ChromaDB vectors. No separate
index command is needed for a normal successful upload. If an upload reports
a ChromaDB indexing failure, retry the vector indexing after restoring
ChromaDB:

```bash
python -m services.audit_demo index complete_user_01 complete-doc-01
```

This recovery command reads the active document and current file version from
MongoDB. Re-indexing the same version is safe.

Search the indexed text:

```bash
python -m services.audit_demo search complete_user_01 \
  "What does the document say about the NoSQL databases?" \
  --document-id complete-doc-01
```

The results include chunk text, source metadata, and cosine distance (lower
distance is closer). This semantic search also writes a `SEMANTIC_SEARCH`
event to Cassandra. To confirm owner isolation, query the fixture document
`doc003`, which belongs to `demo_other`:

```bash
python -m services.audit_demo search complete_user_01 \
  "What is in the greenhouse?" \
  --document-id doc003
```

That search should return an empty list because `doc003` is not owned by
`complete_user_01`.

## 8. Demonstrate Cassandra and the optional RAG answer

For the local fixture demonstration, seed three documents into MongoDB,
index their chunks in ChromaDB, and write `UPLOAD` events to Cassandra:

```bash
python -m services.audit_demo seed-demo
```

The fixtures are `aly01/doc001`, `aly01/doc002`, and `demo_other/doc003`.
`seed-demo` is a trusted local utility: it creates MongoDB document fixtures,
but it does not create MongoDB user accounts or Neo4j graph nodes. Do not
expose this CLI as a user-facing service. It refuses to overwrite a matching
document ID that does not belong to its own fixture. Use a disposable local
database or skip this step if those IDs already belong to real data.

For an answer using the document uploaded by the logged-in user, install and
start Ollama if it is not already running, and make sure the configured model
is available:

```bash
ollama pull qwen2.5:3b
ollama serve
```

Keep `ollama serve` running in a separate terminal, then ask a question:

```bash
python -m services.audit_demo ask complete_user_01 \
  "What does the NoSQL Fundamentals document say about MongoDB and Neo4j?" \
  --document-id complete-doc-01
```

The response includes the answer, cited source passages, retrieved-chunk
count, elapsed time, and graph recommendations when available. The operation
stores the prompt and retrieval metrics in Cassandra. If no relevant passage
is found, the assistant returns its no-context message without calling Ollama.

The `ask` operation on a seeded fixture owner may show that graph
recommendations are unavailable: the fixture loader intentionally does not
create Neo4j nodes or MongoDB user accounts. The answer and source retrieval
are separate from those optional recommendations.

## 9. Inspect activity in Cassandra

The audit CLI defaults to the current UTC date. Show all daily activity, the
denormalized recent document events, and assistant-query history:

```bash
python -m services.audit_demo activity complete_user_01
python -m services.audit_demo recent complete_user_01
python -m services.audit_demo assistant-history complete_user_01
```

`activity` includes events such as `LOGIN`, `UPLOAD`, `SEMANTIC_SEARCH`, and
`ASSISTANT_QUERY`. `recent` contains document `UPLOAD`, `OPEN`, and `DOWNLOAD`
events. `assistant-history` contains the prompt, retrieval count, elapsed time,
and optional document filter. The fixture seeder also writes `UPLOAD` events
for its sample records under `aly01` and `demo_other`.

To inspect Cassandra directly:

```bash
docker compose exec cassandra cqlsh
```

At the `cqlsh` prompt:

```sql
DESCRIBE KEYSPACE documents_app;
USE documents_app;
DESCRIBE TABLE user_activity_log;
DESCRIBE TABLE recent_document_activity;
DESCRIBE TABLE assistant_query_log;
```

Use the current UTC date in the following queries. On macOS or Linux, obtain
it with `date -u +%F`:

```sql
SELECT user_id, activity_date, timestamp, action_type, document_id, detail
FROM user_activity_log
WHERE user_id = 'complete_user_01' AND activity_date = 'YYYY-MM-DD';

SELECT user_id, activity_date, timestamp, action_type, document_id
FROM recent_document_activity
WHERE user_id = 'complete_user_01' AND activity_date = 'YYYY-MM-DD'
LIMIT 10;

SELECT user_id, query_date, query_timestamp, prompt_text,
       retrieved_chunks_count, execution_time_ms, document_filter_id
FROM assistant_query_log
WHERE user_id = 'complete_user_01' AND query_date = 'YYYY-MM-DD'
LIMIT 10;
```

Replace `YYYY-MM-DD` with the UTC date before running the statements. These
queries provide the full partition key expected by the Cassandra tables.

## 10. Verify ChromaDB records and MongoDB sessions

Inspect the local ChromaDB collection and sample metadata:

```bash
python - <<'PY'
from databases.chromadb_client import get_chromadb, init_chromadb

collection = init_chromadb(get_chromadb())
print("Collection:", collection.name)
print("Total chunks:", collection.count())
records = collection.get(
    where={"owner_id": "complete_user_01"},
    include=["metadatas"],
)
print("User chunks:", len(records["ids"]))
print("Sample metadata:", records["metadatas"][:3])
PY
```

Each record should include `owner_id`, `document_id`, `version`,
`chunk_index`, `page_number`, `file_name`, and `token_count`.

Check the MongoDB session and document records. With the standalone MongoDB
container, open a shell using:

```bash
docker exec -it NoSQL_project mongosh documents_app
```

With the Compose MongoDB service, use
`docker compose exec mongodb mongosh documents_app` instead.

At the `mongosh` prompt:

```javascript
db.sessions.find(
  { user_id: "complete_user_01" },
  { _id: 0, user_id: 1, created_at: 1, expires_at: 1 }
).forEach(printjson)

db.documents.find(
  { user_id: "complete_user_01", document_id: "complete-doc-01" },
  { _id: 0, document_id: 1, user_id: 1, title: 1, tags: 1, is_deleted: 1 }
).forEach(printjson)

exit
```

Log out from the application CLI and verify the active session is gone:

```bash
python cli.py logout
```

Open `mongosh` again using the appropriate command from above, then check:

```javascript
db.sessions.countDocuments({
  user_id: "complete_user_01",
  expires_at: { $gt: new Date() }
})
```

The result should be `0`. The uploaded MongoDB documents and their Neo4j graph
relationships remain available for repeat demonstrations.

## Troubleshooting notes

- **MongoDB port is already in use:** choose either the standalone
  `NoSQL_project` container or the Compose `mongodb` service, not both.
- **Cassandra connection error:** wait for Cassandra readiness, then rerun the
  full initialization command from Step 2; inspect `docker compose logs
  cassandra`.
- **Neo4j authentication error:** confirm `.env` has the password for the
  existing Neo4j database, then rerun the full initialization command from
  Step 2.
- **Chroma collection incompatibility:** use a new collection name or
  persistent path and reindex active documents. Do not mix embedding models
  in the same collection.
- **No semantic results:** confirm the document is active in MongoDB, run the
  `index` command, and search within the same owner and document ID.
- **Ollama connection error:** start `ollama serve` in another terminal and
  confirm the configured model has been pulled.

