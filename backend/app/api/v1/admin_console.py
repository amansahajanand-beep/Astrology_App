"""Admin console: dashboard, users, consultations, flagged replies, AI cost analytics, audit log.

Every endpoint is permission-gated (see api/deps.py ROLE_PERMISSIONS). Reading sensitive data (birth details,
transcripts) is itself written to the audit log.
"""
import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import has_permission, require_permission
from app.core.database import get_db
from app.models import (Astrologer, AuditLog, AiUsageEvent, BirthProfile, ChatMessage, Consultation, MessageFlag, Payment,
                        Refund, Report, User, UserSession, Wallet)
from app.services.consultation import billing
from app.services.knowledge.service import audit

router = APIRouter(prefix="/admin", tags=["admin-console"])
ROLES = ("user", "support", "reviewer", "admin")


def _since(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


def _n(v) -> int:
    return int(v or 0)


# ------------------------------------------------------------------ dashboard
@router.get("/dashboard")
def dashboard(days: int = Query(30, ge=1, le=365), _: User = Depends(require_permission("dashboard.read")),
              db: Session = Depends(get_db)):
    since = _since(days)
    count = lambda q: _n(db.scalar(q))
    users_total = count(select(func.count()).select_from(User).where(User.role == "user"))
    customers = select(User.id).where(User.role == "user")
    signed_in = set(db.scalars(select(UserSession.user_id).where(
        UserSession.created_at >= since, UserSession.user_id.in_(customers)).distinct()))
    chatted = set(db.scalars(select(Consultation.user_id).where(
        Consultation.created_at >= since, Consultation.user_id.in_(customers)).distinct()))
    cash_in = count(select(func.sum(Payment.amount_paise)).where(Payment.status.in_(("captured", "partially_refunded", "refunded"))))
    cash_in_w = count(select(func.sum(Payment.amount_paise)).where(
        Payment.status.in_(("captured", "partially_refunded", "refunded")), Payment.created_at >= since))
    refunded_w = count(select(func.sum(Refund.amount_paise)).where(Refund.status == "processed", Refund.created_at >= since))
    consult_rev = count(select(func.sum(Consultation.charged_paise)).where(Consultation.created_at >= since))
    report_rev = count(select(func.sum(Report.price_paise)).where(Report.created_at >= since))
    ai_cost = float(db.scalar(select(func.sum(AiUsageEvent.cost_usd)).where(AiUsageEvent.created_at >= since)) or 0)
    popular = db.execute(
        select(Astrologer.name, func.count(Consultation.id), func.sum(Consultation.charged_paise))
        .join(Consultation, Consultation.astrologer_id == Astrologer.id).where(Consultation.created_at >= since)
        .group_by(Astrologer.name).order_by(func.count(Consultation.id).desc()).limit(10)).all()
    return {
        "window_days": days,
        "users": {"total": users_total, "active_in_window": len(signed_in | chatted)},
        "consultations": {
            "in_window": count(select(func.count()).select_from(Consultation).where(Consultation.created_at >= since)),
            "active_now": count(select(func.count()).select_from(Consultation).where(Consultation.status == "active")),
            "total": count(select(func.count()).select_from(Consultation)),
        },
        "money_paise": {
            "recognised_revenue_in_window": consult_rev + report_rev, "consultation_revenue": consult_rev,
            "report_revenue": report_rev, "cash_received_in_window": cash_in_w, "refunds_in_window": refunded_w,
            "cash_received_all_time": cash_in,
            "wallet_liability": count(select(func.sum(Wallet.balance_paise)).join(User, User.id == Wallet.user_id).where(User.role == "user")),
            "shortfall_absorbed": count(select(func.sum(Consultation.shortfall_paise))),
        },
        "free_trial_seconds_outstanding": count(select(func.sum(Wallet.free_seconds)).join(User, User.id == Wallet.user_id).where(User.role == "user")),
        "ai_cost_usd_in_window": round(ai_cost, 4),
        "popular_personas": [{"name": n, "consultations": c, "charged_paise": _n(r)} for n, c, r in popular],
        "open_flags": count(select(func.count()).select_from(MessageFlag).where(MessageFlag.status == "open")),
        "definitions": {
            "recognised_revenue": "money actually consumed from wallets (consultation charges + report purchases)",
            "wallet_liability": "prepaid balances users could still spend or ask to be refunded",
            "active_users": "users who signed in or started a consultation in the window (staff accounts excluded from customer counts and wallet totals)"},
    }


# ------------------------------------------------------------------ users
def _user_row(u: User) -> dict:
    return {"id": u.id, "full_name": u.full_name, "email": u.email, "phone": u.phone, "role": u.role,
            "is_active": u.is_active, "created_at": u.created_at}


@router.get("/users")
def list_users(q: str | None = None, role: str | None = None, page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=100),
               _: User = Depends(require_permission("users.read")), db: Session = Depends(get_db)):
    st = select(User).order_by(User.created_at.desc())
    if q:
        like = f"%{q.strip()}%"
        st = st.where(or_(User.email.ilike(like), User.phone.ilike(like), User.full_name.ilike(like)))
    if role:
        st = st.where(User.role == role)
    return [_user_row(u) for u in db.scalars(st.limit(size).offset((page - 1) * size))]


