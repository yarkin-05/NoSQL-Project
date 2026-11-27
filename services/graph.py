# Jacqueline | RF-18 a RF-22; colaboracion RF-35.
def index_document(user_id, document_id, tags):
    # TODO: leer titulo y fecha desde MongoDB; MERGE nodos y sincronizar tags.
    raise NotImplementedError('TODO: graph.index_document')


def get_related_documents(user_id, document_id):
    # TODO: Jaccard y traversal Document -> Tag -> Document, mismo propietario.
    raise NotImplementedError('TODO: get_related_documents')


def remove_document(user_id, document_id):
    raise NotImplementedError('TODO: graph.remove_document')
