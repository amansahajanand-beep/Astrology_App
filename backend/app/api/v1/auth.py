from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.ratelimit import limit
from app.models import User
from app.schemas.auth import (LoginIn, MessageOut, OtpSendIn, OtpVerifyIn, PasswordResetConfirmIn,
                              PasswordResetRequestIn, RefreshIn, RegisterIn, TokenOut)
from app.schemas.auth import DeviceAuthIn, DeviceAuthOut
from app.services.auth import service

router = APIRouter(prefix="/auth", tags=["auth"])


def _client(request: Request) -> tuple[str | None, str | None]:
    return request.headers.get("user-agent"), request.client.host if request.client else None


@router.post("/register", dependencies=[Depends(limit("register", 10, 3600))], response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def register(data: RegisterIn, request: Request, db: Session = Depends(get_db)):
    user = service.register(db, data)
    from app.services.privacy import service as privacy
    ip = _client(request)[1]
    for purpose in ("terms", "privacy", "ai_disclosure"):
        privacy.record_consent(db, user.id, purpose, True, ip)
    db.commit()
    return service.issue_tokens(db, user, *_client(request))


@router.post("/device", dependencies=[Depends(limit("device", 60, 3600))], response_model=DeviceAuthOut)
def device_login(data: DeviceAuthIn, request: Request, db: Session = Depends(get_db)):
    """Guest identity for mobile apps (no email/phone/password). New device -> account + free trial + `device_secret`
    (returned once). Known device -> must send its secret. Returns the same tokens as /auth/login."""
    if not data.device_secret:  # the app may send its secret in the identity headers instead of the body
        hs = request.headers.get("x-device-secret")
        if hs and request.headers.get("x-device-id", data.device_id) == data.device_id:
            data = data.model_copy(update={"device_secret": hs})
    out, user = service.device_auth(db, data, *_client(request))
    if out.is_new:
        from app.services.privacy import service as privacy
        for purpose in ("terms", "privacy", "ai_disclosure"):
            privacy.record_consent(db, user.id, purpose, True, _client(request)[1])
        db.commit()
    return out


@router.post("/login", dependencies=[Depends(limit("login", 10, 60))], response_model=TokenOut)
def login(data: LoginIn, request: Request, db: Session = Depends(get_db)):
    user = service.authenticate(db, data.identifier, data.password)
    return service.issue_tokens(db, user, *_client(request))


@router.post("/refresh", dependencies=[Depends(limit("refresh", 60, 60))], response_model=TokenOut)
def refresh(data: RefreshIn, request: Request, db: Session = Depends(get_db)):
    return service.rotate_refresh(db, data.refresh_token, *_client(request))


@router.post("/logout", response_model=MessageOut)
def logout(data: RefreshIn, db: Session = Depends(get_db)):
    service.revoke_refresh(db, data.refresh_token)
    return MessageOut(message="Logged out")


@router.post("/otp/send", dependencies=[Depends(limit("otp_send", 10, 3600))], response_model=MessageOut)
def otp_send(data: OtpSendIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    service.send_verification_otp(db, user, data.channel)
    return MessageOut(message="Code sent")


@router.post("/otp/verify", response_model=MessageOut)
def otp_verify(data: OtpVerifyIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    service.verify_otp(db, user, data.channel, data.code)
    return MessageOut(message="Verified")


@router.post("/password-reset/request", dependencies=[Depends(limit("pwreset", 5, 3600))], response_model=MessageOut)
def pw_reset_request(data: PasswordResetRequestIn, db: Session = Depends(get_db)):
    service.request_password_reset(db, data.identifier)
    return MessageOut(message="If the account exists, a code has been sent")


@router.post("/password-reset/confirm", dependencies=[Depends(limit("pwreset_confirm", 10, 3600))], response_model=MessageOut)
def pw_reset_confirm(data: PasswordResetConfirmIn, db: Session = Depends(get_db)):
    service.confirm_password_reset(db, data.identifier, data.code, data.new_password)
    return MessageOut(message="Password updated")