@router.get("/users/{user_id}")
def get_user(user_id: uuid.UUID, _: User = Depends(require_permission("users.read")), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    w = db.scalar(select(Wallet).where(Wallet.user_id == u.id))
    cons = db.scalars(select(Consultation).where(Consultation.user_id == u.id).order_by(Consultation.created_at.desc()).limit(20)).all()
    names = {a.id: a.name for a in db.scalars(select(Astrologer))}
    return {**_user_row(u), "wallet": {"balance_paise": w.balance_paise if w else 0, "free_seconds": w.free_seconds if w else 0},
            "birth_profile_count": _n(db.scalar(select(func.count()).select_from(BirthProfile).where(
                BirthProfile.user_id == u.id, BirthProfile.deleted_at.is_(None)))),
            "consultations": [{"id": c.id, "astrologer": names.get(c.astrologer_id), "status": c.status, "charged_paise": c.charged_paise,
                               "created_at": c.created_at} for c in cons]}


@router.get("/users/{user_id}/birth-profiles")
def user_birth_profiles(user_id: uuid.UUID, admin: User = Depends(require_permission("users.birth_data")),
                        db: Session = Depends(get_db)):
    """Restricted: birth data is sensitive personal data. Each read is audited."""
    if not db.get(User, user_id):
        raise HTTPException(404, "User not found")
    rows = db.scalars(select(BirthProfile).where(BirthProfile.user_id == user_id, BirthProfile.deleted_at.is_(None))).all()
    audit(db, admin, "user.view_birth_data", "user", user_id, count=len(rows))
    db.commit()
    return [{"id": p.id, "name": p.name, "date_of_birth": p.date_of_birth, "time_of_birth": str(p.time_of_birth),
             "place_name": p.place_name, "timezone": p.timezone} for p in rows]


class UserPatch(BaseModel):
    is_active: bool | None = None
    role: Literal["user", "support", "reviewer", "admin"] | None = None
    reason: str = Field(min_length=5, max_length=300)


@router.patch("/users/{user_id}")
def patch_user(user_id: uuid.UUID, data: UserPatch, admin: User = Depends(require_permission("users.manage")),
               db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    if u.id == admin.id:
        raise HTTPException(422, "You cannot change your own role or status")
    changes = {}
    if data.role is not None and data.role != u.role:
        changes["role"] = [u.role, data.role]
        u.role = data.role
    if data.is_active is not None and data.is_active != u.is_active:
        changes["is_active"] = [u.is_active, data.is_active]
        u.is_active = data.is_active
        if not data.is_active:  # a disabled account must lose its sessions immediately
            for s in db.scalars(select(UserSession).where(UserSession.user_id == u.id, UserSession.revoked_at.is_(None))):
                s.revoked_at = datetime.now(UTC)
    if not changes:
        return _user_row(u)
    audit(db, admin, "user.update", "user", u.id, changes=changes, reason=data.reason)
    db.commit()
    return _user_row(u)


# ------------------------------------------------------------------ consultations
def _consult_row(c: Consultation, names: dict, users: dict) -> dict:
    return {"id": c.id, "user_id": c.user_id, "user": users.get(c.user_id), "astrologer": names.get(c.astrologer_id),
            "status": c.status, "end_reason": c.end_reason, "rate_paise_per_min": c.rate_paise_per_min,
            "free_seconds_used": c.free_seconds_used, "paid_seconds": c.paid_seconds, "charged_paise": c.charged_paise,
            "shortfall_paise": c.shortfall_paise, "ai_cost_usd": float(c.ai_cost_usd or 0), "created_at": c.created_at,
            "ended_at": c.ended_at}


@router.get("/consultations")
def list_consultations(status: str | None = None, user_id: uuid.UUID | None = None, astrologer_id: uuid.UUID | None = None,
                       page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=100),
                       _: User = Depends(require_permission("consultations.read")), db: Session = Depends(get_db)):
    st = select(Consultation).order_by(Consultation.created_at.desc())
    for col, val in ((Consultation.status, status), (Consultation.user_id, user_id), (Consultation.astrologer_id, astrologer_id)):
        if val is not None:
            st = st.where(col == val)
    rows = db.scalars(st.limit(size).offset((page - 1) * size)).all()
    names = {a.id: a.name for a in db.scalars(select(Astrologer))}
    users = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_({c.user_id for c in rows})))}
    return [_consult_row(c, names, users) for c in rows]


