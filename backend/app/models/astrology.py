import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class KundliChart(Base):
    """A reproducible calculation: inputs snapshot + engine version + config + full result."""
    __tablename__ = "kundli_charts"
    __table_args__ = (UniqueConstraint("birth_profile_id", "input_hash", "engine_version"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    birth_profile_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("birth_profiles.id", ondelete="CASCADE"), index=True)
    input_hash: Mapped[str] = mapped_column(String(64))  # hash of UTC time + lat/lon: detects profile edits
    engine_version: Mapped[str] = mapped_column(String(20))
    config: Mapped[dict] = mapped_column(JSON)
    chart: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DashaPeriod(Base):
    __tablename__ = "dasha_periods"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    chart_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("kundli_charts.id", ondelete="CASCADE"), index=True)
    level: Mapped[int] = mapped_column(Integer)  # 1 maha, 2 antar, 3 pratyantar
    lords: Mapped[str] = mapped_column(String(60))  # e.g. "Venus>Sun"
    start_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    end_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
