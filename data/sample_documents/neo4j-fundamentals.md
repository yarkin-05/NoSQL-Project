# Neo4j Fundamentals

Neo4j stores information as nodes and relationships. A node can represent a
person, document, or topic, while a relationship describes how two nodes are
connected. Each node and relationship can have properties such as a name,
creation date, or category.

For a document library, a document node can connect to its owner and to tag
nodes. These connections make it possible to find documents by shared tags or
follow relationships across the graph.

Cypher is Neo4j's query language. A basic pattern uses parentheses for nodes
and brackets for relationships, such as `(document)-[:TAGGED_BY]->(tag)`.