@router.get("/consultations/{cid}")
def get_consultation(cid: uuid.UUID, include_transcript: bool = False, admin: User = Depends(require_permission("consultations.read")),
                     db: Session = Depends(get_db)):
    c = db.get(Consultation, cid)
    if not c:
        raise HTTPException(404, "Consultation not found")
    names = {a.id: a.name for a in db.scalars(select(Astrologer))}
    u = db.get(User, c.user_id)
    out = _consult_row(c, names, {c.user_id: u.full_name if u else None})
    if include_transcript:
        if not has_permission(admin, "consultations.transcript"):
            raise HTTPException(403, "You do not have permission to read transcripts")
        msgs = db.scalars(select(ChatMessage).where(ChatMessage.consultation_id == cid).order_by(ChatMessage.seq)).all()
        audit(db, admin, "consultation.view_transcript", "consultation", cid, messages=len(msgs))
        db.commit()
        out["messages"] = [{"id": m.id, "seq": m.seq, "role": m.role, "content": m.content, "status": m.status,
                            "meta": m.meta if m.role == "astrologer" else None, "created_at": m.created_at} for m in msgs]
    return out


@router.post("/consultations/{cid}/end")
def force_end(cid: uuid.UUID, admin: User = Depends(require_permission("consultations.end")), db: Session = Depends(get_db)):
    """Stop a live consultation and bill exactly what was used so far (never more)."""
    if not db.get(Consultation, cid):
        raise HTTPException(404, "Consultation not found")
    c = billing.lock(db, cid)
    was = c.status
    billing.end(db, c, "admin")
    if was == "active":
        audit(db, admin, "consultation.force_end", "consultation", cid, charged_paise=c.charged_paise)
        db.commit()
    return _consult_row(c, {}, {})


# ------------------------------------------------------------------ flagged replies
@router.get("/flags")
def list_flags(status: Literal["open", "actioned", "dismissed"] | None = "open", page: int = Query(1, ge=1),
               size: int = Query(25, ge=1, le=100), _: User = Depends(require_permission("flags.review")),
               db: Session = Depends(get_db)):
    st = select(MessageFlag, ChatMessage).join(ChatMessage, ChatMessage.id == MessageFlag.message_id).order_by(MessageFlag.created_at.desc())
    if status:
        st = st.where(MessageFlag.status == status)
    return [{"id": f.id, "consultation_id": f.consultation_id, "reason": f.reason, "comment": f.comment, "status": f.status,
             "created_at": f.created_at, "review_note": f.review_note, "reply": m.content, "model": (m.meta or {}).get("model"),
             "sources": (m.meta or {}).get("sources")}
            for f, m in db.execute(st.limit(size).offset((page - 1) * size)).all()]


class FlagReview(BaseModel):
    status: Literal["actioned", "dismissed"]
    note: str = Field(min_length=3, max_length=1000)


