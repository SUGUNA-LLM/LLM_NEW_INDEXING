import asyncio
from dataclasses import dataclass
from typing import Optional

from app.core.config import settings
from app.core.logging import logger
from app.db.database import SessionLocal
from app.db.repository import BookRepository, DocRepository
from app.services.chunking_service import split_text_into_chunks
from app.services.embedding_service import embedding_service
from app.utils.s3_reader import read_text_from_s3


@dataclass
class PipelineResult:
    pipeline: str
    ok: bool
    error: Optional[str] = None


class VectorPipeline:
    async def process(self, doc_id: str, md_key: str, doc_type: str) -> PipelineResult:
        try:
            md_text = await asyncio.to_thread(read_text_from_s3, md_key)
            chunks = split_text_into_chunks(
                md_text,
                chunk_size=settings.CHUNK_SIZE,
                overlap=settings.CHUNK_OVERLAP,
            )
            if not chunks:
                return PipelineResult(pipeline="vector", ok=True)

            embeddings = await asyncio.to_thread(embedding_service.generate_embeddings, chunks)

            db = SessionLocal()
            try:
                dt = (doc_type or "").strip().lower()
                if "book" in dt:
                    repo = BookRepository(db)
                    payload = [
                        {
                            "file_hash": doc_id,
                            "chunk_number": i,
                            "chunk_text": chunks[i],
                            "embedding": embeddings[i],
                            "source_file": md_key,
                            "chunk_metadata": {"doc_id": doc_id, "type": doc_type},
                        }
                        for i in range(len(chunks))
                    ]
                    repo.bulk_insert(payload)
                else:
                    repo = DocRepository(db)
                    payload = [
                        {
                            "file_hash": doc_id,
                            "domain": dt or "document",
                            "sub_domain": "",
                            "chunk_index": i,
                            "chunk_text": chunks[i],
                            "embedding": embeddings[i],
                            "source_file": md_key,
                            "chunk_metadata": {"doc_id": doc_id, "type": dt},
                        }
                        for i in range(len(chunks))
                    ]
                    repo.bulk_insert(payload)
            finally:
                db.close()

            logger.info("✅ Vector completed", extra={"doc_id": doc_id, "chunks": len(chunks)})
            return PipelineResult(pipeline="vector", ok=True)
        except Exception as e:
            logger.exception("❌ Vector failed", extra={"doc_id": doc_id, "error": str(e)})
            return PipelineResult(pipeline="vector", ok=False, error=str(e))


vector_pipeline = VectorPipeline()

