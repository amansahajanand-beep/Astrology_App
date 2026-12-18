import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.v1.matching import own_profile
from app.core.database import get_db
from app.models import Report, User
from app.services.horoscope import service

router = APIRouter(prefix="/reports", tags=["reports"])


class PurchaseIn(BaseModel):
    type: Literal["kundali", "matching", "transit"]
    profile_id: uuid.UUID
    partner_profile_id: uuid.UUID | None = None
    idempotency_key: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


def _row(r: Report, with_payload=False):
    out = {"id": r.id, "type": r.type, "title": service.CATALOG[r.type]["title"], "profile_id": r.profile_id,
           "partner_profile_id": r.partner_profile_id, "price_paise": r.price_paise, "created_at": r.created_at}
    if with_payload:
        out["payload"] = r.payload
    return out


@router.get("/catalog")
def catalog():
    return [{"type": k, **v, "price_paise": service.price_of(k)} for k, v in service.CATALOG.items()]


@router.post("", status_code=201)
def buy(body: PurchaseIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = own_profile(db, user, body.profile_id)
    partner = None
    if service.CATALOG[body.type]["needs_partner"]:
        if not body.partner_profile_id or body.partner_profile_id == body.profile_id:
            raise HTTPException(422, "Matching needs a second, different birth profile")
        partner = own_profile(db, user, body.partner_profile_id)
    elif body.partner_profile_id:
        raise HTTPException(422, "This report does not use a second profile")
    rep, _created = service.purchase(db, user.id, body.type, p, partner, body.idempotency_key)
    return _row(rep, with_payload=True)


@router.get("")
def my_reports(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=50), user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    rows = db.scalars(select(Report).where(Report.user_id == user.id).order_by(Report.created_at.desc())
                      .offset((page - 1) * size).limit(size)).all()
    return [_row(r) for r in rows]


@router.get("/{report_id}")
def get_report(report_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = db.scalar(select(Report).where(Report.id == report_id, Report.user_id == user.id))
    if not r:
        raise HTTPException(404, "Report not found")
    return _row(r, with_payload=True)
