"""Consultation lifecycle and one chat turn (start, send message, end, rate)."""
import uuid
from datetime import datetime
from typing import Callable, Iterator

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (Astrologer, BirthProfile, ChatMessage, ChatSummary, Consultation, Rating)
from app.services.ai.gemini import GeminiClient
from app.services.ai.orchestrator import AskRequest, respond
from app.services.astrology.engine import as_utc
from app.services.consultation import billing
from app.services.kundali.service import get_or_create_chart
from app.services.personas.service import request_fields
from app.services.rag.embeddings import EmbeddingProvider
from app.services.wallet.service import InsufficientFunds, get_wallet, post_entry

MAX_MESSAGE_CHARS = 2000


def start(db: Session, user_id: uuid.UUID, astrologer_slug: str, birth_profile_id: uuid.UUID,
          now: datetime | None = None) -> Consultation:
    now = as_utc(now or billing.utcnow())
    a = db.scalar(select(Astrologer).where(Astrologer.slug == astrologer_slug, Astrologer.is_active.is_(True)))
    if not a:
        raise HTTPException(404, "Astrologer not found")
    if a.status != "available":
        raise HTTPException(409, f"{a.name} is currently {a.status}")
    p = db.scalar(select(BirthProfile).where(BirthProfile.id == birth_profile_id, BirthProfile.user_id == user_id,
                                             BirthProfile.deleted_at.is_(None)))
    if not p:
        raise HTTPException(404, "Birth profile not found")
    w = get_wallet(db, user_id)
    db.refresh(w)
    need = get_settings().min_start_seconds
    if w.tokens < get_settings().tokens_per_reply and billing.coverage_seconds(w, a.price_per_minute_paise) < need:
        raise HTTPException(402, "Insufficient balance. Please recharge your wallet to start a consultation.")
    c = Consultation(user_id=user_id, astrologer_id=a.id, birth_profile_id=p.id,
                     rate_paise_per_min=a.price_per_minute_paise, last_activity_at=now)
    db.add(c)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "You already have an active consultation. End it before starting another.")
    return c


def owned(db: Session, user_id: uuid.UUID, consultation_id: uuid.UUID) -> Consultation:
    c = db.scalar(select(Consultation).where(Consultation.id == consultation_id, Consultation.user_id == user_id))
    if not c:
        raise HTTPException(404, "Consultation not found")
    return c


def _history(db: Session, cid: uuid.UUID, before_seq: int) -> list[dict]:
    rows = db.scalars(select(ChatMessage).where(ChatMessage.consultation_id == cid, ChatMessage.seq < before_seq)
                      .order_by(ChatMessage.seq)).all()
    return [{"role": "user" if m.role == "user" else "model", "text": m.content}
            for m in rows if m.role == "user" or m.status == "ok"]


def _next_seq(db: Session, cid: uuid.UUID) -> int:
    return (db.scalar(select(func.max(ChatMessage.seq)).where(ChatMessage.consultation_id == cid)) or 0) + 1


