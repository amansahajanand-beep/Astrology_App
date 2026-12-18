import uuid
from typing import Literal

from pydantic import BaseModel, Field


class StartIn(BaseModel):
    astrologer_slug: str = Field(min_length=3, max_length=60)
    birth_profile_id: uuid.UUID


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    client_msg_id: str | None = Field(default=None, max_length=64)


class RatingIn(BaseModel):
    stars: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)


class AdjustIn(BaseModel):
    user_id: uuid.UUID
    amount_paise: int = Field(ge=-10_000_000, le=10_000_000)
    note: str = Field(min_length=5, max_length=500)
    idempotency_key: str = Field(min_length=8, max_length=100)
    kind: str = Field(default="adjustment", pattern="^(adjustment|promo_credit)$")


class FlagIn(BaseModel):
    reason: Literal["inaccurate", "harmful", "inappropriate", "other"]
    comment: str | None = Field(default=None, max_length=1000)
