import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import Astrologer, ChatMessage, ChatSummary, Consultation, MessageFlag, User
from app.schemas.consultation import FlagIn, MessageIn, RatingIn, StartIn
from app.services.ai.factory import get_llm, try_get_embedder
from app.services.ai.gemini import GeminiClient
from app.services.consultation import billing, chat

router = APIRouter(prefix="/consultations", tags=["consultations"])


def out(db: Session, c: Consultation, snap: billing.Snapshot | None = None) -> dict:
    a = db.get(Astrologer, c.astrologer_id)
    d = {"id": c.id, "status": c.status, "end_reason": c.end_reason,
         "astrologer": {"slug": a.slug, "name": a.name, "is_ai": True},
         "rate_paise_per_min": c.rate_paise_per_min, "billing_started": c.billing_started_at is not None,
         "billing_started_at": c.billing_started_at, "free_seconds_used": c.free_seconds_used,
         "paid_seconds": c.paid_seconds, "charged_paise": c.charged_paise, "created_at": c.created_at,
         "ended_at": c.ended_at}
    if snap:
        d |= {"seconds_left": snap.seconds_left, "balance_paise": snap.balance_paise, "free_seconds": snap.free_seconds, "tokens": snap.tokens}
    return d


@router.post("", status_code=201)
def start(data: StartIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = chat.start(db, user.id, data.astrologer_slug, data.birth_profile_id)
    c, snap = billing.refresh_state(db, c.id)
    return out(db, c, snap)


@router.get("")
def history(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
            user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Consultation).where(Consultation.user_id == user.id)
                      .order_by(Consultation.created_at.desc()).limit(size).offset((page - 1) * size)).all()
    return [out(db, c) for c in rows]


@router.get("/{consultation_id}")
def detail(consultation_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    chat.owned(db, user.id, consultation_id)
    c, snap = billing.refresh_state(db, consultation_id)
    msgs = db.scalars(select(ChatMessage).where(ChatMessage.consultation_id == c.id).order_by(ChatMessage.seq)).all()
    summary = db.scalar(select(ChatSummary.summary).where(ChatSummary.consultation_id == c.id, ChatSummary.kind == "final"))
    return out(db, c, snap) | {"summary": summary, "messages": [
        {"seq": m.seq, "role": m.role, "content": m.content, "status": m.status, "created_at": m.created_at} for m in msgs]}


@router.post("/{consultation_id}/messages")
def send_message(consultation_id: uuid.UUID, data: MessageIn, user: User = Depends(get_current_user),
                 db: Session = Depends(get_db), llm: GeminiClient = Depends(get_llm)):
    """Server-sent events stream of one validated AI answer. Same events as the WebSocket."""
    gen = chat.run_turn(db, llm, try_get_embedder(), user.id, consultation_id, data.text, data.client_msg_id)
    first = next(gen)  # raises HTTPException (402/409/422...) before any streaming starts

    def events():
        yield f"data: {json.dumps(first, default=str)}\n\n"
        for ev in gen:
            yield f"data: {json.dumps(ev, default=str)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@router.post("/{consultation_id}/end")
def end(consultation_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        llm = get_llm()
    except Exception:
        llm = None  # ending must always work, even if AI is unavailable (no summary then)
    c = chat.end_consultation(db, llm, user.id, consultation_id, "user")
    return out(db, c, billing._snapshot(db, c))


@router.post("/{consultation_id}/rating", status_code=201)
def rate(consultation_id: uuid.UUID, data: RatingIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = chat.rate(db, user.id, consultation_id, data.stars, data.comment)
    return {"stars": r.stars, "comment": r.comment}


@router.post("/{consultation_id}/messages/{seq}/flag", status_code=201)
def flag_reply(consultation_id: uuid.UUID, seq: int, data: FlagIn, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    """Report an AI reply for staff review. Only the consultation's owner can flag, and only astrologer replies."""
    chat.owned(db, user.id, consultation_id)
    m = db.scalar(select(ChatMessage).where(ChatMessage.consultation_id == consultation_id, ChatMessage.seq == seq))
    if not m or m.role != "astrologer":
        raise HTTPException(404, "Reply not found")
    f = MessageFlag(message_id=m.id, consultation_id=consultation_id, user_id=user.id, reason=data.reason, comment=data.comment)
    try:
        db.add(f)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "You have already reported this reply")
    return {"id": f.id, "status": f.status}
