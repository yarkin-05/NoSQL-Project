# Graph-Based Document Recommendations

A recommendation system can suggest documents that share tags with a document
the user is viewing. One simple measure is Jaccard similarity: the number of
shared tags divided by the number of distinct tags across both documents.

For example, documents tagged `neo4j` and `graph-database` have a stronger
connection than documents that share only one tag. Ranking by similarity helps
place the closest matches first.

Recommendations should not include the source document, deleted documents, or
documents owned by another user.
