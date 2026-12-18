import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import BirthProfile, User
from app.services.astrology.panchang import panchang
from app.services.horoscope import service

router = APIRouter(prefix="/horoscope", tags=["horoscope"])


def _today_in(tz: str) -> date:
    return datetime.now(UTC).astimezone(ZoneInfo(tz)).date()


def _check_date(d: date) -> date:
    if not (date(1900, 1, 1) <= d <= date(2100, 12, 31)):
        raise HTTPException(422, "Date must be between 1900 and 2100")
    return d


@router.get("/panchang")
def get_panchang(latitude: float = Query(ge=-66, le=66), longitude: float = Query(ge=-180, le=180),
                 timezone: str = "Asia/Kolkata", on: date | None = None):
    """Panchang for a place. Public. Latitudes beyond +/-66 are refused (sunrise is unreliable near the poles)."""
    try:
        tz = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(422, "Unknown timezone")
    return panchang(_check_date(on or _today_in(timezone)), latitude, longitude, timezone)


@router.get("/daily")
def get_daily(profile_id: uuid.UUID, on: date | None = None, user: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    p = db.scalar(select(BirthProfile).where(BirthProfile.id == profile_id, BirthProfile.user_id == user.id,
                                             BirthProfile.deleted_at.is_(None)))
    if not p:
        raise HTTPException(404, "Birth profile not found")
    day = _check_date(on or _today_in(p.timezone))
    if abs((day - _today_in(p.timezone)).days) > 366:
        raise HTTPException(422, "Daily horoscope is available within one year of today")
    return service.daily(db, p, day)
