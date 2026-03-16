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
    logger.info("🚀 LLM RAG Ingestion Service starting with PostgreSQL + pgvector")
    
    app.state.DB_AVAILABLE = True
    
    try:
        # Step 1: Ensure pgvector extension exists
        with engine.connect() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            conn.commit()
            logger.info("✅ pgvector extension ensured")

        # Step 2: Create tables if they don't exist
        models.Base.metadata.create_all(bind=engine)
        logger.info("✅ Database tables initialized (if not exists)")

        with engine.connect() as conn:
            # Step 2.5: Inject Unique Constraints for Deduplication to existing tables
            try:
                conn.execute(text("ALTER TABLE docs_chunks ADD CONSTRAINT uix_docs_file_chunk UNIQUE (file_hash, chunk_index);"))
                conn.commit()
                logger.info("✅ Unique constraint uix_docs_file_chunk applied")
            except Exception as e:
                conn.rollback()
                logger.debug(f"ℹ️ Constraint uix_docs_file_chunk likely exists: {str(e)}")

            try:
                conn.execute(text("ALTER TABLE book_chunks ADD CONSTRAINT uix_book_file_chunk UNIQUE (file_hash, chunk_number);"))
                conn.commit()
                logger.info("✅ Unique constraint uix_book_file_chunk applied")
            except Exception as e:
                conn.rollback()
                logger.debug(f"ℹ️ Constraint uix_book_file_chunk likely exists: {str(e)}")

            # Basic DB connectivity check
            conn.execute(text("SELECT 1"))
            logger.info("✅ PostgreSQL connection successful")

            # Check required tables
            tables = ["document_chunks", "docs_chunks", "book_chunks"]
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
                    logger.error(f"❌ Table MISSING: {table_name}")

            logger.info("🚀 Database check completed successfully")

    except Exception as e:
        logger.exception(f"❌ DATABASE STARTUP CHECK FAILED: {str(e)}")
        app.state.DB_AVAILABLE = False
    
    yield
    
    # Shutdown
    logger.info("🛑 LLM Ingestion Service shutting down")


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
