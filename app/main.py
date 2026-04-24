"""
LLM Ingestion Service - Main Application
Handles document upload, processing, and ingestion into the database.
"""

from contextlib import asynccontextmanager
import os
from fastapi import FastAPI
from sqlalchemy import text

from app.db.database import engine, Base
from app.db import models
from app.api.routes import api_router
from app.core.logging import logger

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("🚀 Started: LLM RAG Ingestion Service (PostgreSQL + pgvector)")
    
    app.state.DB_AVAILABLE = True
    
    try:
        # Step 1: Ensure pgvector extension exists
        with engine.connect() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            conn.commit()
            logger.info("✅ Ready: pgvector extension ensured")

        # Step 2: Create tables if they don't exist
        models.Base.metadata.create_all(bind=engine)
        logger.info("✅ Ready: DB tables created (if missing)")

        with engine.connect() as conn:
            # Basic DB connectivity check
            conn.execute(text("SELECT 1"))
            logger.info("✅ Ready: PostgreSQL connection OK")

            # Step 3: Lightweight migrations for existing DBs
            # - existing `page_index_jobs` table in your DB dump does not have `doc_id`
            conn.execute(text("ALTER TABLE IF EXISTS public.page_index_jobs ADD COLUMN IF NOT EXISTS doc_id text"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS page_index_jobs_doc_id_idx ON public.page_index_jobs(doc_id)"))
            conn.commit()
            logger.info("✅ Ready: migrations applied (page_index_jobs.doc_id)")

            # Check required tables
            tables = [
                "docs_chunks",
                "book_chunks",
                "ingestion_jobs",
                "ingestion_runs",
                "page_index_jobs",
                "page_index_nodes",
            ]
            for table_name in tables:
                result = conn.execute(
                    text("""
                        SELECT EXISTS (
                            SELECT 1
                            FROM information_schema.tables
                            WHERE table_name = :table_name
                        )
                    """),
                    {"table_name": table_name}
                )
                exists = result.scalar()
                if exists:
                    logger.info(f"✅ Table found: {table_name}")
                else:
                    logger.error(f"❌ Table missing: {table_name}")

            logger.info("✅ Completed: DB startup checks")

    except Exception as e:
        logger.exception(f"❌ Failed: DB startup checks: {str(e)}")
        app.state.DB_AVAILABLE = False
    
    yield
    
    # Shutdown
    logger.info("🛑 Stopped: LLM Ingestion Service")


app = FastAPI(
    title="LLM RAG Ingestion Service",
    description="Production-grade document indexing pipeline for RAG architecture",
    lifespan=lifespan
)

# -------------------------------------------------
# INCLUDE ROUTERS
# -------------------------------------------------

# API Routes
app.include_router(api_router, prefix="/api/ingestion")


# -------------------------------------------------
# UPLOAD DIRECTORY
# -------------------------------------------------
UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)
