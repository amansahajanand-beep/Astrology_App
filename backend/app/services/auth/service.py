import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import get_settings
from app.models import OtpVerification, User, UserSession
from app.schemas.auth import PHONE_RE, RegisterIn, TokenOut
from app.services.notifications import send_otp
from app.services.wallet.service import get_wallet

_DUMMY_HASH = security.hash_password("dummy-password-for-timing")


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _unauthorized(msg: str = "Invalid credentials") -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, msg)


def normalize_identifier(identifier: str) -> tuple[str, str]:
    """Return (field, value) where field is 'email' or 'phone'."""
    v = identifier.strip().replace(" ", "")
    if "@" in v:
        return "email", v.lower()
    if PHONE_RE.match(v):
        return "phone", v
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Enter a valid email or +phone number")


def find_user(db: Session, identifier: str) -> User | None:
    field, value = normalize_identifier(identifier)
    return db.scalar(select(User).where(getattr(User, field) == value))


def issue_tokens(db: Session, user: User, user_agent: str | None, ip: str | None) -> TokenOut:
    s = get_settings()
    refresh = security.new_refresh_token()
    db.add(UserSession(
        user_id=user.id, refresh_token_hash=security.hash_token(refresh),
        user_agent=(user_agent or "")[:300] or None, ip_address=ip,
        expires_at=_now() + timedelta(days=s.refresh_token_days),
    ))
    db.commit()
    access, ttl = security.create_access_token(user.id, user.role)
    return TokenOut(access_token=access, refresh_token=refresh, expires_in=ttl)


def register(db: Session, data: RegisterIn) -> User:
    email = data.email.lower() if data.email else None
    clash = db.scalar(select(User).where(or_(
        User.email == email if email else False, User.phone == data.phone if data.phone else False)))
    if clash:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email or phone already exists")
    referrer_id = None
    if data.referral_code:
        ref = db.scalar(select(User).where(User.referral_code == data.referral_code.upper()))
        if not ref:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid referral code")
        referrer_id = ref.id
    user = User(email=email, phone=data.phone, full_name=data.full_name.strip(),
                password_hash=security.hash_password(data.password),
                referral_code=security.new_referral_code(), referred_by_id=referrer_id)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email or phone already exists")
    get_wallet(db, user.id)  # creates the wallet and grants the one-time free trial
    return user


def authenticate(db: Session, identifier: str, password: str) -> User:
    user = find_user(db, identifier)
    ok = security.verify_password(password, user.password_hash if user else _DUMMY_HASH)
    if not user or not ok or not user.is_active:
        raise _unauthorized()
    return user


def rotate_refresh(db: Session, refresh_token: str, user_agent: str | None, ip: str | None) -> TokenOut:
    sess = db.scalar(select(UserSession).where(
        UserSession.refresh_token_hash == security.hash_token(refresh_token)))
    if not sess:
        raise _unauthorized("Invalid refresh token")
    if sess.revoked_at is not None:
        # Reuse of a rotated token => likely theft: revoke every session of this user.
        revoke_all_sessions(db, sess.user_id)
        raise _unauthorized("Refresh token reuse detected; please log in again")
    if _aware(sess.expires_at) <= _now():
        raise _unauthorized("Refresh token expired")
    user = db.get(User, sess.user_id)
    if not user or not user.is_active:
        raise _unauthorized()
    sess.revoked_at = _now()
    return issue_tokens(db, user, user_agent, ip)


def revoke_refresh(db: Session, refresh_token: str) -> None:
    sess = db.scalar(select(UserSession).where(
        UserSession.refresh_token_hash == security.hash_token(refresh_token)))
    if sess and sess.revoked_at is None:
        sess.revoked_at = _now()
        db.commit()


def revoke_all_sessions(db: Session, user_id: uuid.UUID) -> None:
    for s in db.scalars(select(UserSession).where(
            UserSession.user_id == user_id, UserSession.revoked_at.is_(None))):
        s.revoked_at = _now()
    db.commit()


# ---- OTP ----
def issue_otp(db: Session, user: User | None, channel: str, destination: str, purpose: str) -> None:
    cfg = get_settings()
    recent = db.scalar(select(func.count()).select_from(OtpVerification).where(
        OtpVerification.destination == destination, OtpVerification.purpose == purpose,
        OtpVerification.created_at > _now() - timedelta(hours=1)))
    if recent >= cfg.otp_max_per_hour:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many codes requested. Try again later.")
    code, salt = security.new_otp_code(), secrets.token_hex(8)
    db.add(OtpVerification(
        user_id=user.id if user else None, channel=channel, destination=destination, purpose=purpose,
        salt=salt, code_hash=security.hash_otp(code, salt),
        expires_at=_now() + timedelta(minutes=cfg.otp_ttl_minutes)))
    db.commit()
    send_otp(channel, destination, code, purpose)


def check_otp(db: Session, destination: str, purpose: str, code: str) -> OtpVerification:
    """Validate the latest unconsumed OTP; consumes it on success."""
    cfg = get_settings()
    otp = db.scalar(select(OtpVerification).where(
        OtpVerification.destination == destination, OtpVerification.purpose == purpose,
        OtpVerification.consumed_at.is_(None)).order_by(OtpVerification.created_at.desc()))
    bad = HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired code")
    if not otp or _aware(otp.expires_at) <= _now() or otp.attempts >= cfg.otp_max_attempts:
        raise bad
    if not secrets.compare_digest(otp.code_hash, security.hash_otp(code, otp.salt)):
        otp.attempts += 1
        db.commit()
        raise bad
    otp.consumed_at = _now()
    db.commit()
    return otp


def send_verification_otp(db: Session, user: User, channel: str) -> None:
    dest = user.email if channel == "email" else user.phone
    if not dest:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"No {channel} on this account")
    issue_otp(db, user, channel, dest, "verify")


def verify_otp(db: Session, user: User, channel: str, code: str) -> None:
    dest = user.email if channel == "email" else user.phone
    if not dest:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"No {channel} on this account")
    check_otp(db, dest, "verify", code)
    setattr(user, "email_verified_at" if channel == "email" else "phone_verified_at", _now())
    db.commit()


def request_password_reset(db: Session, identifier: str) -> None:
    """Always succeeds from the caller's view, to avoid revealing which accounts exist."""
    field, value = normalize_identifier(identifier)
    user = db.scalar(select(User).where(getattr(User, field) == value))
    if user and user.is_active:
        issue_otp(db, user, "email" if field == "email" else "sms", value, "password_reset")


def confirm_password_reset(db: Session, identifier: str, code: str, new_password: str) -> None:
    field, value = normalize_identifier(identifier)
    user = db.scalar(select(User).where(getattr(User, field) == value))
    if not user:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired code")
    check_otp(db, value, "password_reset", code)
    user.password_hash = security.hash_password(new_password)
    db.commit()
    revoke_all_sessions(db, user.id)
