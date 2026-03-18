from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.core.config import settings
from app.services.indexing_service import indexing_service
from app.core.logging import logger

router = APIRouter(
    prefix="/ingest",
    tags=["Ingestion"]
)


@router.post("/books")
async def ingest_books(
    background_tasks: BackgroundTasks,
    bucket: str = settings.S3_BUCKET_NAME,
    key: str = "output/master_books.csv"
):
    """
    Ingest books from a master CSV in S3.
    """
    if not bucket:
        raise HTTPException(status_code=400, detail="S3_BUCKET_NAME not configured")
        
    logger.info(f"🚀 Starting book ingestion from s3://{bucket}/{key}")
    
    # Run in background to avoid timeout
    # DB session is now handled inside indexing_service
    background_tasks.add_task(indexing_service.process_books, bucket, key)
    
    return {
        "status": "processing",
        "message": f"Book ingestion started for s3://{bucket}/{key}",
        "bucket": bucket,
        "key": key
    }
