from fastapi import HTTPException

from app.core.config import get_settings
from app.services.ai.gemini import GeminiClient
from app.services.rag.embeddings import EmbeddingProvider, get_embedding_provider


def get_llm() -> GeminiClient:
    key = get_settings().gemini_api_key
    if not key:
        raise HTTPException(503, "AI is not configured (GEMINI_API_KEY missing)")
    return GeminiClient(key)


def try_get_embedder() -> EmbeddingProvider | None:
    try:
        return get_embedding_provider()
    except HTTPException:
        return None
