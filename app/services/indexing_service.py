"""
Legacy CSV indexing service has been removed.

Use:
- `app/application/ingestion_service.py` for unified orchestration
- `app/services/vector_pipeline.py` for Markdown → chunks → embeddings → DB
- `app/services/pageindex_pipeline.py` for PDF → PageIndex → nodes → DB
"""
