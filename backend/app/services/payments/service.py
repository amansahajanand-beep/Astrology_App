"""Recharge, settlement, refunds, webhooks, reconciliation.

Invariants:
- Order amounts are set by the server; a captured payment is credited only if Razorpay's amount equals ours.
- A wallet is credited at most once per Razorpay payment: ledger key `rzp:pay:<payment_id>` is shared by the checkout
  callback, the webhook and reconciliation, whichever comes first.
- Payment status only moves forward; a late `payment.failed` can never undo a capture.
- A refund first RESERVES the money by debiting the wallet, then calls Razorpay, and compensates if Razorpay says no.
"""
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Payment, Refund, User, Wallet, WalletTransaction, WebhookEvent
from app.services.astrology.engine import as_utc
from app.services.payments.gateway import Gateway, GatewayError, verify_checkout_signature
from app.services.wallet.service import InsufficientFunds, credit, get_wallet, post_entry

REFUND_ACTIVE = ("requested", "processing", "processed")


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------- orders ----------------
def create_order(db: Session, gw: Gateway, user: User, amount_paise: int) -> Payment:
    s = get_settings()
    if not (s.recharge_min_paise <= amount_paise <= s.recharge_max_paise):
        raise HTTPException(422, f"Recharge amount must be between ₹{s.recharge_min_paise // 100} and ₹{s.recharge_max_paise // 100}")
    receipt = f"rc_{uuid.uuid4().hex[:30]}"
    try:
        order = gw.create_order(amount_paise, receipt, {"user_id": str(user.id)})
    except GatewayError as e:
        raise HTTPException(502 if not e.definite else 400, "Could not create the payment order. Please try again.")
    if order.get("amount") != amount_paise or order.get("currency") != "INR":
        raise HTTPException(502, "Payment provider returned an unexpected order")
    p = Payment(user_id=user.id, razorpay_order_id=order["id"], receipt=receipt, amount_paise=amount_paise)
    db.add(p)
    db.commit()
    return p


# ---------------- settlement (the only place a recharge is credited) ----------------
def settle_captured(db: Session, p: Payment, razorpay_payment_id: str, amount_paise: int, currency: str = "INR") -> bool:
    """Credit the wallet for a captured payment. Idempotent. Returns True if this call performed the credit."""
    if p.status in ("captured", "partially_refunded", "refunded"):
        return False
    if amount_paise != p.amount_paise or currency != p.currency:
        p.status = "amount_mismatch"  # never credit; needs a human
        p.razorpay_payment_id = p.razorpay_payment_id or razorpay_payment_id
        db.commit()
        return False
    tx, created = credit(db, p.user_id, p.amount_paise, "recharge", f"rzp:pay:{razorpay_payment_id}",
                         reference=razorpay_payment_id)
    p = db.get(Payment, p.id)
    p.status, p.razorpay_payment_id, p.credit_tx_id = "captured", razorpay_payment_id, tx.id
    p.captured_at = p.captured_at or _now()
    p.failure_reason = None
    db.commit()
    return created


def verify_checkout(db: Session, gw: Gateway, user: User, order_id: str, payment_id: str, signature: str) -> tuple[Payment, str]:
    """Called with the browser's Checkout result. Returns (payment, outcome) where outcome is credited|already|pending."""
    p = db.scalar(select(Payment).where(Payment.razorpay_order_id == order_id, Payment.user_id == user.id))
    if not p:
        raise HTTPException(404, "Order not found")
    if not verify_checkout_signature(p.razorpay_order_id, payment_id, signature, get_settings().razorpay_key_secret):
        raise HTTPException(400, "Payment signature is invalid")
    if p.status in ("captured", "partially_refunded", "refunded"):
        return p, "already"
    try:
        rp = gw.fetch_payment(payment_id)  # never trust the browser for status or amount
    except GatewayError:
        return p, "pending"  # webhook/reconciliation will complete it
    if rp.get("order_id") != p.razorpay_order_id:
        raise HTTPException(400, "Payment does not belong to this order")
    if rp.get("status") != "captured":
        return p, "pending"
    created = settle_captured(db, p, payment_id, rp.get("amount", -1), rp.get("currency", "INR"))
    return db.get(Payment, p.id), "credited" if created else "already"


