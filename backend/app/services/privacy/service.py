"""Consent records, personal-data export, and account erasure.

Erasure policy (needs legal review before launch):
- Personal data is removed or scrubbed: identity, credentials, birth details, charts, chat content,
  summaries, free-text feedback, report contents.
- Financial records (wallet ledger, payments, refunds, consultation billing numbers) are KEPT, unlinked
  from identity, because tax / payment-audit retention duties generally apply.
- Deletion is refused while a consultation is active or real money remains in the wallet.
"""
import hmac
import secrets
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import get_settings
from app.models import (AuditLog, BirthProfile, ChatMessage, ChatSummary, ConsentRecord, Consultation,
                        DashaPeriod, DoshaResult, KundliChart, MessageFlag, OtpVerification, Payment,
                        Rating, Report, RetrievalLog, User, UserDevice, UserSession, Wallet, WalletTransaction, YogaResult)

PURPOSES = ("terms", "privacy", "ai_disclosure", "birth_data", "marketing")
REQUIRED_AT_SIGNUP = ("terms", "privacy", "ai_disclosure")
DELETED_TEXT = "[deleted at the user's request]"


def record_consent(db: Session, user_id: uuid.UUID, purpose: str, granted: bool, ip: str | None) -> ConsentRecord:
    if purpose not in PURPOSES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown consent purpose: {purpose}")
    row = ConsentRecord(user_id=user_id, purpose=purpose, version=get_settings().consent_version,
                        granted=granted, ip_address=ip,
                        created_at=datetime.now(UTC))  # microsecond precision: ordering decides the current state
    db.add(row)
    return row


def current_consents(db: Session, user_id: uuid.UUID) -> dict[str, dict]:
    """Latest decision per purpose."""
    rows = db.scalars(select(ConsentRecord).where(ConsentRecord.user_id == user_id)
                      .order_by(ConsentRecord.created_at, ConsentRecord.id)).all()
    out: dict[str, dict] = {}
    for r in rows:
        out[r.purpose] = {"granted": r.granted, "version": r.version, "at": r.created_at.isoformat()}
    return out


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


def export_user_data(db: Session, user: User) -> dict:
    uid = user.id
    wallet = db.scalar(select(Wallet).where(Wallet.user_id == uid))
    profiles = db.scalars(select(BirthProfile).where(BirthProfile.user_id == uid, BirthProfile.deleted_at.is_(None))).all()
    consultations = db.scalars(select(Consultation).where(Consultation.user_id == uid).order_by(Consultation.created_at)).all()
    cons = []
    for c in consultations:
        msgs = db.scalars(select(ChatMessage).where(ChatMessage.consultation_id == c.id).order_by(ChatMessage.seq)).all()
        summ = db.scalars(select(ChatSummary).where(ChatSummary.consultation_id == c.id)).all()
        rating = db.scalar(select(Rating).where(Rating.consultation_id == c.id))
        cons.append({
            "id": str(c.id), "astrologer_id": str(c.astrologer_id), "status": c.status,
            "started": _iso(c.created_at), "ended": _iso(c.ended_at), "charged_paise": c.charged_paise,
            "free_seconds_used": c.free_seconds_used, "paid_seconds": c.paid_seconds,
            "messages": [{"seq": m.seq, "role": m.role, "content": m.content, "at": _iso(m.created_at)} for m in msgs],
            "summaries": [{"kind": s.kind, "summary": s.summary} for s in summ],
            "rating": {"stars": rating.stars, "comment": rating.comment} if rating else None,
        })
    txs = []
    if wallet:
        txs = [{"kind": t.kind, "amount_paise": t.amount_paise, "free_seconds_delta": t.free_seconds_delta,
                "reference": t.reference, "at": _iso(t.created_at)}
               for t in db.scalars(select(WalletTransaction).where(WalletTransaction.wallet_id == wallet.id)
                                   .order_by(WalletTransaction.created_at)).all()]
    return {
        "exported_at": datetime.now(UTC).isoformat(),
        "account": {"id": str(uid), "full_name": user.full_name, "email": user.email, "phone": user.phone,
                    "created_at": _iso(user.created_at), "referral_code": user.referral_code},
        "consents": current_consents(db, uid),
        "birth_profiles": [{"id": str(p.id), "name": p.name, "gender": p.gender, "date_of_birth": p.date_of_birth.isoformat(),
                            "time_of_birth": p.time_of_birth.isoformat(), "time_accuracy": p.time_accuracy,
                            "place": p.place_name, "latitude": float(p.latitude), "longitude": float(p.longitude),
                            "timezone": p.timezone} for p in profiles],
        "wallet": {"balance_paise": wallet.balance_paise, "free_seconds": wallet.free_seconds} if wallet else None,
        "wallet_transactions": txs,
        "payments": [{"order_id": p.razorpay_order_id, "payment_id": p.razorpay_payment_id, "amount_paise": p.amount_paise,
                      "status": p.status, "at": _iso(p.created_at)}
                     for p in db.scalars(select(Payment).where(Payment.user_id == uid)).all()],
        "consultations": cons,
        "reports": [{"id": str(r.id), "type": r.type, "price_paise": r.price_paise, "at": _iso(r.created_at), "payload": r.payload}
                    for r in db.scalars(select(Report).where(Report.user_id == uid)).all()],
    }


