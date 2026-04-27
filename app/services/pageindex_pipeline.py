import asyncio
import os
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from datetime import datetime

from app.core.logging import logger
from app.db.database import SessionLocal
from app.db.repository import PageIndexJobRepository, PageIndexNodeRepository
from app.services.pageindex_service import pageindex_service
from app.utils.s3_reader import download_s3_to_tempfile


@dataclass
class PipelineResult:
    pipeline: str
    ok: bool
    error: Optional[str] = None


def _flatten_structure(structure: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []

    def visit(node: Dict[str, Any], parent_id: Optional[str], level: int, *, id_prefix: str):
        node_id = node.get("node_id")
        if node_id is not None and id_prefix:
            node_id = f"{id_prefix}{node_id}"
        rows.append(
            {
                "node_id": node_id,
                "title": node.get("title"),
                "content": node.get("text"),
                "summary": node.get("summary"),
                "parent_id": parent_id,
                "level": level,
            }
        )
        for child in node.get("nodes") or []:
            visit(child, node_id, level + 1, id_prefix=id_prefix)

    for top in structure or []:
        visit(top, None, 0, id_prefix="")

    return rows


class PageIndexPipeline:
    async def process_pdf_file(self, *, doc_id: str, pdf_path: str, source_file: str) -> PipelineResult:
        db = SessionLocal()
        jobs = PageIndexJobRepository(db)
        nodes = PageIndexNodeRepository(db)

        try:
            if jobs.already_completed(doc_id):
                return PipelineResult(pipeline="pageindex", ok=True)

            job_id = str(uuid.uuid4())
            jobs.create(
                id=job_id,
                doc_id=doc_id,
                filename=os.path.basename(source_file or pdf_path),
                status="processing",
                options={"source_file": source_file},
            )

            # Close this session; heartbeat + final write use fresh sessions.
            db.close()
            db = None

            result_holder: Dict[str, Any] = {}
            error_holder: Dict[str, Exception] = {}

            async def _run_pageindex():
                try:
                    result_holder["result"] = await asyncio.to_thread(pageindex_service.process_pdf, pdf_path)
                except Exception as e:
                    error_holder["error"] = e

            async def _heartbeat(job_id: str, interval_sec: int):
                while True:
                    await asyncio.sleep(interval_sec)
                    if "result" in result_holder or "error" in error_holder:
                        break
                    try:
                        hb_db = SessionLocal()
                        hb_jobs = PageIndexJobRepository(hb_db)
                        hb_jobs.update(job_id, updated_at=datetime.utcnow())
                        hb_db.close()
                    except Exception:
                        pass

            heartbeat_interval = int(os.getenv("PAGEINDEX_HEARTBEAT_SEC", "60"))
            await asyncio.gather(_run_pageindex(), _heartbeat(job_id, heartbeat_interval))

            if "error" in error_holder:
                raise error_holder["error"]

            result = result_holder.get("result") or {}
            structure = result.get("structure") or []
            rows = _flatten_structure(structure)

            if not rows:
                raise RuntimeError("PageIndex returned empty structure (no nodes extracted)")

            db = SessionLocal()
            jobs = PageIndexJobRepository(db)
            nodes = PageIndexNodeRepository(db)
            jobs.complete(job_id, result=result)
            nodes.replace_for_doc(doc_id=doc_id, job_id=job_id, rows=rows)

            logger.info("✅ PageIndex completed", extra={"doc_id": doc_id, "nodes": len(rows)})
            return PipelineResult(pipeline="pageindex", ok=True)
        except Exception as e:
            logger.exception("❌ PageIndex failed", extra={"doc_id": doc_id, "error": str(e)})
            try:
                err_db = SessionLocal()
                PageIndexJobRepository(err_db).fail_latest(doc_id=doc_id, error=str(e)[:4000])
                err_db.close()
            except Exception:
                pass
            return PipelineResult(pipeline="pageindex", ok=False, error=str(e))
        finally:
            try:
                if db is not None:
                    db.close()
            except Exception:
                pass

    async def process(self, doc_id: str, pdf_key: str) -> PipelineResult:
        local_pdf = None
        db = SessionLocal()
        jobs = PageIndexJobRepository(db)
        nodes = PageIndexNodeRepository(db)

        try:
            if jobs.already_completed(doc_id):
                return PipelineResult(pipeline="pageindex", ok=True)

            job_id = str(uuid.uuid4())
            jobs.create(
                id=job_id,
                doc_id=doc_id,
                filename=os.path.basename(pdf_key),
                status="processing",
                options={"source_key": pdf_key},
            )

            local_pdf = await asyncio.to_thread(download_s3_to_tempfile, pdf_key, suffix=".pdf")
            # Close this session; heartbeat + final write use fresh sessions.
            db.close()
            db = None

            result_holder: Dict[str, Any] = {}
            error_holder: Dict[str, Exception] = {}

            async def _run_pageindex():
                try:
                    result_holder["result"] = await asyncio.to_thread(pageindex_service.process_pdf, local_pdf)
                except Exception as e:
                    error_holder["error"] = e

            async def _heartbeat(job_id: str, interval_sec: int):
                while True:
                    await asyncio.sleep(interval_sec)
                    if "result" in result_holder or "error" in error_holder:
                        break
                    try:
                        hb_db = SessionLocal()
                        hb_jobs = PageIndexJobRepository(hb_db)
                        hb_jobs.update(job_id, updated_at=datetime.utcnow())
                        hb_db.close()
                    except Exception:
                        pass

            heartbeat_interval = int(os.getenv("PAGEINDEX_HEARTBEAT_SEC", "60"))
            await asyncio.gather(_run_pageindex(), _heartbeat(job_id, heartbeat_interval))

            if "error" in error_holder:
                raise error_holder["error"]

            result = result_holder.get("result") or {}

            structure = result.get("structure") or []
            rows = _flatten_structure(structure)

            # Treat empty structure as a failure (common when LLM response is empty/corrupt).
            if not rows:
                raise RuntimeError("PageIndex returned empty structure (no nodes extracted)")

            db = SessionLocal()
            jobs = PageIndexJobRepository(db)
            nodes = PageIndexNodeRepository(db)
            jobs.complete(job_id, result=result)
            nodes.replace_for_doc(doc_id=doc_id, job_id=job_id, rows=rows)

            logger.info("✅ PageIndex completed", extra={"doc_id": doc_id, "nodes": len(rows)})
            return PipelineResult(pipeline="pageindex", ok=True)
        except Exception as e:
            logger.exception("❌ PageIndex failed", extra={"doc_id": doc_id, "error": str(e)})
            try:
                err_db = SessionLocal()
                PageIndexJobRepository(err_db).fail_latest(doc_id=doc_id, error=str(e)[:4000])
                err_db.close()
            except Exception:
                pass
            return PipelineResult(pipeline="pageindex", ok=False, error=str(e))
        finally:
            try:
                if db is not None:
                    db.close()
            except Exception:
                pass
            if local_pdf and os.path.exists(local_pdf):
                try:
                    os.remove(local_pdf)
                except Exception:
                    pass


pageindex_pipeline = PageIndexPipeline()

