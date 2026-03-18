"""
Admin routes (FastAPI) - Management and diagnostic utilities.
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import List
from sqlalchemy.orm import Session
from sqlalchemy import func
import os

from app.db.database import get_db
from app.db.models import DocsChunk
from app.services.indexing_service import indexing_service
from app.core.logging import logger

router = APIRouter(prefix="/admin", tags=["Admin"])


class CSVIngestRequest(BaseModel):
    csv_paths: List[str]


@router.post("/ingest-csv")
def ingest_csv(req: CSVIngestRequest):
    """
    Ingest CSV files into PostgreSQL (pgvector)
    """
    if not req.csv_paths:
        raise HTTPException(status_code=400, detail="No CSV paths provided")

    # Validate all paths first
    for csv_path in req.csv_paths:
        if not os.path.isfile(csv_path):
            logger.error(f"CSV path not found: {csv_path}")
            raise HTTPException(status_code=400, detail=f"File not found: {csv_path}")

    results = []
    try:
        for csv_path in req.csv_paths:
            # db is no longer passed to indexing_service methods
            result = indexing_service.ingest_cleaned_csv(
                csv_file_path=csv_path
            )
            results.append(result)
    except Exception as e:
        logger.exception(f"CSV processing failed for manual ingestion: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

    if not results:
        raise HTTPException(status_code=400, detail="No content extracted from CSV files")

    return {
        "status": "success",
        "csv_count": len(req.csv_paths),
        "total_rows_inserted": sum(r["rows"] for r in results),
        "files": results
    }


@router.get("/ingested-sources")
def list_ingested_sources(db: Session = Depends(get_db)):
    """
    List all ingested sources from docs_chunks.
    """
    try:
        sources = db.query(
            func.distinct(DocsChunk.source_file).label('source_file')
        ).filter(
            DocsChunk.source_file.isnot(None)
        ).all()
        
        source_list = [s.source_file for s in sources if s.source_file]
        
        return {
            "status": "success",
            "sources": source_list
        }
    except Exception as e:
        logger.exception("Failed to list sources")
        raise HTTPException(status_code=500, detail=str(e))
