import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import BirthProfile, User
from app.schemas.birth_profile import BirthProfileIn, BirthProfileOut
from app.services.users.birth_time import BirthTimeError, to_utc

router = APIRouter(prefix="/birth-profiles", tags=["birth-profiles"])
MAX_PROFILES = 20


def _owned(db: Session, user: User, pid: uuid.UUID) -> BirthProfile:
    # Filtering by user_id means other users' profiles are indistinguishable from missing ones.
    p = db.scalar(select(BirthProfile).where(
        BirthProfile.id == pid, BirthProfile.user_id == user.id, BirthProfile.deleted_at.is_(None)))
    if not p:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Birth profile not found")
    return p


def _apply(p: BirthProfile, data: BirthProfileIn) -> None:
    try:
        utc, offset = to_utc(data.date_of_birth, data.time_of_birth, data.timezone, data.ambiguous_time_fold)
    except BirthTimeError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))
    for f in ("name", "gender", "date_of_birth", "time_of_birth", "time_accuracy",
              "place_name", "latitude", "longitude", "timezone"):
        setattr(p, f, getattr(data, f))
    p.utc_offset_minutes, p.birth_datetime_utc = offset, utc


def _clear_default(db: Session, user: User) -> None:
    db.execute(update(BirthProfile).where(BirthProfile.user_id == user.id).values(is_default=False))


@router.get("", response_model=list[BirthProfileOut])
def list_profiles(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(select(BirthProfile).where(
        BirthProfile.user_id == user.id, BirthProfile.deleted_at.is_(None)
    ).order_by(BirthProfile.created_at)).all()


@router.post("", response_model=BirthProfileOut, status_code=status.HTTP_201_CREATED)
def create_profile(data: BirthProfileIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    existing = db.scalars(select(BirthProfile).where(
        BirthProfile.user_id == user.id, BirthProfile.deleted_at.is_(None))).all()
    if len(existing) >= MAX_PROFILES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Maximum {MAX_PROFILES} birth profiles")
    p = BirthProfile(user_id=user.id)
    _apply(p, data)
    p.is_default = data.is_default or not existing
    if p.is_default:
        _clear_default(db, user)
    db.add(p)
    db.commit()
    return p


@router.get("/{profile_id}", response_model=BirthProfileOut)
def get_profile(profile_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _owned(db, user, profile_id)


@router.put("/{profile_id}", response_model=BirthProfileOut)
def update_profile(profile_id: uuid.UUID, data: BirthProfileIn, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    p = _owned(db, user, profile_id)
    _apply(p, data)
    if data.is_default:
        _clear_default(db, user)
        p.is_default = True
    db.commit()
    return p


@router.delete("/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_profile(profile_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = _owned(db, user, profile_id)
    p.deleted_at, was_default = datetime.now(UTC), p.is_default
    p.is_default = False
    if was_default:
        nxt = db.scalar(select(BirthProfile).where(
            BirthProfile.user_id == user.id, BirthProfile.deleted_at.is_(None),
            BirthProfile.id != p.id).order_by(BirthProfile.created_at))
        if nxt:
            nxt.is_default = True
    db.commit()
