"""Model routing: cheap default, escalate for complex questions or failed validation."""
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import ModelRoute

_HARD = re.compile(r"\b(compare|versus|vs\.?|which (?:is|one)|timing|when exactly|best time|multiple|both|and also|abroad|"
                   r"settle|relocate|remarr|separation|divorce|yoga|dosha|combination|why)\b", re.I)


@dataclass
class RouteDecision:
    tier: str
    score: int
    reasons: list[str]


def complexity(question: str, intents: list[str], history_len: int = 0) -> tuple[int, list[str]]:
    """Transparent heuristic. Thresholds are UNVALIDATED until the model evaluation has been run."""
    score, why = 0, []
    if len(question) > 400:
        score += 2; why.append("long question")
    if len(intents) > 1 and "general" not in intents:
        score += len(intents) - 1; why.append(f"{len(intents)} topics")
    n_hard = len(set(m.lower() for m in _HARD.findall(question)))
    if n_hard:
        score += min(n_hard, 3); why.append(f"{n_hard} complexity cue(s)")
    if question.count("?") >= 3:
        score += 1; why.append("several questions")
    return score, why


def choose_tier(question: str, intents: list[str], escalation_available: bool, persona_tier: str | None = None,
                history_len: int = 0) -> RouteDecision:
    score, why = complexity(question, intents, history_len)
    if persona_tier == "escalation" and escalation_available:
        return RouteDecision("escalation", score, why + ["persona pinned to escalation"])
    if escalation_available and score >= get_settings().escalation_score_threshold:
        return RouteDecision("escalation", score, why)
    return RouteDecision("default", score, why)


def seed_routes(db: Session) -> None:
    """Create missing routes from settings. Existing (admin-edited) routes are never overwritten."""
    s = get_settings()
    wanted = {}
    if s.gemini_model_default:
        wanted["default"] = (s.gemini_model_default, s.gemini_default_price_in, s.gemini_default_price_out)
    if s.gemini_model_escalation:
        wanted["escalation"] = (s.gemini_model_escalation, s.gemini_escalation_price_in, s.gemini_escalation_price_out)
    for tier, (model, pin, pout) in wanted.items():
        if not db.scalar(select(ModelRoute).where(ModelRoute.tier == tier)):
            db.add(ModelRoute(tier=tier, model_id=model, input_price_per_million=pin, output_price_per_million=pout))
    db.commit()


def get_route(db: Session, tier: str) -> ModelRoute | None:
    r = db.scalar(select(ModelRoute).where(ModelRoute.tier == tier, ModelRoute.enabled.is_(True)))
    if r is None and tier == "default":
        seed_routes(db)
        r = db.scalar(select(ModelRoute).where(ModelRoute.tier == tier, ModelRoute.enabled.is_(True)))
    return r


def mark_verified(db: Session, available: set[str]) -> dict[str, bool]:
    out = {}
    for r in db.scalars(select(ModelRoute)):
        ok = r.model_id in available
        r.verified_at = datetime.now(UTC) if ok else None
        out[r.tier] = ok
    db.commit()
    return out
