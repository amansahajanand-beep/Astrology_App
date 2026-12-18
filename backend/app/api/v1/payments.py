import json

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.models import Payment, User
from app.services.payments import service as svc
from app.services.payments.gateway import Gateway, get_gateway, verify_webhook_signature

router = APIRouter(prefix="/payments", tags=["payments"])


class OrderIn(BaseModel):
    amount_paise: int = Field(gt=0)


class VerifyIn(BaseModel):
    razorpay_order_id: str = Field(max_length=40)
    razorpay_payment_id: str = Field(max_length=40)
    razorpay_signature: str = Field(max_length=200)


@router.post("/orders", status_code=201)
def create_order(data: OrderIn, user: User = Depends(get_current_user), db: Session = Depends(get_db),
                 gw: Gateway = Depends(get_gateway)):
    """Create a Razorpay order for a wallet recharge. The client then opens Razorpay Checkout with these values."""
    p = svc.create_order(db, gw, user, data.amount_paise)
    return {"order_id": p.razorpay_order_id, "amount_paise": p.amount_paise, "currency": p.currency,
            "key_id": gw.key_id, "payment_id": p.id}


@router.post("/verify")
def verify(data: VerifyIn, user: User = Depends(get_current_user), db: Session = Depends(get_db),
           gw: Gateway = Depends(get_gateway)):
    p, outcome = svc.verify_checkout(db, gw, user, data.razorpay_order_id, data.razorpay_payment_id, data.razorpay_signature)
    return {"status": p.status, "outcome": outcome}  # outcome 'pending': the webhook will credit shortly


@router.get("")
def my_payments(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Payment).where(Payment.user_id == user.id).order_by(Payment.created_at.desc()).limit(100)).all()
    return [{"id": p.id, "amount_paise": p.amount_paise, "status": p.status, "refunded_paise": p.refunded_paise,
             "created_at": p.created_at, "captured_at": p.captured_at} for p in rows]


@router.post("/webhook/razorpay", include_in_schema=False)
async def razorpay_webhook(request: Request, db: Session = Depends(get_db),
                           x_razorpay_signature: str | None = Header(default=None),
                           x_razorpay_event_id: str | None = Header(default=None)):
    raw = await request.body()  # verify against the exact bytes Razorpay signed, before parsing
    if not verify_webhook_signature(raw, x_razorpay_signature, get_settings().razorpay_webhook_secret):
        raise HTTPException(401, "Invalid signature")
    if not x_razorpay_event_id:
        raise HTTPException(400, "Missing event id")
    try:
        event = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "Invalid JSON")
    try:
        result = svc.handle_webhook(db, x_razorpay_event_id, event)
    except Exception:
        raise HTTPException(500, "Processing failed; will be retried")
    return {"status": result}
