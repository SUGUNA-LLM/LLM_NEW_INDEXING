"""
Admin routes (FastAPI) - CSV ingestion only
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import List
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.db.database import get_db
from app.db.models import DocumentChunk
from app.services.indexing_service import indexing_service
from app.core.logging import logger

router = APIRouter(prefix="/admin", tags=["Admin"])


class CSVIngestRequest(BaseModel):
    csv_paths: List[str]


import os

@router.post("/ingest-csv")
def ingest_csv(req: CSVIngestRequest, db: Session = Depends(get_db)):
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
            result = indexing_service.ingest_cleaned_csv(
                csv_file_path=csv_path,
                db=db
            )
            results.append(result)
    except Exception as e:
        logger.exception(f"CSV processing failed for manual ingestion: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

    if not results:
        raise HTTPException(status_code=400, detail="No content extracted from CSV files")

    # Get sources from database
    sources = db.query(
        func.distinct(DocumentChunk.source_name).label('source_name')
    ).filter(
        DocumentChunk.source_name.isnot(None)
    ).all()
    source_list = [s.source_name for s in sources if s.source_name]

    total_rows = sum(r["rows"] for r in results)
    
    return {
        "status": "success",
        "csv_count": len(req.csv_paths),
        "total_rows_inserted": total_rows,
        "files": results,
        "sources": source_list
    }


@router.get("/ingested-sources")
def list_ingested_sources(db: Session = Depends(get_db)):
    """
    List all ingested sources
    """
    try:
        sources = db.query(
            func.distinct(DocumentChunk.source_name).label('source_name')
        ).filter(
            DocumentChunk.source_name.isnot(None)
        ).all()
        
        source_list = [s.source_name for s in sources if s.source_name]
        
        return {
            "status": "success",
            "sources": source_list
        }
    except Exception as e:
        logger.exception("Failed to list sources")
        raise HTTPException(status_code=500, detail=str(e))
