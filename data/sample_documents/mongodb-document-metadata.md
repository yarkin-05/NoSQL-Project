# MongoDB Document Metadata

MongoDB stores document metadata as documents in a collection. A record can
include a document ID, owner ID, title, MIME type, tags, storage path, and
version history.

MongoDB is the source of truth for document ownership and whether a document
has been soft-deleted. Neo4j stores a graph projection used for relationship
queries, and graph results are checked against MongoDB before being returned.

Keeping the two roles distinct helps prevent stale graph nodes from exposing
deleted or incorrectly owned documents.
