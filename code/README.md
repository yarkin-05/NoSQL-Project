# NoSQL-Project

- **Nombre del Proyecto:** DocuMind Drive
- **Asignatura:** Bases No Relacionales — 02026_ESI31891A
- **Plataforma:** Gestión documental e interacción conversacional inteligente
- **Integrantes:** Jacqueline Cruz Solís y Alia Mishell García Pérez
- **Entrega:** Project Intermediate Revision — 1 de noviembre de 2026

Prerequisites
---

## 1. Resumen Ejecutivo y Confirmación de Requerimientos Funcionales

**DocuMind Drive** es el diseño de una plataforma de gestión documental y asistente conversacional con una arquitectura políglota NoSQL: **MongoDB** para cuentas, metadatos y analítica; **Neo4j** para relaciones de usuarios, documentos y etiquetas; **Cassandra** para registros de actividad y consultas; y **ChromaDB** para búsqueda semántica y recuperación RAG. Los requerimientos y ejemplos de este documento definen el diseño y sus criterios de prueba; no son evidencia de que todas las funciones ya estén implementadas.

### Cobertura de los Requerimientos Funcionales

A continuación se resume la asignación propuesta de los **35 requerimientos funcionales (RF-01 a RF-35)** a los módulos y bases de datos principales:

| Requirement ID | System Module | Functional Description | Primary NoSQL Database |
| :--- | :--- | :--- | :--- |
| **RF-01 a RF-05** | Gestión de usuarios | Registro, autenticación, perfil, preferencias y roles. | **MongoDB** |
| **RF-06 a RF-12** | Gestión documental | Carga, metadatos, versiones, edición, borrado lógico, categorías y etiquetas. | **MongoDB** |
| **RF-13 a RF-17** | Estadísticas y analítica | Almacenamiento utilizado, conteos por MIME, etiquetas populares y comparación con cuota. | **MongoDB (aggregation pipelines)** |
| **RF-18 a RF-22** | Relaciones y grafo | Nodos y relaciones de documentos, etiquetas compartidas, recomendaciones Jaccard, recorrido de dos saltos y autoría. | **Neo4j** |
| **RF-23 a RF-27** | Registro y auditoría | Aperturas, descargas, inicios de sesión, búsquedas y consultas al asistente. | **Cassandra** |
| **RF-28 a RF-31** | Búsqueda semántica y RAG | Extracción, fragmentación, embeddings, indexación y búsqueda de pasajes. | **ChromaDB** |
| **RF-32 a RF-35** | Integración del asistente | Respuestas fundamentadas, métricas de consulta, límites de acceso y navegación vectorial-grafo. | **ChromaDB + Cassandra + Neo4j** |

#### Criterios de aceptación

Estos son criterios propuestos para probar cada requerimiento:

