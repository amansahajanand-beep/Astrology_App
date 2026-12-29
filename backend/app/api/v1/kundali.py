import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import BirthProfile, DashaPeriod, KundliChart, User
from app.services.astrology import transits
from app.services.horoscope.service import get_analysis
from app.services.kundali.service import get_or_create_chart, warnings_for

router = APIRouter(prefix="/kundali", tags=["kundali"])


def _profile(db: Session, user: User, pid: uuid.UUID) -> BirthProfile:
    p = db.scalar(select(BirthProfile).where(
        BirthProfile.id == pid, BirthProfile.user_id == user.id, BirthProfile.deleted_at.is_(None)))
    if not p:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Birth profile not found")
    return p


@router.get("/{profile_id}")
def get_kundali(profile_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Full calculated chart (D1-D60 divisional charts, Ashtakavarga, nakshatras, aspects). Calculated once, then served from the DB."""
    p = _profile(db, user, profile_id)
    row = get_or_create_chart(db, p)
    return {"chart_id": row.id, "profile_id": p.id, "birth_datetime_utc": p.birth_datetime_utc,
            "warnings": warnings_for(p, row.chart), "chart": row.chart}


@router.get("/{profile_id}/ashtakavarga")
def get_ashtakavarga(profile_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Bhinnashtakavarga per planet and Sarvashtakavarga, by sign and by house from the Lagna."""
    row = get_or_create_chart(db, _profile(db, user, profile_id))
    return row.chart["ashtakavarga"]


@router.get("/{profile_id}/dasha")
def get_dasha(profile_id: uuid.UUID, level: int = Query(2, ge=1, le=3),
              current_only: bool = False, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = _profile(db, user, profile_id)
    row = get_or_create_chart(db, p)
    q = select(DashaPeriod).where(DashaPeriod.chart_id == row.id, DashaPeriod.level <= level)
    if current_only:
        now = datetime.now(UTC)
        q = q.where(DashaPeriod.start_utc <= now, DashaPeriod.end_utc > now)
    rows = db.scalars(q.order_by(DashaPeriod.level, DashaPeriod.start_utc)).all()
    return {"chart_id": row.id, "periods": [
        {"level": r.level, "lords": r.lords.split(">"), "start": r.start_utc, "end": r.end_utc} for r in rows]}


@router.get("/{profile_id}/yogas")
def get_yogas(profile_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Rule-based yoga/dosha indicators, each with the exact rule applied. Persisted per rule version."""
    row = get_or_create_chart(db, _profile(db, user, profile_id))
    return {"chart_id": row.id, **get_analysis(db, row)}


@router.get("/{profile_id}/transits")
def get_transits(profile_id: uuid.UUID, at: datetime | None = None, user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    """Current (or given-time) planetary positions related to this natal chart (gochar)."""
    row = get_or_create_chart(db, _profile(db, user, profile_id))
    return transits.gochar(row.chart, at or datetime.now(UTC))
