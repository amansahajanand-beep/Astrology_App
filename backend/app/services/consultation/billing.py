"""Server-authoritative per-second billing.

Rules (all enforced here, never by the client):
- The clock starts when the FIRST successful AI reply is delivered, not at session creation.
- The clock is paused while an AI turn is in flight and resumes only when a reply is delivered, so waiting for
  the AI is not billed. A failed turn is never billed and does not (re)start the clock.
- Whole seconds only; the one-time free pool is spent before any money.
- Charge is CUMULATIVE: charged = ceil(paid_seconds * rate_paise_per_min / 60). Each settlement debits only the
  difference, so rounding never compounds (total over-rounding is < 1 paisa).
- The balance can never go negative. If money runs out mid-interval the uncollectable remainder is recorded as
  `shortfall_paise` (absorbed by the platform) and the consultation ends.
"""
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Consultation, Wallet
from app.services.astrology.engine import as_utc
from app.services.wallet.service import InsufficientFunds, get_wallet, post_entry

PENDING_STALE_SECONDS = 180


def utcnow() -> datetime:
    return datetime.now(UTC)


def cost_paise(paid_seconds: int, rate_paise_per_min: int) -> int:
    return -(-paid_seconds * rate_paise_per_min // 60)  # ceil


def coverage_seconds(wallet: Wallet, rate_paise_per_min: int) -> int:
    """Seconds the wallet can still pay for: free pool + whole seconds the balance buys."""
    if rate_paise_per_min <= 0:
        return 10**9
    return wallet.free_seconds + (wallet.balance_paise * 60) // rate_paise_per_min


@dataclass
class Snapshot:
    seconds_left: int
    charged_paise: int
    free_seconds_used: int
    paid_seconds: int
    balance_paise: int
    free_seconds: int
    exhausted: bool
    low_balance: bool  # True only the first time the warning threshold is crossed
    tokens: int = 0


def lock(db: Session, consultation_id: uuid.UUID) -> Consultation:
    c = db.scalar(select(Consultation).where(Consultation.id == consultation_id).with_for_update())
    if not c:
        raise HTTPException(404, "Consultation not found")
    return c


def settle(db: Session, c: Consultation, now: datetime | None = None) -> Snapshot:
    """Charge for the time elapsed since the last settlement. Caller holds the row lock and commits."""
    now = as_utc(now or utcnow())
    w = get_wallet(db, c.user_id)
    db.refresh(w)
    exhausted = False
    since = as_utc(c.clock_running_since) if c.clock_running_since else None
    elapsed = int((now - since).total_seconds()) if since else 0
    if c.status == "active" and elapsed > 0:
        c.clock_running_since = since + timedelta(seconds=elapsed)  # keep the fractional remainder for next time
        use_free = min(w.free_seconds, elapsed)
        paid = elapsed - use_free
        if use_free:
            post_entry(db, w.id, "free_trial_use", 0, f"c:{c.id}:free:{c.free_seconds_used + use_free}",
                       free_delta=-use_free, consultation_id=c.id)
            c.free_seconds_used += use_free
        if paid:
            new_total = c.paid_seconds + paid
            target = cost_paise(new_total, c.rate_paise_per_min)
            delta = target - c.charged_paise
            db.refresh(w)
            if delta > w.balance_paise:  # cannot collect everything: take what exists, record the rest
                c.shortfall_paise += delta - w.balance_paise
                delta, exhausted = w.balance_paise, True
                target = c.charged_paise + delta
            if delta > 0:
                try:
                    post_entry(db, w.id, "consultation_debit", -delta, f"c:{c.id}:paid:{new_total}",
                               consultation_id=c.id)
                except InsufficientFunds:  # lost a race with another debit: take nothing, end the session
                    c.shortfall_paise += delta
                    delta, exhausted = 0, True
                    target = c.charged_paise
            c.paid_seconds = new_total
            c.charged_paise = target
    db.refresh(w)
    left = coverage_seconds(w, c.rate_paise_per_min)
    if c.billing_started_at is not None and left <= 0:
        exhausted = True
    cfg = get_settings()
    warn = (c.billing_started_at is not None and not c.warned_low_balance and 0 < left <= cfg.low_balance_warn_seconds)
    if warn:
        c.warned_low_balance = True
    return Snapshot(left, c.charged_paise, c.free_seconds_used, c.paid_seconds, w.balance_paise, w.free_seconds,
                    exhausted, warn, w.tokens)


def end(db: Session, c: Consultation, reason: str, now: datetime | None = None) -> Consultation:
    """Settle up to `now` and close the consultation. Idempotent."""
    if c.status == "ended":
        return c
    now = as_utc(now or utcnow())
    settle(db, c, now)
    c.status, c.end_reason, c.ended_at = "ended", reason, now
    c.clock_running_since, c.turn_pending = None, False
    db.commit()
    return c


def refresh_state(db: Session, consultation_id: uuid.UUID, now: datetime | None = None) -> tuple[Consultation, Snapshot]:
    """Lock, settle, and apply the automatic end rules (money exhausted / idle). Commits."""
    now = as_utc(now or utcnow())
    c = lock(db, consultation_id)
    if c.status == "ended":
        db.commit()
        return c, _snapshot(db, c)
    cfg = get_settings()
    if c.turn_pending and c.turn_pending_since and (now - as_utc(c.turn_pending_since)).total_seconds() > PENDING_STALE_SECONDS:
        c.turn_pending, c.turn_pending_since = False, None  # crashed/abandoned turn: unblock; paused time stays unbilled
        if c.billing_started_at and c.clock_running_since is None:
            c.clock_running_since = now
    idle_deadline = as_utc(c.last_activity_at) + timedelta(seconds=cfg.idle_timeout_seconds)
    if not c.turn_pending and now >= idle_deadline:
        end(db, c, "idle", idle_deadline)  # charge only up to the idle deadline, not beyond
        return c, _snapshot(db, c)
    snap = settle(db, c, now)
    if snap.exhausted:
        end(db, c, "low_balance", now)
        return c, _snapshot(db, c)
    db.commit()
    return c, snap


def _snapshot(db: Session, c: Consultation) -> Snapshot:
    w = get_wallet(db, c.user_id)
    return Snapshot(max(0, coverage_seconds(w, c.rate_paise_per_min)), c.charged_paise, c.free_seconds_used,
                    c.paid_seconds, w.balance_paise, w.free_seconds, False, False, w.tokens)


def sweep(db: Session, now: datetime | None = None) -> dict:
    """Run periodically (every ~30s) so consultations whose client disconnected still stop and settle."""
    out = {"checked": 0, "ended": 0}
    for cid in db.scalars(select(Consultation.id).where(Consultation.status == "active")).all():
        out["checked"] += 1
        c, _ = refresh_state(db, cid, now)
        out["ended"] += c.status == "ended"
    return out
