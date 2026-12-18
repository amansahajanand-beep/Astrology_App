import uuid

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.models import Payment, Refund, User, WebhookEvent
from app.services.knowledge.service import audit
from app.services.payments import service as svc
from app.services.payments.gateway import Gateway, get_gateway

router = APIRouter(prefix="/admin/payments", tags=["admin-payments"])


class RefundIn(BaseModel):
    amount_paise: int = Field(gt=0)
    reason: str = Field(min_length=5, max_length=500)
    idempotency_key: str = Field(min_length=8, max_length=100)


@router.get("")
def list_payments(status: str | None = None, page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=200),
                  _: User = Depends(require_admin), db: Session = Depends(get_db)):
    q = select(Payment).order_by(Payment.created_at.desc())
    if status:
        q = q.where(Payment.status == status)
    return [{"id": p.id, "user_id": p.user_id, "order_id": p.razorpay_order_id, "payment_id": p.razorpay_payment_id,
             "amount_paise": p.amount_paise, "status": p.status, "refunded_paise": p.refunded_paise,
             "failure_reason": p.failure_reason, "created_at": p.created_at}
            for p in db.scalars(q.limit(size).offset((page - 1) * size))]


@router.post("/{payment_id}/refund", status_code=201)
def refund(payment_id: uuid.UUID, data: RefundIn, admin: User = Depends(require_admin), db: Session = Depends(get_db),
           gw: Gateway = Depends(get_gateway)):
    r = svc.request_refund(db, gw, admin, payment_id, data.amount_paise, data.reason, f"admin:{data.idempotency_key}")
    audit(db, admin, "payment.refund", "refund", r.id, payment_id=str(payment_id), amount_paise=data.amount_paise,
          reason=data.reason, status=r.status)
    db.commit()
    return {"refund_id": r.id, "status": r.status, "amount_paise": r.amount_paise}


@router.get("/refunds")
def list_refunds(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [{"id": r.id, "payment_id": r.payment_id, "amount_paise": r.amount_paise, "status": r.status,
             "reason": r.reason, "created_at": r.created_at}
            for r in db.scalars(select(Refund).order_by(Refund.created_at.desc()).limit(200))]


@router.get("/webhook-events")
def webhook_events(status: str | None = None, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    q = select(WebhookEvent).order_by(WebhookEvent.received_at.desc()).limit(200)
    if status:
        q = q.where(WebhookEvent.status == status)
    return [{"event_id": e.event_id, "type": e.event_type, "status": e.status, "attempts": e.attempts,
             "error": e.error, "received_at": e.received_at} for e in db.scalars(q)]


@router.post("/reconcile")
def reconcile(_: User = Depends(require_admin), db: Session = Depends(get_db), gw: Gateway = Depends(get_gateway)):
    return svc.reconcile(db, gw)


@router.get("/ledger-integrity")
def integrity(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    bad = svc.ledger_integrity(db)
    return {"ok": not bad, "mismatches": bad}
