# Punto de entrada compartido. Por ahora solo prueba conexiones e inicializa esquemas.
import argparse


def setup(initialize=False, only=None):
    # Keep each database selectable so local development need not start every engine.
    tasks = [
        ('mongodb', 'MongoDB', 'databases.mongodb', 'get_mongodb', 'init_mongodb'),
        ('cassandra', 'Cassandra', 'databases.cassandra', 'get_cassandra', 'init_cassandra'),
        ('neo4j', 'Neo4j', 'databases.neo4j', 'get_neo4j', 'init_neo4j'),
        ('chromadb', 'ChromaDB', 'databases.chromadb_client', 'get_chromadb', 'init_chromadb'),
    ]
    if only:
        tasks = [task for task in tasks if task[0] in only]

    from importlib import import_module
    success = True
    for _, name, module_name, getter, initializer in tasks:
        connection = None
        try:
            module = import_module(module_name)
            connection = getattr(module, getter)()
            if name == 'MongoDB':
                connection.client.admin.command('ping')
            elif name == 'Cassandra':
                connection.execute('SELECT release_version FROM system.local')
            elif name == 'Neo4j':
                connection.verify_connectivity()
            else:
                connection.heartbeat()
            if initialize:
                getattr(module, initializer)(connection)
            print(f'{name}: OK')
        except Exception as error:
            success = False
            print(f'{name}: ERROR - {error}')
        finally:
            if connection is not None:
                if name == 'MongoDB':
                    connection.client.close()
                elif name == 'Cassandra':
                    connection.cluster.shutdown()
                elif name == 'Neo4j':
                    connection.close()
    return success


def main():
    parser = argparse.ArgumentParser(description='NoSQL Document Management - starter')
    parser.add_argument('--init', action='store_true', help='Create initial schemas and indexes')
    parser.add_argument(
        '--only',
        action='append',
        choices=('mongodb', 'cassandra', 'neo4j', 'chromadb'),
        help='Check or initialize only this database; repeat to select multiple',
    )
    args = parser.parse_args()
    return 0 if setup(args.init, args.only) else 1


if __name__ == '__main__':
    raise SystemExit(main())
