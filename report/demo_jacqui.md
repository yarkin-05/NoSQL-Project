# Jacqui's DocuMind Demo

This walkthrough has all the commands used in our demo, with explanations with a separate demo account and two new sample documents.

The project already have its `.env` configured.

## 1. Start the databases

Start the standalone MongoDB container and the Compose services:

```bash
docker start NoSQL_project
docker compose up -d cassandra neo4j
docker compose ps
```

If MongoDB has not been created yet, create the container.
```bash
docker run --name NoSQL_project -d -p 27017:27017 mongo:7
```


Initialize the database schemas and indexes:
```bash
python main.py --init \
  --only mongodb \
  --only cassandra \
  --only neo4j \
  --only chromadb
```

## 2. Register Jacqui's demo account

The account is created with the `student` role. 

```bash
python cli.py register \
  --user-id jacqui_demo_01 \
  --name "Jacqui Demo" \
  --email jacqui_demo_01@example.test
```

Confirm the account and role in MongoDB:

```bash
docker exec -it NoSQL_project mongosh documents_app
```

At the `mongosh` prompt:

```javascript
db.users.find(
  { user_id: "jacqui_demo_01" },
  { _id: 0, user_id: 1, name: 1, email: 1, role: 1 }
).forEach(printjson)
exit
```

## 3. Log in and upload Jacqui's documents

First, verify that uploading while logged out is rejected:

```bash
python cli.py logout
python cli.py upload \
  --file data/sample_documents/jacqui_sustainable-mobility.md \
  --title "Sustainable Mobility in Growing Cities" \
  --tag urban-planning --tag sustainability --tag public-transit \
  --category Coursework \
  --document-id jacqui-doc-01
```

Now log in. Enter the password at the hidden prompt:

```bash
python cli.py login --user-id jacqui_demo_01
```

Upload two distinct documents with overlapping tags so Neo4j can recommend
one based on the other:

```bash
python cli.py upload \
  --file data/sample_documents/jacqui_sustainable-mobility.md \
  --title "Sustainable Mobility in Growing Cities" \
  --tag urban-planning --tag sustainability --tag public-transit \
  --category Coursework \
  --summary "Transit and land-use choices for growing cities." \
  --document-id jacqui-doc-01

python cli.py upload \
  --file data/sample_documents/jacqui_urban-green-spaces.md \
  --title "Urban Green Spaces and Neighborhood Well-Being" \
  --tag urban-planning --tag sustainability --tag green-space \
  --category Coursework \
  --summary "Planning accessible parks and resilient green infrastructure." \
  --document-id jacqui-doc-02
```

Each successful command prints the document ID, do not repeat the upload with the same ID.

## 4. Inspect Jacqui's graph in Neo4j

Open Neo4j Browser at `http://localhost:7474` and sign in with the Neo4j
credentials from `.env`. List Jacqui's documents and tags:

```cypher
MATCH (u:User {user_id: "jacqui_demo_01"})-[:CREATED]->(d:Document)
OPTIONAL MATCH (d)-[:TAGGED_BY]->(t:Tag)
RETURN d.document_id AS document_id,
       d.title AS title,
       collect(DISTINCT t.tag_name) AS tags
ORDER BY document_id;
```

Show the two-hop path from Jacqui's first document through shared tags:

```cypher
MATCH (owner:User {user_id: "jacqui_demo_01"})<-[:OWNED_BY]-
      (source:Document {document_id: "jacqui-doc-01"})
MATCH (source)-[:TAGGED_BY]->(tag:Tag)<-[:TAGGED_BY]-
      (related:Document)-[:OWNED_BY]->(owner)
WHERE related <> source
RETURN DISTINCT related.document_id AS document_id,
       related.title AS title,
       tag.tag_name AS shared_tag
ORDER BY document_id, shared_tag;
```

Calculate Jaccard recommendations for the same source document:

```cypher
MATCH (owner:User {user_id: "jacqui_demo_01"})<-[:OWNED_BY]-
      (source:Document {document_id: "jacqui-doc-01"})
MATCH (source)-[:TAGGED_BY]->(sourceTag:Tag)
WITH owner, source, collect(DISTINCT sourceTag.tag_name) AS sourceTags
MATCH (owner)<-[:OWNED_BY]-
      (candidate:Document)-[:TAGGED_BY]->(candidateTag:Tag)
WHERE candidate <> source
WITH candidate, sourceTags,
     collect(DISTINCT candidateTag.tag_name) AS candidateTags
WITH candidate, sourceTags, candidateTags,
     size([tag IN sourceTags WHERE tag IN candidateTags]) AS shared
WITH candidate, shared,
     size(sourceTags) + size(candidateTags) - shared AS unionSize
WHERE shared > 0 AND unionSize > 0
RETURN candidate.document_id AS document_id,
       candidate.title AS title,
       shared AS shared_tags,
       unionSize AS union_tags,
       toFloat(shared) / unionSize AS jaccard_score
ORDER BY jaccard_score DESC, document_id;
```

`jacqui-doc-02` is recommended with a Jaccard score of `0.5`: the
documents share two of four distinct tags in their union.

You can also call the graph service functions directly from Python:

```bash
python - <<'PY'
from services.graph import (
    get_document_author,
    get_related_documents,
    get_two_hop_documents,
)

user_id = "jacqui_demo_01"
document_id = "jacqui-doc-01"

print("Author:", get_document_author(user_id, document_id))
print("Related:", get_related_documents(user_id, document_id))
print("Two-hop:", get_two_hop_documents(user_id, document_id))
PY
```

## 5. Search Jacqui's documents in ChromaDB

Search only Jacqui's first document:

```bash
python -m services.audit_demo search jacqui_demo_01 \
  "How can public transit reduce traffic in growing cities?" \
  --document-id jacqui-doc-01
```

Each result is a matching text chunk with document metadata and a cosine
distance. Lower distance means a closer match. The search also records a
`SEMANTIC_SEARCH` activity in Cassandra.

## 6. Ask the assistant and inspect Cassandra activity

If Ollama is already running, do not start a second server. Otherwise start
it in a separate terminal and make sure the configured model is available:

```bash
ollama ps
ollama serve
```

Ask a question grounded in Jacqui's first document:

```bash
python -m services.audit_demo ask jacqui_demo_01 \
  "What data can cities use to evaluate sustainable mobility?" \
  --document-id jacqui-doc-01
```

The assistant returns an answer and cited chunks. Its prompt and retrieval
details are recorded in Cassandra. Inspect Jacqui's activity for the current date:

```bash
python -m services.audit_demo activity jacqui_demo_01
python -m services.audit_demo assistant-history jacqui_demo_01
```

## 7. Log out and verify the session

```bash
python cli.py logout
docker exec -it NoSQL_project mongosh documents_app
```

At the `mongosh` prompt, confirm no unexpired session remains:

```javascript
db.sessions.countDocuments({
  user_id: "jacqui_demo_01",
  expires_at: { $gt: new Date() }
})
exit
```

The count should be `0`. Logging out removes the active session; it does not
delete Jacqui's uploaded documents.