def erase_account(db: Session, user: User, password: str | None, ip: str | None, device_secret: str | None = None) -> None:
    uid = user.id
    if device_secret is not None:  # guest account: prove ownership with the secret issued at first registration
        devices = db.scalars(select(UserDevice).where(UserDevice.user_id == uid)).all()
        if not any(hmac.compare_digest(d.secret_hash, security.hash_token(device_secret)) for d in devices):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Device credentials are incorrect")
    elif not password or not security.verify_password(password, user.password_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Password is incorrect")
    if user.role != "user":
        raise HTTPException(status.HTTP_409_CONFLICT, "Staff accounts must be demoted by an administrator first")
    if db.scalar(select(Consultation.id).where(Consultation.user_id == uid, Consultation.status == "active")):
        raise HTTPException(status.HTTP_409_CONFLICT, "End your active consultation first")
    wallet = db.scalar(select(Wallet).where(Wallet.user_id == uid))
    if wallet and wallet.balance_paise > 0:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Your wallet still holds money. Contact support to have it refunded, then delete the account")

    # 1. personal content
    cons_ids = list(db.scalars(select(Consultation.id).where(Consultation.user_id == uid)).all())
    if cons_ids:
        db.execute(update(ChatMessage).where(ChatMessage.consultation_id.in_(cons_ids))
                   .values(content=DELETED_TEXT, meta={}))
        db.execute(delete(ChatSummary).where(ChatSummary.consultation_id.in_(cons_ids)))
        db.execute(update(Rating).where(Rating.consultation_id.in_(cons_ids)).values(comment=None))
    db.execute(update(MessageFlag).where(MessageFlag.user_id == uid).values(comment=None))
    db.execute(update(Report).where(Report.user_id == uid).values(payload={"deleted": True}))
    db.execute(update(RetrievalLog).where(RetrievalLog.user_id == uid).values(query_text=""))
    # 2. birth data: charts deleted, profile rows scrubbed in place (billing rows still reference them)
    pids = list(db.scalars(select(BirthProfile.id).where(BirthProfile.user_id == uid)).all())
    if pids:
        chart_ids = list(db.scalars(select(KundliChart.id).where(KundliChart.birth_profile_id.in_(pids))).all())
        if chart_ids:
            for model in (DashaPeriod, YogaResult, DoshaResult):
                db.execute(delete(model).where(model.chart_id.in_(chart_ids)))
            db.execute(delete(KundliChart).where(KundliChart.id.in_(chart_ids)))
        now = datetime.now(UTC)
        db.execute(update(BirthProfile).where(BirthProfile.user_id == uid).values(
            name="Deleted", gender=None, place_name="", latitude=0, longitude=0, timezone="UTC",
            utc_offset_minutes=0, date_of_birth=datetime(1900, 1, 1).date(), time_of_birth=datetime(1900, 1, 1).time(),
            birth_datetime_utc=datetime(1900, 1, 1, tzinfo=UTC), is_default=False, deleted_at=now))
    # 3. credentials and identity
    db.execute(delete(UserSession).where(UserSession.user_id == uid))
    db.execute(delete(UserDevice).where(UserDevice.user_id == uid))
    db.execute(delete(OtpVerification).where(OtpVerification.user_id == uid))
    user.email = None
    user.phone = None
    user.full_name = "Deleted user"
    user.password_hash = security.hash_password(secrets.token_urlsafe(32))  # unusable
    user.is_active = False
    user.email_verified_at = None
    user.phone_verified_at = None
    record_consent(db, uid, "marketing", False, ip)
    db.add(AuditLog(actor_id=uid, action="account.erase", entity="user", entity_id=str(uid), details={}))
    db.commit()
