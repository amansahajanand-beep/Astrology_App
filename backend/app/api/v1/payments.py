import hashlib
import json
import logging
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.models import Payment, User
from app.models.billing import Subscription, WalletTransaction
from app.services.payments import play
from app.services.wallet.service import credit_tokens, get_wallet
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


class PlayVerifyIn(BaseModel):
    product_id: str = Field(min_length=1, max_length=100)
    purchase_token: str = Field(min_length=10, max_length=4096)
    tokens: int | None = Field(default=None, ge=1, le=100000)  # amount the app says it sold (used in trust mode only)


@router.get("/play/packs")
def play_packs():
    """Token packs the Android app may sell: product id -> tokens. Create the same product ids in Play Console."""
    return [{"product_id": k, "tokens": v} for k, v in play.token_packs().items()]


@router.post("/play/verify")
def play_verify(data: PlayVerifyIn, user: User = Depends(get_current_user), db: Session = Depends(get_db),
                v: play.PlayVerifier = Depends(play.get_play_verifier)):
    """Credit tokens for a Google Play purchase. Safe to retry: a purchase token is credited exactly once."""
    cfg = get_settings()
    table = play.token_packs().get(data.product_id)
    if cfg.play_verify_mode == "trust":
        tokens = data.tokens or table  # testing mode: the app's amount wins, the table is only a fallback
    else:
        tokens = table  # verified mode: only the server's table counts, an app-supplied amount is never trusted
        if data.tokens and data.tokens != table:
            logging.getLogger("play").warning("App sent tokens=%s for %s but the server table says %s",
                                              data.tokens, data.product_id, table)
    if not tokens:
        raise HTTPException(404, "Unknown product")
    try:
        info = v.get(data.product_id, data.purchase_token)
    except play.PlayError as e:
        logging.getLogger("play").warning("Play verify failed for %s: %s", data.product_id, e)
        raise HTTPException(400 if e.definite else 503, "Purchase could not be verified" if e.definite else
                            "Google Play is unreachable, try again")
    state = info.get("purchaseState", 0)
    if state == 2:
        return {"status": "pending", "tokens_added": 0}  # pay-later methods: call again once it completes
    if state != 0:
        raise HTTPException(402, "This purchase was cancelled")
    tx, created = credit_tokens(db, user.id, tokens, "token_purchase", play.ledger_key(data.purchase_token),
                                reference=info.get("orderId"), note=f"play:{data.product_id}")
    if tx.wallet_id != get_wallet(db, user.id).id:
        raise HTTPException(409, "This purchase was already redeemed by another account")
    try:  # consumable: consume so the user can buy it again (retried on later calls if this fails)
        if info.get("consumptionState", 0) == 0:
            v.consume(data.product_id, data.purchase_token)
    except play.PlayError:
        pass
    w = get_wallet(db, user.id)
    db.refresh(w)
    return {"status": "credited" if created else "already_credited", "tokens_added": tokens if created else 0, "credited_tokens": tokens,
            "tokens": w.tokens, "tokens_per_reply": get_settings().tokens_per_reply}


class SubVerifyIn(BaseModel):
    product_id: str = Field(min_length=1, max_length=100)
    purchase_token: str = Field(min_length=10, max_length=4096)
    order_id: str | None = Field(default=None, max_length=120)  # Play order id of this billing period (trust mode)
    tokens: int | None = Field(default=None, ge=1, le=100000)  # trust mode only


_SUB_VALID = {"SUBSCRIPTION_STATE_ACTIVE", "SUBSCRIPTION_STATE_IN_GRACE_PERIOD", "SUBSCRIPTION_STATE_CANCELED"}


def _sub_out(sub: Subscription | None, w=None) -> dict:
    if sub is None:
        return {"active": False}
    now = datetime.now(UTC)
    exp = sub.expires_at if sub.expires_at is None or sub.expires_at.tzinfo else sub.expires_at.replace(tzinfo=UTC)
    return {"active": bool(exp and exp > now), "product_id": sub.product_id, "subscription_status": sub.status,
            "auto_renewing": sub.auto_renewing, "expires_at": exp, "periods_credited": sub.periods_credited}


@router.get("/play/subscriptions")
def play_subscription_plans():
    """Subscription plans the app may sell. Create the same product ids as subscriptions in Play Console."""
    return [{"product_id": k, "first_period_tokens": v["first"], "renewal_tokens": v["renewal"], "period_days": v["days"]}
            for k, v in play.subscription_plans().items()]


