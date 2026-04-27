import os
from typing import Any, Dict, Optional

from app.core.logging import logger


class PageIndexService:
    """
    Wrapper around the root-level `pageindex/` package copied from `pageindex.zip`.
    """

    def __init__(self, model: Optional[str] = None):
        self.model = model

    def process_pdf(self, pdf_path: str) -> Dict[str, Any]:
        from app.pageindex.page_index import page_index

        logger.info("🚀 PageIndex started", extra={"pdf_path": pdf_path, "model": self.model})
        return page_index(
            doc=pdf_path,
            model=self.model,
            # Summaries are LLM-generated per node and can consume many credits.
            # Keep them off for predictable PageIndex credit usage.
            if_add_node_summary="no",
            # Include node text in the returned structure (required by UI/consumer).
            # This is local extraction (no credits) and matches the expected response shape.
            if_add_node_text="yes",
            if_add_node_id="yes",
            if_add_doc_description="no",
        )


pageindex_service = PageIndexService(model=os.getenv("PAGEINDEX_MODEL"))

