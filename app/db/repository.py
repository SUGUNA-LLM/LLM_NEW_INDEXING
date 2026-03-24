import logging
from typing import List, Dict, Optional, Any, Type, Generic, TypeVar
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy import text, func
from datetime import datetime

from app.db import models
from app.core.logging import logger

T = TypeVar("T", bound=models.Base)

class BaseRepository(Generic[T]):
    model: Type[T]

    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, id: Any) -> Optional[T]:
        return self.db.query(self.model).filter(self.model.id == id).first()

    def update(self, id: Any, **kwargs) -> Optional[T]:
        obj = self.get_by_id(id)
        if obj:
            for key, value in kwargs.items():
                if hasattr(obj, key):
                    setattr(obj, key, value)
            self.db.commit()
            self.db.refresh(obj)
        return obj

    def delete(self, id: Any) -> bool:
        obj = self.get_by_id(id)
        if obj:
            self.db.delete(obj)
            self.db.commit()
            return True
        return False

class DocRepository(BaseRepository[models.DocsChunk]):
    model = models.DocsChunk

    def bulk_insert(self, chunks_data: List[Dict[str, Any]]) -> int:
        """
        Bulk insert into docs_chunks table, ignoring duplicates based on (file_hash, chunk_index).
        Returns the number of exactly inserted rows.
        """
        if not chunks_data:
            return 0
            
        try:
            stmt = insert(models.DocsChunk).values(chunks_data)
            stmt = stmt.on_conflict_do_nothing(index_elements=['file_hash', 'chunk_index'])
            
            result = self.db.execute(stmt)
            self.db.commit()
            return result.rowcount
        except Exception as e:
            self.db.rollback()
            logger.exception("Error during bulk insert for docs_chunks", extra={"error": str(e)})
            raise

    def exists(self, file_hash: str, chunk_index: int) -> bool:
        return self.db.query(models.DocsChunk).filter(
            models.DocsChunk.file_hash == file_hash,
            models.DocsChunk.chunk_index == chunk_index
        ).first() is not None

class BookRepository(BaseRepository[models.BookChunk]):
    model = models.BookChunk

    def bulk_insert(self, chunks_data: List[Dict[str, Any]]) -> int:
        """
        Bulk insert into book_chunks table, ignoring duplicates based on (file_hash, chunk_number).
        Returns the number of exactly inserted rows.
        """
        if not chunks_data:
            return 0
            
        try:
            stmt = insert(models.BookChunk).values(chunks_data)
            stmt = stmt.on_conflict_do_nothing(index_elements=['file_hash', 'chunk_number'])
            
            result = self.db.execute(stmt)
            self.db.commit()
            return result.rowcount
        except Exception as e:
            self.db.rollback()
            logger.exception("Error during bulk insert for book_chunks", extra={"error": str(e)})
            raise

    def exists(self, file_hash: str, chunk_number: int) -> bool:
        return self.db.query(models.BookChunk).filter(
            models.BookChunk.file_hash == file_hash,
            models.BookChunk.chunk_number == chunk_number
        ).first() is not None

class IngestionJobRepository(BaseRepository[models.IngestionJob]):
    model = models.IngestionJob

    def create(self, file_key: str, total_rows: int = 0) -> models.IngestionJob:
        job = models.IngestionJob(
            file_key=file_key,
            status="processing",
            total_rows=total_rows
        )
        self.db.add(job)
        self.db.commit()
        self.db.refresh(job)
        return job

    def update_progress(
        self, 
        job_id: int, 
        processed_delta: int = 0, 
        skipped_delta: int = 0, 
        failed_delta: int = 0
    ) -> Optional[models.IngestionJob]:
        job = self.get_by_id(job_id)
        if job:
            job.processed_rows += processed_delta
            job.skipped_rows += skipped_delta
            job.failed_rows += failed_delta
            self.db.commit()
            self.db.refresh(job)
        return job

    def complete(self, job_id: int, total_rows: int = None) -> Optional[models.IngestionJob]:
        update_data = {"status": "completed", "completed_at": datetime.now()}
        if total_rows is not None:
            update_data["total_rows"] = total_rows
        return self.update(job_id, **update_data)

    def fail(self, job_id: int, error_message: str) -> Optional[models.IngestionJob]:
        return self.update(job_id, status="failed", error_message=error_message, completed_at=datetime.now())
