import csv
import sys
import logging
import os
import tempfile
import time
import hashlib
from datetime import datetime
from typing import List, Dict, Any, Optional, Callable
from sqlalchemy.orm import Session
from functools import wraps

from app.db.database import SessionLocal
from app.db.repository import DocRepository, BookRepository, IngestionJobRepository
from app.core.config import settings
from app.core.logging import logger
from app.services.chunking_service import split_text_into_chunks
from app.services.embedding_service import embedding_service
from app.services.validation_service import DocRow, BookRow
from app.utils.s3_utils import get_s3_client

def retry_on_exception(max_retries: int = 3, base_delay: float = 1.0):
    def decorator(func: Callable):
        @wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_exception = e
                    delay = base_delay * (2 ** attempt)
                    logger.warning(f"Retry {attempt + 1}/{max_retries} for {func.__name__} after {delay}s: {str(e)}")
                    time.sleep(delay)
            logger.error(f"Max retries reached for {func.__name__}")
            raise last_exception
        return wrapper
    return decorator

# Increase CSV field size limit to handle large document fields (e.g. 10MB)
csv.field_size_limit(10 * 1024 * 1024)

class IndexingService:
    def __init__(self):
        self.s3_client = get_s3_client()
        self.batch_size = 32

    @retry_on_exception(max_retries=3)
    def _download_from_s3(self, bucket: str, key: str) -> str:
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".csv")
        temp_file.close()
        try:
            logger.info("ingestion_s3_download_started", extra={"bucket": bucket, "key": key})
            self.s3_client.download_file(bucket, key, temp_file.name)
            logger.info("ingestion_s3_download_completed", extra={"bucket": bucket, "key": key})
            return temp_file.name
        except Exception as e:
            if os.path.exists(temp_file.name):
                os.remove(temp_file.name)
            raise e

    def _get_file_hash(self, file_path: str) -> str:
        sha256_hash = hashlib.sha256()
        with open(file_path, "rb") as f:
            for byte_block in iter(lambda: f.read(4096), b""):
                sha256_hash.update(byte_block)
        return sha256_hash.hexdigest()

    def process_documents(self, bucket: str, key: str):
        """
        Main pipeline for generic documents.
        Downloads -> Streams -> Validates -> Chunks -> Embeds -> Batch Inserts
        """
        db = SessionLocal()
        job_repo = IngestionJobRepository(db)
        doc_repo = DocRepository(db)
        job = job_repo.create(file_key=key)
        
        start_time = time.time()
        csv_path = None
        try:
            csv_path = self._download_from_s3(bucket, key)
            file_hash = self._get_file_hash(csv_path)
            
            # Simple file-level dedup: check if any chunk with this file_hash exists
            # In a more advanced version, we'd have a 'processed_files' table.
            if doc_repo.exists(file_hash, 0):
                logger.info("ingestion_skipping_duplicate_file", extra={"file_hash": file_hash, "key": key})
                job_repo.complete(job.id, total_rows=0)
                return

            logger.info("INGESTION STARTED", extra={"job_id": job.id, "file": key})
            
            with open(csv_path, mode='r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                
                all_chunks_to_embed = []
                processed_rows = 0
                
                for row_data in reader:
                    # Skip empty rows silently
                    if not any(v.strip() if isinstance(v, str) else v is not None for v in row_data.values()):
                        continue
                        
                    processed_rows += 1
                    
                    # Progress update every 100 rows
                    if processed_rows % 100 == 0:
                        logger.info("progress_update", extra={"processed_rows": processed_rows, "job_id": job.id})

                    try:
                        valid_row = DocRow(**row_data)
                    except Exception as e:
                        logger.warning("ingestion_row_validation_failed", extra={"row": processed_rows, "error": str(e)})
                        job_repo.update_progress(job.id, failed_delta=1)
                        continue

                    chunks = split_text_into_chunks(
                        valid_row.clean_text, 
                        chunk_size=settings.CHUNK_SIZE, 
                        overlap=settings.CHUNK_OVERLAP
                    )

                    for i, chunk_text in enumerate(chunks):
                        all_chunks_to_embed.append({
                            "text": chunk_text,
                            "file_hash": valid_row.file_hash,
                            "domain": valid_row.domain,
                            "sub_domain": valid_row.sub_domain,
                            "source_file": valid_row.original_filename,
                            "index": i
                        })

                    if len(all_chunks_to_embed) >= self.batch_size:
                        self._process_and_insert_doc_batch(doc_repo, job_repo, job.id, all_chunks_to_embed)
                        all_chunks_to_embed = []

                if all_chunks_to_embed:
                    self._process_and_insert_doc_batch(doc_repo, job_repo, job.id, all_chunks_to_embed)

            # Safety check
            if processed_rows == 0:
                logger.warning("No rows processed — possible parsing issue", extra={"job_id": job.id})

            # Final total_rows update
            logger.info("updating_total_rows", extra={"job_id": job.id, "total_rows": processed_rows})
            job_repo.complete(job.id, total_rows=processed_rows)
            
            total_time = time.time() - start_time
            logger.info(
                "INGESTION COMPLETED", 
                extra={
                    "job_id": job.id, 
                    "total_rows": processed_rows,
                    "duration_seconds": round(total_time, 2)
                }
            )

        except Exception as e:
            logger.error("INGESTION FAILED", extra={"job_id": job.id, "error": str(e)})
            job_repo.fail(job.id, str(e))
        finally:
            db.close()
            if csv_path and os.path.exists(csv_path):
                os.remove(csv_path)

    @retry_on_exception(max_retries=3)
    def _process_and_insert_doc_batch(self, doc_repo: DocRepository, job_repo: IngestionJobRepository, job_id: int, batch: List[Dict]):
        texts = [item["text"] for item in batch]
        embeddings = embedding_service.generate_embeddings(texts)
        
        chunks_data = []
        for j, item in enumerate(batch):
            chunks_data.append({
                "file_hash": item["file_hash"],
                "domain": item["domain"],
                "sub_domain": item["sub_domain"],
                "chunk_index": item["index"],
                "chunk_text": item["text"],
                "embedding": embeddings[j],
                "source_file": item["source_file"],
                "chunk_metadata": {
                    "processor": "v2_refactored",
                    "timestamp": datetime.now().isoformat()
                }
            })

        inserted = doc_repo.bulk_insert(chunks_data)
        job_repo.update_progress(job_id, processed_delta=len(batch), skipped_delta=(len(batch) - inserted))

    def process_books(self, bucket: str, key: str):
        """
        Pipeline for books (pre-chunked).
        """
        db = SessionLocal()
        job_repo = IngestionJobRepository(db)
        book_repo = BookRepository(db)
        job = job_repo.create(file_key=key)
        
        start_time = time.time()
        csv_path = None
        try:
            csv_path = self._download_from_s3(bucket, key)
            file_hash = self._get_file_hash(csv_path)

            if book_repo.exists(file_hash, 0):
                logger.info("ingestion_skipping_duplicate_book", extra={"file_hash": file_hash, "key": key})
                job_repo.complete(job.id, total_rows=0)
                return

            logger.info("INGESTION STARTED", extra={"job_id": job.id, "file": key})
            
            with open(csv_path, mode='r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                
                all_chunks = []
                processed_rows = 0
                
                for row_data in reader:
                    # Skip empty rows silently
                    if not any(v.strip() if isinstance(v, str) else v is not None for v in row_data.values()):
                        continue

                    processed_rows += 1
                    
                    # Progress update every 100 rows
                    if processed_rows % 100 == 0:
                        logger.info("progress_update", extra={"processed_rows": processed_rows, "job_id": job.id})

                    try:
                        valid_row = BookRow(**row_data)
                    except Exception as e:
                        logger.warning("ingestion_book_row_validation_failed", extra={"row": processed_rows, "error": str(e)})
                        job_repo.update_progress(job.id, failed_delta=1)
                        continue

                    all_chunks.append({
                        "text": valid_row.text,
                        "file_hash": valid_row.file_hash,
                        "chunk_number": valid_row.chunk_number,
                        "source_file": valid_row.original_filename,
                        "domain": valid_row.domain,
                        "sub_domain": valid_row.sub_domain
                    })

                    if len(all_chunks) >= self.batch_size:
                        self._process_and_insert_book_batch(book_repo, job_repo, job.id, all_chunks)
                        all_chunks = []

                if all_chunks:
                    self._process_and_insert_book_batch(book_repo, job_repo, job.id, all_chunks)

            # Safety check
            if processed_rows == 0:
                logger.warning("No rows processed — possible parsing issue", extra={"job_id": job.id})

            # Final total_rows update
            logger.info("updating_total_rows", extra={"job_id": job.id, "total_rows": processed_rows})
            job_repo.complete(job.id, total_rows=processed_rows)
            
            total_time = time.time() - start_time
            logger.info(
                "INGESTION COMPLETED", 
                extra={
                    "job_id": job.id, 
                    "total_rows": processed_rows,
                    "duration_seconds": round(total_time, 2)
                }
            )

        except Exception as e:
            logger.error("INGESTION FAILED", extra={"job_id": job.id, "error": str(e)})
            job_repo.fail(job.id, str(e))
        finally:
            db.close()
            if csv_path and os.path.exists(csv_path):
                os.remove(csv_path)

    @retry_on_exception(max_retries=3)
    def _process_and_insert_book_batch(self, book_repo: BookRepository, job_repo: IngestionJobRepository, job_id: int, batch: List[Dict]):
        texts = [item["text"] for item in batch]
        embeddings = embedding_service.generate_embeddings(texts)
        
        chunks_data = []
        for j, item in enumerate(batch):
            chunks_data.append({
                "file_hash": item["file_hash"],
                "chunk_number": item["chunk_number"],
                "chunk_text": item["text"],
                "embedding": embeddings[j],
                "source_file": item["source_file"],
                "chunk_metadata": {
                    "domain": item["domain"],
                    "sub_domain": item["sub_domain"],
                    "processor": "v2_refactored",
                    "timestamp": datetime.now().isoformat()
                }
            })

        inserted = book_repo.bulk_insert(chunks_data)
        job_repo.update_progress(job_id, processed_delta=len(batch), skipped_delta=(len(batch) - inserted))

    def ingest_cleaned_csv(self, csv_file_path: str, source_file_name: str = None) -> Dict[str, Any]:
        """
        Manual CSV ingestion (retains legacy path but updated to use repository and streaming)
        """
        db = SessionLocal()
        doc_repo = DocRepository(db)
        
        if not os.path.exists(csv_file_path):
            raise FileNotFoundError(f"CSV file not found: {csv_file_path}")

        if source_file_name is None:
            source_file_name = os.path.basename(csv_file_path)
        
        logger.info("ingestion_manual_started", extra={"file": csv_file_path})

        row_count = 0
        batch_rows = []
        try:
            with open(csv_file_path, newline="", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                for idx, row in enumerate(reader, start=1):
                    # For manual ingestion, we might need a different row model or adapt it
                    # Here we follow the previous logic but with repo
                    content = (row.get("remaining") or row.get("clean_text") or "").strip()
                    if not content:
                        continue
                    
                    batch_rows.append({
                        "content": content,
                        "row": row,
                        "idx": idx
                    })
                    
                    if len(batch_rows) >= self.batch_size:
                        self._process_manual_batch(doc_repo, batch_rows, source_file_name)
                        row_count += len(batch_rows)
                        batch_rows = []
                
                if batch_rows:
                    self._process_manual_batch(doc_repo, batch_rows, source_file_name)
                    row_count += len(batch_rows)

            logger.info("ingestion_manual_completed", extra={"rows": row_count})
            return {
                "status": "success",
                "rows": row_count,
                "csv": os.path.basename(csv_file_path),
                "ingested_at": datetime.utcnow().isoformat() + "Z",
            }
        except Exception as e:
            logger.exception("ingestion_manual_failed", extra={"error": str(e)})
            raise
        finally:
            db.close()

    @retry_on_exception(max_retries=3)
    def _process_manual_batch(self, doc_repo: DocRepository, batch_rows: List[Dict], source_file_name: str):
        texts = [item["content"] for item in batch_rows]
        embeddings = embedding_service.generate_embeddings(texts)
        
        chunks_data = []
        for i, item in enumerate(batch_rows):
            row = item["row"]
            chunks_data.append({
                "file_hash": row.get("file_hash") or f"manual_{hash(item['content'])}",
                "domain": row.get("domain", "manual"),
                "sub_domain": row.get("sub_domain", "manual"),
                "chunk_index": item["idx"],
                "chunk_text": item["content"],
                "embedding": embeddings[i],
                "source_file": source_file_name,
                "chunk_metadata": {
                    "source": "manual_ingestion",
                    "row_number": item["idx"]
                }
            })
        doc_repo.bulk_insert(chunks_data)

# Global instance
indexing_service = IndexingService()
