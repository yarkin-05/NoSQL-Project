# NoSQL-Project

**Nombre del Proyecto:** DocuMind Drive (SmartDrive AI)  
**Asignatura:** Bases de Datos NoSQL — Segunda Entrega (Intermediate Revision)  
**Plataforma:** Sistema de Gestión Documental Inteligente e Interacción Conversacional  
**Integrantes del Equipo:** [Nombres y Apellidos de los Miembros del Equipo]  
**Fecha:** Noviembre 2026  

---

## 1. Resumen Ejecutivo y Confirmación de Requerimientos Funcionales

El proyecto **DocuMind Drive** consiste en una plataforma integral de gestión documental y asistente virtual inteligente construida sobre una arquitectura políglota de bases de datos NoSQL. Para dar respuesta a las demandas de escalabilidad, rendimiento y especialización de datos, el sistema integra cuatro motores NoSQL complementarios: **MongoDB** (almacenamiento de documentos y metadatos), **Dgraph** (modelado de grafos de conocimiento basados en etiquetas), **Cassandra** (registro de series temporales e historial de alta velocidad) y **ChromaDB** (búsqueda vectorial para generación aumentada por recuperación o RAG).

### Matriz de Cumplimiento de Requerimientos Funcionales

A continuación se presenta la matriz sintética que confirma el soporte de los **35 requerimientos funcionales** establecidos para la entrega del sistema, categorizados según el módulo de la aplicación y el motor NoSQL responsable:

| ID Requerimiento | Módulo del Sistema | Descripción Funcional | Base de Datos NoSQL Principal |
| :--- | :--- | :--- | :--- |
| **RF-01 a RF-05** | Gestión de Usuarios | Registro, autenticación, gestión de perfiles, configuración de preferencias y roles de acceso. | **MongoDB** |
| **RF-06 a RF-12** | Gestión Documental | Carga de archivos (PDF/notas), almacenamiento de metadatos, control de versiones, actualización de metadatos, borrado lógico, categorización y asignación de etiquetas (*tags*). | **MongoDB** |
| **RF-13 a RF-17** | Estadísticas y Analítica | Cálculo de espacio utilizado por usuario, distribución por tipo de archivo, resumen de etiquetas más frecuentes y consumo de almacenamiento. | **MongoDB (Aggregation Pipelines)** |
| **RF-18 a RF-22** | Relaciones y Grafo | Creación de nodos de documentos, vinculación automática por etiquetas (*tags*) compartidas, recomendación de documentos relacionados, navegación en profundidad del grafo y búsqueda de autores. | **Dgraph** |
| **RF-23 a RF-27** | Registro y Auditoría | Registro cronológico de aperturas de documentos, descargas, logins, búsquedas ejecutadas y consultas al asistente virtual sin impacto transaccional. | **Cassandra** |
| **RF-28 a RF-31** | Búsqueda Semántica y RAG | Segmentación de texto (*chunking*), generación de *embeddings*, indexación vectorial y búsqueda por similitud de coseno para consultas en lenguaje natural. | **ChromaDB** |
| **RF-32 a RF-35** | Integración del Asistente | Generación de respuestas contextuales del chatbot (RAG), registro de interacciones en log temporal, filtrado por documento y navegación híbrida (Vector + Grafo). | **ChromaDB + Cassandra + Dgraph** |

---

## 2. Modelo de Datos en MongoDB (Almacén de Documentos)

**MongoDB** actúa como la base de datos operacional principal para el manejo de entidades semiestructuradas del sistema, almacenando tanto los perfiles de usuario como la metadatos detallada de los archivos digitales subidos.

### 2.1 Esquema de Colecciones y Estructura JSON

#### Colección: `users`
Almacena la información de cuenta, credenciales encriptadas y preferencias del sistema para cada usuario registrado.

