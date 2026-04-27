import logging
from typing import List, Dict, Optional, Any, Type, Generic, TypeVar
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy import text, func
from datetime import datetime
import uuid
from sqlalchemy.exc import InvalidRequestError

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
            # Some backends / session states can make refresh fail even after commit
            # (e.g., instance is expired/detached or row was modified externally).
            # Refresh is nice-to-have; do not crash pipeline if it fails.
            try:
                self.db.refresh(obj)
            except InvalidRequestError:
                pass
            except Exception:
                # Keep behavior robust for background tasks
                pass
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


class IngestionRunRepository(BaseRepository[models.IngestionRun]):
    model = models.IngestionRun

    def already_processed(self, doc_id: str) -> bool:
        row = self.db.query(models.IngestionRun).filter(models.IngestionRun.doc_id == doc_id).first()
        return bool(row and row.status == "completed" and row.vector_processed and row.pageindex_processed)

    def upsert(
        self,
        *,
        doc_id: str,
        status: Optional[str] = None,
        vector_processed: Optional[bool] = None,
        pageindex_processed: Optional[bool] = None,
        error_message: Optional[str] = None,
    ) -> models.IngestionRun:
        row = self.db.query(models.IngestionRun).filter(models.IngestionRun.doc_id == doc_id).first()
        if row is None:
            row = models.IngestionRun(
                doc_id=doc_id,
                status=status or "pending",
                vector_processed=int(bool(vector_processed)) if vector_processed is not None else 0,
                pageindex_processed=int(bool(pageindex_processed)) if pageindex_processed is not None else 0,
                error_message=error_message,
            )
            self.db.add(row)
        else:
            if status is not None:
                row.status = status
            if vector_processed is not None:
                row.vector_processed = int(bool(vector_processed))
            if pageindex_processed is not None:
                row.pageindex_processed = int(bool(pageindex_processed))
            if error_message is not None:
                row.error_message = error_message
        self.db.commit()
        self.db.refresh(row)
        return row

    def list_recent(self, limit: int = 200) -> List[models.IngestionRun]:
        return (
            self.db.query(models.IngestionRun)
            .order_by(models.IngestionRun.updated_at.desc())
            .limit(limit)
            .all()
        )


class PageIndexJobRepository(BaseRepository[models.PageIndexJob]):
    model = models.PageIndexJob

    def create(self, **kwargs) -> models.PageIndexJob:
        job = models.PageIndexJob(**kwargs)
        self.db.add(job)
        self.db.commit()
        self.db.refresh(job)
        return job

    def already_completed(self, doc_id: str) -> bool:
        return (
            self.db.query(models.PageIndexJob)
            .filter(models.PageIndexJob.doc_id == doc_id, models.PageIndexJob.status == "completed")
            .first()
            is not None
        )

    def complete(self, job_id: str, result: Dict[str, Any]) -> Optional[models.PageIndexJob]:
        return self.update(job_id, status="completed", result=result, updated_at=datetime.now())

    def fail_latest(self, doc_id: str, error: str) -> None:
        job = (
            self.db.query(models.PageIndexJob)
            .filter(models.PageIndexJob.doc_id == doc_id)
            .order_by(models.PageIndexJob.created_at.desc())
            .first()
        )
        if job:
            job.status = "failed"
            job.error = error
            self.db.commit()


class PageIndexNodeRepository(BaseRepository[models.PageIndexNode]):
    model = models.PageIndexNode

    def replace_for_doc(self, *, doc_id: str, job_id: str, rows: List[Dict[str, Any]]) -> int:
        self.db.query(models.PageIndexNode).filter(models.PageIndexNode.doc_id == doc_id).delete()
        inserted = 0
        for r in rows:
            node = models.PageIndexNode(
                id=str(uuid.uuid4()),
                job_id=job_id,
                doc_id=doc_id,
                node_id=r.get("node_id"),
                parent_id=r.get("parent_id"),
                level=int(r.get("level") or 0),
                title=r.get("title"),
                content=r.get("content"),
                summary=r.get("summary"),
            )
            self.db.add(node)
            inserted += 1
        self.db.commit()
        return inserted