@router.get("/play/subscription")
def my_subscription(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id).order_by(Subscription.created_at.desc()))
    return _sub_out(sub)


@router.post("/play/subscriptions/verify", include_in_schema=False)  # plural alias used by the Android app
@router.post("/play/subscription/verify")
def play_subscription_verify(data: SubVerifyIn, user: User = Depends(get_current_user), db: Session = Depends(get_db),
                             v=Depends(play.get_play_verifier)):
    """Start or renew a Google Play subscription and credit that period's tokens, exactly once per Play order.
    The app calls this after buying, and again on app start / after a renewal (re-send the current purchase token)."""
    cfg = get_settings()
    plan = play.subscription_plans().get(data.product_id)
    if not plan:
        raise HTTPException(404, "Unknown subscription")
    try:
        info = v.get_subscription(data.purchase_token)
    except play.PlayError as e:
        logging.getLogger("play").warning("Play subscription verify failed for %s: %s", data.product_id, e)
        raise HTTPException(400 if e.definite else 503, "Subscription could not be verified" if e.definite else
                            "Google Play is unreachable, try again")
    state = info.get("subscriptionState", "")
    if state == "SUBSCRIPTION_STATE_PENDING":
        return {"status": "pending", "tokens_added": 0}
    if state not in _SUB_VALID:
        raise HTTPException(402, "This subscription is not active")
    line = (info.get("lineItems") or [{}])[0]
    if line.get("productId") and line["productId"] != data.product_id:
        raise HTTPException(400, "Subscription does not match the product")
    now = datetime.now(UTC)
    trusted = bool(info.get("trusted"))
    expiry = now + timedelta(days=plan["days"])
    if line.get("expiryTime"):
        expiry = datetime.fromisoformat(line["expiryTime"].replace("Z", "+00:00"))
    th = hashlib.sha256(data.purchase_token.encode()).hexdigest()
    sub = db.scalar(select(Subscription).where(Subscription.token_hash == th))
    if sub and sub.user_id != user.id:
        raise HTTPException(409, "This subscription belongs to another account")
    if sub is None:
        sub = Subscription(user_id=user.id, product_id=data.product_id, token_hash=th, periods_credited=0,
                           started_at=now)
        db.add(sub)
        db.flush()
    sub_exp = sub.expires_at if sub.expires_at is None or sub.expires_at.tzinfo else sub.expires_at.replace(tzinfo=UTC)
    order_id = info.get("latestOrderId") or data.order_id
    if trusted and not order_id:
        # trust mode without an order id: allow one credit per period, only after the previous period ended
        if sub.periods_credited and sub_exp and sub_exp > now:
            db.commit()
            return {"status": "already_credited", "tokens_added": 0, **_sub_out(sub),
                    "tokens": get_wallet(db, user.id).tokens}
        order_id = f"TRUST-{th[:16]}-{sub.periods_credited + 1}"
    if not order_id:
        raise HTTPException(400, "Subscription has no order id")
    first = sub.periods_credited == 0 and ".." not in order_id
    amount = plan["first"] if first else plan["renewal"]
    if trusted and cfg.play_verify_mode == "trust" and data.tokens:
        amount = data.tokens
    tx, created = credit_tokens(db, user.id, amount, "subscription_credit", f"playsub:{order_id}",
                                reference=order_id, note=f"play-sub:{data.product_id}")
    if tx.wallet_id != get_wallet(db, user.id).id:
        raise HTTPException(409, "This subscription period was already credited to another account")
    sub = db.get(Subscription, sub.id)
    sub.expires_at, sub.last_order_id = expiry, order_id
    sub.status = "canceled" if state == "SUBSCRIPTION_STATE_CANCELED" else "active"
    sub.auto_renewing = bool((line.get("autoRenewingPlan") or {}).get("autoRenewEnabled", not trusted))
    if created:
        sub.periods_credited += 1
    db.commit()
    if info.get("acknowledgementState") == "ACKNOWLEDGEMENT_STATE_PENDING":
        try:
            v.acknowledge_subscription(data.product_id, data.purchase_token)
        except play.PlayError:
            pass
    w = get_wallet(db, user.id)
    db.refresh(w)
    return {"status": "credited" if created else "already_credited", "tokens_added": amount if created else 0,
            "tokens": w.tokens, **_sub_out(sub)}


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