```json
{
  "_id": ObjectId("654321789abcdef012345678"),
  "user_id": "usr_109283",
  "email": "estudiante@universidad.edu",
  "password_hash": "$2b$12$eImiTXuWVxfM37uY4JANjO5E.hGz9gN9...",
  "full_name": "Carlos Mendoza",
  "role": "academic_user",
  "storage_quota_bytes": 10737418240,
  "storage_used_bytes": 154857600,
  "preferences": {
    "theme": "dark",
    "language": "es",
    "notifications_enabled": true
  },
  "created_at": ISODate("2026-09-15T10:30:00Z"),
  "updated_at": ISODate("2026-11-01T14:22:10Z")
}
```

#### Colección: `documents`
Almacena los metadatos completos de cada archivo subido al sistema, incluyendo sus atributos técnicos, propietario y la lista de etiquetas (*tags*) asignadas por el usuario.

```json
{
  "_id": ObjectId("654321789abcdef012345679"),
  "document_id": "doc_883920",
  "owner_id": "usr_109283",
  "title": "Redes Neuronales Convolucionales en Visión por Computadora.pdf",
  "file_name": "cnn_vision_2026.pdf",
  "file_size_bytes": 14589200,
  "mime_type": "application/pdf",
  "storage_path": "/s3/buckets/documind/usr_109283/cnn_vision_2026.pdf",
  "tags": ["IA", "Deep Learning", "Visión Por Computadora", "Python"],
  "summary": "Reporte académico sobre arquitecturas CNN, capas de convolución y pooling.",
  "is_deleted": false,
  "created_at": ISODate("2026-10-10T08:15:30Z"),
  "updated_at": ISODate("2026-10-10T08:15:30Z")
}
```

### 2.2 Estrategia de Índices en MongoDB

Para garantizar tiempos de respuesta en milisegundos en operaciones de lectura y filtrado, se definen los siguientes índices estratégicos:

1. **Índice Compuesto Único (`owner_id` + `document_id`):**
   * **Definición:** `db.documents.createIndex({ owner_id: 1, document_id: 1 }, { unique: true })`
   * **Justificación:** Optimiza las búsquedas directas de un documento específico pertenecientes a un usuario determinado, previniendo duplicaciones de identificadores.

2. **Índice Compuesto de Consulta (`owner_id` + `is_deleted` + `created_at`):**
   * **Definición:** `db.documents.createIndex({ owner_id: 1, is_deleted: 1, created_at: -1 })`
   * **Justificación:** Soporta el listado principal del "Drive" del usuario, permitiendo filtrar archivos activos y ordenarlos cronológicamente sin requerir un *in-memory sort*.

3. **Índice Multikey en Arreglo de Etiquetas (`tags`):**
   * **Definición:** `db.documents.createIndex({ tags: 1 })`
   * **Justificación:** Indexa individualmente cada elemento dentro del arreglo `tags`, acelerando las búsquedas y filtrados de documentos por categorías asignadas.

4. **Índice Textual (`title` + `summary`):**
   * **Definición:** `db.documents.createIndex({ title: "text", summary: "text" }, { default_language: "spanish" })`
   * **Justificación:** Habilita búsquedas por palabras clave sobre los títulos y resúmenes de los documentos dentro de la interfaz del usuario.

### 2.3 Pipelines de Agregación (Aggregation Pipelines)

#### Pipeline 1: Análisis de Espacio de Almacenamiento Utilizado por Tipo de Archivo
Este pipeline calcula el total de bytes consumidos por un usuario agrupados por el tipo MIME de sus archivos, filtrando documentos que no hayan sido eliminados.

```javascript
db.documents.aggregate([
  {
    $match: {
      owner_id: "usr_109283",
      is_deleted: false
    }
  },
  {
    $group: {
      _id: "$mime_type",
      total_files: { $sum: 1 },
      total_bytes: { $sum: "$file_size_bytes" },
      avg_file_size: { $avg: "$file_size_bytes" }
    }
  },
  {
    $project: {
      _id: 0,
      mime_type: "$_id",
      total_files: 1,
      total_bytes: 1,
      total_megabytes: { $divide: ["$total_bytes", 1048576] },
      avg_file_size_mb: { $divide: ["$avg_file_size", 1048576] }
    }
  },
  {
    $sort: { total_bytes: -1 }
  }
])
```

