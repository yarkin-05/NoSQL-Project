# MongoDB user and document demo

This walkthrough demonstrates user registration, roles, successful login, and
document upload. Run commands from the `NoSQL-Project` directory.

## 1. Start the databases and initialize the project

If the MongoDB container already exists but is stopped, start it:

```bash
docker start NoSQL_project
```

For a first-time MongoDB setup instead, create the container:

```bash
docker run --name NoSQL_project -d -p 27017:27017 mongo:7
```

Start Neo4j, activate the project virtual environment, and initialize both
databases:

```bash
docker compose up -d neo4j
source .venv311/bin/activate
python main.py --init --only mongodb --only neo4j
```

The `.env` file must contain the local MongoDB and Neo4j connection settings.
Document uploads synchronize tags with Neo4j, so Neo4j must be running for the
upload demonstration. Initialization also creates the MongoDB `sessions`
collection and its indexes.

## 2. Run the automated tests

The tests in `tests/` use mock database objects. They check service behavior
without inserting demo data into the running MongoDB or Neo4j instances.

```bash
python -m unittest discover -s tests -v
```

The current suite has seventeen tests covering user privacy, session token
creation and revocation, CLI login/logout, upload authentication, quota
handling, version retention, soft deletion, duplicate document IDs, storage
reporting, and graph recommendations.

## 3. Register an admin and a regular user

New users receive the `student` role. Register a demo admin account (the
password is entered at the hidden prompt, not included in the command):

```bash
python cli.py register --user-id admin-test --name "Test Admin" --email admin-test@example.test
```

For the first admin only, promote that registered account directly in MongoDB.
If an admin already exists, skip this bootstrap step and use that admin instead.

```bash
docker exec -it NoSQL_project mongosh documents_app
```

At the `mongosh` prompt:

```javascript
db.users.updateOne(
  { user_id: "admin-test" },
  { $set: { role: "admin" } }
)

exit
```

Register a regular student account:

```bash
python cli.py register --user-id regular_01 --name "Regular user" --email regular_01@example.test
```

If either user ID or email was used before, choose a new one. Registration
prompts for the password without echoing it.

## 4. Show registered users and their roles

In `mongosh`, run this query. It displays profile and role information but
deliberately excludes password hashes:

```javascript
db.users.find(
  {},
  { _id: 0, user_id: 1, name: 1, email: 1, role: 1, created_at: 1 }
).sort({ user_id: 1 }).forEach(printjson)
```

Expected result: `admin-test` has role `admin`, and `regular_01` has role
`student`.

## 5. Prove that upload requires a login session

Exit `mongosh` with `exit`. Make sure no session is active:

```bash
python cli.py logout
```

Try to upload while logged out:

```bash
python cli.py upload \
  --file data/sample_documents/nosql-fundamentals.md \
  --title "NoSQL Fundamentals" \
  --tag nosql --tag databases --tag demo \
  --category Coursework \
  --document-id demo-doc-01
```

It should be rejected with:

```text
Not logged in. Run `python cli.py login --user-id <user-id>` first.
```

## 6. Log in and upload the sample document

Test invalid credentials first:

```bash
python cli.py login --user-id regular_01
```

Enter an incorrect password. The CLI should print `Invalid user ID or
password.` and must not create a session.

Run the command again with the correct password:

```bash
python cli.py login --user-id regular_01
```

The password is entered at a hidden prompt. A successful login prints:

```text
Logged in as: Regular user
```

The CLI stores a private local token in `.nosql_session`; MongoDB stores only
its hash. The session expires after eight hours. The token is not printed.

Upload the sample while logged in:

```bash
python cli.py upload \
  --file data/sample_documents/nosql-fundamentals.md \
  --title "NoSQL Fundamentals" \
  --tag nosql --tag databases --tag demo \
  --category Coursework \
  --summary "A sample document for the MongoDB and Neo4j demo." \
  --document-id demo-doc-01
```

Expected output confirms the document ID and logged-in user. MongoDB stores the
metadata and the copied file is placed under `data/uploads/`. Neo4j receives
the document's tag relationships. If this ID was already used, choose a new
`--document-id`.

## 7. Verify the session, upload, and logout

Open MongoDB:

```bash
docker exec -it NoSQL_project mongosh documents_app
```

While logged in, this query should show active session metadata, not its token:

