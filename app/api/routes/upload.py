"""
CSV upload routes removed.

Ingestion is now driven by S3 cleaned outputs:
  cleaned/{doc_id}/cleaned.md
  cleaned/{doc_id}/cleaned.pdf
  cleaned/{doc_id}/cleaned.json
"""

from fastapi import APIRouter

router = APIRouter(prefix="/upload", tags=["Upload"])
