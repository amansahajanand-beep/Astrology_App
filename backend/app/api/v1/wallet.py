from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.config import get_settings
from app.models import User, WalletTransaction
from app.services.wallet.service import get_wallet

router = APIRouter(prefix="/wallet", tags=["wallet"])


@router.get("")
def my_wallet(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    w = get_wallet(db, user.id)
    db.refresh(w)
    return {"balance_paise": w.balance_paise, "balance_inr": w.balance_paise / 100, "free_seconds": w.free_seconds,
            "tokens": w.tokens, "tokens_per_reply": get_settings().tokens_per_reply}


@router.get("/transactions")
def transactions(page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=200),
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    w = get_wallet(db, user.id)
    rows = db.scalars(select(WalletTransaction).where(WalletTransaction.wallet_id == w.id)
                      .order_by(WalletTransaction.created_at.desc(), WalletTransaction.id)
                      .limit(size).offset((page - 1) * size)).all()
    return [{"id": r.id, "kind": r.kind, "amount_paise": r.amount_paise, "free_seconds_delta": r.free_seconds_delta, "tokens_delta": r.tokens_delta,
             "tokens_after": r.tokens_after,
             "balance_after_paise": r.balance_after_paise, "consultation_id": r.consultation_id,
             "reference": r.reference, "created_at": r.created_at} for r in rows]