@router.post("/flags/{flag_id}/review")
def review_flag(flag_id: uuid.UUID, data: FlagReview, admin: User = Depends(require_permission("flags.review")),
                db: Session = Depends(get_db)):
    f = db.get(MessageFlag, flag_id)
    if not f:
        raise HTTPException(404, "Flag not found")
    if f.status != "open":
        raise HTTPException(409, "This flag has already been reviewed")
    f.status, f.review_note, f.reviewed_by, f.reviewed_at = data.status, data.note, admin.id, datetime.now(UTC)
    audit(db, admin, "flag.review", "message_flag", f.id, status=data.status)
    db.commit()
    return {"id": f.id, "status": f.status}


# ------------------------------------------------------------------ AI cost analytics
@router.get("/analytics/ai")
def ai_analytics(days: int = Query(30, ge=1, le=365), _: User = Depends(require_permission("analytics.read")),
                 db: Session = Depends(get_db)):
    since = _since(days)
    by_model = db.execute(
        select(AiUsageEvent.kind, AiUsageEvent.model, func.count(), func.sum(AiUsageEvent.input_tokens),
               func.sum(AiUsageEvent.output_tokens), func.sum(AiUsageEvent.cost_usd))
        .where(AiUsageEvent.created_at >= since).group_by(AiUsageEvent.kind, AiUsageEvent.model)).all()
    by_persona = db.execute(
        select(Astrologer.name, func.count(Consultation.id), func.sum(Consultation.ai_cost_usd), func.sum(Consultation.charged_paise),
               func.sum(Consultation.paid_seconds + Consultation.free_seconds_used))
        .join(Consultation, Consultation.astrologer_id == Astrologer.id).where(Consultation.created_at >= since)
        .group_by(Astrologer.name)).all()
    costs = [float(c or 0) for (c,) in db.execute(select(Consultation.ai_cost_usd).where(Consultation.created_at >= since))]
    # Tiers and outcomes live in each reply's JSON meta; aggregate in Python (portable across SQLite/Postgres).
    tiers, statuses, answered = Counter(), Counter(), 0
    for status, meta in db.execute(select(ChatMessage.status, ChatMessage.meta).where(
            ChatMessage.role == "astrologer", ChatMessage.created_at >= since).limit(50000)):
        statuses[status] += 1
        if status == "ok":
            answered += 1
            tiers[(meta or {}).get("tier", "unknown")] += 1
    top = sorted(costs, reverse=True)[:5]
    return {
        "window_days": days,
        "by_model": [{"kind": k, "model": m, "calls": n, "input_tokens": _n(i), "output_tokens": _n(o), "cost_usd": round(float(c or 0), 6)}
                     for k, m, n, i, o, c in by_model],
        "by_persona": [{"persona": n, "consultations": c, "ai_cost_usd": round(float(a or 0), 6), "charged_paise": _n(r),
                        "seconds": _n(s)} for n, c, a, r, s in by_persona],
        "per_consultation": {"count": len(costs), "avg_usd": round(sum(costs) / len(costs), 6) if costs else 0,
                             "max_usd": round(max(costs), 6) if costs else 0, "top5_usd": [round(c, 6) for c in top]},
        "replies": {"by_status": dict(statuses), "ok_by_tier": dict(tiers),
                    "escalation_rate": round(sum(v for t, v in tiers.items() if t != "default") / answered, 4) if answered else None,
                    "validation_failure_rate": round(statuses.get("failed_validation", 0) / sum(statuses.values()), 4) if statuses else None},
        "note": "Costs use configurable per-model prices that are unverified placeholders until checked against Google's price list.",
    }


# ------------------------------------------------------------------ audit log
@router.get("/audit-logs")
def audit_logs(action: str | None = None, actor_id: uuid.UUID | None = None, page: int = Query(1, ge=1),
               size: int = Query(50, ge=1, le=200), _: User = Depends(require_permission("audit.read")),
               db: Session = Depends(get_db)):
    st = select(AuditLog).order_by(AuditLog.created_at.desc())
    if action:
        st = st.where(AuditLog.action == action)
    if actor_id:
        st = st.where(AuditLog.actor_id == actor_id)
    rows = db.scalars(st.limit(size).offset((page - 1) * size)).all()
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_({r.actor_id for r in rows if r.actor_id})))}
    return [{"id": r.id, "actor": names.get(r.actor_id), "actor_id": r.actor_id, "action": r.action, "entity": r.entity,
             "entity_id": r.entity_id, "details": r.details, "created_at": r.created_at} for r in rows]
