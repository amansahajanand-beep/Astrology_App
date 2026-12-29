from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.ratelimit import client_ip, limit
from app.models import User
from app.schemas.auth import MessageOut
from app.services.privacy import service

router = APIRouter(prefix="/users/me", tags=["privacy"])


class ConsentIn(BaseModel):
    purpose: str = Field(max_length=40)
    granted: bool


class DeleteIn(BaseModel):
    password: str | None = Field(default=None, max_length=128, description="Accounts with a password")
    device_secret: str | None = Field(default=None, max_length=128, description="Guest (device) accounts: the secret from /auth/device")
    confirm: str = Field(max_length=20, description='Must be the word "DELETE"')


@router.get("/consents")
def consents(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"purposes": service.PURPOSES, "required_at_signup": service.REQUIRED_AT_SIGNUP,
            "current": service.current_consents(db, user.id)}


@router.post("/consents", response_model=MessageOut)
def set_consent(data: ConsentIn, request: Request, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    if not data.granted and data.purpose in service.REQUIRED_AT_SIGNUP:
        # Withdrawing a consent the service cannot run without = closing the account.
        return JSONResponse(status_code=409, content={
            "detail": "This consent is required to use the service. Delete your account instead if you withdraw it."})
    service.record_consent(db, user.id, data.purpose, data.granted, client_ip(request))
    db.commit()
    return MessageOut(message="Recorded")


@router.get("/export", dependencies=[Depends(limit("export", 5, 3600))])
def export(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    body = service.export_user_data(db, user)
    return JSONResponse(body, headers={"Content-Disposition": 'attachment; filename="my-data.json"'})


@router.post("/delete", response_model=MessageOut, dependencies=[Depends(limit("erase", 5, 3600))])
def delete_account(data: DeleteIn, request: Request, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    if data.confirm != "DELETE":
        return JSONResponse(status_code=422, content={"detail": 'Type DELETE to confirm'})
    service.erase_account(db, user, data.password, client_ip(request), data.device_secret)
    return MessageOut(message="Your account has been deleted")
