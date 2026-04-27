"""
CSV upload routes removed.

Ingestion is now driven by S3 cleaned outputs:
  cleaned/{doc_id}/cleaned.md
  cleaned/{doc_id}/cleaned.pdf
  cleaned/{doc_id}/cleaned.json
"""

import asyncio
import os
import re
import tempfile
import uuid
from typing import List, Optional

from fastapi import APIRouter, File, UploadFile

from app.core.logging import logger
from app.db.database import SessionLocal
from app.db.repository import IngestionRunRepository
from app.services.pageindex_pipeline import pageindex_pipeline
from app.services.vector_pipeline import vector_pipeline

router = APIRouter(prefix="/upload", tags=["Upload"])


def _safe_stem(filename: str) -> str:
    name = os.path.basename(filename or "file")
    stem, _ext = os.path.splitext(name)
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", stem).strip("-") or "file"
    return stem[:80]


async def _run_vector(doc_id: str, text: str, source_file: str, doc_type: str) -> None:
    db = SessionLocal()
    runs = IngestionRunRepository(db)
    try:
        runs.upsert(doc_id=doc_id, status="processing", vector_processed=False, pageindex_processed=False)
    finally:
        db.close()

    result = await vector_pipeline.process_markdown_text(doc_id=doc_id, md_text=text, doc_type=doc_type, source_file=source_file)

    db = SessionLocal()
    runs = IngestionRunRepository(db)
    try:
        if result.ok:
            runs.upsert(doc_id=doc_id, status="completed", vector_processed=True, pageindex_processed=False)
        else:
            runs.upsert(
                doc_id=doc_id,
                status="failed",
                vector_processed=False,
                pageindex_processed=False,
                error_message=(result.error or "vector failed")[:4000],
            )
    finally:
        db.close()


async def _run_pageindex(doc_id: str, pdf_path: str, source_file: str) -> None:
    db = SessionLocal()
    runs = IngestionRunRepository(db)
    try:
        runs.upsert(doc_id=doc_id, status="processing", vector_processed=False, pageindex_processed=False)
    finally:
        db.close()

    result = await pageindex_pipeline.process_pdf_file(doc_id=doc_id, pdf_path=pdf_path, source_file=source_file)

    db = SessionLocal()
    runs = IngestionRunRepository(db)
    try:
        if result.ok:
            runs.upsert(doc_id=doc_id, status="completed", vector_processed=False, pageindex_processed=True)
        else:
            runs.upsert(
                doc_id=doc_id,
                status="failed",
                vector_processed=False,
                pageindex_processed=False,
                error_message=(result.error or "pageindex failed")[:4000],
            )
    finally:
        db.close()


@router.post("/vector")
async def upload_vector(files: List[UploadFile] = File(...), doc_type: Optional[str] = None):
    """
    Upload Markdown/Text files and run Vector pipeline on them (no S3).
    """
    created: List[str] = []
    for f in files:
        raw = await f.read()
        try:
            text = raw.decode("utf-8", errors="replace")
        except Exception:
            text = str(raw)

        doc_id = f"{_safe_stem(f.filename)}-{uuid.uuid4().hex[:8]}"
        created.append(doc_id)
        asyncio.create_task(_run_vector(doc_id=doc_id, text=text, source_file=f.filename or "upload", doc_type=doc_type or "document"))

    logger.info("📥 Vector upload accepted", extra={"count": len(created)})
    return {"status": "accepted", "doc_ids": created}


@router.post("/pageindex")
async def upload_pageindex(files: List[UploadFile] = File(...)):
    """
    Upload PDF files and run PageIndex pipeline on them (no S3).
    """
    created: List[str] = []
    for f in files:
        raw = await f.read()
        fd, path = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        try:
            with open(path, "wb") as out:
                out.write(raw)
        except Exception:
            try:
                os.remove(path)
            except Exception:
                pass
            raise

        doc_id = f"{_safe_stem(f.filename)}-{uuid.uuid4().hex[:8]}"
        created.append(doc_id)

        async def _runner(p: str, doc: str, name: str):
            try:
                await _run_pageindex(doc_id=doc, pdf_path=p, source_file=name)
            finally:
                try:
                    os.remove(p)
                except Exception:
                    pass

        asyncio.create_task(_runner(path, doc_id, f.filename or "upload.pdf"))

    logger.info("📥 PageIndex upload accepted", extra={"count": len(created)})
    return {"status": "accepted", "doc_ids": created}
