from sqlalchemy import Column, Integer, String, Text, TIMESTAMP, JSON, Index, UniqueConstraint
from sqlalchemy.sql import func
from pgvector.sqlalchemy import Vector
from app.db.database import Base

class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id = Column(Integer, primary_key=True, index=True)
    chunk_text = Column(Text, nullable=False)
    embedding = Column(Vector(384))  # ✅ VERY IMPORTANT
    source_name = Column(String(500))
    file_path = Column(String(1000))
    page_number = Column(Integer)
    chunk_index = Column(Integer)
    section = Column(String(200))
    file_type = Column(String(50))
    ingested_at = Column(TIMESTAMP, server_default=func.now())

    chunk_metadata = Column(JSON, name="metadata")  # ✅ FIX


class DocsChunk(Base):
    __tablename__ = "docs_chunks"

    id = Column(Integer, primary_key=True, index=True)
    file_hash = Column(Text, index=True)
    domain = Column(Text)
    sub_domain = Column(Text)
    chunk_index = Column(Integer)
    chunk_text = Column(Text, nullable=False)
    embedding = Column(Vector(384))
    source_file = Column(Text)
    chunk_metadata = Column(JSON)
    created_at = Column(TIMESTAMP, server_default=func.now())

    __table_args__ = (
        Index(
            "docs_chunks_embedding_idx",
            embedding,
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        UniqueConstraint("file_hash", "chunk_index", name="uix_docs_file_chunk"),
    )


class BookChunk(Base):
    __tablename__ = "book_chunks"

    id = Column(Integer, primary_key=True, index=True)
    file_hash = Column(Text, index=True)
    chunk_number = Column(Integer)
    chunk_text = Column(Text, nullable=False)
    embedding = Column(Vector(384))
    source_file = Column(Text)
    chunk_metadata = Column(JSON)
    created_at = Column(TIMESTAMP, server_default=func.now())

    __table_args__ = (
        Index(
            "book_chunks_embedding_idx",
            embedding,
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        UniqueConstraint("file_hash", "chunk_number", name="uix_book_file_chunk"),
    )

class IngestionJob(Base):
    __tablename__ = "ingestion_jobs"

    id = Column(Integer, primary_key=True, index=True)
    status = Column(String(50), default="pending")  # pending, processing, completed, failed
    file_key = Column(Text)
    total_rows = Column(Integer, default=0)
    processed_rows = Column(Integer, default=0)
    skipped_rows = Column(Integer, default=0)
    failed_rows = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)
    started_at = Column(TIMESTAMP, server_default=func.now())
    completed_at = Column(TIMESTAMP, nullable=True)