# ---------------- refunds ----------------
def request_refund(db: Session, gw: Gateway, admin: User, payment_id: uuid.UUID, amount_paise: int, reason: str,
                   key: str) -> Refund:
    existing = db.scalar(select(Refund).where(Refund.idempotency_key == key))
    if existing:
        return existing
    p = db.get(Payment, payment_id)
    if not p or p.status not in ("captured", "partially_refunded"):
        raise HTTPException(409, "Only captured payments can be refunded")
    reserved = db.scalar(select(func.coalesce(func.sum(Refund.amount_paise), 0)).where(
        Refund.payment_id == p.id, Refund.status.in_(REFUND_ACTIVE)))
    if amount_paise <= 0 or amount_paise > p.amount_paise - reserved:
        raise HTTPException(422, "Refund exceeds the refundable amount of this payment")
    w = get_wallet(db, p.user_id)
    r = Refund(payment_id=p.id, amount_paise=amount_paise, reason=reason, requested_by=admin.id, idempotency_key=key)
    db.add(r)
    try:
        db.flush()
        post_entry(db, w.id, "refund", -amount_paise, f"refund:{r.id}", reference=p.razorpay_payment_id,
                   note=reason, created_by=admin.id)  # reserve: money leaves the wallet BEFORE we call Razorpay
        db.commit()
    except InsufficientFunds:
        db.rollback()
        raise HTTPException(409, "The user has already spent this money; only the unspent wallet balance can be refunded")
    except IntegrityError:
        db.rollback()
        return db.scalar(select(Refund).where(Refund.idempotency_key == key))
    try:
        rz = gw.refund(p.razorpay_payment_id, amount_paise, f"rf_{r.id.hex[:30]}", {"refund_id": str(r.id)})
    except GatewayError as e:
        if e.definite:
            _reverse_refund(db, r)
            raise HTTPException(400, f"Razorpay rejected the refund: {e}")
        return r  # outcome unknown: stays 'requested' with the wallet debited; reconciliation resolves it
    r.razorpay_refund_id = rz.get("id")
    r.status = "processed" if rz.get("status") == "processed" else "processing"
    if r.status == "processed":
        _mark_processed(db, r)
    db.commit()
    return r


def _reverse_refund(db: Session, r: Refund) -> None:
    """Give the reserved money back to the wallet. Idempotent."""
    p = db.get(Payment, r.payment_id)
    w = get_wallet(db, p.user_id)
    post_entry(db, w.id, "refund_reversal", r.amount_paise, f"refund-reverse:{r.id}", reference=p.razorpay_payment_id,
               note="refund did not complete")
    r.status = "failed"
    db.commit()


def _mark_processed(db: Session, r: Refund) -> None:
    if r.status == "processed" and r.processed_at:
        return
    r.status, r.processed_at = "processed", _now()
    p = db.get(Payment, r.payment_id)
    total = db.scalar(select(func.coalesce(func.sum(Refund.amount_paise), 0)).where(
        Refund.payment_id == p.id, Refund.status == "processed", Refund.id != r.id)) + r.amount_paise
    p.refunded_paise = total
    p.status = "refunded" if total >= p.amount_paise else "partially_refunded"


# ---------------- webhooks ----------------
def process_event(db: Session, event: dict) -> str:
    """Apply one verified webhook event. Returns 'processed' or 'ignored'."""
    typ, payload = event.get("event", ""), event.get("payload", {})
    pay = (payload.get("payment") or {}).get("entity") or {}
    if typ in ("payment.captured", "order.paid"):
        if typ == "order.paid":
            pay = pay or {}
        order_id = pay.get("order_id") or ((payload.get("order") or {}).get("entity") or {}).get("id")
        p = db.scalar(select(Payment).where(Payment.razorpay_order_id == order_id)) if order_id else None
        if not p or not pay.get("id"):
            return "ignored"
        settle_captured(db, p, pay["id"], pay.get("amount", -1), pay.get("currency", "INR"))
        return "processed"
    if typ == "payment.failed":
        p = db.scalar(select(Payment).where(Payment.razorpay_order_id == pay.get("order_id")))
        if not p:
            return "ignored"
        if p.status == "created":  # forward-only: a failed attempt never overrides a capture
            p.failure_reason = (pay.get("error_description") or "payment failed")[:300]
            db.commit()
        return "processed"
    if typ in ("refund.processed", "refund.failed"):
        rf = (payload.get("refund") or {}).get("entity") or {}
        r = db.scalar(select(Refund).where(Refund.razorpay_refund_id == rf.get("id"))) if rf.get("id") else None
        if not r:
            note = (rf.get("notes") or {}).get("refund_id")  # refund created but our response was lost
            r = db.get(Refund, uuid.UUID(note)) if note else None
            if r and rf.get("id"):
                r.razorpay_refund_id = rf["id"]
        if not r:
            return "ignored"
        if typ == "refund.processed" and r.status != "failed":
            _mark_processed(db, r)
        elif typ == "refund.failed" and r.status != "processed":
            _reverse_refund(db, r)
        db.commit()
        return "processed"
    return "ignored"


