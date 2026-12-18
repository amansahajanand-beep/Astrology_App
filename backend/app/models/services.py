"""Persisted astrology findings and purchased reports."""
import uuid
from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class _Finding:
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(80))
    present: Mapped[bool] = mapped_column(Boolean)
    rule: Mapped[str] = mapped_column(Text)          # the exact rule applied, so a reviewer can judge it
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    note: Mapped[str | None] = mapped_column(Text)
    rule_version: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class YogaResult(_Finding, Base):
    __tablename__ = "yoga_results"
    __table_args__ = (UniqueConstraint("chart_id", "name", "rule_version"),)
    chart_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("kundli_charts.id", ondelete="CASCADE"), index=True)


class DoshaResult(_Finding, Base):
    __tablename__ = "dosha_results"
    __table_args__ = (UniqueConstraint("chart_id", "name", "rule_version"),)
    chart_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("kundli_charts.id", ondelete="CASCADE"), index=True)


class Report(Base):
    """A purchased, immutable report. The payload records its own inputs and engine/rule versions."""
    __tablename__ = "reports"
    __table_args__ = (UniqueConstraint("user_id", "idempotency_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    type: Mapped[str] = mapped_column(String(20))  # kundali | matching | transit
    profile_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("birth_profiles.id"))
    partner_profile_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("birth_profiles.id"))
    price_paise: Mapped[int] = mapped_column(BigInteger)
    idempotency_key: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MessageFlag(Base):
    """A user's report on an AI reply, queued for staff review."""
    __tablename__ = "message_flags"
    __table_args__ = (UniqueConstraint("message_id", "user_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_messages.id", ondelete="CASCADE"), index=True)
    consultation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("consultations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(20))  # inaccurate | harmful | inappropriate | other
    comment: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="open", index=True)  # open | actioned | dismissed
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    review_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
