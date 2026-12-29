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
    tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # welcome tokens: spent per AI reply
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
    tokens_delta: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    tokens_after: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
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


class Subscription(Base):
    """A Google Play subscription (weekly/monthly/yearly). Each billing period grants tokens, once per Play order."""
    __tablename__ = "subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[str] = mapped_column(String(100))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)  # sha256 of the Play purchase token
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | canceled | expired
    auto_renewing: Mapped[bool] = mapped_column(default=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_order_id: Mapped[str | None] = mapped_column(String(120))
    periods_credited: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
