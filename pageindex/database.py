import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv
from .models import Base

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

# Engine with pool settings for AWS RDS stability
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,    # Test connection before each query
    pool_recycle=3600,     # Recycle connections every hour
    pool_size=10,          # Allow multiple concurrent connections
    max_overflow=20,       # Allow extra connections during peak load
    connect_args={"connect_timeout": 5} # 5 seconds timeout to fail fast
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def init_db():
    """Create tables if they don't exist."""
    Base.metadata.create_all(bind=engine)

def get_db():
    """Helper for fetching a fresh database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