def handle_webhook(db: Session, event_id: str, event: dict) -> str:
    row = db.scalar(select(WebhookEvent).where(WebhookEvent.event_id == event_id))
    if row and row.status in ("processed", "ignored"):
        return "duplicate"
    if not row:
        row = WebhookEvent(event_id=event_id, event_type=event.get("event", "unknown"), payload=event)
        db.add(row)
        try:
            db.commit()
        except IntegrityError:  # concurrent delivery of the same event
            db.rollback()
            return "duplicate"
    row.attempts += 1
    db.commit()  # persist the attempt even if processing fails and rolls back
    try:
        row.status = process_event(db, event)
        row.error, row.processed_at = None, _now()
        db.commit()
        return row.status
    except Exception as e:  # leave it retryable: the endpoint returns 500 so Razorpay redelivers
        db.rollback()
        row = db.scalar(select(WebhookEvent).where(WebhookEvent.event_id == event_id))
        row.status, row.error = "failed", str(e)[:500]
        db.commit()
        raise


# ---------------- reconciliation ----------------
def ledger_integrity(db: Session) -> list[dict]:
    """Every wallet balance must equal the sum of its ledger entries (and the free pool likewise)."""
    bad = []
    sums = {w: (a, f, t) for w, a, f, t in db.execute(select(
        WalletTransaction.wallet_id, func.sum(WalletTransaction.amount_paise), func.sum(WalletTransaction.free_seconds_delta), func.sum(WalletTransaction.tokens_delta)
    ).group_by(WalletTransaction.wallet_id))}
    for w in db.scalars(select(Wallet)):
        a, f, t = sums.get(w.id, (0, 0, 0))
        if int(a or 0) != w.balance_paise or int(f or 0) != w.free_seconds or int(t or 0) != w.tokens:
            bad.append({"wallet_id": str(w.id), "balance": w.balance_paise, "ledger_sum": int(a or 0),
                        "free": w.free_seconds, "free_ledger_sum": int(f or 0)})
    return bad


def reconcile(db: Session, gw: Gateway, now: datetime | None = None) -> dict:
    now = as_utc(now or _now())
    rep = {"settled_missed": 0, "amount_mismatch": [], "stale_orders": 0, "refunds_resolved": 0,
           "refunds_unresolved": [], "ledger_mismatches": []}
    # 1. orders that were paid but whose webhook/callback never arrived
    for p in db.scalars(select(Payment).where(Payment.status == "created", Payment.created_at < now - timedelta(minutes=10))):
        try:
            items = gw.order_payments(p.razorpay_order_id)
        except GatewayError:
            continue
        cap = next((i for i in items if i.get("status") == "captured"), None)
        if cap:
            if settle_captured(db, p, cap["id"], cap.get("amount", -1), cap.get("currency", "INR")):
                rep["settled_missed"] += 1
        elif as_utc(p.created_at) < now - timedelta(days=1):
            rep["stale_orders"] += 1
    rep["amount_mismatch"] = [str(p.id) for p in db.scalars(select(Payment).where(Payment.status == "amount_mismatch"))]
    # 2. refunds stuck in 'requested'/'processing': ask Razorpay what happened
    for r in db.scalars(select(Refund).where(Refund.status.in_(("requested", "processing")),
                                             Refund.created_at < now - timedelta(minutes=10))):
        p = db.get(Payment, r.payment_id)
        try:
            items = gw.payment_refunds(p.razorpay_payment_id)
        except GatewayError:
            rep["refunds_unresolved"].append(str(r.id)); continue
        mine = next((i for i in items if (i.get("notes") or {}).get("refund_id") == str(r.id) or i.get("id") == r.razorpay_refund_id), None)
        if mine and mine.get("status") == "processed":
            r.razorpay_refund_id = mine["id"]; _mark_processed(db, r); db.commit(); rep["refunds_resolved"] += 1
        elif mine and mine.get("status") == "failed":
            _reverse_refund(db, r); rep["refunds_resolved"] += 1
        elif not mine and r.status == "requested":
            _reverse_refund(db, r); rep["refunds_resolved"] += 1  # Razorpay never created it: return the reserved money
        else:
            rep["refunds_unresolved"].append(str(r.id))
    rep["ledger_mismatches"] = ledger_integrity(db)
    return rep
