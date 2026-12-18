"""Embeds approved chunks once per (chunk version, model, dimensions)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import KnowledgeChunk, KnowledgeEmbedding, KnowledgeSource
from app.models.knowledge import LICENSE_USABLE
from app.services.ai.usage import estimate_tokens, record_usage
from app.services.rag.embeddings import EmbeddingProvider


def embedding_text(c: KnowledgeChunk) -> str:
    parts = [c.section_heading or "", c.text]
    if c.interpretation:
        parts.append(f"Interpretation: {c.interpretation}")
    return "\n".join(p for p in parts if p)


def pending_chunks(db: Session, provider: EmbeddingProvider, limit: int) -> list[KnowledgeChunk]:
    """Approved, licensed chunks with no up-to-date embedding for this model/dimension."""
    q = (select(KnowledgeChunk)
         .join(KnowledgeSource, KnowledgeSource.id == KnowledgeChunk.source_id)
         .outerjoin(KnowledgeEmbedding, (KnowledgeEmbedding.chunk_id == KnowledgeChunk.id)
                    & (KnowledgeEmbedding.model == provider.model) & (KnowledgeEmbedding.dimensions == provider.dim))
         .where(KnowledgeChunk.review_status == "approved", KnowledgeSource.license_status.in_(LICENSE_USABLE),
                (KnowledgeEmbedding.id.is_(None)) | (KnowledgeEmbedding.chunk_version != KnowledgeChunk.version))
         .limit(limit))
    return list(db.scalars(q))


def index_pending(db: Session, provider: EmbeddingProvider, limit: int = 500) -> int:
    chunks = pending_chunks(db, provider, limit)
    if not chunks:
        return 0
    texts = [embedding_text(c) for c in chunks]
    vectors = provider.embed(texts, "document")
    for c, v in zip(chunks, vectors):
        row = db.scalar(select(KnowledgeEmbedding).where(
            KnowledgeEmbedding.chunk_id == c.id, KnowledgeEmbedding.model == provider.model,
            KnowledgeEmbedding.dimensions == provider.dim))
        if row:
            row.embedding, row.chunk_version = v, c.version
        else:
            db.add(KnowledgeEmbedding(chunk_id=c.id, chunk_version=c.version, model=provider.model,
                                      dimensions=provider.dim, embedding=v))
    record_usage(db, kind="embedding", provider=provider.name, model=provider.model,
                 input_tokens=sum(estimate_tokens(t) for t in texts), estimated=True,
                 price_in_per_million=provider.price_per_million, purpose="index")
    db.commit()
    return len(chunks)