#### Pipeline 2: Top de Etiquetas (*Tags*) Más Utilizadas por Usuario
Este pipeline descompone el arreglo de etiquetas mediante `$unwind`, agrupa por nombre de etiqueta y determina las categorías más populares dentro de la biblioteca personal del usuario.

```javascript
db.documents.aggregate([
  {
    $match: {
      owner_id: "usr_109283",
      is_deleted: false
    }
  },
  {
    $unwind: "$tags"
  },
  {
    $group: {
      _id: "$tags",
      tag_count: { $sum: 1 }
    }
  },
  {
    $project: {
      _id: 0,
      tag_name: "$_id",
      usage_count: "$tag_count"
    }
  },
  {
    $sort: { usage_count: -1 }
  },
  {
    $limit: 10
  }
])
```

---

## 3. Modelo de Datos en Dgraph (Grafo de Conocimiento Basado en Etiquetas)

**Dgraph** modela la red de conocimiento de **DocuMind Drive**. Siguiendo la recomendación de diseño para acotar la complejidad y garantizar la viabilidad del proyecto, el grafo se construye explícitamente a partir de las **etiquetas (*tags*) asignadas por el usuario** a los documentos, evitando dependencias costosas de NLP.

### 3.1 Nodos, Predicados y Relaciones

El esquema de Dgraph se compone de tres tipos de nodos principales: `User`, `Document` y `Tag`.

```graphql
type User {
  user_id: string
  name: string
  email: string
  owns: [Document]
}

type Document {
  document_id: string
  title: string
  upload_date: datetime
  has_tag: [Tag]
  created_by: User
}

type Tag {
  tag_name: string
  tagged_in: [Document]
}

user_id: string @index(exact) .
name: string @index(term) .
email: string @index(exact) .
document_id: string @index(exact) .
title: string @index(term, fulltext) .
upload_date: datetime @index(hour) .
tag_name: string @index(hash, exact) .
owns: [uid] @reverse .
has_tag: [uid] @reverse .
created_by: uid @reverse .
```

### 3.2 Estrategia de Índices en Dgraph

* **`@index(exact)` en `user_id` y `document_id`:** Permite identificar y vincular de forma precisa las entidades mediante sus claves primarias.
* **`@index(hash)` en `tag_name`:** Optimiza las búsquedas de coincidencias exactas en cadenas de texto cortas como las etiquetas (e.g., `"IA"`, `"Deep Learning"`).
* **`@reverse` en relaciones (`owns`, `has_tag`, `created_by`):** Habilita la navegación bidireccional en el grafo sin necesidad de duplicar bordes explícitos. Por ejemplo, permite ir de un `Tag` a todos los `Document` asociados de forma transparente.

### 3.3 Consultas en DQL (Dgraph Query Language) para Recorrido de Relaciones

#### Consulta: Descubrimiento de Documentos Relacionados por Etiquetas Compartidas
Dadas las etiquetas de un documento consultado, la siguiente consulta atraviesa el grafo (`Document -> Tag -> Document`) para encontrar otros archivos que compartan al menos una etiqueta en común:

```dql
query getRelatedDocuments($doc_id: string) {
  var(func: eq(document_id, $doc_id)) {
    has_tag {
      tagged_in {
        related_docs as uid
      }
    }
  }

  relatedDocuments(func: uid(related_docs)) @filter(not eq(document_id, $doc_id)) {
    document_id
    title
    has_tag {
      tag_name
    }
    created_by {
      name
    }
  }
}
```

---

## 4. Modelo de Datos en Cassandra (Almacén de Series Temporales y Logs de Actividad)

