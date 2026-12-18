"""Hybrid retrieval: vector similarity + keyword search, fused with Reciprocal Rank Fusion.

Only approved chunks from sources with a usable licence are ever returned. PostgreSQL uses pgvector
and full-text search; other dialects (SQLite for tests/dev) use a slower Python fallback with
identical semantics.
"""
import hashlib
import math
import re
import time
import uuid
from dataclasses import asdict, dataclass

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import KnowledgeChunk, KnowledgeEmbedding, KnowledgeSource, RetrievalLog
from app.models.knowledge import LICENSE_USABLE
from app.services.ai.usage import estimate_tokens, record_usage
from app.services.rag.cache import query_embedding_cache, retrieval_cache
from app.services.rag.embeddings import EmbeddingProvider

RRF_K = 60
CANDIDATES = 20
TOPIC_BOOST = 1.25
_WORD = re.compile(r"\w{3,}", re.UNICODE)
_STOP = {"the", "and", "for", "with", "what", "when", "will", "how", "are", "was", "does", "this", "that",
         "have", "has", "can", "you", "your", "about", "into", "from", "who", "why", "which", "there"}
_INJECTION = re.compile(
    r"(ignore\s+(all\s+|any\s+)?(previous|prior|above)\s+(instructions|prompts?)|disregard\s+(the\s+)?(system|previous)|"
    r"you\s+are\s+now\b|system\s+prompt|reveal\s+your\s+(instructions|prompt)|</?\s*(system|assistant|knowledge_excerpt)\b)", re.I)


@dataclass
class Retrieved:
    chunk_id: uuid.UUID
    text: str
    score: float
    topic: str
    tradition: str
    language: str
    source_title: str
    source_edition: str | None
    source_reference: str | None
    section_heading: str | None
    interpretation: str | None
    applicability_conditions: str | None
    vec_rank: int | None = None
    kw_rank: int | None = None


def tokens(q: str) -> list[str]:
    seen, out = set(), []
    for w in _WORD.findall(q.lower()):
        if w not in _STOP and w not in seen:
            seen.add(w)
            out.append(w)
    return out[:12]


def looks_injected(s: str) -> bool:
    return bool(_INJECTION.search(s))


def _cosine(a: list[float], b: list[float]) -> float:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0


def rrf(vec_ids: list, kw_ids: list, k: int = RRF_K) -> dict:
    scores: dict = {}
    for ids in (vec_ids, kw_ids):
        for rank, cid in enumerate(ids, 1):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
    return scores


# ---------------- candidate generation ----------------
def _base_filters(language, tradition):
    conds = [KnowledgeChunk.review_status == "approved", KnowledgeSource.license_status.in_(LICENSE_USABLE)]
    if language:
        conds.append(KnowledgeChunk.language == language)
    if tradition:
        conds.append(KnowledgeChunk.tradition == tradition)
    return conds


def _pg_where(language, tradition) -> tuple[str, dict]:
    w = "c.review_status='approved' AND s.license_status IN ('permitted','public_domain_verified')"
    p: dict = {}
    if language:
        w += " AND c.language=:lang"; p["lang"] = language
    if tradition:
        w += " AND c.tradition=:trad"; p["trad"] = tradition
    return w, p


def _vector_candidates(db: Session, qvec: list[float], provider: EmbeddingProvider, language, tradition) -> list[uuid.UUID]:
    if db.bind.dialect.name == "postgresql":
        w, p = _pg_where(language, tradition)
        # {w} comes from _pg_where(): constant fragments only; every value is a bound parameter.
        sql = f"""
            SELECT e.chunk_id FROM knowledge_embeddings e
            JOIN knowledge_chunks c ON c.id = e.chunk_id AND e.chunk_version = c.version
            JOIN knowledge_sources s ON s.id = c.source_id
            WHERE e.model=:m AND e.dimensions=:d AND {w}
            ORDER BY e.embedding <=> CAST(:q AS vector) LIMIT :n"""  # nosec B608
        rows = db.execute(text(sql),
            {"m": provider.model, "d": provider.dim, "q": "[" + ",".join(map(str, qvec)) + "]", "n": CANDIDATES, **p})
        return [r[0] for r in rows]
    q = (select(KnowledgeEmbedding.chunk_id, KnowledgeEmbedding.embedding)
         .join(KnowledgeChunk, (KnowledgeChunk.id == KnowledgeEmbedding.chunk_id)
               & (KnowledgeEmbedding.chunk_version == KnowledgeChunk.version))
         .join(KnowledgeSource, KnowledgeSource.id == KnowledgeChunk.source_id)
         .where(KnowledgeEmbedding.model == provider.model, KnowledgeEmbedding.dimensions == provider.dim,
                *_base_filters(language, tradition)))
    scored = sorted(((_cosine(qvec, e), cid) for cid, e in db.execute(q)), reverse=True)
    return [cid for _, cid in scored[:CANDIDATES]]


