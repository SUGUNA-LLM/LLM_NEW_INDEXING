# Execution Flow: LLM Ingestion Service

## 1. Entry Point
The system starts via **[run.py](file:///d:/1-c/1and2/Ingestion-service/run.py)**, which initializes a **FastAPI** application using **Uvicorn**.
- **Endpoint Discovery**: The app exposes multiple endpoints under `/api/ingestion`.
- **Startup Logic**: During `app.main` startup, the `pgvector` extension is enabled, and SQLAlchemy models are used to create required tables (`docs_chunks`, `book_chunks`, `ingestion_jobs`).

---

## 2. Step-by-Step Flow: Document Ingestion Pipeline

### Step 1: Request Trigger
The flow is typically triggered by a `POST` request to `/api/ingestion/ingest/documents`.
- **Route**: [app/api/routes/documents.py](file:///d:/1-c/1and2/Ingestion-service/app/api/routes/documents.py) -> [ingest_documents()](file:///d:/1-c/1and2/Ingestion-service/app/api/routes/documents.py#15-39).
- **Input**: Optional `bucket` and `key` (defaults are provided).

### Step 2: Background Task Hand-off
The router adds a background task to the [IndexingService](file:///d:/1-c/1and2/Ingestion-service/app/services/indexing_service.py#39-334) and returns a `202 Accepted` style response immediately.
- **Function**: `indexing_service.process_documents(bucket, key)`.

### Step 3: Initialization & Job Tracking
Inside the [IndexingService](file:///d:/1-c/1and2/Ingestion-service/app/services/indexing_service.py#39-334):
- A new [IngestionJob](file:///d:/1-c/1and2/Ingestion-service/app/db/models.py#54-67) is created in the database with status `processing`.

### Step 4: S3 Ingestion
- **S3 Download**: The file is downloaded from S3 to a local temporary file using `s3_utils`.
- **File Hashing**: An SHA-256 hash of the file is computed to check if it has already been processed (File-level Dedup).

### Step 5: Streaming & Validation
- The CSV file is opened and read line-by-line using `csv.DictReader`.
- Each row is validated against the [DocRow](file:///d:/1-c/1and2/Ingestion-service/app/services/validation_service.py#4-16) Pydantic model ([app/services/validation_service.py](file:///d:/1-c/1and2/Ingestion-service/app/services/validation_service.py)).

### Step 6: Text Processing (Chunking)
- Valid text is passed to [split_text_into_chunks()](file:///d:/1-c/1and2/Ingestion-service/app/services/chunking_service.py#4-32).
- **Chunking Strategy**: 800-word chunks with 100-word overlap.

### Step 7: Batch Embedding
- Chunks are accumulated into batches (default size 32).
- The batch is sent to `embedding_service.generate_embeddings()`.
- **Model**: `all-MiniLM-L6-v2` generates 384-dimensional vectors.

### Step 8: Database Persistence
- The batch of chunks, along with their embeddings and metadata, is sent to `DocRepository.bulk_insert()`.
- **Idempotency**: `ON CONFLICT DO NOTHING` ensures that if a process is interrupted and restarted, duplicate chunks are not created.

### Step 9: Finalization
- Once the stream is finished, the [IngestionJob](file:///d:/1-c/1and2/Ingestion-service/app/db/models.py#54-67) is marked as `completed` (or `failed` if an error occurred).
- Local temporary files are cleaned up.

---

## 3. Data Flow
1. **Raw Source**: CSV in S3 (Bucket).
2. **Local Buffer**: Temporary `.csv` file on disk.
3. **Structured Object**: Pydantic Model ([DocRow](file:///d:/1-c/1and2/Ingestion-service/app/services/validation_service.py#4-16)).
4. **Segments**: List of text strings (Chunks).
5. **Vectors**: List of floats (384-d).
6. **Final Storage**: PostgreSQL Record ([DocsChunk](file:///d:/1-c/1and2/Ingestion-service/app/db/models.py#7-30) table).

---

## 4. Pipeline Flow (Visual Representation)

```text
AWS S3 Bucket
      ↓ (Download & Retry)
Local Temp Storage
      ↓ (File Hash Check)
CSV Stream (Lazy Load)
      ↓ (Pydantic Validation)
Validation Layer (DocRow/BookRow)
      ↓ (Semantic Chunking)
Text Segments
      ↓ (Sentence Transformer)
Vector Embeddings
      ↓ (Bulk Repository Insert)
PostgreSQL (pgvector)
```

---

## 5. Sequence Representation

```mermaid
sequenceDiagram
    participant User
    participant Router
    participant IndexingService
    participant S3
    participant Transformer
    participant Postgres

    User->>Router: POST /ingest/documents
    Router->>IndexingService: background_task (process_documents)
    Router-->>User: 202 Status: "processing"
    
    IndexingService->>S3: Download CSV
    S3-->>IndexingService: File Path
    
    IndexingService->>IndexingService: Stream & Validate Chunks
    
    loop Batch Processing
        IndexingService->>Transformer: generate_embeddings(batch)
        Transformer-->>IndexingService: Return Vectors
        IndexingService->>Postgres: bulk_insert(chunks + embeddings)
    end
    
    IndexingService->>Postgres: update_job_status(completed)
```
