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
python cli.py register --user-id demo_admin_01 --name "Demo Admin" --email demo_admin_01@example.test
```

For the first admin only, promote that registered account directly in MongoDB.
If an admin already exists, skip this bootstrap step and use that admin instead.

```bash
docker exec -it NoSQL_project mongosh documents_app
```

At the `mongosh` prompt:

```javascript
db.users.updateOne(
  { user_id: "demo_admin_01" },
  { $set: { role: "admin" } }
)

exit
```

Register a regular student account:

```bash
python cli.py register --user-id demo_user_01 --name "Demo User" --email demo_user_01@example.test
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

Expected result: `demo_admin_01` has role `admin`, and `demo_user_01` has role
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
python cli.py login --user-id demo_user_01
```

Enter an incorrect password. The CLI should print `Invalid user ID or
password.` and must not create a session.

Run the command again with the correct password:

```bash
python cli.py login --user-id demo_user_01
```

The password is entered at a hidden prompt. A successful login prints:

```text
Logged in as: Demo User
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

## 7. Verify the session and uploaded document

Open MongoDB:

```bash
docker exec -it NoSQL_project mongosh documents_app
```

While logged in, this query should show the active session metadata, not its
token:

```javascript
db.sessions.find(
  { user_id: "demo_user_01" },
  { _id: 0, user_id: 1, created_at: 1, expires_at: 1 }
).forEach(printjson)
```

Verify the uploaded document:

```javascript
db.documents.find(
  { user_id: "demo_user_01", document_id: "demo-doc-01" },
  { _id: 0, document_id: 1, user_id: 1, title: 1, tags: 1, is_deleted: 1 }
).forEach(printjson)
```

Exit `mongosh`, then log out:

```bash
python cli.py logout
```

The CLI prints `Logged out.` and MongoDB removes the active session. Query
`db.sessions` again; there should be no session for this user. Try the upload
command again and verify it is rejected. To repeat the demo, log in again and
use a new document ID.