```javascript
db.sessions.find(
  { user_id: "regular_01" },
  { _id: 0, user_id: 1, created_at: 1, expires_at: 1 }
).forEach(printjson)
```

Verify the uploaded document:

```javascript
db.documents.find(
  { user_id: "regular_01", document_id: "demo-doc-01" },
  { _id: 0, document_id: 1, user_id: 1, title: 1, tags: 1, is_deleted: 1 }
).forEach(printjson)
```

Exit `mongosh`, then log out:

```bash
python cli.py logout
```

The CLI prints `Logged out.` and MongoDB removes the active session. 

To verify that no active sessions remain, run these commands in `mongosh`:

```javascript
db.sessions.find(
  { expires_at: { $gt: new Date() } },
  { _id: 0, user_id: 1, created_at: 1, expires_at: 1 }
).forEach(printjson)

db.sessions.countDocuments({
  expires_at: { $gt: new Date() }
})
```

The first command lists active sessions; the second counts them. The count is
zero if no user currently has a valid session.

## 8. Neo4j graph demo

The sample files below have overlapping tags so recommendations and graph
traversals return useful results. They are Markdown files because the uploader
currently accepts PDF, TXT, and Markdown documents.

Log in as the same user before uploading:

```bash
python cli.py login --user-id regular_01
```

Enter the password at the hidden prompt. Then upload the five samples:

```bash
python cli.py upload --file data/sample_documents/neo4j-fundamentals.md --title "Neo4j Fundamentals" --tag neo4j --tag graph-database --tag cypher --category Coursework --document-id neo4j-demo-01

python cli.py upload --file data/sample_documents/graph-traversal.md --title "Graph Traversal" --tag neo4j --tag graph-database --tag traversal --category Coursework --document-id neo4j-demo-02

python cli.py upload --file data/sample_documents/graph-recommendations.md --title "Graph-Based Recommendations" --tag graph-database --tag recommendations --tag similarity --category Coursework --document-id neo4j-demo-03

python cli.py upload --file data/sample_documents/cypher-query-patterns.md --title "Cypher Query Patterns" --tag neo4j --tag cypher --tag query-patterns --category Coursework --document-id neo4j-demo-04

python cli.py upload --file data/sample_documents/mongodb-document-metadata.md --title "MongoDB Document Metadata" --tag mongodb --tag documents --tag metadata --category Coursework --document-id neo4j-demo-05
```

Each successful upload saves the file and metadata in MongoDB and indexes the
document, owner, and tags in Neo4j. `neo4j-demo-05` has no tags in common with
the first document, so it should not appear as a recommendation for it.

### Test Neo4j service functions

Run this from the project directory while MongoDB and Neo4j are running:

```bash
python - <<'PY'
from services.graph import (
    get_document_author,
    get_related_documents,
    get_two_hop_documents,
    index_document,
)

user_id = "regular_01"
source_id = "neo4j-demo-01"

# Re-indexing is safe; document upload already creates this graph projection.
print("Indexed:", index_document(user_id, source_id))
print("Related:", get_related_documents(user_id, source_id))
print("Two-hop:", get_two_hop_documents(user_id, source_id))
print("Author:", get_document_author(user_id, source_id))
PY
```

Expected behavior:

- `index_document` returns `neo4j-demo-01`.
- `get_related_documents` returns `neo4j-demo-02` and `neo4j-demo-04` first,
  followed by `neo4j-demo-03`; it excludes `neo4j-demo-05`.
- `get_two_hop_documents` reports documents connected through shared tags.
- `get_document_author` returns `regular_01` and the user's name.

### Inspect the graph in Neo4j Browser

Open `http://localhost:7474` in browser, the project maps Neo4j's browser 
Run this Cypher query to display the user's documents and their tag nodes:

```cypher
MATCH (u:User {user_id: "regular_01"})-[:CREATED]->(d:Document)
OPTIONAL MATCH (d)-[:TAGGED_BY]->(t:Tag)
RETURN u, d, t
ORDER BY d.document_id
```

The graph uses `CREATED` and `OWNED_BY` relationships between users and
documents, and `TAGGED_BY` relationships between documents and tags.

After the demo, `python cli.py logout` revokes the active session. The uploaded
documents remain available for repeat graph tests. To upload the same samples
again, choose new document IDs because document IDs are unique.