**Cassandra** se encarga del registro masivo de eventos e interacciones del usuario (*Time-Series Activity Logging*). Al aislar estas operaciones de alto volumen de escritura en Cassandra, se evita sobrecargar el almacén relacional/documental transaccional de MongoDB.

### 4.1 Definición de Tablas CQL y Claves Primarias

#### Tabla 1: `user_activity_log`
Registra cada acción ejecutada por el usuario en la plataforma (subida de archivos, descargas, aperturas, eliminación).

```sql
CREATE TABLE documind_ks.user_activity_log (
    user_id text,
    activity_date date,
    timestamp timestamp,
    activity_id timeuuid,
    action_type text,
    document_id text,
    device_info text,
    ip_address text,
    PRIMARY KEY ((user_id, activity_date), timestamp, activity_id)
) WITH CLUSTERING ORDER BY (timestamp DESC, activity_id DESC);
```

* **Partition Key `(user_id, activity_date)`:** Distribuye los registros entre los nodos del cluster combinando el identificador del usuario con la fecha. Esto evita particiones gigantescas a lo largo del tiempo y permite lecturas muy eficientes orientadas a días específicos.
* **Clustering Key `(timestamp DESC, activity_id DESC)`:** Ordena cronológicamente los eventos dentro de cada partición de forma descendente, permitiendo obtener de inmediato la actividad reciente del usuario.

#### Tabla 2: `assistant_query_log`
Registra la interacción conversacional entre el usuario y el asistente inteligente (preguntas realizadas y métricas de latencia de respuesta).

```sql
CREATE TABLE documind_ks.assistant_query_log (
    user_id text,
    query_date date,
    query_timestamp timestamp,
    query_id timeuuid,
    prompt_text text,
    retrieved_chunks_count int,
    execution_time_ms int,
    document_filter_id text,
    PRIMARY KEY ((user_id, query_date), query_timestamp, query_id)
) WITH CLUSTERING ORDER BY (query_timestamp DESC, query_id DESC);
```

* **Partition Key `(user_id, query_date)`:** Agrupa las consultas de un usuario por día para facilitar la auditoría y análisis de uso diario.
* **Clustering Key `(query_timestamp DESC, query_id DESC)`:** Garantiza la ordenación secuencial de la conversación.

### 4.2 Modelo Orientado a Consultas (*Query-Driven Design*)

Las consultas CQL soportadas de forma directa y óptima incluyen:

```sql
-- Obtener los últimos 20 eventos de actividad de un usuario en una fecha específica
SELECT * FROM documind_ks.user_activity_log 
WHERE user_id = 'usr_109283' AND activity_date = '2026-11-03' 
LIMIT 20;

-- Consultar el historial de preguntas del chatbot de un usuario en un día determinado
SELECT prompt_text, query_timestamp, execution_time_ms 
FROM documind_ks.assistant_query_log 
WHERE user_id = 'usr_109283' AND query_date = '2026-11-03';
```

---

## 5. Modelo de Datos en ChromaDB (Base de Datos Vectorial y RAG)

**ChromaDB** actúa como el motor vectorial encargado del procesamiento semántico y la alimentación del Asistente Conversacional Inteligente mediante **Generación Aumentada por Recuperación (RAG)**.

### 5.1 Colección de Vectores y Atributos de Metadatos

En ChromaDB se define la colección `document_embeddings`. Cada elemento indexado representa un fragmento de texto (*chunk*) extraído de un archivo cargado.

* **Estructura del Registro Vectorial:**
  * **ID:** `doc_883920_chunk_004`
  * **Vector Embedding:** `[0.023, -0.114, 0.882, ..., 0.005]` (Vector de dimensión 1536).
  * **Document Text (Payload):** Fragmento de texto crudo correspondiente a la sección extraída del PDF.
  * **Metadatos:**
    ```json
    {
      "document_id": "doc_883920",
      "owner_id": "usr_109283",
      "chunk_index": 4,
      "page_number": 12,
      "file_name": "cnn_vision_2026.pdf"
    }
    ```

