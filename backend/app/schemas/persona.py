import uuid
from typing import Literal

from pydantic import BaseModel, Field, computed_field


class AstrologerPublic(BaseModel):
    """Everything a user may see. Deliberately excludes prompts and settings."""
    model_config = {"from_attributes": True}
    id: uuid.UUID
    slug: str
    name: str
    title: str
    avatar_url: str | None
    description: str
    specializations: list[str]
    languages: list[str]
    intro: str
    ai_disclosure: str
    price_per_minute_paise: int
    status: str

    @computed_field
    @property
    def is_ai(self) -> bool:
        return True

    @computed_field
    @property
    def price_per_minute_inr(self) -> float:
        return self.price_per_minute_paise / 100


class AstrologerIn(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9-]{3,60}$")
    name: str = Field(min_length=2, max_length=80)
    title: str = Field(min_length=2, max_length=120)
    avatar_url: str | None = Field(default=None, max_length=500)
    description: str = Field(min_length=10)
    specializations: list[str] = Field(min_length=1, max_length=8)
    languages: list[str] = Field(min_length=1, max_length=10)
    intro: str = Field(min_length=10)
    ai_disclosure: str
    price_per_minute_paise: int = Field(ge=0, le=100000)
    status: Literal["available", "busy", "offline"] = "available"
    is_active: bool = True
    sort_order: int = 100
    instructions: str = Field(min_length=30, max_length=4000)
    preferred_topics: list[str] = []
    model_tier: Literal["escalation"] | None = None


class AstrologerPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    title: str | None = Field(default=None, min_length=2, max_length=120)
    avatar_url: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, min_length=10)
    specializations: list[str] | None = Field(default=None, min_length=1, max_length=8)
    languages: list[str] | None = Field(default=None, min_length=1, max_length=10)
    intro: str | None = Field(default=None, min_length=10)
    ai_disclosure: str | None = None
    price_per_minute_paise: int | None = Field(default=None, ge=0, le=100000)
    status: Literal["available", "busy", "offline"] | None = None
    is_active: bool | None = None
    sort_order: int | None = None
    preferred_topics: list[str] | None = None
    model_tier: Literal["escalation"] | None = None


class PromptIn(BaseModel):
    instructions: str = Field(min_length=30, max_length=4000)