| ID | Criterio de aceptación |
| :--- | :--- |
| RF-01 | La cuenta se guarda con un `user_id` único. |
| RF-02 | Credenciales válidas autentican; las inválidas se rechazan. |
| RF-03 | Los cambios al perfil persisten en MongoDB. |
| RF-04 | Las preferencias se conservan y se recuperan sin cambios tras recargar. |
| RF-05 | Una operación no autorizada es denegada según el rol. |
| RF-06 | La carga de un PDF o nota crea un archivo accesible y su registro. |
| RF-07 | Se guardan nombre, MIME, tamaño, ruta y propietario del archivo. |
| RF-08 | Al reemplazar un documento, sus metadatos de versiones anteriores siguen recuperables. |
| RF-09 | Los cambios de título y resumen aparecen en consultas posteriores. |
| RF-10 | El borrado lógico marca `is_deleted` y excluye el documento de listados activos. |
| RF-11 | El filtro de categorías devuelve los documentos esperados. |
| RF-12 | Las etiquetas se pueden agregar o quitar y quedan sincronizadas con el grafo. |
| RF-13 | La suma de almacenamiento considera solo archivos activos. |
| RF-14 | El conteo de archivos activos por MIME es correcto. |
| RF-15 | El almacenamiento agrupado por MIME suma los bytes correctos. |
| RF-16 | El pipeline devuelve las cinco etiquetas más frecuentes, en orden. |
| RF-17 | El porcentaje de uso calculado con almacenamiento y cuota es consistente. |
| RF-18 | Los documentos se representan con nodos `Document` únicos por `document_id`. |
| RF-19 | Las etiquetas asignadas aparecen en el recorrido del grafo. |
| RF-20 | Las recomendaciones se ordenan por similitud Jaccard de etiquetas. |
| RF-21 | El recorrido `Document → Tag → Document` devuelve coincidencias. |
| RF-22 | La relación de autoría devuelve el nodo `User` correspondiente. |
| RF-23 | Los eventos de apertura se recuperan por usuario y fecha. |
| RF-24 | Los eventos de descarga se recuperan por usuario y fecha. |
| RF-25 | Los inicios de sesión aparecen en el historial cronológico. |
| RF-26 | Las búsquedas por palabra clave y semánticas aparecen en el registro. |
| RF-27 | Cada consulta del asistente guarda prompt, latencia y cantidad de fragmentos. |
| RF-28 | Los fragmentos respetan el límite de tokens configurado. |
| RF-29 | Cada fragmento indexado tiene un vector con la dimensión del modelo elegido. |
| RF-30 | El ID vectorial y sus metadatos de usuario/documento se pueden recuperar. |
| RF-31 | Los pasajes relevantes se devuelven ordenados por similitud. |
| RF-32 | La respuesta incluye información fundamentada en los pasajes recuperados. |
| RF-33 | La consulta y su tiempo transcurrido se registran en Cassandra. |
| RF-34 | La recuperación excluye documentos fuera del alcance autorizado del usuario. |
| RF-35 | El asistente puede enlazar fragmentos relevantes con documentos relacionados. |

---

## 2. MongoDB Data Model (Document Store)

**MongoDB** actúa como la base de datos operacional principal para el manejo de entidades semiestructuradas del sistema, almacenando perfiles y metadatos detallados de los archivos digitales.

### 2.1 Collection Schemas & JSON Structure

#### Collection: `users`
Stores account information, encrypted credentials, and system preferences for each registered user.

```json
{
  "_id": ObjectId("654321789abcdef012345678"),
  "user_id": "aly01",
  "email": "aly@example.test",
  "password_hash": "<hashed-password-placeholder>",
  "name": "Aly",
  "role": "student",
  "preferences": { "language": "en" },
  "storage_quota_bytes": 104857600,
  "storage_used_bytes": 4096,
  "created_at": ISODate("2026-11-07T09:00:00Z"),
  "updated_at": ISODate("2026-11-07T09:00:00Z")
}
```

#### Collection: `documents`
Stores complete metadata for each file uploaded to the system, including technical attributes, owner information, and user-assigned tags.

```json
{
  "_id": ObjectId("654321789abcdef012345679"),
  "document_id": "doc001",
  "user_id": "aly01",
  "title": "NoSQL Databases",
  "file_name": "nosql.pdf",
  "file_size_byte": 4096,
  "mime_type": "application/pdf",
  "storage_path": "/files/aly01/doc001.pdf",
  "category": "Academics",
  "tags": ["nosql", "databases"],
  "summary": "Introduction to non-relational databases.",
  "is_deleted": false,
  "versions": [{ "version": 1, "storage_path": "/files/aly01/doc001.pdf" }],
  "created_at": ISODate("2026-11-07T10:00:00Z"),
  "updated_at": ISODate("2026-11-07T10:00:00Z")
}
```

### 2.2 Estrategia de Índices en MongoDB

Para favorecer las operaciones de lectura y filtrado, se definen los siguientes índices:

1. **Índices únicos:** `user_id` y `email` identifican cuentas; `document_id` es globalmente único, de acuerdo con el contrato compartido.

2. **Índice multikey de etiquetas:** permite buscar etiquetas dentro del arreglo `tags`.
3. **Índice textual:** permite búsquedas por palabras clave en `title` y `summary`.
4. **Índice para filtros:** `(user_id, is_deleted, mime_type)` ayuda a filtrar los documentos del usuario por estado y tipo.

```javascript
db.users.createIndex({ user_id: 1 }, { unique: true });
db.users.createIndex({ email: 1 }, { unique: true });
db.documents.createIndex({ document_id: 1 }, { unique: true });
db.documents.createIndex({ user_id: 1, tags: 1 });
db.documents.createIndex({ title: "text", summary: "text" });
db.documents.createIndex({ user_id: 1, is_deleted: 1, mime_type: 1 });
```

