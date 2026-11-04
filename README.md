# Data Model Design Report and Project Intermediate Revision

**Project Name:** DocuMind Drive (SmartDrive AI)  
**Course:** NoSQL Databases — Second Deliverable (Intermediate Revision)  
**Platform:** Intelligent Document Management and Conversational Interaction System  
**Team Members:** Jacqueline Cruz Solís. Alía Mishell García Pérez.
**Date:** November 2026  

---

## 1. Executive Summary and Functional Requirements Confirmation

The **DocuMind Drive** project consists of a comprehensive document management platform and intelligent virtual assistant built on a polyglot NoSQL database architecture. To address scalability, performance, and data specialization demands, the system integrates four complementary NoSQL engines: **MongoDB** (document and metadata storage), **Dgraph** (tag-based knowledge graph modeling), **Cassandra** (high-speed time-series and activity logging), and **ChromaDB** (vector search for retrieval-augmented generation or RAG).

### Functional Requirements Compliance Matrix

The following synthetic matrix confirms support for all **35 functional requirements** established for the system deliverable, categorized by application module and responsible NoSQL engine:

| Requirement ID | System Module | Functional Description | Primary NoSQL Database |
| :--- | :--- | :--- | :--- |
| **FR-01 to FR-05** | User Management | User registration, authentication, profile management, preference configuration, and access roles. | **MongoDB** |
| **FR-06 to FR-12** | Document Management | File uploading (PDF/notes), metadata storage, version control, metadata updates, soft deletion, categorization, and tag assignment. | **MongoDB** |
| **FR-13 to FR-17** | Statistics & Analytics | Calculation of storage space used per user, distribution by file type, most frequent tag summaries, and storage consumption. | **MongoDB (Aggregation Pipelines)** |
| **FR-18 to FR-22** | Relationships & Graph | Creation of document nodes, automatic linking by shared tags, recommendation of related documents, deep graph navigation, and author lookup. | **Dgraph** |
| **FR-23 to FR-27** | Logging & Auditing | Chronological logging of document opens, downloads, logins, search executions, and virtual assistant queries with zero transactional overhead. | **Cassandra** |
| **FR-28 to FR-31** | Semantic Search & RAG | Text chunking, embedding generation, vector indexing, and cosine similarity search for natural language queries. | **ChromaDB** |
| **FR-32 to FR-35** | Assistant Integration | Contextual chatbot response generation (RAG), time-log interaction recording, document-based filtering, and hybrid navigation (Vector + Graph). | **ChromaDB + Cassandra + Dgraph** |

---

## 2. MongoDB Data Model (Document Store)

**MongoDB** acts as the primary operational database for managing semi-structured entities within the system, storing both user profiles and detailed metadata for uploaded digital files.

### 2.1 Collection Schemas & JSON Structure

#### Collection: `users`
Stores account information, encrypted credentials, and system preferences for each registered user.

```json
{
  "_id": ObjectId("654321789abcdef012345678"),
  "user_id": "usr_109283",
  "email": "estudiante@universidad.edu",
  "password_hash": "$2b$12$eImiTXuWVxfM37uY4JANjO5E.hGz9gN9...",
  "full_name": "Carlos Mendoza",
  "role": "academic_user",
  "storage_quota_bytes": 10737418240,
  "storage_used_bytes": 154857600,
  "preferences": {
    "theme": "dark",
    "language": "es",
    "notifications_enabled": true
  },
  "created_at": ISODate("2026-09-15T10:30:00Z"),
  "updated_at": ISODate("2026-11-01T14:22:10Z")
}
```

#### Collection: `documents`
Stores complete metadata for each file uploaded to the system, including technical attributes, owner information, and user-assigned tags.