def run_turn(db: Session, llm: GeminiClient, embedder: EmbeddingProvider | None, user_id: uuid.UUID,
             consultation_id: uuid.UUID, text: str, client_msg_id: str | None = None,
             clock: Callable[[], datetime] = billing.utcnow) -> Iterator[dict]:
    """Yields events: ack, meta, delta..., low_balance?, turn_done, ended?. Raises HTTPException before the first event."""
    text = text.strip()
    if not text or len(text) > MAX_MESSAGE_CHARS:
        raise HTTPException(422, f"Message must be 1-{MAX_MESSAGE_CHARS} characters")
    owned(db, user_id, consultation_id)
    now = as_utc(clock())

    # --- phase 1: short transaction. Settle, check coverage, claim the turn, store the user's message.
    c, snap = billing.refresh_state(db, consultation_id, now)
    if c.status == "ended":
        raise HTTPException(409, f"This consultation has ended ({c.end_reason})")
    if client_msg_id:
        dup = db.scalar(select(ChatMessage).where(ChatMessage.consultation_id == c.id,
                                                  ChatMessage.client_msg_id == client_msg_id))
        if dup:  # client retry: replay the stored answer instead of calling the AI (and billing) again
            reply = db.scalar(select(ChatMessage).where(ChatMessage.consultation_id == c.id,
                                                        ChatMessage.seq == dup.seq + 1, ChatMessage.role == "astrologer"))
            yield {"type": "ack", "message_id": str(dup.id), "duplicate": True}
            if reply:
                yield {"type": "delta", "text": reply.content}
            yield {"type": "turn_done", "status": reply.status if reply else "pending", "duplicate": True,
                   **_state(snap)}
            return
    # Tokens pay for replies only once the free minute / wallet balance can no longer cover a chat.
    w = get_wallet(db, user_id)
    db.refresh(w)
    cfg = get_settings()
    covered = billing.coverage_seconds(w, c.rate_paise_per_min) >= cfg.min_start_seconds  # free minute / money
    use_tokens = (c.billing_started_at is None and cfg.tokens_per_reply > 0 and w.tokens >= cfg.tokens_per_reply
                  and not covered)  # the free minute (and any paid balance) is spent first; tokens come after
    if c.billing_started_at is None and not use_tokens and \
            billing.coverage_seconds(w, c.rate_paise_per_min) < cfg.min_start_seconds:
        db.rollback()
        raise HTTPException(402, "Your free tokens are used up. Please recharge your wallet to continue.")
    claimed = db.execute(update(Consultation).where(Consultation.id == c.id, Consultation.turn_pending.is_(False),
                                                    Consultation.status == "active")
                         .values(turn_pending=True, turn_pending_since=now, last_activity_at=now)).rowcount
    if not claimed:
        db.rollback()
        raise HTTPException(409, "Your previous message is still being answered")
    db.refresh(c)
    # pause the clock: time spent waiting for the AI is never billed
    billing.settle(db, c, now)
    c.clock_running_since = None
    seq = _next_seq(db, c.id)
    um = ChatMessage(consultation_id=c.id, seq=seq, role="user", content=text, client_msg_id=client_msg_id)
    db.add(um)
    db.commit()
    yield {"type": "ack", "message_id": str(um.id)}

    # --- phase 2: AI turn, no locks or open transaction held.
    prof = db.get(BirthProfile, c.birth_profile_id)
    chart = get_or_create_chart(db, prof).chart
    astro = db.get(Astrologer, c.astrologer_id)
    summary = db.scalar(select(ChatSummary.summary).where(ChatSummary.consultation_id == c.id, ChatSummary.kind == "rolling")
                        .order_by(ChatSummary.created_at.desc()).limit(1))
    req = AskRequest(question=text, chart=chart, birth_utc=as_utc(prof.birth_datetime_utc), time_accuracy=prof.time_accuracy,
                     history=_history(db, c.id, seq), summary=summary, user_id=user_id, consultation_id=c.id,
                     **request_fields(db, astro))
    result = None
    try:
        for ev in respond(db, llm, embedder, req):
            if ev["type"] == "done":
                result = ev["result"]
            else:
                yield ev
    finally:
        # --- phase 3: always release the turn, even if the client disconnected mid-stream.
        done_at = as_utc(clock())
        c = billing.lock(db, consultation_id)
        ok = result is not None and result.billable and result.status == "ok"
        if result is not None:
            db.add(ChatMessage(consultation_id=c.id, seq=_next_seq(db, c.id), role="astrologer", content=result.text,
                               status=result.status, meta={"model": result.model, "tier": result.tier,
                                                           "input_tokens": result.input_tokens,
                                                           "output_tokens": result.output_tokens,
                                                           "cost_usd": round(result.cost_usd, 6),
                                                           "sources": result.sources, "billable": result.billable}))
            c.ai_cost_usd = float(c.ai_cost_usd or 0) + result.cost_usd
        c.turn_pending, c.turn_pending_since, c.last_activity_at = False, None, done_at
        paid_by_tokens = False
        if ok and use_tokens:
            try:
                post_entry(db, get_wallet(db, user_id).id, "token_use", 0, f"c:{c.id}:tok:{seq}",
                           tokens_delta=-cfg.tokens_per_reply, consultation_id=c.id)
                paid_by_tokens = True
            except InsufficientFunds:
                pass  # lost a race with another spend: fall through to normal billing
        if ok and c.billing_started_at is None and not paid_by_tokens:
            c.billing_started_at = done_at  # first delivered reply (not paid by tokens) starts billing
        if c.billing_started_at is not None and c.status == "active":
            c.clock_running_since = done_at
        db.commit()
    c, snap = billing.refresh_state(db, consultation_id, done_at)
    if snap.low_balance:
        yield {"type": "low_balance", "seconds_left": snap.seconds_left}
    yield {"type": "turn_done", "status": result.status if result else "interrupted",
           "billable": bool(result and result.billable), **_state(snap)}
    if c.status == "ended":
        yield {"type": "ended", "reason": c.end_reason, **_state(snap)}


def _state(s: billing.Snapshot) -> dict:
    return {"seconds_left": s.seconds_left, "charged_paise": s.charged_paise, "balance_paise": s.balance_paise,
            "free_seconds": s.free_seconds, "tokens": s.tokens}


def end_consultation(db: Session, llm: GeminiClient | None, user_id: uuid.UUID, consultation_id: uuid.UUID,
                     reason: str = "user", now: datetime | None = None) -> Consultation:
    owned(db, user_id, consultation_id)
    c = billing.lock(db, consultation_id)
    billing.end(db, c, reason, now)
    if llm is not None:
        from app.services.consultation.summary import final_summary
        final_summary(db, llm, c)
    return c


def rate(db: Session, user_id: uuid.UUID, consultation_id: uuid.UUID, stars: int, comment: str | None) -> Rating:
    c = owned(db, user_id, consultation_id)
    if c.status != "ended":
        raise HTTPException(409, "You can rate a consultation after it has ended")
    r = Rating(consultation_id=c.id, user_id=user_id, astrologer_id=c.astrologer_id, stars=stars, comment=comment)
    db.add(r)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "You have already rated this consultation")
    return r
