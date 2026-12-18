import uuid
from datetime import datetime

from sqlalchemy import (JSON, BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, Numeric, String, Text,
                        UniqueConstraint, Uuid, func, text)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Consultation(Base):
    __tablename__ = "consultations"
    __table_args__ = (
        # at most one live consultation per user, enforced by the database
        Index("uq_one_active_consultation", "user_id", unique=True,
              postgresql_where=text("status = 'active'"), sqlite_where=text("status = 'active'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    astrologer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("astrologers.id"))
    birth_profile_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("birth_profiles.id"))
    status: Mapped[str] = mapped_column(String(10), default="active")  # active | ended
    end_reason: Mapped[str | None] = mapped_column(String(20))  # user | low_balance | idle | admin
    rate_paise_per_min: Mapped[int] = mapped_column(Integer)  # snapshot at start
    # Billing state (server-authoritative)
    billing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    clock_running_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    free_seconds_used: Mapped[int] = mapped_column(Integer, default=0)
    paid_seconds: Mapped[int] = mapped_column(Integer, default=0)
    charged_paise: Mapped[int] = mapped_column(BigInteger, default=0)
    shortfall_paise: Mapped[int] = mapped_column(BigInteger, default=0)  # owed but not collectable; absorbed by platform
    # Turn state
    turn_pending: Mapped[bool] = mapped_column(Boolean, default=False)
    turn_pending_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    warned_low_balance: Mapped[bool] = mapped_column(Boolean, default=False)
    ai_cost_usd: Mapped[float] = mapped_column(Numeric(12, 6), default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (UniqueConstraint("consultation_id", "seq"), UniqueConstraint("consultation_id", "client_msg_id"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    consultation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("consultations.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(10))  # user | astrologer
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="ok")  # ok | failed_validation | llm_error
    client_msg_id: Mapped[str | None] = mapped_column(String(64))
    meta: Mapped[dict] = mapped_column(JSON, default=dict)  # model, tier, tokens, cost, sources
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ChatSummary(Base):
    __tablename__ = "chat_summaries"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    consultation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("consultations.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # rolling | final
    upto_seq: Mapped[int] = mapped_column(Integer)
    summary: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Rating(Base):
    __tablename__ = "ratings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    consultation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("consultations.id", ondelete="CASCADE"), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    astrologer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("astrologers.id"), index=True)
    stars: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
