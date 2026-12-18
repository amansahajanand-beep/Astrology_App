import uuid
from datetime import datetime

from sqlalchemy import (BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, Uuid, event, func)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Wallet(Base):
    __tablename__ = "wallets"
    __table_args__ = (CheckConstraint("balance_paise >= 0", name="ck_wallet_balance_nonneg"),
                      CheckConstraint("free_seconds >= 0", name="ck_wallet_free_nonneg"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), unique=True)
    balance_paise: Mapped[int] = mapped_column(BigInteger, default=0)
    free_seconds: Mapped[int] = mapped_column(Integer, default=0)  # one-time free trial pool
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WalletTransaction(Base):
    """Append-only ledger. Never updated or deleted (enforced in ORM and, on PostgreSQL, by a trigger)."""
    __tablename__ = "wallet_transactions"
    __table_args__ = (Index("ix_wtx_wallet_created", "wallet_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    wallet_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("wallets.id"))  # no cascade: financial records persist
    # recharge | promo_credit | refund | adjustment | consultation_debit | free_trial_grant | free_trial_use
    kind: Mapped[str] = mapped_column(String(30))
    amount_paise: Mapped[int] = mapped_column(BigInteger)  # signed
    free_seconds_delta: Mapped[int] = mapped_column(Integer, default=0)
    balance_after_paise: Mapped[int] = mapped_column(BigInteger)
    free_seconds_after: Mapped[int] = mapped_column(Integer, default=0)
    idempotency_key: Mapped[str] = mapped_column(String(120), unique=True)
    consultation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    reference: Mapped[str | None] = mapped_column(String(120))  # e.g. Razorpay payment id
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


@event.listens_for(WalletTransaction, "before_update")
@event.listens_for(WalletTransaction, "before_delete")
def _ledger_is_append_only(*_):
    raise RuntimeError("wallet_transactions is append-only")
