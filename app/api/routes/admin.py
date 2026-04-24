"""
Admin routes.

CSV ingestion admin endpoints removed.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/admin", tags=["Admin"])
