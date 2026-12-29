import logging
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import get_settings
from app.models import OtpVerification, User, UserDevice, UserSession
from app.schemas.auth import PHONE_RE, DeviceAuthIn, DeviceAuthOut, RegisterIn, TokenOut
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


def _secret_matches(dev: UserDevice, secret: str | None) -> bool:
    return bool(secret) and hmac.compare_digest(dev.secret_hash, security.hash_token(secret))


def user_from_device(db: Session, device_id: str | None, device_secret: str | None) -> User | None:
    """Resolve the account behind a mobile device's id + secret (no tokens). None if anything does not match."""
    if not device_id or not device_secret:
        return None
    dev = db.scalar(select(UserDevice).where(UserDevice.device_id == device_id))
    if not dev or not _secret_matches(dev, device_secret):
        return None
    user = db.get(User, dev.user_id)
    return user if user and user.is_active else None


def device_auth(db: Session, data: DeviceAuthIn, user_agent: str | None, ip: str | None) -> tuple[DeviceAuthOut, User]:
    """Guest identity for mobile apps. Returns (tokens, user); the caller records consents when the user is new."""
    dev = db.scalar(select(UserDevice).where(UserDevice.device_id == data.device_id))
    if dev:
        if not data.device_secret:
            if get_settings().device_allow_reclaim:
                # Reinstall / cleared data: the secret is gone but the device id survived. Re-claim the account by issuing
                # a NEW secret (the old one stops working). Anyone who knows the device id could do the same, so keep the
                # id private and consider Play Integrity before enabling this for real money.
                user = db.get(User, dev.user_id)
                if not user or not user.is_active:
                    raise _unauthorized()
                new_secret = secrets.token_urlsafe(32)
                dev.secret_hash = security.hash_token(new_secret)
                dev.last_seen_at = _now()
                dev.app_version = data.app_version or dev.app_version
                logging.getLogger("auth").warning("device %s...%s re-claimed with a new secret", data.device_id[:6],
                                                  data.device_id[-4:])
                t = issue_tokens(db, user, user_agent, ip)  # commits
                return DeviceAuthOut(**t.model_dump(), user_id=user.id, is_new=False, device_secret=new_secret), user
            logging.getLogger("auth").warning("device %s...%s is registered but the app sent no device_secret",
                                              data.device_id[:6], data.device_id[-4:])
            raise _unauthorized("device_secret_required")  # this device already has an account; its secret is needed
        if not _secret_matches(dev, data.device_secret):
            logging.getLogger("auth").warning("device %s...%s sent a device_secret that does not match",
                                              data.device_id[:6], data.device_id[-4:])
            raise _unauthorized("Invalid device credentials")
        user = db.get(User, dev.user_id)
        if not user or not user.is_active:
            raise _unauthorized()
        dev.last_seen_at = _now()
        dev.app_version = data.app_version or dev.app_version
        t = issue_tokens(db, user, user_agent, ip)  # commits
        return DeviceAuthOut(**t.model_dump(), user_id=user.id, is_new=False), user
    if not (data.accepted_terms and data.accepted_ai_disclosure):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "You must accept the terms/privacy policy and the AI disclosure")
    referrer_id = None
    if data.referral_code:
        ref = db.scalar(select(User).where(User.referral_code == data.referral_code.upper()))
        if not ref:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid referral code")
        referrer_id = ref.id
    secret = secrets.token_urlsafe(32)
    user = User(full_name=(data.full_name or "").strip() or "Guest",
                password_hash=security.hash_password(secrets.token_urlsafe(32)),  # unusable: guests have no password
                referral_code=security.new_referral_code(), referred_by_id=referrer_id)
    db.add(user)
    db.flush()
    db.add(UserDevice(user_id=user.id, device_id=data.device_id, secret_hash=security.hash_token(secret),
                      platform=data.platform, app_version=data.app_version, last_seen_at=_now()))
    try:
        db.commit()
    except IntegrityError:  # two first-launch requests raced; the other one created it
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This device is already registered; retry with its secret")
    cfg = get_settings()
    try:
        get_wallet(db, user.id, trial_seconds=cfg.device_free_trial_seconds,
                   welcome_tokens=cfg.device_free_tokens)  # Android welcome credit
    except Exception:
        # Never leave a half-created account behind: its secret was never returned, so the device could not retry.
        db.rollback()
        db.execute(delete(UserDevice).where(UserDevice.user_id == user.id))
        db.execute(delete(User).where(User.id == user.id))
        db.commit()
        raise
    t = issue_tokens(db, user, user_agent, ip)
    return DeviceAuthOut(**t.model_dump(), user_id=user.id, is_new=True, device_secret=secret), user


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