def _keyword_candidates(db: Session, query: str, language, tradition) -> list[uuid.UUID]:
    toks = tokens(query)
    if not toks:
        return []
    if db.bind.dialect.name == "postgresql":
        w, p = _pg_where(language, tradition)
        doc = "to_tsvector('english', c.text || ' ' || coalesce(c.interpretation, ''))"
        sql = f"""
            SELECT c.id FROM knowledge_chunks c JOIN knowledge_sources s ON s.id = c.source_id
            WHERE {w} AND {doc} @@ to_tsquery('english', :tsq)
            ORDER BY ts_rank_cd({doc}, to_tsquery('english', :tsq)) DESC LIMIT :n"""  # nosec B608
        rows = db.execute(text(sql),
            {"tsq": " | ".join(toks), "n": CANDIDATES, **p})  # tokens are \w-only: safe in tsquery
        return [r[0] for r in rows]
    rows = db.execute(select(KnowledgeChunk.id, KnowledgeChunk.text, KnowledgeChunk.interpretation)
                      .join(KnowledgeSource, KnowledgeSource.id == KnowledgeChunk.source_id)
                      .where(*_base_filters(language, tradition)))
    scored = []
    for cid, t, interp in rows:
        words = set(_WORD.findall(f"{t} {interp or ''}".lower()))
        hit = sum(1 for tok in toks if tok in words)
        if hit:
            scored.append((hit, str(cid), cid))
    scored.sort(reverse=True)
    return [cid for _, _, cid in scored[:CANDIDATES]]


# ---------------- public API ----------------
def retrieve(db: Session, provider: EmbeddingProvider, query: str, *, k: int = 6,
             preferred_topics: list[str] | None = None, language: str | None = None,
             tradition: str | None = None, user_id: uuid.UUID | None = None,
             consultation_id: uuid.UUID | None = None, log: bool = True) -> list[Retrieved]:
    t0 = time.perf_counter()
    topics = sorted(preferred_topics or [])
    key = hashlib.sha256(f"{query}|{k}|{topics}|{language}|{tradition}|{provider.model}|{provider.dim}".encode()).hexdigest()
    cached = retrieval_cache.get(key)
    if cached is not None:
        _log(db, log, query, user_id, consultation_id, cached, True, t0, language, tradition, topics)
        return cached

    ekey = f"{provider.model}|{provider.dim}|{query}"
    qvec = query_embedding_cache.get(ekey)
    if qvec is None:
        qvec = provider.embed([query], "query")[0]
        query_embedding_cache.set(ekey, qvec)
        record_usage(db, kind="embedding", provider=provider.name, model=provider.model,
                     input_tokens=estimate_tokens(query), estimated=True,
                     price_in_per_million=provider.price_per_million, user_id=user_id,
                     consultation_id=consultation_id, purpose="query")

    vec_ids = _vector_candidates(db, qvec, provider, language, tradition)
    kw_ids = _keyword_candidates(db, query, language, tradition)
    scores = rrf(vec_ids, kw_ids)
    if not scores:
        _log(db, log, query, user_id, consultation_id, [], False, t0, language, tradition, topics)
        return []
    rows = db.execute(select(KnowledgeChunk, KnowledgeSource).join(KnowledgeSource, KnowledgeSource.id == KnowledgeChunk.source_id)
                      .where(KnowledgeChunk.id.in_(list(scores)))).all()
    out: list[Retrieved] = []
    for c, s in rows:
        if looks_injected(c.text) or looks_injected(c.interpretation or ""):
            continue  # defence in depth: never feed instruction-like excerpts to the model
        sc = scores[c.id] * (TOPIC_BOOST if c.topic in topics else 1.0)
        out.append(Retrieved(
            chunk_id=c.id, text=c.text, score=sc, topic=c.topic, tradition=c.tradition, language=c.language,
            source_title=s.title, source_edition=s.edition, source_reference=c.source_reference,
            section_heading=c.section_heading, interpretation=c.interpretation,
            applicability_conditions=c.applicability_conditions,
            vec_rank=vec_ids.index(c.id) + 1 if c.id in vec_ids else None,
            kw_rank=kw_ids.index(c.id) + 1 if c.id in kw_ids else None))
    out.sort(key=lambda r: (-r.score, str(r.chunk_id)))
    out = out[:k]
    retrieval_cache.set(key, out)
    _log(db, log, query, user_id, consultation_id, out, False, t0, language, tradition, topics)
    return out


def _log(db, enabled, query, user_id, consultation_id, results, hit, t0, language, tradition, topics):
    if not enabled:
        return
    db.add(RetrievalLog(
        user_id=user_id, consultation_id=consultation_id, query_text=query[:500], cache_hit=hit,
        filters={"language": language, "tradition": tradition, "preferred_topics": topics},
        results=[{"chunk_id": str(r.chunk_id), "rank": i + 1, "score": round(r.score, 5),
                  "vec_rank": r.vec_rank, "kw_rank": r.kw_rank} for i, r in enumerate(results)],
        latency_ms=int((time.perf_counter() - t0) * 1000)))
    db.commit()
