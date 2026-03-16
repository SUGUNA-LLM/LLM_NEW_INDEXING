"""
Upload routes - CSV upload (FastAPI).
Stores chunks into PostgreSQL (pgvector).
Supports both S3 auto-ingestion and manual file upload.
"""

from fastapi import APIRouter, UploadFile, File, HTTPException, Depends
from sqlalchemy.orm import Session
import os
import shutil
import uuid
from typing import Dict, Any

from app.db.database import get_db
from app.services.indexing_service import indexing_service
from app.utils.s3_utils import fetch_csvs_from_s3, cleanup_temp_files
from app.core.logging import logger

router = APIRouter(prefix="/upload", tags=["Upload"])

ALLOWED_EXTENSIONS = {".csv"}
UPLOAD_DIR = "uploads"


def allowed_file(filename: str) -> bool:
    return os.path.splitext(filename.lower())[1] in ALLOWED_EXTENSIONS


@router.post("/csv")
def upload_csv_from_s3(db: Session = Depends(get_db)):
    """
    Automatically fetch and ingest CSV files from AWS S3.
    """
    csv_files = []
    try:
        logger.info("🚀 Starting S3 CSV ingestion...")
        
        # Fetch CSV files from S3
        csv_files, file_count = fetch_csvs_from_s3()
        
        if file_count == 0:
            return {
                "success": True,
                "source": "s3",
                "message": "No CSV files found in S3 bucket",
                "files_processed": 0,
                "rows_inserted": 0
            }
        
        total_rows = 0
        processed_files = []
        
        for csv_path in csv_files:
            try:
                s3_filename = os.path.basename(csv_path)
                result = indexing_service.ingest_cleaned_csv(
                    csv_file_path=csv_path,
                    db=db,
                    source_file_name=s3_filename
                )
                total_rows += result["rows"]
                processed_files.append({
                    "filename": s3_filename,
                    "rows": result["rows"]
                })
            except Exception as e:
                logger.error(f"❌ Failed to process {os.path.basename(csv_path)}: {str(e)}")
                continue
        
        return {
            "success": True,
            "source": "s3",
            "files_processed": len(processed_files),
            "rows_inserted": total_rows,
            "files": processed_files
        }
    except Exception as e:
        logger.exception("S3 ingestion failed")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if csv_files:
            cleanup_temp_files(csv_files)


MAX_FILE_SIZE = 50 * 1024 * 1024  # 50MB

@router.post("/csv/manual")
async def upload_csv_manual(
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    """
    Manual CSV upload endpoint with strict safety checks.
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file selected")

    if not allowed_file(file.filename):
        raise HTTPException(
            status_code=400,
            detail="Invalid file type. Only CSV files are allowed"
        )
        
    if file.content_type not in ["text/csv", "application/vnd.ms-excel"]:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid MIME type: {file.content_type}. Must be a CSV."
        )

    # Validate file size
    if getattr(file, "size", 0) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Maximum size is {MAX_FILE_SIZE / (1024*1024)}MB."
        )

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    file_id = str(uuid.uuid4())
    file_path = os.path.join(UPLOAD_DIR, f"{file_id}_{file.filename}")

    try:
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        result = indexing_service.ingest_cleaned_csv(
            csv_file_path=file_path,
            db=db,
            source_file_name=file.filename
        )

        return {
            "success": True,
            "filename": file.filename,
            "rows_inserted": result["rows"],
            "ingested_at": result["ingested_at"]
        }
    except Exception as e:
        logger.exception("Upload failed")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        file.file.close()
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except:
                pass
