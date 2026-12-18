import re
import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Astrologer, AstrologerPrompt, PersonaSettings
from app.services.knowledge.taxonomy import TOPICS

DEFAULT_DISCLOSURE = ("I am an AI astrologer, not a human. My readings combine your birth chart, calculated by "
                      "software, with a reviewed Vedic astrology knowledge base. Astrology offers perspective, not "
                      "certainty, and is not a substitute for professional medical, legal or financial advice.")
_HUMAN_CLAIM = re.compile(r"(human astrologer|real person|i am (a )?human|years of (real )?experience|i('ve| have) been practi[cs]ing|"
                          r"my (clients|students|family)|pandit ji from)", re.I)
_PAYMENT_PUSH = re.compile(r"(pay|buy|purchase|recharge) (more|now|extra)|upsell|premium report", re.I)
STATUSES = ("available", "busy", "offline")


def check_disclosure(text: str) -> None:
    if not re.search(r"\bAI\b", text) or len(text) < 40:
        raise HTTPException(422, "ai_disclosure must clearly state that this persona is an AI (min 40 chars)")


def check_instructions(text: str) -> None:
    if _HUMAN_CLAIM.search(text):
        raise HTTPException(422, "Persona instructions must not present the persona as a human or invent a human background")
    if _PAYMENT_PUSH.search(text):
        raise HTTPException(422, "Persona instructions must not pressure users to pay or recharge")


def check_topics(topics: list[str]) -> None:
    bad = [t for t in topics if t not in TOPICS]
    if bad:
        raise HTTPException(422, f"Unknown knowledge topics: {bad}")


def active_instructions(db: Session, astrologer_id: uuid.UUID) -> str | None:
    return db.scalar(select(AstrologerPrompt.instructions).where(
        AstrologerPrompt.astrologer_id == astrologer_id, AstrologerPrompt.is_active.is_(True)))


def add_prompt_version(db: Session, astrologer_id: uuid.UUID, instructions: str, by: uuid.UUID | None) -> int:
    check_instructions(instructions)
    rows = db.scalars(select(AstrologerPrompt).where(AstrologerPrompt.astrologer_id == astrologer_id)).all()
    for r in rows:
        r.is_active = False
    v = max((r.version for r in rows), default=0) + 1
    db.add(AstrologerPrompt(astrologer_id=astrologer_id, version=v, instructions=instructions, is_active=True, created_by=by))
    return v


def request_fields(db: Session, a: Astrologer) -> dict:
    """Fields for AskRequest: persona identity block, retrieval topics, pinned tier, default language."""
    st = db.get(PersonaSettings, a.id)
    body = active_instructions(db, a.id) or ""
    identity = (f"You are {a.name}, an AI astrologer specialising in {', '.join(a.specializations) or a.title}. "
                f"You are an AI and must say so if asked.\n{body}").strip()
    return {"persona_instructions": identity, "persona_topics": list(st.preferred_topics) if st else [],
            "persona_tier": st.model_tier if st else None}
