import asyncio
import os
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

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

    def visit(node: Dict[str, Any], parent_id: Optional[str], level: int):
        node_id = node.get("node_id")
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
            visit(child, node_id, level + 1)

    for top in structure or []:
        visit(top, None, 0)

    return rows


class PageIndexPipeline:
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
            result = await asyncio.to_thread(pageindex_service.process_pdf, local_pdf)

            structure = result.get("structure") or []
            rows = _flatten_structure(structure)

            # Treat empty structure as a failure (common when LLM response is empty/corrupt).
            if not rows:
                raise RuntimeError("PageIndex returned empty structure (no nodes extracted)")

            jobs.complete(job_id, result=result)
            nodes.replace_for_doc(doc_id=doc_id, job_id=job_id, rows=rows)

            logger.info("✅ PageIndex completed", extra={"doc_id": doc_id, "nodes": len(rows)})
            return PipelineResult(pipeline="pageindex", ok=True)
        except Exception as e:
            logger.exception("❌ PageIndex failed", extra={"doc_id": doc_id, "error": str(e)})
            try:
                jobs.fail_latest(doc_id=doc_id, error=str(e)[:4000])
            except Exception:
                pass
            return PipelineResult(pipeline="pageindex", ok=False, error=str(e))
        finally:
            db.close()
            if local_pdf and os.path.exists(local_pdf):
                try:
                    os.remove(local_pdf)
                except Exception:
                    pass


pageindex_pipeline = PageIndexPipeline()

