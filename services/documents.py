# Jacqueline | RF-06 a RF-12
from pathlib import Path


def get_file_size(file_path):
    return Path(file_path).stat().st_size


def upload_document(user_id, file_path, title, tags, document_id=None):
    # TODO: validar usuario, copiar archivo a data/uploads, guardar metadatos.
    # Despues llamar graph.index_document, semantic_search.index_document y log_activity.
    # Si la indexacion falla, no reportarla como exitosa; permitir reintento.
    raise NotImplementedError('TODO: upload_document')


def delete_document(user_id, document_id):
    # TODO: validar propietario, soft delete y sincronizar grafo y vectores.
    raise NotImplementedError('TODO: delete_document')