### 5.2 Estrategia de Segmentación (*Chunking*) y Modelo de Embeddings

1. **Estrategia de Segmentación (*Text Chunking*):**
   * **Tamaño de Chunk:** 512 tokens por fragmento.
   * **Solapamiento (*Overlap*):** 50 tokens entre fragmentos consecutivos para mantener la continuidad contextual de las oraciones en los bordes de cada bloque.

2. **Modelo de Embeddings:**
   * **Modelo Recomendado:** `text-embedding-3-small` (OpenAI) o `all-MiniLM-L6-v2` (Sentence-Transformers local).
   * **Métrica de Distancia / Similitud:** **Similitud Coseno** (*Cosine Similarity*), optimizada mediante algoritmos de grafos HNSW (*Hierarchical Navigable Small World*) para búsquedas de vecinos más cercanos (*ANN*).

### 5.3 Arquitectura del Asistente Virtual RAG (Retrieval-Augmented Generation)

El módulo de RAG utiliza ChromaDB para resolver preguntas sobre el contenido de los documentos en 4 pasos principales:

```
[Pregunta del Usuario] 
         │
         ▼
 1. Generación de Embedding del Prompt (Vector de Dimensión N)
         │
         ▼
 2. Búsqueda Vectorial (ChromaDB: Cosine Similarity + Filter by owner_id)
         │
         ▼
 3. Recuperación de los Top-K Chunks de Texto más Relevantes
         │
         ▼
 4. Augmentación de Prompt a LLM -> Respuesta Grounded & Precisa
```

---

## 6. Demostración Integrada del Flujo de Datos

Para validar el diseño armónico entre las 4 bases de datos, a continuación se describe la secuencia de operaciones que ocurren en el sistema durante el ciclo de vida de un documento:

1. **Carga y Etiquetado (MongoDB):**  
   El usuario `usr_109283` sube un PDF titulado *"Redes Neuronales Convolucionales"*. MongoDB almacena los metadatos del archivo en la colección `documents` con las etiquetas `["IA", "Deep Learning"]`.

2. **Indexación Vectorial (ChromaDB):**  
   El documento es extraído y dividido en 15 *chunks*. Cada *chunk* se convierte en un vector y se almacena en ChromaDB junto con los metadatos del documento.

3. **Construcción del Grafo por Etiquetas (Dgraph):**  
   Se crea el nodo `Document` en Dgraph. Se vincula mediante el predicado `has_tag` a los nodos `Tag` correspondientes (`"IA"` y `"Deep Learning"`). Esto conecta automáticamente el documento con otros archivos previos que poseen esas mismas etiquetas.

4. **Interacción Conversacional y Auditoría (ChromaDB + Cassandra):**  
   El usuario formula la pregunta: *"¿Qué función cumplen las capas de pooling?"*.  
   * **ChromaDB** ejecuta una búsqueda por similitud vectorial y recupera los 3 fragmentos de texto más relevantes para generar la respuesta.
   * **Cassandra** registra en tiempo real el evento de la pregunta en la tabla `assistant_query_log` y la acción de lectura en `user_activity_log`.

---

## 7. Conclusión y Justificación Arquitectural

La combinación de **MongoDB, Dgraph, Cassandra y ChromaDB** en **DocuMind Drive** demuestra una arquitectura NoSQL políglota equilibrada y highly especializada:
* **MongoDB** proporciona la flexibilidad necesaria para datos transaccionales de usuario y metadatos variables.
* **Dgraph** resuelve eficientemente la exploración de relaciones complejas N:M mediante recorridos de grafos basados en etiquetas.
* **Cassandra** absorbe el patrón intensivo de escrituras de series temporales para logs de auditoría sin degradar la base de datos principal.
* **ChromaDB** aporta la capacidad conversacional e inteligencia semántica esencial para el funcionamiento del asistente RAG.
