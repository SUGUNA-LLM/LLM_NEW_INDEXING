# Codebase Breakdown: LLM Ingestion Service

## 1. Project Overview
The **LLM Ingestion Service** is a high-performance, production-ready microservice designed to ingest, process, and index large-scale document data for Retrieval-Augmented Generation (RAG) systems. It fetches data from AWS S3 (or manual uploads), validates it, chunks long text, generates vector embeddings using `sentence-transformers`, and stores them in a PostgreSQL database equipped with the `pgvector` extension.

---

## 2. Folder Structure Explanation
- **[app/](file:///d:/1-c/1and2/Ingestion-service/app/services/indexing_service.py#23-36)**: Core application directory.
  - **[api/](file:///d:/1-c/1and2/Ingestion-service/app/api/routes/main.py#12-22)**: Contains FastAPI route definitions.
    - **`routes/`**: Specific endpoint logic grouped by feature (admin, books, docs, upload).
  - **`core/`**: Central configuration and logging setup.
  - **[db/](file:///d:/1-c/1and2/Ingestion-service/app/db/database.py#33-39)**: Database models, connection handling, and repository patterns.
  - **`services/`**: Core business logic (chunking, embedding, indexing, validation).
  - **`utils/`**: Shared utility functions (S3 operations).
- **`uploads/`**: Temporary storage for manually uploaded files.
- **[run.py](file:///d:/1-c/1and2/Ingestion-service/run.py)**: Root entry point script.

---

## 3. File-Level Breakdown

### [run.py](file:///d:/1-c/1and2/Ingestion-service/run.py)
- **Purpose**: Main entry point for starting the FastAPI application.
- **Role**: Configures and runs the `uvicorn` server.
- **Dependencies**: `uvicorn`, `app.main`.

### [app/main.py](file:///d:/1-c/1and2/Ingestion-service/app/main.py)
- **Purpose**: FastAPI application initialization and lifecycle management.
- **Role**: Configures the app, includes routers, and handles startup/shutdown (e.g., ensuring `pgvector` is enabled and tables are created).
- **Dependencies**: `fastapi`, `app.db.database`, `app.api.routes`.

### [app/core/config.py](file:///d:/1-c/1and2/Ingestion-service/app/core/config.py)
- **Purpose**: Centralized configuration management.
- **Role**: Loads environment variables into a structured Pydantic [Settings](file:///d:/1-c/1and2/Ingestion-service/app/core/config.py#8-32) class.
- **Dependencies**: `pydantic-settings`, `dotenv`.

### [app/core/logging.py](file:///d:/1-c/1and2/Ingestion-service/app/core/logging.py)
- **Purpose**: Standardized logging for the service.
- **Role**: Implements a [StructuredLogger](file:///d:/1-c/1and2/Ingestion-service/app/core/logging.py#20-33) that outputs logs in JSON format for production monitoring.
- **Dependencies**: `logging`, `json`.

### [app/db/database.py](file:///d:/1-c/1and2/Ingestion-service/app/db/database.py)
- **Purpose**: Database connection management.
- **Role**: Initializes the SQLAlchemy engine and provides the [get_db](file:///d:/1-c/1and2/Ingestion-service/app/db/database.py#33-39) session dependency.
- **Dependencies**: `sqlalchemy`.

### [app/db/models.py](file:///d:/1-c/1and2/Ingestion-service/app/db/models.py)
- **Purpose**: Database schema definitions.
- **Role**: Defines [DocsChunk](file:///d:/1-c/1and2/Ingestion-service/app/db/models.py#7-30), [BookChunk](file:///d:/1-c/1and2/Ingestion-service/app/db/models.py#32-53), and [IngestionJob](file:///d:/1-c/1and2/Ingestion-service/app/db/models.py#54-67) SQLAlchemy models.
- **Dependencies**: `sqlalchemy`, `pgvector.sqlalchemy`.

### [app/db/repository.py](file:///d:/1-c/1and2/Ingestion-service/app/db/repository.py)
- **Purpose**: Data Access Object (DAO) layer.
- **Role**: Implements the Repository pattern for clean database interactions, including bulk inserts with `ON CONFLICT` handling.
- **Dependencies**: `sqlalchemy`, `app.db.models`.

### [app/services/indexing_service.py](file:///d:/1-c/1and2/Ingestion-service/app/services/indexing_service.py)
- **Purpose**: Core orchestration of the ingestion pipeline.
- **Role**: Manages downloading from S3, streaming CSVs, validating rows, generating embeddings, and bulk insertion.
- **Dependencies**: `app.db`, `app.services.embedding_service`, `app.services.chunking_service`, `app.utils.s3_utils`.

### [app/services/embedding_service.py](file:///d:/1-c/1and2/Ingestion-service/app/services/embedding_service.py)
- **Purpose**: Vector embedding generation.
- **Role**: Wraps `SentenceTransformer` to convert text into high-dimensional vector representations.
- **Dependencies**: `sentence-transformers`.

### [app/services/chunking_service.py](file:///d:/1-c/1and2/Ingestion-service/app/services/chunking_service.py)
- **Purpose**: Text segmentation logic.
- **Role**: Implements semantic chunking with overlap to preserve context across splits.
- **Dependencies**: [re](file:///d:/1-c/1and2/Ingestion-service/.gitignore).

### [app/services/validation_service.py](file:///d:/1-c/1and2/Ingestion-service/app/services/validation_service.py)
- **Purpose**: Data integrity and validation.
- **Role**: Uses Pydantic to ensure CSV rows strictly adhere to expected schemas ([DocRow](file:///d:/1-c/1and2/Ingestion-service/app/services/validation_service.py#4-16), [BookRow](file:///d:/1-c/1and2/Ingestion-service/app/services/validation_service.py#17-30)).
- **Dependencies**: `pydantic`.

### [app/utils/s3_utils.py](file:///d:/1-c/1and2/Ingestion-service/app/utils/s3_utils.py)
- **Purpose**: AWS S3 integration.
- **Role**: Utilities for listing, downloading, and cleaning up temporary files from S3.
- **Dependencies**: `boto3`.

---

## 4. Function-Level Breakdown

### [app/services/indexing_service.py](file:///d:/1-c/1and2/Ingestion-service/app/services/indexing_service.py) -> `IndexingService.process_documents`
- **Inputs**: `bucket: str`, `key: str`.
- **Output**: None (updates DB).
- **Logic**:
  1. Creates an [IngestionJob](file:///d:/1-c/1and2/Ingestion-service/app/db/models.py#54-67) record.
  2. Downloads CSV from S3.
  3. Computes file hash for deduplication.
  4. Streams CSV rows.
  5. Validates each row using [DocRow](file:///d:/1-c/1and2/Ingestion-service/app/services/validation_service.py#4-16).
  6. Chunks text using [split_text_into_chunks](file:///d:/1-c/1and2/Ingestion-service/app/services/chunking_service.py#4-32).
  7. Batches chunks and calls [_process_and_insert_doc_batch](file:///d:/1-c/1and2/Ingestion-service/app/services/indexing_service.py#142-165).
  8. Finalizes job status.
- **Why**: Primary pipeline for generic document ingestion.

### [app/services/embedding_service.py](file:///d:/1-c/1and2/Ingestion-service/app/services/embedding_service.py) -> `EmbeddingService.generate_embeddings`
- **Inputs**: `texts: List[str]`.
- **Output**: `List[List[float]]`.
- **Logic**:
  1. Passes a list of texts to the `SentenceTransformer` model.
  2. Returns the resulting list of floating-point vectors.
- **Why**: Essential for vector search; allows batch processing for performance.

### [app/db/repository.py](file:///d:/1-c/1and2/Ingestion-service/app/db/repository.py) -> `DocRepository.bulk_insert`
- **Inputs**: `chunks_data: List[Dict]`.
- **Output**: [int](file:///d:/1-c/1and2/Ingestion-service/app/services/chunking_service.py#4-32) (count of inserted rows).
- **Logic**:
  1. Uses PostgreSQL's `INSERT ... ON CONFLICT DO NOTHING` on [(file_hash, chunk_index)](file:///d:/1-c/1and2/Ingestion-service/app/core/logging.py#21-33).
  2. Executes the statement and commits.
- **Why**: Guarantees idempotency and performance during high-volume ingestion.

---

## 5. Key Observations
- **Performance**: Extensive use of batch processing (embeddings and DB inserts) ensures high throughput.
- **Reliability**: Implements [retry_on_exception](file:///d:/1-c/1and2/Ingestion-service/app/services/indexing_service.py#21-38) decorators for flaky operations like S3 downloads.
- **Clean Architecture**: Strong separation between API, business logic (Services), and Data Access (Repository).
- **Observability**: Structured JSON logging and [IngestionJob](file:///d:/1-c/1and2/Ingestion-service/app/db/models.py#54-67) tracking make it production-ready.
- **Scalability**: Designed for statelessness and concurrent job processing.
