from sentence_transformers import SentenceTransformer
from typing import List
from functools import lru_cache
from app.core.config import settings
from app.core.logging import logger

class EmbeddingService:
    def __init__(self, model_name: str = settings.EMBEDDING_MODEL_NAME):
        logger.info(f"Loading embedding model: {model_name} (This should only happen once)")
        self.model = SentenceTransformer(model_name)

    def generate_embedding(self, text: str) -> List[float]:
        """
        Generate embedding for a given text.
        """
        if not text:
            return [0.0] * settings.EMBEDDING_DIMENSION
            
        embedding = self.model.encode(text, show_progress_bar=False)
        return embedding.tolist()

    def generate_embeddings(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for a list of texts.
        """
        if not texts:
            return []
            
        embeddings = self.model.encode(texts, show_progress_bar=False)
        return embeddings.tolist()

@lru_cache(maxsize=1)
def get_embedding_service() -> EmbeddingService:
    return EmbeddingService()

# Global instance for backward compatibility with existing code
embedding_service = get_embedding_service()
