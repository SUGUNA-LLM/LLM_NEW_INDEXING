# System Design: LLM Ingestion Service

## 1. Tech Stack
- **Languages**: Python 3.10+
- **Web Framework**: FastAPI (Uvicorn)
- **Database**: PostgreSQL with `pgvector` extension
- **ORM**: SQLAlchemy 2.0+
- **Validation**: Pydantic
- **AI/ML**: `sentence-transformers` (Hugging Face)
- **Cloud Interface**: `boto3` (AWS S3)
- **Infrastucture**: Docker-ready, local/S3 hybrid storage support

---

## 2. Architecture Style
- **Microservice**: Designed to be a standalone component in a larger AI/RAG ecosystem.
- **Worker/Long-running Task**: Uses FastAPI BackgroundTasks to handle heavy embedding operations without blocking API responses.
- **Hybrid Storage**: Combines Object Storage (S3) for source data and Vector Database (PostgreSQL) for indexed metadata.

---

## 3. Design Decisions
- **Repository Pattern**: Abstracts database logic from business logic, making it easier to swap storage layers or add unit tests.
- **Structured Logging**: Uses JSON output for logs, essential for ELK/CloudWatch integration in production.
- **Lifespan Management**: Uses FastAPI's [lifespan](file:///d:/1-c/1and2/Ingestion-service/app/main.py#16-68) to handle database health checks and schema migrations at startup.
- **Idempotency**: Leverages Postgres `UniqueConstraint` and `ON CONFLICT` to handle partial failures and duplicate uploads gracefully.

---

## 4. Models & Algorithms
- **Embedding Model**: `all-MiniLM-L6-v2`
  - **Reason**: Excellent balance between speed and quality. 384 dimensions are efficient for storage and search.
- **Chunking Algorithm**: Word-based sliding window with overlap.
  - **Reason**: Maintains semantic continuity; overlap ensures that context isn't lost at the split boundaries.
- **Vector Indexing**: HNSW (Hierarchical Navigable Small World)
  - **Reason**: Integrated into `pgvector` for extremely fast Approximate Nearest Neighbor (ANN) search during retrieval phase.

---

## 5. Features
- **Auto-Ingestion**: Monitors S3 prefixes and pulls new files automatically.
- **Manual Upload**: Multi-part upload support for local testing.
- **Job Tracking**: Detailed tracking of rows processed, skipped (duplicates), and failed via `ingestion_jobs` table.
- **Batch Processing**: Embeddings and inserts are batched to minimize GPU/CPU overhead and DB roundtrips.

---

## 6. Advantages
- **Performance**: High throughput due to batched vectorization and bulk SQL inserts.
- **Scalability**: Stateless API nodes can scale horizontally; Postgres handles concurrency.
- **Maintainability**: Clear folder structure and strictly typed models (Pydantic/SQLAlchemy).
- **Cost-Effective**: Uses smaller, fast embedding models and standard SQL infrastructure.

---

## 7. Limitations
- **Current Bottleneck**: Embedding generation is CPU-bound if GPUs are not available.
- **Risk**: Large CSVs are downloaded to temporary disk space; requires sufficient EBS/disk volume.
- **Tech Debt**: Manual ingestion path does not currently create [IngestionJob](file:///d:/1-c/1and2/Ingestion-service/app/db/models.py#54-67) entries unlike the S3 path.

---

## 8. Improvements
- **GPU Acceleration**: Deploy with Torch-CUDA to speed up embedding of millions of rows.
- **Task Queues**: Replace FastAPI BackgroundTasks with **Celery + Redis** for better reliability and monitoring of long-running jobs.
- **Delta Ingestion**: Add a dedicated `processed_files` table with ETag tracking to avoid re-downloading unchanged S3 assets.
- **Schema Evolution**: Use **Alembic** for formal database migrations instead of `Base.metadata.create_all`.

---

## 9. End-to-End Flow Summary
The service acts as a "bridge" between raw data in S3 and a searchable vector database. It takes CSV files containing text, slices them into small context-rich pieces, turns those pieces into mathematical vectors (embeddings), and stores them in Postgres so they can be retrieved by an LLM during a chat interaction.
