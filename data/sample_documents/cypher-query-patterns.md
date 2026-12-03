# Cypher Query Patterns

Cypher describes graph patterns directly. `MATCH` finds existing nodes and
relationships, while `MERGE` finds or creates a pattern. `RETURN` selects the
values to display.

The document graph uses `CREATED` to connect a user with a document,
`OWNED_BY` to record document ownership, and `TAGGED_BY` to connect a document
with a tag. A query can follow these relationships to find a document's
creator or related documents.

Using parameters for values such as document IDs keeps query structure
separate from user-provided data.
