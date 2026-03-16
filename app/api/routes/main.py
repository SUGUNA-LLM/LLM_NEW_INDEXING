"""
Main routes - health, diagnostics (FastAPI).
"""

from fastapi import APIRouter, Request
import platform
from datetime import datetime

router = APIRouter(tags=["Main"])


@router.get("/info")
def api_info():
    """
    API info endpoint.
    """
    return {
        "service": "LLM Ingestion Service",
        "status": "running",
        "description": "Document ingestion and processing service"
    }


@router.get("/health")
def health(request: Request):
    """
    Health check endpoint.
    """
    state = request.app.state
    status = "healthy"

    if not getattr(state, "DB_AVAILABLE", False):
        status = "degraded"

    return {
        "status": status,
        "database_connected": getattr(state, "DB_AVAILABLE", False),
    }


@router.get("/diagnostics")
def diagnostics(request: Request):
    """
    Diagnostics endpoint for debugging.
    """
    state = request.app.state

    diag = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "system": {
            "platform": platform.system(),
            "platform_release": platform.release(),
            "python_version": platform.python_version(),
            "machine": platform.machine(),
        },
        "components": {
            "database": {
                "connected": getattr(state, "DB_AVAILABLE", False),
                "type": "PostgreSQL (pgvector)",
            },
        },
    }

    return diag
