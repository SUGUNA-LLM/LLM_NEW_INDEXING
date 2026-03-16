import csv
import logging
import os
import tempfile
import time
from datetime import datetime
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session

from app.db import crud, models
from app.core.config import settings
from app.core.logging import logger
from app.services.chunking_service import split_text_into_chunks
from app.services.embedding_service import embedding_service
from app.utils.s3_utils import get_s3_client

class IndexingService:
    def __init__(self):
        self.s3_client = get_s3_client()
        self.batch_size = 32

    def _download_from_s3(self, bucket: str, key: str) -> str:
        """Download file from S3 with retry logic (3 attempts)."""
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".csv")
        temp_file.close()

        max_attempts = 3
        for attempt in range(max_attempts):
            try:
                logger.info(f"⬇️ Downloading s3://{bucket}/{key} to {temp_file.name} (Attempt {attempt + 1})")
                self.s3_client.download_file(bucket, key, temp_file.name)
                logger.info(f"✅ CSV download complete: {key}")
                return temp_file.name
            except Exception as e:
                if attempt < max_attempts - 1:
                    wait_time = 2 ** attempt
                    logger.warning(f"⚠️ S3 download failed: {str(e)}. Retrying in {wait_time}s...")
                    time.sleep(wait_time)
                else:
                    logger.error(f"❌ Failed to download from S3 after {max_attempts} attempts: {str(e)}")
                    if os.path.exists(temp_file.name):
                        os.remove(temp_file.name)
                    raise

    def _validate_columns(self, reader: csv.DictReader, required_cols: List[str]):
        """Validate if required columns exist in the CSV."""
        if not reader.fieldnames:
            raise ValueError("CSV file is empty or has no headers")
        
        missing = [col for col in required_cols if col not in reader.fieldnames]
        if missing:
            raise ValueError(f"Missing required columns in CSV: {', '.join(missing)}")

    def process_documents(self, db: Session, bucket: str, key: str):
        """
        Refactored Pipeline for documents:
        S3 CSV -> Validate -> Batch Chunk -> Batch Embed -> Store -> Job Tracking
        """
        job = crud.create_ingestion_job(db, file_key=key)
        csv_path = None
        
        try:
            start_time = time.time()
            logger.info(f"🚀 Starting document ingestion from s3://{bucket}/{key}")
            csv_path = self._download_from_s3(bucket, key)
            
            with open(csv_path, mode='r', encoding='utf-8') as f:
                # Use DictReader to count exact records correctly, instead of raw lines
                reader = csv.DictReader(f)
                total_rows = sum(1 for _ in reader)
                f.seek(0)
                
                # Re-initialize reader after seek
                reader = csv.DictReader(f)
                
                job.total_rows = total_rows
                db.commit()
                logger.info(f"📊 Validating CSV with {total_rows} total rows")

                self._validate_columns(reader, ["domain", "sub_domain", "clean_text", "original_filename", "file_hash"])

                all_chunks_to_embed = []  # List of dicts: {text, metadata}
                
                processed_rows = 0
                success_count = 0
                skipped_count = 0
                error_count = 0
                
                for row in reader:
                    processed_rows += 1
                    
                    file_hash = row.get("file_hash")
                    domain = row.get("domain")
                    sub_domain = row.get("sub_domain")
                    clean_text = row.get("clean_text")
                    source_file = row.get("original_filename")

                    if not file_hash or not clean_text:
                        crud.update_job_progress(db, job.id, failed_delta=1)
                        error_count += 1
                        continue

                    # Chunking
                    chunks = split_text_into_chunks(
                        clean_text, 
                        chunk_size=settings.CHUNK_SIZE, 
                        overlap=settings.CHUNK_OVERLAP
                    )

                    for i, chunk_text in enumerate(chunks):
                        all_chunks_to_embed.append({
                            "text": chunk_text,
                            "file_hash": file_hash,
                            "domain": domain,
                            "sub_domain": sub_domain,
                            "source_file": source_file,
                            "index": i
                        })

                    # Batch Embedding and Insertion dynamically during loop
                    if len(all_chunks_to_embed) >= self.batch_size:
                        batch = all_chunks_to_embed[:self.batch_size]
                        all_chunks_to_embed = all_chunks_to_embed[self.batch_size:]
                        
                        batch_texts = [item["text"] for item in batch]
                        embeddings = embedding_service.generate_embeddings(batch_texts)
                        
                        chunks_data = []
                        for j, item in enumerate(batch):
                            chunk_metadata = {
                                "file_hash": item["file_hash"],
                                "domain": item["domain"],
                                "sub_domain": item["sub_domain"],
                                "source_file": item["source_file"],
                                "chunk_index": item["index"],
                                "processing_timestamp": datetime.now().isoformat()
                            }
                            chunks_data.append({
                                "file_hash": item["file_hash"],
                                "domain": item["domain"],
                                "sub_domain": item["sub_domain"],
                                "chunk_index": item["index"],
                                "chunk_text": item["text"],
                                "embedding": embeddings[j],
                                "source_file": item["source_file"],
                                "chunk_metadata": chunk_metadata
                            })

                        inserted_count = crud.bulk_insert_docs_chunks(db, chunks_data)
                        success_count += inserted_count
                        skipped_count += (len(batch) - inserted_count)
                        crud.update_job_progress(db, job.id, processed_delta=len(batch), skipped_delta=(len(batch) - inserted_count))
                        logger.info(f"✅ Processed batch: {inserted_count} inserted, {len(batch) - inserted_count} skipped.")

                    # Log progress dynamically based on threshold
                    if total_rows > 0 and (processed_rows % max(1, total_rows // 10) == 0):
                        progress = (processed_rows / total_rows) * 100
                        logger.info(f"📈 Processing row {processed_rows}/{total_rows} ({progress:.0f}%)")

                # Flush final remaining chunks
                if all_chunks_to_embed:
                    batch = all_chunks_to_embed
                    batch_texts = [item["text"] for item in batch]
                    embeddings = embedding_service.generate_embeddings(batch_texts)
                    
                    chunks_data = []
                    for j, item in enumerate(batch):
                        chunk_metadata = {
                            "file_hash": item["file_hash"],
                            "domain": item["domain"],
                            "sub_domain": item["sub_domain"],
                            "source_file": item["source_file"],
                            "chunk_index": item["index"],
                            "processing_timestamp": datetime.now().isoformat()
                        }
                        chunks_data.append({
                            "file_hash": item["file_hash"],
                            "domain": item["domain"],
                            "sub_domain": item["sub_domain"],
                            "chunk_index": item["index"],
                            "chunk_text": item["text"],
                            "embedding": embeddings[j],
                            "source_file": item["source_file"],
                            "chunk_metadata": chunk_metadata
                        })

                    inserted_count = crud.bulk_insert_docs_chunks(db, chunks_data)
                    success_count += inserted_count
                    skipped_count += (len(batch) - inserted_count)
                    crud.update_job_progress(db, job.id, processed_delta=len(batch), skipped_delta=(len(batch) - inserted_count))
                    logger.info(f"✅ Processed final batch: {inserted_count} inserted, {len(batch) - inserted_count} skipped.")

            db.commit()
            crud.complete_job(db, job.id)
            
            elapsed_time = time.time() - start_time
            logger.info(f"✅ Document ingestion completed in {elapsed_time:.2f}s: total={total_rows}, success={success_count}, "
                        f"skipped={skipped_count}, failed={error_count}.")

        except Exception as e:
            db.rollback()
            logger.exception("❌ Error processing documents")
            if job:
                try:
                    crud.fail_job(db, job.id, str(e))
                except Exception as inner_e:
                    logger.error(f"Failed to update job status: {inner_e}")
            raise
        finally:
            if csv_path and os.path.exists(csv_path):
                os.remove(csv_path)

    def process_books(self, db: Session, bucket: str, key: str):
        """
        Refactored Pipeline for books (already chunked):
        S3 CSV -> Validate -> Batch Embed -> Store -> Job Tracking
        """
        job = crud.create_ingestion_job(db, file_key=key)
        csv_path = None
        
        try:
            start_time = time.time()
            logger.info(f"🚀 Starting book ingestion from s3://{bucket}/{key}")
            csv_path = self._download_from_s3(bucket, key)
            
            with open(csv_path, mode='r', encoding='utf-8') as f:
                # Use DictReader to count exact records correctly, instead of raw lines
                reader = csv.DictReader(f)
                total_rows = sum(1 for _ in reader)
                f.seek(0)
                
                # Re-initialize reader after seek
                reader = csv.DictReader(f)
                
                job.total_rows = total_rows
                db.commit()
                logger.info(f"📊 Validating Book CSV with {total_rows} total rows")

                self._validate_columns(reader, ["file_hash", "chunk_number", "text"])

                all_chunks = []
                
                processed_rows = 0
                success_count = 0
                skipped_count = 0
                error_count = 0
                
                for row in reader:
                    processed_rows += 1
                    
                    file_hash = row.get("file_hash")
                    chunk_number_str = row.get("chunk_number")
                    try:
                        chunk_number = int(chunk_number_str) if chunk_number_str else 0
                    except (ValueError, TypeError):
                        chunk_number = 0
                    text = row.get("text")
                    source_file = row.get("original_filename")
                    domain = row.get("domain")
                    sub_domain = row.get("sub_domain")

                    if not file_hash or not text:
                        crud.update_job_progress(db, job.id, failed_delta=1)
                        error_count += 1
                        continue

                    all_chunks.append({
                        "text": text,
                        "file_hash": file_hash,
                        "chunk_number": chunk_number,
                        "source_file": source_file,
                        "domain": domain,
                        "sub_domain": sub_domain
                    })

                    # Batch Embedding and Insertion dynamically during loop
                    if len(all_chunks) >= self.batch_size:
                        batch = all_chunks[:self.batch_size]
                        all_chunks = all_chunks[self.batch_size:]
                        
                        batch_texts = [item["text"] for item in batch]
                        embeddings = embedding_service.generate_embeddings(batch_texts)
                        
                        chunks_data = []
                        for j, item in enumerate(batch):
                            chunk_metadata = {
                                "file_hash": item["file_hash"],
                                "domain": item["domain"],
                                "sub_domain": item["sub_domain"],
                                "source_file": item["source_file"],
                                "chunk_index": item["chunk_number"],
                                "processing_timestamp": datetime.now().isoformat()
                            }
                            chunks_data.append({
                                "file_hash": item["file_hash"],
                                "chunk_number": item["chunk_number"],
                                "chunk_text": item["text"],
                                "embedding": embeddings[j],
                                "source_file": item["source_file"],
                                "chunk_metadata": chunk_metadata
                            })

                        inserted_count = crud.bulk_insert_book_chunks(db, chunks_data)
                        success_count += inserted_count
                        skipped_count += (len(batch) - inserted_count)
                        crud.update_job_progress(db, job.id, processed_delta=len(batch), skipped_delta=(len(batch) - inserted_count))
                        logger.info(f"✅ Processed batch: {inserted_count} inserted, {len(batch) - inserted_count} skipped.")

                    # Log progress dynamically based on threshold
                    if total_rows > 0 and (processed_rows % max(1, total_rows // 10) == 0):
                        progress = (processed_rows / total_rows) * 100
                        logger.info(f"📈 Processing row {processed_rows}/{total_rows} ({progress:.0f}%)")

                # Flush final remaining chunks
                if all_chunks:
                    batch = all_chunks
                    batch_texts = [item["text"] for item in batch]
                    embeddings = embedding_service.generate_embeddings(batch_texts)
                    
                    chunks_data = []
                    for j, item in enumerate(batch):
                        chunk_metadata = {
                            "file_hash": item["file_hash"],
                            "domain": item["domain"],
                            "sub_domain": item["sub_domain"],
                            "source_file": item["source_file"],
                            "chunk_index": item["chunk_number"],
                            "processing_timestamp": datetime.now().isoformat()
                        }
                        chunks_data.append({
                            "file_hash": item["file_hash"],
                            "chunk_number": item["chunk_number"],
                            "chunk_text": item["text"],
                            "embedding": embeddings[j],
                            "source_file": item["source_file"],
                            "chunk_metadata": chunk_metadata
                        })

                    inserted_count = crud.bulk_insert_book_chunks(db, chunks_data)
                    success_count += inserted_count
                    skipped_count += (len(batch) - inserted_count)
                    crud.update_job_progress(db, job.id, processed_delta=len(batch), skipped_delta=(len(batch) - inserted_count))
                    logger.info(f"✅ Processed final batch: {inserted_count} inserted, {len(batch) - inserted_count} skipped.")

            db.commit()
            crud.complete_job(db, job.id)
            
            elapsed_time = time.time() - start_time
            logger.info(f"✅ Book ingestion completed in {elapsed_time:.2f}s: total={total_rows}, success={success_count}, "
                        f"skipped={skipped_count}, failed={error_count}.")

        except Exception as e:
            db.rollback()
            logger.exception("❌ Error processing books")
            if job:
                try:
                    crud.fail_job(db, job.id, str(e))
                except Exception as inner_e:
                    logger.error(f"Failed to update job status: {inner_e}")
            raise
        finally:
            if csv_path and os.path.exists(csv_path):
                os.remove(csv_path)

    def ingest_cleaned_csv(
        self,
        csv_file_path: str,
        db: Session,
        source_file_name: str = None
    ) -> Dict[str, Any]:
        """
        Ingest cleaned CSV file into PostgreSQL (pgvector).
        Uses batching for performance and wraps in a safe transaction.
        """
        if not os.path.exists(csv_file_path):
            raise FileNotFoundError(f"CSV file not found: {csv_file_path}")

        if source_file_name is None:
            source_file_name = os.path.basename(csv_file_path)
        
        logger.info("📥 Starting manual CSV ingestion: %s (source: %s)", csv_file_path, source_file_name)

        row_count = 0
        batch_rows = []
        try:
            with open(csv_file_path, newline="", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                for idx, row in enumerate(reader, start=1):
                    content = (row.get("remaining") or "").strip()
                    if not content:
                        continue
                    
                    batch_rows.append({
                        "content": content,
                        "row": row,
                        "idx": idx
                    })
                    
                    if len(batch_rows) >= self.batch_size:
                        self._process_csv_batch(db, batch_rows, source_file_name)
                        row_count += len(batch_rows)
                        batch_rows = []
                
                # Process remaining
                if batch_rows:
                    self._process_csv_batch(db, batch_rows, source_file_name)
                    row_count += len(batch_rows)

            db.commit()
            logger.info("✅ CSV ingestion complete: %d rows indexed", row_count)

            return {
                "status": "success",
                "rows": row_count,
                "csv": os.path.basename(csv_file_path),
                "ingested_at": datetime.utcnow().isoformat() + "Z",
            }

        except Exception as e:
            db.rollback()
            logger.exception(f"❌ Manual CSV ingestion failed: {str(e)}")
            raise

    def _process_csv_batch(self, db: Session, batch_rows: List[Dict], source_file_name: str):
        """Helper to process a batch of CSV rows."""
        texts = [item["content"] for item in batch_rows]
        embeddings = embedding_service.generate_embeddings(texts)
        
        for i, item in enumerate(batch_rows):
            row = item["row"]
            crud.insert_document(
                db=db,
                content=item["content"],
                embedding=embeddings[i],
                metadata={
                    "notice_type": row.get("notice_type", ""),
                    "assessment_year": row.get("assessment_year", ""),
                    "section": row.get("section", ""),
                    "original_filename": row.get("original_filename", ""),
                    "processed_at": row.get("processed_at", ""),
                    "source": "csv_ingestion",
                    "source_name": source_file_name,
                    "row_number": item["idx"],
                    "file_type": "csv",
                    "csv_source_file": source_file_name,
                }
            )
        logger.info(f"➕ Inserted batch of {len(batch_rows)} rows")

# Global instance
indexing_service = IndexingService()
