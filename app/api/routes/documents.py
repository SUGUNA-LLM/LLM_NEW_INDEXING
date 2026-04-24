"""
Deprecated CSV routes removed. Use `/api/ingestion/ingest/run`.
"""

from fastapi import APIRouter

router = APIRouter(
    prefix="/ingest",
    tags=["Ingestion"]
)
