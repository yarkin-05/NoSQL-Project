# NoSQL Data Stores for a Document Assistant

## Purpose

This note explains how a document-management assistant can use several NoSQL
databases together. Each database stores a different kind of information.
MongoDB stores user accounts and document metadata, Neo4j stores relationships,
Cassandra stores time-ordered activity, and ChromaDB stores text embeddings
for semantic search. A single document identifier connects the records across
these databases.

## Document metadata in MongoDB

MongoDB stores a document record with fields such as `document_id`, `user_id`,
`title`, `file_name`, `file_size_byte`, `mime_type`, `category`, `tags`,
`summary`, `is_deleted`, and `versions`. The application uses `user_id` to
restrict each user to their own documents. A document can be soft-deleted by
setting `is_deleted` to `true`; this preserves its metadata while excluding it
from normal active-document searches.

Tags and categories serve different purposes. A category usually places a
document into one broad group, such as “Coursework.” Tags are a flexible list
of descriptive keywords, such as “databases,” “NoSQL,” and “search.” The
application can use MongoDB aggregation pipelines to count active files, sum
their sizes, and find the most frequently used tags.

## Relationships in Neo4j

Neo4j represents users, documents, and tags as graph nodes. A user can create
and own documents; documents can be connected to multiple tag nodes. For
example, a document tagged “NoSQL” and “databases” can be related to another
document with either tag.

A two-hop traversal follows `Document → Tag → Document` to find documents
that share tags. The application can rank those candidates with Jaccard
similarity. If document A has tags `{NoSQL, databases}` and document B has
`{databases, search}`, their intersection contains one tag and their union
contains three, so their Jaccard similarity is one third. This score measures
tag overlap; it does not claim that two documents have identical content.

## Activity history in Cassandra

Cassandra stores events such as document opens, downloads, logins, and
assistant queries. A query-oriented activity table can use `(user_id,
activity_date)` as its partition key and `(timestamp, activity_id)` as its
clustering columns. This makes it straightforward to retrieve one user's
events for one day in newest-first order.

The assistant query table can use `(user_id, query_date)` as its partition
key. Each row can record the prompt, query timestamp, number of retrieved
text chunks, elapsed time in milliseconds, and an optional document filter.
The application should supply the partition-key values when querying; this
schema is designed for per-user, per-day lookups rather than unrestricted
searches across all users and dates.

## Semantic search in ChromaDB

The assistant extracts text from an uploaded file and divides it into
overlapping chunks. A chunk size of about 512 tokens and an overlap of about
50 tokens are useful initial settings: the overlap helps preserve meaning
when a sentence or topic crosses a chunk boundary. The exact chunking and
embedding model should be kept consistent between document indexing and
query-time search.

For each chunk, ChromaDB stores an ID, the text, its embedding, and metadata
such as `document_id`, `owner_id`, `chunk_index`, `page_number`, and
`file_name`. A natural-language question is converted to an embedding and
compared with stored vectors using cosine distance. The search must filter on
the authenticated user's ID, and optionally on a requested document ID, so a
user cannot retrieve another user's passages.

## Retrieval-augmented generation

Retrieval-augmented generation (RAG) combines search with a language model.
The assistant first retrieves a small set of relevant chunks from ChromaDB.
It then sends the question and those chunks to the language model as context.
The answer should be based on the retrieved text; if the search returns no
useful passages, the assistant should say that the note does not provide
enough information rather than inventing a source-backed answer.

An upload therefore starts with the document and its owner in MongoDB, then
indexes its tags in Neo4j and its text chunks in ChromaDB. A later question
uses the owner filter during retrieval, and Cassandra records the query,
retrieval count, and elapsed time. Updates and deletions should also be
propagated to the graph and vector index so that stale tags or passages are
not returned.