La inicialización de la aplicación también crea validadores `$jsonSchema` para
`users`, `documents` y `sessions`, junto con sus índices. Las sesiones guardan
un hash del token y expiran después de ocho horas; MongoDB elimina las
expiradas mediante un índice TTL. El tamaño se almacena como `file_size_byte`,
y las fechas como BSON `Date`.

### Ejecutar MongoDB 7 localmente

Para una instalación local que requiere específicamente MongoDB 7, inicia el
contenedor con:

```bash
docker run --name NoSQL_project -d -p 27017:27017 mongo:7
```

Configura `MONGO_URI=mongodb://127.0.0.1:27017/` y
`MONGO_DB=documents_app` en `.env`, instala las dependencias con
`pip install -r requirements.txt` y ejecuta
`python main.py --init --only mongodb` para crear las colecciones validadas e
índices. No inicies a la vez el servicio MongoDB de Docker Compose, pues ambos
intentan publicar el puerto 27017.

Para iniciar Neo4j usando las credenciales de `.env`, abre otra terminal y
ejecuta `docker compose up -d neo4j`. Después inicializa ambos motores con:

```bash
python main.py --init --only mongodb --only neo4j
```

La opción `--only` evita que la comprobación dependa de Cassandra y ChromaDB,
que pueden iniciarse e inicializarse por separado cuando sus servicios estén
listos.

### Servicios MongoDB y Neo4j

Registra primero una cuenta (la contraseña se solicita de forma interactiva):

```bash
python cli.py register --user-id aly01 --name Aly --email aly@example.test
```

Las cuentas nuevas reciben el rol `student`. Para designar al administrador
inicial, un operador con acceso local a MongoDB debe asignar ese rol una sola
vez; luego los administradores pueden usar `services.users.assign_role()`:

```bash
docker exec -it NoSQL_project mongosh documents_app
```

```javascript
db.users.updateOne(
  { user_id: "aly01" },
  { $set: { role: "admin" } }
)
```

Inicia sesión para crear una sesión y cargar un archivo. La sesión se guarda
localmente en `.nosql_session` (ignorado por Git) y MongoDB conserva solo el
hash del token. El comando de carga rechaza solicitudes sin una sesión activa:

```bash
python cli.py login --user-id aly01
python cli.py upload \
  --file data/sample_documents/nosql-fundamentals.md \
  --title "NoSQL fundamentals" \
  --tag nosql --tag databases --tag rag \
  --category Coursework \
  --document-id doc001
python cli.py logout
```

Después de cerrar sesión, vuelve a ejecutar `upload` para comprobar que se
rechaza hasta que el usuario inicie sesión de nuevo.

`services.documents` también ofrece listado, búsqueda, edición, reemplazo con
historial de versiones y borrado lógico. `services.analytics` calcula
almacenamiento activo por usuario y tipo, etiquetas populares y porcentaje de
cuota. `services.graph` ofrece recomendaciones Jaccard, recorrido de dos saltos
y búsqueda del creador. El inicio de sesión exitoso registra `LOGIN` en
Cassandra. Las cargas y reemplazos sincronizan Neo4j y ChromaDB y registran
`UPLOAD` o `UPDATE` en Cassandra después de guardar los metadatos en MongoDB.
Las búsquedas semánticas y consultas del asistente también generan sus eventos
y métricas de Cassandra. Si una sincronización falla después del guardado en
MongoDB, el error indica que la operación quedó parcial; no repitas la carga
con el mismo identificador.

### 2.3 Aggregation Pipelines

#### Pipeline 1: Storage Space Analysis by File Type
Calculates total bytes consumed by a user grouped by MIME type, excluding soft-deleted documents.

```javascript
db.documents.aggregate([
  {
    $match: {
      user_id: "aly01",
      is_deleted: false
    }
  },
  {
    $group: {
      _id: "$mime_type",
      file_count: { $sum: 1 },
      used_bytes: { $sum: "$file_size_byte" }
    }
  },
  {
    $sort: { used_bytes: -1 }
  }
])
```

Con el documento de ejemplo, el resultado es `application/pdf`, un archivo y `4096` bytes.

