from fastapi import APIRouter, Depends, HTTPException
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import Consultation

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    """Liveness: the process is up."""
    return {"status": "ok"}


@router.get("/health/db")
def health_db(db: Session = Depends(get_db)) -> dict:
    """Readiness: the database answers a query."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="database unavailable")
    return {"status": "ok", "database": "up"}


STALE_AFTER_SECONDS = 90


@router.get("/health/billing")
def health_billing(db: Session = Depends(get_db)) -> dict:
    """Monitor target. Unhealthy (503) when a live consultation has not been settled for >90 s, which means
    neither a connected client nor the sweeper is billing it. Exposes counts only."""
    cutoff = datetime.now(UTC) - timedelta(seconds=STALE_AFTER_SECONDS)
    try:
        active = db.scalar(select(func.count(Consultation.id)).where(Consultation.status == "active")) or 0
        stale = db.scalar(select(func.count(Consultation.id)).where(
            Consultation.status == "active", Consultation.clock_running_since.is_not(None),
            Consultation.turn_pending.is_(False), Consultation.clock_running_since < cutoff)) or 0
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="database unavailable")
    if stale:
        raise HTTPException(status_code=503, detail=f"{stale} active consultation(s) not settled for over {STALE_AFTER_SECONDS}s: is the sweeper running?")
    return {"status": "ok", "active_consultations": active, "stale": 0}
