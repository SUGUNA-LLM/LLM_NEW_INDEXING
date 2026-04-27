import asyncio
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.core.logging import logger
from app.db.database import SessionLocal
from app.db.repository import IngestionRunRepository
from app.services.pageindex_pipeline import pageindex_pipeline
from app.services.vector_pipeline import vector_pipeline
from app.utils.s3_reader import get_paths, list_doc_ids, read_json_from_s3, s3_exists


@dataclass
class IngestionResult:
    doc_id: str
    vector_processed: bool
    pageindex_processed: bool
    status: str
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "doc_id": self.doc_id,
            "vector_processed": self.vector_processed,
            "pageindex_processed": self.pageindex_processed,
            "status": self.status,
        }


class IngestionService:
    _run_lock: asyncio.Lock = asyncio.Lock()
    _is_running: bool = False

    async def run(self) -> List[Dict[str, Any]]:
        # Prevent double-spend: ignore concurrent triggers.
        async with self._run_lock:
            if self._is_running:
                logger.info("⏭️ Skipped: ingestion already running")
                return []
            self._is_running = True

        try:
            doc_ids = list_doc_ids()
            logger.info("🚀 Started: ingestion run", extra={"doc_count": len(doc_ids)})

            max_concurrent_docs = int(os.getenv("INGESTION_MAX_CONCURRENT_DOCS", "3"))
            semaphore = asyncio.Semaphore(max_concurrent_docs)

            async def process_with_sem(doc_id: str):
                async with semaphore:
                    return await self.process_document(doc_id)

            results = await asyncio.gather(
                *[process_with_sem(doc_id) for doc_id in doc_ids],
                return_exceptions=True,
            )

            output: List[Dict[str, Any]] = []
            for doc_id, r in zip(doc_ids, results):
                if isinstance(r, Exception):
                    output.append({"doc_id": doc_id, "status": "failed", "error": str(r)})
                else:
                    output.append(r.to_dict())
            return output
        finally:
            async with self._run_lock:
                self._is_running = False

    async def process_document(self, doc_id: str) -> IngestionResult:
        db = SessionLocal()
        runs = IngestionRunRepository(db)
        try:
            if runs.already_processed(doc_id):
                logger.info("✅ Skipped: already processed", extra={"doc_id": doc_id})
                return IngestionResult(doc_id, True, True, "completed")

            runs.upsert(doc_id=doc_id, status="processing", vector_processed=False, pageindex_processed=False)
            logger.info("🚀 Processing doc", extra={"doc_id": doc_id})

            paths = get_paths(doc_id)
            meta = read_json_from_s3(paths["json"]) if s3_exists(paths["json"]) else {}
            raw_class = meta.get("classification") or meta.get("type") or meta.get("doc_type") or "document"
            if isinstance(raw_class, dict):
                raw_class = raw_class.get("label") or raw_class.get("name") or "document"
            doc_type_str = str(raw_class).strip().lower()
            is_book = "book" in doc_type_str
            doc_type = "book" if is_book else "document"

            tasks = []
            if s3_exists(paths["md"]):
                tasks.append(vector_pipeline.process(doc_id=doc_id, md_key=paths["md"], doc_type=doc_type))
            if s3_exists(paths["pdf"]):
                tasks.append(pageindex_pipeline.process(doc_id=doc_id, pdf_key=paths["pdf"]))

            if not tasks:
                runs.upsert(doc_id=doc_id, status="completed", vector_processed=False, pageindex_processed=False)
                return IngestionResult(doc_id, False, False, "completed")

            task_results = await asyncio.gather(*tasks, return_exceptions=True)

            vector_ok = False
            page_ok = False
            errors: List[str] = []
            for r in task_results:
                if isinstance(r, Exception):
                    errors.append(str(r))
                    continue
                if getattr(r, "pipeline", "") == "vector":
                    vector_ok = bool(getattr(r, "ok", False))
                    if not vector_ok and getattr(r, "error", None):
                        errors.append(str(r.error))
                if getattr(r, "pipeline", "") == "pageindex":
                    page_ok = bool(getattr(r, "ok", False))
                    if not page_ok and getattr(r, "error", None):
                        errors.append(str(r.error))

            if errors:
                runs.upsert(
                    doc_id=doc_id,
                    status="failed",
                    vector_processed=vector_ok,
                    pageindex_processed=page_ok,
                    error_message=" | ".join(errors)[:4000],
                )
                logger.error("❌ Failed: doc", extra={"doc_id": doc_id, "error": errors[0]})
                return IngestionResult(doc_id, vector_ok, page_ok, "failed", error=errors[0])

            runs.upsert(doc_id=doc_id, status="completed", vector_processed=vector_ok, pageindex_processed=page_ok)
            logger.info("✅ Completed: doc", extra={"doc_id": doc_id, "vector": vector_ok, "pageindex": page_ok})
            return IngestionResult(doc_id, vector_ok, page_ok, "completed")
        except Exception as e:
            logger.exception("process_document_failed", extra={"doc_id": doc_id, "error": str(e)})
            try:
                runs.upsert(doc_id=doc_id, status="failed", error_message=str(e)[:4000])
            except Exception:
                pass
            return IngestionResult(doc_id, False, False, "failed", error=str(e))
        finally:
            db.close()


ingestion_service = IngestionService()

