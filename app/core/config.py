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
    S3_CSV_PREFIX: str = Field("", env="S3_CSV_PREFIX")
    
    # Embedding Model
    EMBEDDING_MODEL_NAME: str = "all-MiniLM-L6-v2"
    EMBEDDING_DIMENSION: int = 384
    
    # Chunking Parameters
    CHUNK_SIZE: int = 800
    CHUNK_OVERLAP: int = 100

    class Config:
        env_file = ".env"
        case_sensitive = True

try:
    settings = Settings()
except Exception as e:
    print(f"❌ Configuration error: {str(e)}")
    print("Please ensure all required environment variables are set in your .env file.")
    # In production, we might want to exit, but for now we'll allow it to fail at runtime if needed
    # Settings(...) | None
    settings = None
