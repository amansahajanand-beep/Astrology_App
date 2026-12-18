"""AI usage / cost recording. Used by embeddings now and by generation in Phase 6."""
import uuid

from sqlalchemy.orm import Session

from app.models import AiUsageEvent


def estimate_tokens(text: str) -> int:
    """Rough (~4 chars/token). Only used when the provider does not report usage; flagged as estimated."""
    return max(1, len(text) // 4)


def record_usage(db: Session, *, kind: str, provider: str, model: str, input_tokens: int, output_tokens: int = 0,
                 price_in_per_million: float = 0.0, price_out_per_million: float = 0.0, estimated: bool = False,
                 user_id: uuid.UUID | None = None, consultation_id: uuid.UUID | None = None,
                 purpose: str | None = None) -> AiUsageEvent:
    cost = (input_tokens * price_in_per_million + output_tokens * price_out_per_million) / 1_000_000
    ev = AiUsageEvent(kind=kind, provider=provider, model=model, input_tokens=input_tokens,
                      output_tokens=output_tokens, tokens_estimated=estimated, cost_usd=round(cost, 6),
                      user_id=user_id, consultation_id=consultation_id, purpose=purpose)
    db.add(ev)
    return ev
