import uuid

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.models import RetrievalLog, User
from app.services.rag.context import build_context
from app.services.rag.embeddings import EmbeddingError, EmbeddingProvider, get_embedding_provider
from app.services.rag.evaluation import evaluate
from app.services.rag.indexer import index_pending
from app.services.rag.retrieval import retrieve
from fastapi import HTTPException

router = APIRouter(prefix="/admin/knowledge", tags=["admin-rag"])


class SearchIn(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    k: int = Field(default=6, ge=1, le=20)
    preferred_topics: list[str] = []
    language: str | None = None
    tradition: str | None = None


class EvalCase(BaseModel):
    query: str
    relevant: list[uuid.UUID]


class EvalIn(BaseModel):
    cases: list[EvalCase] = Field(min_length=1, max_length=500)
    k: int = Field(default=5, ge=1, le=20)


def _wrap(fn):
    try:
        return fn()
    except EmbeddingError as e:
        raise HTTPException(502, str(e))


@router.post("/reindex")
def reindex(limit: int = Query(500, ge=1, le=2000), _: User = Depends(require_admin), db: Session = Depends(get_db),
            provider: EmbeddingProvider = Depends(get_embedding_provider)):
    """Embed approved chunks that have no up-to-date embedding."""
    return {"indexed": _wrap(lambda: index_pending(db, provider, limit))}


@router.post("/search")
def search(data: SearchIn, admin: User = Depends(require_admin), db: Session = Depends(get_db),
           provider: EmbeddingProvider = Depends(get_embedding_provider)):
    """Try retrieval exactly as a consultation would, including the context block sent to the model."""
    res = _wrap(lambda: retrieve(db, provider, data.query, k=data.k, preferred_topics=data.preferred_topics,
                                 language=data.language, tradition=data.tradition, user_id=admin.id))
    ctx, used = build_context(res)
    return {"results": [{**{k: v for k, v in r.__dict__.items() if k != "text"}, "text": r.text} for r in res],
            "context": ctx, "included": len(used)}


@router.post("/evaluate")
def run_eval(data: EvalIn, _: User = Depends(require_admin), db: Session = Depends(get_db),
             provider: EmbeddingProvider = Depends(get_embedding_provider)):
    return _wrap(lambda: evaluate(db, provider, [c.model_dump(mode="json") for c in data.cases], k=data.k))


@router.get("/retrieval-logs")
def logs(page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=200), _: User = Depends(require_admin),
         db: Session = Depends(get_db)):
    rows = db.scalars(select(RetrievalLog).order_by(RetrievalLog.created_at.desc())
                      .limit(size).offset((page - 1) * size)).all()
    return [{"id": r.id, "query": r.query_text, "filters": r.filters, "results": r.results,
             "cache_hit": r.cache_hit, "latency_ms": r.latency_ms, "created_at": r.created_at} for r in rows]