```json
{
  "_id": ObjectId("654321789abcdef012345679"),
  "document_id": "doc_883920",
  "owner_id": "usr_109283",
  "title": "Redes Neuronales Convolucionales en Visión por Computadora.pdf",
  "file_name": "cnn_vision_2026.pdf",
  "file_size_bytes": 14589200,
  "mime_type": "application/pdf",
  "storage_path": "/s3/buckets/documind/usr_109283/cnn_vision_2026.pdf",
  "tags": ["IA", "Deep Learning", "Visión Por Computadora", "Python"],
  "summary": "Reporte académico sobre arquitecturas CNN, capas de convolución y pooling.",
  "is_deleted": false,
  "created_at": ISODate("2026-10-10T08:15:30Z"),
  "updated_at": ISODate("2026-10-10T08:15:30Z")
}
```

### 2.2 Indexing Strategy in MongoDB

To ensure sub-millisecond response times for read and filtering operations, the following strategic indexes are defined:

1. **Unique Compound Index (`owner_id` + `document_id`):**
   * **Definition:** `db.documents.createIndex({ owner_id: 1, document_id: 1 }, { unique: true })`
   * **Justification:** Optimizes direct lookups for a specific document belonging to a given user while preventing identifier duplication.

2. **Query Compound Index (`owner_id` + `is_deleted` + `created_at`):**
   * **Definition:** `db.documents.createIndex({ owner_id: 1, is_deleted: 1, created_at: -1 })`
   * **Justification:** Powers the main user "Drive" file list, filtering active files and sorting them chronologically without requiring an in-memory sort.

3. **Multikey Index on Tags Array (`tags`):**
   * **Definition:** `db.documents.createIndex({ tags: 1 })`
   * **Justification:** Individually indexes each element within the `tags` array, accelerating document searches and filtering by assigned categories.

4. **Text Index (`title` + `summary`):**
   * **Definition:** `db.documents.createIndex({ title: "text", summary: "text" }, { default_language: "spanish" })`
   * **Justification:** Enables keyword-based searches across document titles and summaries within the user interface.

### 2.3 Aggregation Pipelines

#### Pipeline 1: Storage Space Analysis by File Type
Calculates total bytes consumed by a user grouped by MIME type, excluding soft-deleted documents.

```javascript
db.documents.aggregate([
  {
    $match: {
      owner_id: "usr_109283",
      is_deleted: false
    }
  },
  {
    $group: {
      _id: "$mime_type",
      total_files: { $sum: 1 },
      total_bytes: { $sum: "$file_size_bytes" },
      avg_file_size: { $avg: "$file_size_bytes" }
    }
  },
  {
    $project: {
      _id: 0,
      mime_type: "$_id",
      total_files: 1,
      total_bytes: 1,
      total_megabytes: { $divide: ["$total_bytes", 1048576] },
      avg_file_size_mb: { $divide: ["$avg_file_size", 1048576] }
    }
  },
  {
    $sort: { total_bytes: -1 }
  }
])
```

#### Pipeline 2: Top Most Used Tags per User
Deconstructs the tag array using `$unwind`, groups by tag name, and identifies the top categories within the user's personal library.

```javascript
db.documents.aggregate([
  {
    $match: {
      owner_id: "usr_109283",
      is_deleted: false
    }
  },
  {
    $unwind: "$tags"
  },
  {
    $group: {
      _id: "$tags",
      tag_count: { $sum: 1 }
    }
  },
  {
    $project: {
      _id: 0,
      tag_name: "$_id",
      usage_count: "$tag_count"
    }
  },
  {
    $sort: { usage_count: -1 }
  },
  {
    $limit: 10
  }
])
```

---

## 3. Dgraph Data Model (Tag-Based Knowledge Graph)

**Dgraph** models the knowledge network of **DocuMind Drive**. Following design guidelines to manage complexity and ensure project feasibility, the graph is constructed explicitly from **user-assigned document tags**, avoiding costly NLP processing overhead.

### 3.1 Nodes, Predicates & Relationships

The Dgraph schema comprises three main node types: `User`, `Document`, and `Tag`.

