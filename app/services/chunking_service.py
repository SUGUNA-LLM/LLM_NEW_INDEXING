import re
from typing import List

def split_text_into_chunks(text: str, chunk_size: int = 800, overlap: int = 100) -> List[str]:
    """
    Split long text into smaller semantic chunks with overlap.
    Approximates tokens by words (1 token roughly equals 1 word for simplicity 
    given no heavy tokenizer).
    """
    if not text:
        return []

    # Simple word-based splitting to approximate tokens
    words = text.split()
    chunks = []
    
    start = 0
    while start < len(words):
        end = start + chunk_size
        chunk_words = words[start:end]
        chunk_text = " ".join(chunk_words)
        chunks.append(chunk_text)
        
        # Increment by chunk_size - overlap
        start += (chunk_size - overlap)
        
        # If we are near the end, stop
        if start + overlap >= len(words):
            break
            
    return chunks
