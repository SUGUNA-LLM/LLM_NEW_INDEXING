import os
from pydantic_settings import BaseSettings
from pydantic import Field
from dotenv import load_dotenv

load_dotenv()

class Settings(BaseSettings):
    PROJECT_NAME: str = "LLM Ingestion Service"
    
    # Database
    DATABASE_URL: str = Field(..., env="DATABASE_URL")
    
    # S3 Configurations
    AWS_ACCESS_KEY_ID: str = Field(..., env="AWS_ACCESS_KEY_ID")
    AWS_SECRET_ACCESS_KEY: str = Field(..., env="AWS_SECRET_ACCESS_KEY")
    AWS_REGION: str = Field("us-east-1", env="AWS_REGION")
    S3_BUCKET_NAME: str = Field(..., env="S3_BUCKET_NAME")
    S3_CLEANED_PREFIX: str = Field("cleaned/", env="S3_CLEANED_PREFIX")
    
    # Embedding Model
    EMBEDDING_MODEL_NAME: str = "all-MiniLM-L6-v2"
    EMBEDDING_DIMENSION: int = 384
    
    # Chunking Parameters
    CHUNK_SIZE: int = 800
    CHUNK_OVERLAP: int = 100
    
    # PageIndex (used by `pageindex/utils.py`)
    PAGEINDEX_API_KEY: str | None = Field(default=None, env="PAGEINDEX_API_KEY")
    PAGEINDEX_API_BASE: str | None = Field(default=None, env="PAGEINDEX_API_BASE")

    class Config:
        env_file = ".env"
        case_sensitive = True
        extra = "ignore"

settings = Settings()