```graphql
type User {
  user_id: string
  name: string
  email: string
  owns: [Document]
}

type Document {
  document_id: string
  title: string
  upload_date: datetime
  has_tag: [Tag]
  created_by: User
}

type Tag {
  tag_name: string
  tagged_in: [Document]
}

user_id: string @index(exact) .
name: string @index(term) .
email: string @index(exact) .
document_id: string @index(exact) .
title: string @index(term, fulltext) .
upload_date: datetime @index(hour) .
tag_name: string @index(hash, exact) .
owns: [uid] @reverse .
has_tag: [uid] @reverse .
created_by: uid @reverse .
```

### 3.2 Dgraph Indexing Strategy

* **`@index(exact)` on `user_id` and `document_id`:** Enables precise identification and linking of entities via primary keys.
* **`@index(hash)` on `tag_name`:** Optimizes exact string matching for short tag strings (e.g., `"IA"`, `"Deep Learning"`).
* **`@reverse` on relationships (`owns`, `has_tag`, `created_by`):** Enables bidirectional graph traversal without duplicating explicit edges. For instance, it allows navigating seamlessly from a `Tag` to all associated `Document` nodes.

### 3.3 DQL Queries for Relationship Traversal

#### Query: Discovering Related Documents via Shared Tags
Given the tags of a target document, the following query traverses the graph (`Document -> Tag -> Document`) to find other files sharing at least one common tag:

```dql
query getRelatedDocuments($doc_id: string) {
  var(func: eq(document_id, $doc_id)) {
    has_tag {
      tagged_in {
        related_docs as uid
      }
    }
  }

  relatedDocuments(func: uid(related_docs)) @filter(not eq(document_id, $doc_id)) {
    document_id
    title
    has_tag {
      tag_name
    }
    created_by {
      name
    }
  }
}
```

---

## 4. Cassandra Data Model (Time-Series Activity Log Store)

**Cassandra** handles high-volume user event logging (*Time-Series Activity Logging*). Isolating write-heavy operations within Cassandra prevents load degradation on MongoDB's operational document store.

### 4.1 CQL Table Definitions & Primary Keys

#### Table 1: `user_activity_log`
Logs every user action executed across the platform (file uploads, downloads, opens, deletions).

```sql
CREATE TABLE documind_ks.user_activity_log (
    user_id text,
    activity_date date,
    timestamp timestamp,
    activity_id timeuuid,
    action_type text,
    document_id text,
    device_info text,
    ip_address text,
    PRIMARY KEY ((user_id, activity_date), timestamp, activity_id)
) WITH CLUSTERING ORDER BY (timestamp DESC, activity_id DESC);
```

* **Partition Key `(user_id, activity_date)`:** Distributes log records across cluster nodes by combining user ID and date. This prevents unbounded partition growth over time and enables highly efficient day-specific reads.
* **Clustering Key `(timestamp DESC, activity_id DESC)`:** Sorts events chronologically within each partition in descending order, instantly exposing recent user activity.

#### Table 2: `assistant_query_log`
Logs conversational interactions between the user and the virtual assistant (prompts asked and response latency metrics).

```sql
CREATE TABLE documind_ks.assistant_query_log (
    user_id text,
    query_date date,
    query_timestamp timestamp,
    query_id timeuuid,
    prompt_text text,
    retrieved_chunks_count int,
    execution_time_ms int,
    document_filter_id text,
    PRIMARY KEY ((user_id, query_date), query_timestamp, query_id)
) WITH CLUSTERING ORDER BY (query_timestamp DESC, query_id DESC);
```

* **Partition Key `(user_id, query_date)`:** Groups user queries by day to simplify daily usage auditing and analytics.
* **Clustering Key `(query_timestamp DESC, query_id DESC)`:** Guarantees sequential conversation ordering.

### 4.2 Query-Driven Design Model

Directly and optimally supported CQL queries include:

```sql
-- Get the last 20 activity events for a user on a specific date
SELECT * FROM documind_ks.user_activity_log 
WHERE user_id = 'usr_109283' AND activity_date = '2026-11-03' 
LIMIT 20;

-- Retrieve chatbot query history for a user on a given day
SELECT prompt_text, query_timestamp, execution_time_ms 
FROM documind_ks.assistant_query_log 
WHERE user_id = 'usr_109283' AND query_date = '2026-11-03';
```