#### Pipeline 2: Top de Etiquetas (*Tags*) Más Utilizadas por Usuario
Este pipeline descompone el arreglo de etiquetas mediante `$unwind`, agrupa por nombre de etiqueta y determina las categorías más populares dentro de la biblioteca personal del usuario.

```javascript
db.documents.aggregate([
  {
    $match: {
      user_id: "aly01",
      is_deleted: false
    }
  },
  {
    $unwind: "$tags"
  },
  {
    $group: {
      _id: "$tags",
      occurrences: { $sum: 1 }
    }
  },
  {
    $project: {
      _id: 0,
      tag_name: "$_id",
      usage_count: "$occurrences"
    }
  },
  {
    $sort: { usage_count: -1 }
  },
  {
    $limit: 5
  }
])
```

Con el documento de ejemplo, `nosql` y `databases` aparecen una vez cada una.

Con el documento de ejemplo, `nosql` y `databases` aparecen una vez cada una.

---

## 3. Modelo de Datos en Neo4j (Grafo de Conocimiento)

**Neo4j** modela las relaciones entre usuarios, documentos y etiquetas asignadas por los usuarios. El modelo usa nodos `User`, `Document` y `Tag`, y relaciones `CREATED`, `OWNED_BY` y `TAGGED_BY`.

### 3.1 Nodos y relaciones

| Nodo | Propiedades principales |
| :--- | :--- |
| `User` | `user_id`, `name`, `email` |
| `Document` | `document_id`, `title`, `upload_date`, `created_by` |
| `Tag` | `tag_name` |

```text
(User)-[:CREATED]->(Document)
(Document)-[:OWNED_BY]->(User)
(Document)-[:TAGGED_BY]->(Tag)
```

La relación de propiedad se puede recorrer en ambas direcciones. Las etiquetas permiten navegar entre documentos relacionados con el recorrido de dos saltos `Document → Tag → Document`. Las recomendaciones ordenan los documentos por similitud Jaccard:

`J(A, B) = |A ∩ B| / |A ∪ B|`

### 3.2 Restricciones e índices

Neo4j usa restricciones de unicidad respaldadas por índices para localizar entidades y evitar identificadores duplicados:

```cypher
CREATE CONSTRAINT unique_user_id IF NOT EXISTS
FOR (u:User) REQUIRE u.user_id IS UNIQUE;

CREATE CONSTRAINT unique_document_id IF NOT EXISTS
FOR (d:Document) REQUIRE d.document_id IS UNIQUE;

CREATE CONSTRAINT unique_tag_name IF NOT EXISTS
FOR (t:Tag) REQUIRE t.tag_name IS UNIQUE;
```

No se requiere una directiva `@reverse`: las relaciones de Neo4j se pueden recorrer en sentido inverso.

`python main.py --init` crea estas tres restricciones. La indexación lee el
documento activo y su propietario desde MongoDB y sincroniza los nodos y
relaciones `CREATED`, `OWNED_BY` y `TAGGED_BY`; MongoDB sigue siendo la fuente
de verdad. La eliminación de nodos del grafo debe invocarse después del
borrado lógico del documento en MongoDB.

### 3.3 Consultas Cypher

#### Recomendar documentos del mismo usuario por similitud Jaccard

```cypher
MATCH (u:User {user_id: $user_id})<-[:OWNED_BY]-
      (source:Document {document_id: $document_id})
MATCH (source)-[:TAGGED_BY]->(st:Tag)
WITH u, source, collect(DISTINCT st.tag_name) AS sourceTags
MATCH (u)<-[:OWNED_BY]-(candidate:Document)-[:TAGGED_BY]->(ct:Tag)
WHERE candidate <> source
WITH candidate, sourceTags, collect(DISTINCT ct.tag_name) AS candidateTags
WITH candidate,
     size([t IN sourceTags WHERE t IN candidateTags]) AS shared,
     size(sourceTags) + size(candidateTags) -
       size([t IN sourceTags WHERE t IN candidateTags]) AS unionSize
WHERE shared > 0 AND unionSize > 0
RETURN candidate.document_id AS document_id,
       candidate.title AS title,
       toFloat(shared) / unionSize AS jaccard_score
ORDER BY jaccard_score DESC
LIMIT 5;
```

La consulta restringe las recomendaciones a documentos del mismo usuario. Para probarla con resultados, se necesitan al menos dos documentos de ese usuario que compartan etiquetas.

