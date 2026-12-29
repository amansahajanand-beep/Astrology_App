import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

PHONE_RE = re.compile(r"^\+[1-9]\d{7,14}$")


def validate_phone(v: str | None) -> str | None:
    if v is None:
        return v
    v = re.sub(r"[\s-]", "", v)
    if not PHONE_RE.match(v):
        raise ValueError("phone must be in international format, e.g. +919876543210")
    return v


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    email: EmailStr | None = None
    phone: str | None = None
    password: str = Field(min_length=8, max_length=128)
    referral_code: str | None = Field(default=None, max_length=12)
    accepted_terms: bool = False
    accepted_ai_disclosure: bool = False

    _phone = field_validator("phone")(validate_phone)

    @model_validator(mode="after")
    def need_contact(self):
        if not self.email and not self.phone:
            raise ValueError("email or phone is required")
        if not (self.accepted_terms and self.accepted_ai_disclosure):
            raise ValueError("You must accept the terms/privacy policy and the AI disclosure")
        return self


class LoginIn(BaseModel):
    identifier: str = Field(min_length=3, max_length=320)  # email or phone
    password: str = Field(max_length=128)


class RefreshIn(BaseModel):
    refresh_token: str


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class DeviceAuthIn(BaseModel):
    """Mobile guest identity. First call: omit device_secret (and accept the terms) to create the account.
    Later calls: send the device_secret the server returned the first time."""
    device_id: str = Field(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:\-]+$")
    device_secret: str | None = Field(default=None, min_length=20, max_length=128)
    full_name: str | None = Field(default=None, max_length=120)
    referral_code: str | None = Field(default=None, max_length=12)
    platform: str = Field(default="android", max_length=20)
    app_version: str | None = Field(default=None, max_length=20)
    accepted_terms: bool = False
    accepted_ai_disclosure: bool = False


class DeviceAuthOut(TokenOut):
    user_id: uuid.UUID
    is_new: bool
    device_secret: str | None = None  # returned ONCE, on first registration: the app must store it securely


class OtpSendIn(BaseModel):
    channel: Literal["email", "sms"]


class OtpVerifyIn(BaseModel):
    channel: Literal["email", "sms"]
    code: str = Field(pattern=r"^\d{6}$")


class PasswordResetRequestIn(BaseModel):
    identifier: str = Field(min_length=3, max_length=320)


class PasswordResetConfirmIn(BaseModel):
    identifier: str
    code: str = Field(pattern=r"^\d{6}$")
    new_password: str = Field(min_length=8, max_length=128)


class UserOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    email: str | None
    phone: str | None
    full_name: str
    role: str
    email_verified: bool
    phone_verified: bool
    referral_code: str
    created_at: datetime


class MessageOut(BaseModel):
    message: str
