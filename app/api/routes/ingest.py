from fastapi import APIRouter, BackgroundTasks, Depends, Request, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.application.ingestion_service import ingestion_service
from app.db.database import get_db
from app.db.repository import IngestionRunRepository


router = APIRouter(prefix="/ingest", tags=["Ingestion"])
templates = Jinja2Templates(directory="templates")

# UI-only reset token (does not change DB)
_RESET_VERSION = 0


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


# NOTE: These endpoints are placeholders until the unified orchestrator
# fully replaces the legacy CSV indexing service in this repo snapshot.
@router.post("/run")
async def run_ingestion(background_tasks: BackgroundTasks):
    if ingestion_service._is_running:
        raise HTTPException(status_code=409, detail="Ingestion already in progress. Wait for it to complete.")
    background_tasks.add_task(ingestion_service.run)
    return {"status": "processing", "message": "Processing started..."}

@router.post("/reset")
def reset_results(db: Session = Depends(get_db)):
    """
    Reset endpoint (safe): does NOT delete anything in the database.
    Only deletes local `./logs/*` files if present (PageIndex can write there).
    """
    # Best-effort local cleanup only
    import os
    try:
        if os.path.isdir("logs"):
            for name in os.listdir("logs"):
                p = os.path.join("logs", name)
                try:
                    if os.path.isfile(p):
                        os.remove(p)
                except Exception:
                    pass
    except Exception:
        pass

    global _RESET_VERSION
    _RESET_VERSION += 1
    return {
        "status": "ok",
        "message": "✅ Reset completed (no DB changes; local logs cleared)",
        "reset_version": _RESET_VERSION,
    }


@router.get("/status")
def ingest_status(db: Session = Depends(get_db)):
    rows = IngestionRunRepository(db).list_recent(limit=200)
    return {
        "reset_version": _RESET_VERSION,
        "results": [
        {
            "doc_id": r.doc_id,
            "vector_processed": bool(r.vector_processed),
            "pageindex_processed": bool(r.pageindex_processed),
            "status": r.status,
        }
        for r in rows
        ],
    }