#### Recorrido de dos saltos por etiquetas compartidas

```cypher
MATCH (u:User {user_id: $user_id})<-[:OWNED_BY]-
      (start:Document {document_id: $document_id})
MATCH (start)-[:TAGGED_BY]->(tag:Tag)<-[:TAGGED_BY]-(related:Document)
MATCH (related)-[:OWNED_BY]->(u)
WHERE related <> start
RETURN DISTINCT related.document_id AS document_id,
       related.title AS title,
       tag.tag_name AS shared_tag;
```

#### Buscar el autor de un documento

```cypher
MATCH (author:User)-[:CREATED]->(document:Document {document_id: $document_id})
RETURN author.user_id, author.name, document.title;
```

---

## 4. Cassandra Data Model (Time-Series Activity Log Store)

**Cassandra** registra eventos de actividad e interacciones con el asistente. Las tablas se diseñan alrededor de consultas por usuario y día.

### 4.1 CQL Table Definitions & Primary Keys

#### Table 1: `user_activity_log`
Logs every user action executed across the platform (file uploads, downloads, opens, deletions).

```sql
CREATE KEYSPACE IF NOT EXISTS documents_app
WITH replication = {'class': 'SimpleStrategy', 'replication_factor': 1};

USE documents_app;

CREATE TABLE IF NOT EXISTS user_activity_log (
    user_id text,
    activity_date date,
    timestamp timestamp,
    activity_id uuid,
    action_type text,
    document_id text,
    detail text,
    PRIMARY KEY ((user_id, activity_date), timestamp, activity_id)
) WITH CLUSTERING ORDER BY (timestamp DESC, activity_id DESC);
```

* **Partition Key `(user_id, activity_date)`:** Agrupa los eventos de un usuario por día.
* **Clustering Key `(timestamp DESC, activity_id DESC)`:** Ordena los eventos de cada partición del más reciente al más antiguo.

#### Table 2: `assistant_query_log`
Logs conversational interactions between the user and the virtual assistant (prompts asked and response latency metrics).

```sql
CREATE TABLE IF NOT EXISTS assistant_query_log (
    user_id text,
    query_date date,
    query_timestamp timestamp,
    query_id uuid,
    prompt_text text,
    retrieved_chunks_count int,
    execution_time_ms int,
    document_filter_id text,
    PRIMARY KEY ((user_id, query_date), query_timestamp, query_id)
) WITH CLUSTERING ORDER BY (query_timestamp DESC, query_id DESC);
```

* **Partition Key `(user_id, query_date)`:** Agrupa las consultas de un usuario por día para facilitar la auditoría y análisis de uso diario.
* **Clustering Key `(query_timestamp DESC, query_id DESC)`:** Ordena las consultas cronológicamente dentro de cada partición.

El factor de replicación 1 del ejemplo es solo para una práctica de un nodo; en un clúster debe configurarse según su topología.

### 4.2 Query-Driven Design Model

Los siguientes ejemplos ilustran inserciones y consultas CQL:

```sql
INSERT INTO user_activity_log
    (user_id, activity_date, timestamp, activity_id, action_type, document_id, detail)
VALUES
    ('aly01', '2026-11-23', '2026-11-23T09:10:00Z',
     11111111-1111-4111-8111-111111111111, 'open', 'doc001', 'Opened PDF');

INSERT INTO assistant_query_log
    (user_id, query_date, query_timestamp, query_id, prompt_text,
     retrieved_chunks_count, execution_time_ms, document_filter_id)
VALUES
    ('aly01', '2026-11-23', '2026-11-23T09:15:00Z',
     22222222-2222-4222-8222-222222222222, 'Summarize my notes', 3, 148, 'doc001');

-- Obtener los últimos eventos de un usuario en un día específico
SELECT * FROM user_activity_log
WHERE user_id = 'aly01' AND activity_date = '2026-11-23'
LIMIT 20;

-- Consultar preguntas del asistente de un usuario en un día determinado
SELECT prompt_text, query_timestamp, execution_time_ms
FROM assistant_query_log
WHERE user_id = 'aly01' AND query_date = '2026-11-23'
LIMIT 10;
```

---

## 5. ChromaDB Data Model (Vector Database & RAG)

**ChromaDB** es el motor vectorial para la búsqueda semántica y la recuperación de contexto del asistente mediante **Generación Aumentada por Recuperación (RAG)**.

