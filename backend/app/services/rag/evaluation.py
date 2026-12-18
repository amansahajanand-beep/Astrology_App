"""Retrieval quality metrics over a labelled set: [{"query": str, "relevant": [chunk_id, ...]}]."""
import uuid

from sqlalchemy.orm import Session

from app.services.rag.embeddings import EmbeddingProvider
from app.services.rag.retrieval import retrieve


def evaluate(db: Session, provider: EmbeddingProvider, cases: list[dict], k: int = 5, **kw) -> dict:
    hits = recall_sum = rr_sum = 0.0
    per_case = []
    for case in cases:
        rel = {uuid.UUID(str(x)) for x in case["relevant"]}
        got = [r.chunk_id for r in retrieve(db, provider, case["query"], k=k, log=False, **kw)]
        found = [i for i, cid in enumerate(got, 1) if cid in rel]
        hit = bool(found)
        recall = len(rel & set(got)) / len(rel) if rel else 0.0
        rr = 1 / found[0] if found else 0.0
        hits += hit; recall_sum += recall; rr_sum += rr
        per_case.append({"query": case["query"], "hit": hit, "recall": round(recall, 3), "rr": round(rr, 3)})
    n = len(cases) or 1
    return {"k": k, "cases": len(cases), "hit_rate": round(hits / n, 4), f"recall@{k}": round(recall_sum / n, 4),
            "mrr": round(rr_sum / n, 4), "per_case": per_case}
