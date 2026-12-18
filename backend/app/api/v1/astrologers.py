from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import Astrologer
from app.schemas.persona import AstrologerPublic

router = APIRouter(prefix="/astrologers", tags=["astrologers"])


@router.get("", response_model=list[AstrologerPublic])
def list_astrologers(specialization: str | None = None, language: str | None = None,
                     db: Session = Depends(get_db)):
    """Public marketplace listing: only enabled personas, ordered for display."""
    rows = db.scalars(select(Astrologer).where(Astrologer.is_active.is_(True))
                      .order_by(Astrologer.sort_order, Astrologer.name)).all()
    if specialization:
        rows = [a for a in rows if specialization.lower() in (s.lower() for s in a.specializations)]
    if language:
        rows = [a for a in rows if language in a.languages]
    return rows


@router.get("/{slug}", response_model=AstrologerPublic)
def get_astrologer(slug: str, db: Session = Depends(get_db)):
    a = db.scalar(select(Astrologer).where(Astrologer.slug == slug, Astrologer.is_active.is_(True)))
    if not a:
        raise HTTPException(404, "Astrologer not found")
    return a
