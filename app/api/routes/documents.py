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


@router.post("/documents")
async def ingest_documents(
    background_tasks: BackgroundTasks,
    bucket: str = settings.S3_BUCKET_NAME,
    key: str = "output/master_documents.csv",
    db: Session = Depends(get_db)
):
    """
    Ingest general documents from a master CSV in S3.
    """
    if not bucket:
        raise HTTPException(status_code=400, detail="S3_BUCKET_NAME not configured")
        
    logger.info(f"🚀 Starting document ingestion from s3://{bucket}/{key}")
    
    # Run in background to avoid timeout
    background_tasks.add_task(indexing_service.process_documents, db, bucket, key)
    
    return {
        "status": "processing",
        "message": f"Document ingestion started for s3://{bucket}/{key}",
        "bucket": bucket,
        "key": key
    }
