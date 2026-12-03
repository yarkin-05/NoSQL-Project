# Graph Traversal

Graph traversal follows relationships from a starting node to connected nodes.
In a document graph, traversal can start at one document, follow its tag
relationships, and discover other documents that share those tags.

A one-hop path reaches an immediately connected node. A two-hop path can move
from a document to a tag and then to another document. The shared tag explains
why the two documents are related.

Traversal results should be limited to documents that are still active and
belong to the requesting user.
