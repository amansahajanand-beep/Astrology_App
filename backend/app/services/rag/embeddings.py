"""Embedding provider abstraction + Gemini REST implementation."""
import math
import time
from typing import Protocol

import httpx
from fastapi import HTTPException

from app.core.config import get_settings

BATCH = 100


class EmbeddingError(RuntimeError):
    pass


class EmbeddingProvider(Protocol):
    name: str
    model: str
    dim: int
    price_per_million: float

    def embed(self, texts: list[str], task: str) -> list[list[float]]:
        """task: 'document' or 'query'."""


def _normalize(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class GeminiEmbeddingProvider:
    name = "gemini"

    def __init__(self, api_key: str, model: str, dim: int, price_per_million: float, client: httpx.Client | None = None):
        self.api_key, self.model, self.dim, self.price_per_million = api_key, model, dim, price_per_million
        self.client = client or httpx.Client(timeout=30)

    def embed(self, texts: list[str], task: str) -> list[list[float]]:
        task_type = "RETRIEVAL_QUERY" if task == "query" else "RETRIEVAL_DOCUMENT"
        out: list[list[float]] = []
        for i in range(0, len(texts), BATCH):
            batch = texts[i:i + BATCH]
            body = {"requests": [{
                "model": f"models/{self.model}", "content": {"parts": [{"text": t}]},
                "taskType": task_type, "outputDimensionality": self.dim} for t in batch]}
            data = self._post(f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:batchEmbedContents", body)
            vecs = [e["values"] for e in data.get("embeddings", [])]
            if len(vecs) != len(batch) or any(len(v) != self.dim for v in vecs):
                raise EmbeddingError("Embedding response had unexpected shape")
            # Truncated (<3072) Gemini embeddings are not unit length; normalise for cosine search.
            out.extend(_normalize(v) for v in vecs)
        return out

    def _post(self, url: str, body: dict) -> dict:
        for attempt in range(4):
            try:
                r = self.client.post(url, json=body, headers={"x-goog-api-key": self.api_key})
            except httpx.HTTPError as e:
                if attempt == 3:
                    raise EmbeddingError(f"Embedding request failed: {e}")
            else:
                if r.status_code == 200:
                    return r.json()
                if r.status_code not in (429, 500, 502, 503, 504) or attempt == 3:
                    raise EmbeddingError(f"Embedding API error {r.status_code}")
            time.sleep(2 ** attempt * 0.5)
        raise EmbeddingError("unreachable")


def get_embedding_provider() -> EmbeddingProvider:
    s = get_settings()
    if not s.gemini_api_key:
        raise HTTPException(503, "Embeddings are not configured (GEMINI_API_KEY missing)")
    return GeminiEmbeddingProvider(s.gemini_api_key, s.embedding_model, s.embedding_dim, s.embedding_price_per_million)