### 5.1 Vector Collection & Metadata Attributes

In ChromaDB, the `document_embeddings` collection is defined. Each indexed item represents a text chunk extracted from an uploaded document.

* **Estructura del registro vectorial:**
  * **ID:** `doc001_v1_chunk0`
  * **Embedding:** vector denso; la dimensión depende del modelo elegido.
  * **Document Text (Payload):** Fragmento de texto crudo correspondiente a la sección extraída del PDF.
  * **Metadatos:**
    ```json
    {
        "document_id": "doc001",
        "owner_id": "aly01",
        "chunk_index": 0,
        "page_number": 1,
        "file_name": "nosql.pdf"
    }
    ```

### 5.2 Text Chunking Strategy & Embeddings Model

1. **Estrategia de Segmentación (*Text Chunking*):**
   * **Tamaño de fragmento:** objetivo de 512 tokens.
   * **Solapamiento:** 50 tokens entre fragmentos consecutivos para mantener el contexto entre sus límites.

2. **Modelo de Embeddings:**
   * **Modelo del ejemplo:** `bge-small`, mediante Sentence-Transformers.
   * **Métrica de similitud:** coseno (`hnsw:space: cosine` en ChromaDB).

El mismo modelo debe usarse al indexar fragmentos y al generar el embedding de las consultas. El proceso de fragmentación debe aplicar el límite de 512 tokens y el solapamiento de 50 tokens antes de indexar. Cuando un documento se borre o se reemplace por otra versión, sus vectores deben eliminarse o reindexarse.

#### Ejemplo de indexación y búsqueda

```python
import chromadb
from sentence_transformers import SentenceTransformer

model = SentenceTransformer("BAAI/bge-small-en-v1.5")
client = chromadb.PersistentClient(path="./chroma_data")
collection = client.get_or_create_collection(
    "document_embeddings",
    metadata={"hnsw:space": "cosine"},
)

chunk = "A short extracted paragraph from a document."
collection.add(
    ids=["doc001_v1_chunk0"],
    documents=[chunk],
    embeddings=model.encode([chunk]).tolist(),
    metadatas=[{
        "document_id": "doc001",
        "owner_id": "aly01",
        "chunk_index": 0,
        "page_number": 1,
        "file_name": "nosql.pdf",
    }],
)

query = "Explain non-relational databases"
results = collection.query(
    query_embeddings=model.encode([query]).tolist(),
    n_results=3,
    where={"owner_id": "aly01"},
)
```

### 5.3 Arquitectura del Asistente Virtual RAG (Retrieval-Augmented Generation)

El proceso RAG recupera pasajes de los documentos del usuario y los usa como contexto para generar una respuesta:

```
[Pregunta del Usuario] 
         │
         ▼
 1. Embedding de la consulta con el modelo usado para indexar
         │
         ▼
 2. Búsqueda por similitud en ChromaDB (coseno y filtro de propietario)
         │
         ▼
 3. Recuperación de los pasajes más relevantes
         │
         ▼
 4. Envío de consulta y contexto al modelo de lenguaje
         │
         ▼
 5. Respuesta fundamentada en el contenido recuperado
```

---

## 6. Flujo de procesamiento del asistente

1. La aplicación almacena en MongoDB la cuenta y los metadatos del documento, incluidas sus etiquetas, categoría y versiones.
2. El texto se extrae y divide en fragmentos de 512 tokens con 50 tokens de solapamiento. Cada fragmento se convierte en embedding y se indexa en ChromaDB con `document_id`, `owner_id`, `chunk_index`, `page_number` y `file_name`.
3. Las etiquetas del documento se sincronizan con Neo4j, donde las relaciones permiten recorrer documentos que comparten etiquetas y ordenarlos por similitud Jaccard.
4. Para responder una pregunta, ChromaDB busca pasajes similares dentro del alcance autorizado del usuario. La aplicación combina esos pasajes con la consulta y los envía al modelo de lenguaje para generar una respuesta fundamentada.
5. Cassandra registra la consulta, el número de fragmentos recuperados y el tiempo de ejecución. Las acciones de apertura, descarga, inicio de sesión y búsqueda también se registran en las tablas de actividad.

Los ejemplos son ilustrativos y deben ejecutarse y probarse como parte de la implementación.
