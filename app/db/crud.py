from datetime import datetime
from sqlalchemy.orm import Session
from app.db import models
from typing import List, Dict, Optional


def insert_document_chunk(
    db: Session,
    text: str,
    embedding: List[float],
    metadata: Optional[Dict] = None
):
    """Insert into legacy document_chunks table."""
    metadata = metadata or {}
    chunk = models.DocumentChunk(
        chunk_text=text,
        embedding=embedding,
        source_name=metadata.get("source") or metadata.get("source_name"),
        file_path=metadata.get("file_path"),
        page_number=metadata.get("page_number"),
        chunk_index=metadata.get("chunk_index"),
        section=metadata.get("section"),
        file_type=metadata.get("file_type"),
        chunk_metadata=metadata
    )
    db.add(chunk)
    db.flush()
    return chunk


def insert_document(
    db: Session,
    content: str,
    embedding: List[float],
    metadata: Optional[Dict] = None
):
    """Insert a document chunk (alias for insert_document_chunk)."""
    return insert_document_chunk(db, content, embedding, metadata)


def check_docs_chunk_exists(db: Session, file_hash: str, chunk_index: int) -> bool:
    """Check if specific chunk exists in docs_chunks."""
    return db.query(models.DocsChunk).filter(
        models.DocsChunk.file_hash == file_hash,
        models.DocsChunk.chunk_index == chunk_index
    ).first() is not None


def insert_docs_chunk(
    db: Session,
    file_hash: str,
    domain: str,
    sub_domain: str,
    chunk_index: int,
    chunk_text: str,
    embedding: List[float],
    source_file: str,
    metadata_dict: Dict
):
    """Insert into docs_chunks table."""
    chunk = models.DocsChunk(
        file_hash=file_hash,
        domain=domain,
        sub_domain=sub_domain,
        chunk_index=chunk_index,
        chunk_text=chunk_text,
        embedding=embedding,
        source_file=source_file,
        chunk_metadata=metadata_dict
    )
    db.add(chunk)
    db.flush()
    return chunk


def check_book_chunk_exists(db: Session, file_hash: str, chunk_number: int) -> bool:
    """Check if specific chunk exists in book_chunks."""
    return db.query(models.BookChunk).filter(
        models.BookChunk.file_hash == file_hash,
        models.BookChunk.chunk_number == chunk_number
    ).first() is not None


def insert_book_chunk(
    db: Session,
    file_hash: str,
    chunk_number: int,
    chunk_text: str,
    embedding: List[float],
    source_file: str,
    metadata_dict: Dict
):
    """Insert into book_chunks table."""
    chunk = models.BookChunk(
        file_hash=file_hash,
        chunk_number=chunk_number,
        chunk_text=chunk_text,
        embedding=embedding,
        source_file=source_file,
        chunk_metadata=metadata_dict
    )
    db.add(chunk)
    db.flush()
    return chunk


from sqlalchemy.dialects.postgresql import insert

def bulk_insert_docs_chunks(db: Session, chunks_data: List[Dict]) -> int:
    """
    Bulk insert into docs_chunks table, ignoring duplicates based on (file_hash, chunk_index).
    Returns the number of exactly inserted rows.
    """
    if not chunks_data:
        return 0
        
    stmt = insert(models.DocsChunk).values(chunks_data)
    stmt = stmt.on_conflict_do_nothing(index_elements=['file_hash', 'chunk_index'])
    
    result = db.execute(stmt)
    db.commit()
    return result.rowcount


def bulk_insert_book_chunks(db: Session, chunks_data: List[Dict]) -> int:
    """
    Bulk insert into book_chunks table, ignoring duplicates based on (file_hash, chunk_number).
    Returns the number of exactly inserted rows.
    """
    if not chunks_data:
        return 0
        
    stmt = insert(models.BookChunk).values(chunks_data)
    stmt = stmt.on_conflict_do_nothing(index_elements=['file_hash', 'chunk_number'])
    
    result = db.execute(stmt)
    db.commit()
    return result.rowcount


# --- Ingestion Job Tracking ---

def create_ingestion_job(db: Session, file_key: str, total_rows: int = 0):
    job = models.IngestionJob(
        file_key=file_key,
        status="processing",
        total_rows=total_rows
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def update_job_progress(
    db: Session, 
    job_id: int, 
    processed_delta: int = 0, 
    skipped_delta: int = 0, 
    failed_delta: int = 0
):
    job = db.query(models.IngestionJob).filter(models.IngestionJob.id == job_id).first()
    if job:
        job.processed_rows += processed_delta
        job.skipped_rows += skipped_delta
        job.failed_rows += failed_delta
        db.commit()
    return job


def complete_job(db: Session, job_id: int):
    job = db.query(models.IngestionJob).filter(models.IngestionJob.id == job_id).first()
    if job:
        job.status = "completed"
        job.completed_at = datetime.now()
        db.commit()
    return job


def fail_job(db: Session, job_id: int, error_message: str):
    job = db.query(models.IngestionJob).filter(models.IngestionJob.id == job_id).first()
    if job:
        job.status = "failed"
        job.error_message = error_message
        job.completed_at = datetime.now()
        db.commit()
    return job

