from typing import Optional
from pydantic import BaseModel, Field, validator

class DocRow(BaseModel):
    domain: str = Field(..., min_length=1)
    sub_domain: str = Field(..., min_length=1)
    clean_text: str = Field(..., min_length=1)
    original_filename: str = Field(..., min_length=1)
    file_hash: str = Field(..., min_length=1)

    @validator("clean_text")
    def text_must_not_be_empty(cls, v):
        if not v or not v.strip():
            raise ValueError("clean_text must not be empty or whitespace only")
        return v

class BookRow(BaseModel):
    file_hash: str = Field(..., min_length=1)
    chunk_number: int = Field(..., ge=0)
    text: str = Field(..., min_length=1)
    original_filename: Optional[str] = None
    domain: Optional[str] = None
    sub_domain: Optional[str] = None

    @validator("text")
    def text_must_not_be_empty(cls, v):
        if not v or not v.strip():
            raise ValueError("text must not be empty or whitespace only")
        return v
