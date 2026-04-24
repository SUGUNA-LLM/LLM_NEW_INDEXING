import uuid

from sqlalchemy import Column, Integer, String, Text, TIMESTAMP, JSON, Index, UniqueConstraint
from sqlalchemy.sql import func
from pgvector.sqlalchemy import Vector
from app.db.database import Base
from sqlalchemy.dialects.postgresql import JSONB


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


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"

    doc_id = Column(Text, primary_key=True)
    status = Column(String(50), default="pending")  # pending, processing, completed, failed
    vector_processed = Column(Integer, default=0)
    pageindex_processed = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)
    created_at = Column(TIMESTAMP, server_default=func.now())
    updated_at = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())


class PageIndexJob(Base):
    __tablename__ = "page_index_jobs"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    doc_id = Column(Text, index=True, nullable=False)
    filename = Column(String, nullable=False)
    status = Column(String(50), default="pending")
    options = Column(JSON, nullable=True)
    result = Column(JSONB, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(TIMESTAMP, server_default=func.now())
    updated_at = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())


class PageIndexNode(Base):
    __tablename__ = "page_index_nodes"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    job_id = Column(String, index=True, nullable=False)
    doc_id = Column(Text, index=True, nullable=False)

    node_id = Column(String, index=True, nullable=True)
    parent_id = Column(String, index=True, nullable=True)
    level = Column(Integer, default=0)

    title = Column(Text, nullable=True)
    content = Column(Text, nullable=True)
    summary = Column(Text, nullable=True)

    created_at = Column(TIMESTAMP, server_default=func.now())

    __table_args__ = (
        Index("page_index_nodes_doc_node_idx", "doc_id", "node_id"),
    )
