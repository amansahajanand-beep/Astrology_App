"""Wallet + append-only ledger. Every balance change is one conditional UPDATE (never below zero)
plus one ledger row, in the caller's transaction, guarded by a unique idempotency key."""
import uuid

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Wallet, WalletTransaction


class InsufficientFunds(Exception):
    pass


def get_wallet(db: Session, user_id: uuid.UUID, trial_seconds: int | None = None, welcome_tokens: int = 0) -> Wallet:
    """Fetch the user's wallet, creating it (with the one-time free trial) on first use."""
    w = db.scalar(select(Wallet).where(Wallet.user_id == user_id))
    if w:
        return w
    secs = get_settings().free_trial_seconds if trial_seconds is None else trial_seconds
    try:
        w = Wallet(user_id=user_id, balance_paise=0, free_seconds=secs, tokens=welcome_tokens)
        db.add(w)
        db.flush()
        db.add(WalletTransaction(wallet_id=w.id, kind="free_trial_grant", amount_paise=0, free_seconds_delta=secs,
                                 balance_after_paise=0, free_seconds_after=secs, tokens_delta=welcome_tokens,
                                 tokens_after=welcome_tokens, idempotency_key=f"trial:{user_id}"))
        db.commit()
    except IntegrityError:  # concurrent creation: the other request won
        db.rollback()
        w = db.scalar(select(Wallet).where(Wallet.user_id == user_id))
    return w


def post_entry(db: Session, wallet_id: uuid.UUID, kind: str, amount_paise: int, key: str, *, free_delta: int = 0, tokens_delta: int = 0,
               consultation_id: uuid.UUID | None = None, reference: str | None = None, note: str | None = None,
               created_by: uuid.UUID | None = None) -> tuple[WalletTransaction, bool]:
    """Apply a ledger entry once. Returns (entry, created). Does NOT commit: the caller owns the transaction.
    Raises InsufficientFunds (nothing written) if it would make the balance or free pool negative."""
    existing = db.scalar(select(WalletTransaction).where(WalletTransaction.idempotency_key == key))
    if existing:
        return existing, False
    row = db.execute(
        update(Wallet).where(Wallet.id == wallet_id, Wallet.balance_paise + amount_paise >= 0,
                             Wallet.free_seconds + free_delta >= 0, Wallet.tokens + tokens_delta >= 0)
        .values(balance_paise=Wallet.balance_paise + amount_paise, free_seconds=Wallet.free_seconds + free_delta,
                tokens=Wallet.tokens + tokens_delta)
        .returning(Wallet.balance_paise, Wallet.free_seconds, Wallet.tokens)).first()
    if row is None:
        raise InsufficientFunds()
    tx = WalletTransaction(wallet_id=wallet_id, kind=kind, amount_paise=amount_paise, free_seconds_delta=free_delta,
                           balance_after_paise=row[0], free_seconds_after=row[1], tokens_delta=tokens_delta,
                           tokens_after=row[2], idempotency_key=key,
                           consultation_id=consultation_id, reference=reference, note=note, created_by=created_by)
    db.add(tx)
    db.flush()
    return tx, True


def credit(db: Session, user_id: uuid.UUID, amount_paise: int, kind: str, key: str, **kw) -> tuple[WalletTransaction, bool]:
    """Add money (recharge, promo, refund, adjustment). Commits. Idempotent per key, also under races."""
    if amount_paise <= 0:
        raise HTTPException(422, "Credit amount must be positive")
    w = get_wallet(db, user_id)
    try:
        tx, created = post_entry(db, w.id, kind, amount_paise, key, **kw)
        db.commit()
    except IntegrityError:  # same key inserted concurrently
        db.rollback()
        return db.scalar(select(WalletTransaction).where(WalletTransaction.idempotency_key == key)), False
    return tx, created


def adjust(db: Session, user_id: uuid.UUID, amount_paise: int, key: str, note: str, admin_id: uuid.UUID) -> tuple[WalletTransaction, bool]:
    """Admin adjustment, positive or negative. Cannot overdraw."""
    if amount_paise == 0:
        raise HTTPException(422, "Amount must be non-zero")
    w = get_wallet(db, user_id)
    try:
        tx, created = post_entry(db, w.id, "adjustment", amount_paise, key, note=note, created_by=admin_id)
        db.commit()
    except InsufficientFunds:
        db.rollback()
        raise HTTPException(409, "Adjustment would make the balance negative")
    except IntegrityError:
        db.rollback()
        return db.scalar(select(WalletTransaction).where(WalletTransaction.idempotency_key == key)), False
    return tx, created


def credit_tokens(db: Session, user_id: uuid.UUID, tokens: int, kind: str, key: str, **kw) -> tuple[WalletTransaction, bool]:
    """Add tokens (e.g. a Google Play purchase). Commits. Idempotent per key, also under races."""
    if tokens <= 0:
        raise HTTPException(422, "Token amount must be positive")
    w = get_wallet(db, user_id)
    try:
        tx, created = post_entry(db, w.id, kind, 0, key, tokens_delta=tokens, **kw)
        db.commit()
    except IntegrityError:
        db.rollback()
        return db.scalar(select(WalletTransaction).where(WalletTransaction.idempotency_key == key)), False
    return tx, created
