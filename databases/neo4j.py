# Jacqueline: conexiones y operaciones Cypher.
import os
from neo4j import GraphDatabase
from dotenv import load_dotenv
load_dotenv()


def get_neo4j():
    return GraphDatabase.driver(os.environ['NEO4J_URI'], auth=(
        os.environ['NEO4J_USER'], os.environ['NEO4J_PASSWORD']))


def init_neo4j(driver):
    with driver.session() as session:
        for label, field in [('User', 'user_id'), ('Document', 'document_id'), ('Tag', 'tag_name')]:
            session.run(f'CREATE CONSTRAINT unique_{field} IF NOT EXISTS FOR (n:{label}) REQUIRE n.{field} IS UNIQUE').consume()
    # TODO: implementar CREATED, OWNED_BY y TAGGED_BY.
