import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import BirthProfile, User
from app.services.horoscope import service

router = APIRouter(prefix="/matching", tags=["matching"])


class MatchIn(BaseModel):
    groom_profile_id: uuid.UUID
    bride_profile_id: uuid.UUID


def own_profile(db: Session, user: User, pid: uuid.UUID) -> BirthProfile:
    p = db.scalar(select(BirthProfile).where(BirthProfile.id == pid, BirthProfile.user_id == user.id,
                                             BirthProfile.deleted_at.is_(None)))
    if not p:
        raise HTTPException(404, "Birth profile not found")
    return p


@router.post("")
def run_matching(body: MatchIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Free Ashtakoota score for two of the user's saved profiles. A detailed saved report is a paid product."""
    if body.groom_profile_id == body.bride_profile_id:
        raise HTTPException(422, "Choose two different birth profiles")
    return service.match(db, own_profile(db, user, body.groom_profile_id), own_profile(db, user, body.bride_profile_id))
