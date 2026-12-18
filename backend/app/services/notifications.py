"""OTP delivery. No provider is wired yet: production refuses to run without one."""
import logging

from fastapi import HTTPException

from app.core.config import get_settings

log = logging.getLogger(__name__)


def send_otp(channel: str, destination: str, code: str, purpose: str) -> None:
    if get_settings().app_env == "development":
        # Development only: no email/SMS provider configured, so the code goes to the server log.
        log.warning("DEV OTP [%s/%s] to %s: %s", channel, purpose, destination, code)
        return
    # TODO(provider): integrate email (SMTP/SES) and SMS (e.g. MSG91/Twilio, DLT-registered in India).
    raise HTTPException(status_code=503, detail="OTP delivery is not configured")
