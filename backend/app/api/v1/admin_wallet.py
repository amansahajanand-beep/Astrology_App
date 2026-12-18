from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.models import User
from app.schemas.consultation import AdjustIn
from app.services.knowledge.service import audit
from app.services.wallet import service as wallet

router = APIRouter(prefix="/admin/wallet", tags=["admin-wallet"])


@router.post("/adjust")
def adjust(data: AdjustIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Credit or debit a wallet by hand. Idempotent per key, cannot overdraw, always audited."""
    if data.amount_paise > 0:
        tx, created = wallet.credit(db, data.user_id, data.amount_paise, data.kind, f"admin:{data.idempotency_key}",
                                    note=data.note, created_by=admin.id)
    else:
        tx, created = wallet.adjust(db, data.user_id, data.amount_paise, f"admin:{data.idempotency_key}", data.note, admin.id)
    if created:
        audit(db, admin, "wallet.adjust", "wallet_transaction", tx.id, user_id=str(data.user_id),
              amount_paise=data.amount_paise, note=data.note)
        db.commit()
    return {"transaction_id": tx.id, "created": created, "balance_after_paise": tx.balance_after_paise}