---

## 5. ChromaDB Data Model (Vector Database & RAG)

**ChromaDB** acts as the vector engine responsible for semantic processing and powering the Intelligent Conversational Assistant via **Retrieval-Augmented Generation (RAG)**.

### 5.1 Vector Collection & Metadata Attributes

In ChromaDB, the `document_embeddings` collection is defined. Each indexed item represents a text chunk extracted from an uploaded document.

* **Vector Record Structure:**
  * **ID:** `doc_883920_chunk_004`
  * **Vector Embedding:** `[0.023, -0.114, 0.882, ..., 0.005]` (1536-dimensional vector).
  * **Document Text (Payload):** Raw text excerpt extracted from the target PDF section.
  * **Metadata:**
    ```json
    {
      "document_id": "doc_883920",
      "owner_id": "usr_109283",
      "chunk_index": 4,
      "page_number": 12,
      "file_name": "cnn_vision_2026.pdf"
    }
    ```

### 5.2 Text Chunking Strategy & Embeddings Model

1. **Text Chunking Strategy:**
   * **Chunk Size:** 512 tokens per fragment.
   * **Overlap:** 50 tokens between consecutive fragments to preserve contextual continuity across chunk boundaries.

2. **Embeddings Model:**
   * **Recommended Model:** `text-embedding-3-small` (OpenAI) or `all-MiniLM-L6-v2` (local Sentence-Transformers).
   * **Distance / Similarity Metric:** **Cosine Similarity**, optimized via HNSW (*Hierarchical Navigable Small World*) graph indexing for Approximate Nearest Neighbor (*ANN*) search.

### 5.3 RAG Virtual Assistant Architecture

The RAG module utilizes ChromaDB to answer document-related queries in 4 main steps:

```
[User Query] 
     │
     ▼
 1. Prompt Embedding Generation (N-Dimensional Vector)
     │
     ▼
 2. Vector Search (ChromaDB: Cosine Similarity + Filter by owner_id)
     │
     ▼
 3. Retrieval of Top-K Most Relevant Text Chunks
     │
     ▼
 4. Prompt Augmentation to LLM -> Grounded & Accurate Response
```

---

## 6. Integrated Data Flow Walkthrough

To demonstrate seamless integration across all 4 database engines, the following sequence illustrates system operations during a document's lifecycle:

1. **Upload and Tagging (MongoDB):**  
   User `usr_109283` uploads a PDF titled *"Convolutional Neural Networks"*. MongoDB stores document metadata in the `documents` collection with tags `["IA", "Deep Learning"]`.

2. **Vector Indexing (ChromaDB):**  
   Text is extracted and split into 15 chunks. Each chunk is embedded as a vector and stored in ChromaDB alongside document metadata.

3. **Graph Construction by Tags (Dgraph):**  
   A `Document` node is created in Dgraph and linked via the `has_tag` predicate to the corresponding `Tag` nodes (`"IA"` and `"Deep Learning"`). This automatically connects the document to pre-existing files sharing those tags.

4. **Conversational Interaction & Logging (ChromaDB + Cassandra):**  
   The user asks: *"What is the function of pooling layers?"*.  
   * **ChromaDB** executes a vector similarity search and retrieves the top 3 relevant text chunks to ground the LLM response.  
   * **Cassandra** logs the question event in real time into `assistant_query_log` and the read action into `user_activity_log`.

---

## 7. Conclusion & Architectural Justification

The combination of **MongoDB, Dgraph, Cassandra, and ChromaDB** in **DocuMind Drive** showcases a balanced, highly specialized polyglot NoSQL architecture:
* **MongoDB** provides the required flexibility for transactional user data and variable file metadata.
* **Dgraph** efficiently handles complex N:M relationship exploration via tag-based graph traversals.
* **Cassandra** absorbs write-intensive time-series workloads for audit logging without degrading the primary database.
* **ChromaDB** delivers conversational capabilities and semantic intelligence required to power the RAG virtual assistant.
