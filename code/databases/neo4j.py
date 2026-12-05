import os
from DocuMind.code.databases.neo4j import GraphDatabase
from dotenv import load_dotenv

load_dotenv()


def get_neo4j():
    return GraphDatabase.driver(os.environ['NEO4J_URI'], auth=(
        os.environ['NEO4J_USER'], os.environ['NEO4J_PASSWORD']))


def init_neo4j(driver):
    with driver.session() as session:
        session.run(
            'CREATE CONSTRAINT unique_user_id IF NOT EXISTS '
            'FOR (n:User) REQUIRE n.user_id IS UNIQUE'
        ).consume()
        session.run(
            'CREATE CONSTRAINT unique_document_id IF NOT EXISTS '
            'FOR (n:Document) REQUIRE n.document_id IS UNIQUE'
        ).consume()
        session.run(
            'CREATE CONSTRAINT unique_tag_name IF NOT EXISTS '
            'FOR (n:Tag) REQUIRE n.tag_name IS UNIQUE'
        ).consume()
