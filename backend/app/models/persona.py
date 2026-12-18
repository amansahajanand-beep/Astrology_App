import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Astrologer(Base):
    """An AI persona. Public-facing fields only; instructions live in astrologer_prompts."""
    __tablename__ = "astrologers"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(120))  # e.g. "Career & Business"
    avatar_url: Mapped[str | None] = mapped_column(String(500))  # illustrated/monogram only, never a human photo
    description: Mapped[str] = mapped_column(Text)
    specializations: Mapped[list] = mapped_column(JSON, default=list)
    languages: Mapped[list] = mapped_column(JSON, default=list)  # ISO codes
    intro: Mapped[str] = mapped_column(Text)
    ai_disclosure: Mapped[str] = mapped_column(Text)
    # Integer paise per minute. Billing (Phase 8) derives the per-second rate from this.
    price_per_minute_paise: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="available")  # available | busy | offline
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=100)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AstrologerPrompt(Base):
    __tablename__ = "astrologer_prompts"
    __table_args__ = (UniqueConstraint("astrologer_id", "version"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    astrologer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("astrologers.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    instructions: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PersonaSettings(Base):
    """Retrieval and model preferences. Same engine and knowledge base for every persona."""
    __tablename__ = "persona_settings"

    astrologer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("astrologers.id", ondelete="CASCADE"), primary_key=True)
    preferred_topics: Mapped[list] = mapped_column(JSON, default=list)  # knowledge taxonomy topics (retrieval boost)
    model_tier: Mapped[str | None] = mapped_column(String(20))  # None = router decides; "escalation" pins stronger model
