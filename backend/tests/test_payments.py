import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.main import app
from app.models import AuditLog, Payment, Refund, User, Wallet, WalletTransaction, WebhookEvent
from app.services.payments import service as svc
from app.services.payments.gateway import GatewayError, get_gateway, verify_checkout_signature
from tests.conftest import USER

KS, WS = "key_secret_test", "webhook_secret_test"
P = "/api/v1/payments"


class FakeGateway:
    """TEST-ONLY scripted Razorpay."""
    key_id = "rzp_test_abc"

    def __init__(self):
        self.orders, self.payments, self.refunds_made, self.refund_error, self.listed = [], {}, [], None, []
        self.n = 0

    def create_order(self, amount_paise, receipt, notes):
        self.n += 1
        o = {"id": f"order_{self.n:04d}", "amount": amount_paise, "currency": "INR", "receipt": receipt}
        self.orders.append(o)
        return o

    def fetch_payment(self, pid):
        if pid not in self.payments:
            raise GatewayError("not found", True)
        return self.payments[pid]

    def order_payments(self, oid):
        return [p for p in self.payments.values() if p["order_id"] == oid]

    def refund(self, pid, amount, receipt, notes):
        if self.refund_error:
            raise self.refund_error
        self.n += 1
        r = {"id": f"rfnd_{self.n:04d}", "payment_id": pid, "amount": amount, "status": "pending", "notes": notes}
        self.refunds_made.append(r)
        return r

    def payment_refunds(self, pid):
        return self.listed


@pytest.fixture(autouse=True)
def secrets(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "razorpay_key_secret", KS)
    monkeypatch.setattr(s, "razorpay_webhook_secret", WS)
    monkeypatch.setattr(s, "razorpay_key_id", "rzp_test_abc")


@pytest.fixture
def gw():
    g = FakeGateway()
    app.dependency_overrides[get_gateway] = lambda: g
    return g


@pytest.fixture
def me(client, gw):
    r = client.post("/api/v1/auth/register", json=USER)
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    with client.Session() as db:
        uid = db.scalar(select(User.id))
    return type("M", (), {"c": client, "h": h, "uid": uid, "gw": gw, "db": None})()


def sign(order, pay, secret=KS):
    return hmac.new(secret.encode(), f"{order}|{pay}".encode(), hashlib.sha256).hexdigest()


def new_order(me, amount=50000):
    r = me.c.post(f"{P}/orders", headers=me.h, json={"amount_paise": amount})
    assert r.status_code == 201, r.text
    return r.json()


def captured(me, order, pay_id="pay_1", amount=None, status="captured"):
    me.gw.payments[pay_id] = {"id": pay_id, "order_id": order["order_id"], "status": status,
                              "amount": amount if amount is not None else order["amount_paise"], "currency": "INR"}


def balance(client, uid):
    with client.Session() as db:
        w = db.scalar(select(Wallet).where(Wallet.user_id == uid))
        return w.balance_paise


def post_event(me, event, event_id="evt_1", secret=WS, sig=None):
    raw = json.dumps(event).encode()
    headers = {"X-Razorpay-Signature": sig or hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest(),
               "X-Razorpay-Event-Id": event_id, "Content-Type": "application/json"}
    return me.c.post(f"{P}/webhook/razorpay", content=raw, headers=headers)


def captured_event(order_id, pay_id="pay_1", amount=50000, typ="payment.captured"):
    return {"event": typ, "payload": {"payment": {"entity": {"id": pay_id, "order_id": order_id, "amount": amount,
                                                              "currency": "INR", "status": "captured"}}}}


# ---------- orders ----------
def test_order_amount_limits_and_server_side_amount(me):
    for bad in (100, 4999, 1_000_001, 0, -5):
        assert me.c.post(f"{P}/orders", headers=me.h, json={"amount_paise": bad}).status_code == 422
    o = new_order(me, 25000)
    assert o["amount_paise"] == 25000 and o["key_id"] == "rzp_test_abc" and "secret" not in json.dumps(o).lower()
    assert me.gw.orders[0]["amount"] == 25000
    assert me.c.post(f"{P}/orders", json={"amount_paise": 25000}).status_code == 401


def test_provider_returning_wrong_amount_is_rejected(me, monkeypatch):
    monkeypatch.setattr(me.gw, "create_order", lambda a, r, n: {"id": "order_x", "amount": a + 1, "currency": "INR"})
    assert me.c.post(f"{P}/orders", headers=me.h, json={"amount_paise": 25000}).status_code == 502


def test_not_configured_returns_503(client):
    app.dependency_overrides.pop(get_gateway, None)
    s = get_settings(); old = s.razorpay_key_id; s.razorpay_key_id = ""
    try:
        r = client.post("/api/v1/auth/register", json=USER)
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        assert client.post(f"{P}/orders", headers=h, json={"amount_paise": 25000}).status_code == 503
    finally:
        s.razorpay_key_id = old


# ---------- checkout verification ----------
def test_verify_credits_once(me):
    o = new_order(me); captured(me, o)
    body = {"razorpay_order_id": o["order_id"], "razorpay_payment_id": "pay_1", "razorpay_signature": sign(o["order_id"], "pay_1")}
    r = me.c.post(f"{P}/verify", headers=me.h, json=body)
    assert r.json() == {"status": "captured", "outcome": "credited"} and balance(me.c, me.uid) == 50000
    r2 = me.c.post(f"{P}/verify", headers=me.h, json=body)
    assert r2.json()["outcome"] == "already" and balance(me.c, me.uid) == 50000
    with me.c.Session() as db:
        tx = db.scalar(select(WalletTransaction).where(WalletTransaction.kind == "recharge"))
        assert tx.reference == "pay_1" and tx.amount_paise == 50000 and tx.idempotency_key == "rzp:pay:pay_1"


def test_forged_or_foreign_verification_rejected(me):
    o = new_order(me); captured(me, o)
    base = {"razorpay_order_id": o["order_id"], "razorpay_payment_id": "pay_1"}
    assert me.c.post(f"{P}/verify", headers=me.h, json={**base, "razorpay_signature": "0" * 64}).status_code == 400
    assert me.c.post(f"{P}/verify", headers=me.h, json={**base, "razorpay_signature": sign(o["order_id"], "pay_1", "wrong")}).status_code == 400
    assert me.c.post(f"{P}/verify", headers=me.h, json={**base, "razorpay_signature": ""}).status_code == 400
    # signature valid for a DIFFERENT payment id must not credit this one
    assert me.c.post(f"{P}/verify", headers=me.h, json={**base, "razorpay_signature": sign(o["order_id"], "pay_other")}).status_code == 400
    assert balance(me.c, me.uid) == 0
    other = me.c.post("/api/v1/auth/register", json={**USER, "email": "o@example.com", "phone": None}).json()
    h2 = {"Authorization": f"Bearer {other['access_token']}"}
    ok = {**base, "razorpay_signature": sign(o["order_id"], "pay_1")}
    assert me.c.post(f"{P}/verify", headers=h2, json=ok).status_code == 404  # someone else's order


def test_verify_does_not_trust_browser_for_status_amount_or_order(me):
    o = new_order(me)
    body = lambda: {"razorpay_order_id": o["order_id"], "razorpay_payment_id": "pay_1", "razorpay_signature": sign(o["order_id"], "pay_1")}
    captured(me, o, status="authorized")
    assert me.c.post(f"{P}/verify", headers=me.h, json=body()).json()["outcome"] == "pending" and balance(me.c, me.uid) == 0
    captured(me, o, amount=100)  # gateway says a different amount was paid
    r = me.c.post(f"{P}/verify", headers=me.h, json=body())
    assert r.json()["status"] == "amount_mismatch" and balance(me.c, me.uid) == 0
    o2 = new_order(me, 20000)
    me.gw.payments["pay_2"] = {"id": "pay_2", "order_id": "order_other", "status": "captured", "amount": 20000, "currency": "INR"}
    r = me.c.post(f"{P}/verify", headers=me.h, json={"razorpay_order_id": o2["order_id"], "razorpay_payment_id": "pay_2",
                                                     "razorpay_signature": sign(o2["order_id"], "pay_2")})
    assert r.status_code == 400 and balance(me.c, me.uid) == 0


def test_signature_helper_is_constant_time_and_total():
    assert verify_checkout_signature("o", "p", sign("o", "p"), KS)
    assert not verify_checkout_signature("o", "p", "", KS) and not verify_checkout_signature("o", "p", None, KS)


# ---------- webhooks ----------
def test_webhook_signature_required(me):
    o = new_order(me)
    ev = captured_event(o["order_id"])
    assert post_event(me, ev, sig="deadbeef").status_code == 401
    assert post_event(me, ev, secret="wrong").status_code == 401
    assert me.c.post(f"{P}/webhook/razorpay", json=ev).status_code == 401
    assert balance(me.c, me.uid) == 0
    get_settings().razorpay_webhook_secret = ""  # unset secret must reject everything, even a "valid" empty-key signature
    assert post_event(me, ev, secret="").status_code == 401


def test_webhook_credits_once_and_dedupes(me):
    o = new_order(me)
    ev = captured_event(o["order_id"])
    assert post_event(me, ev, "evt_1").json() == {"status": "processed"} and balance(me.c, me.uid) == 50000
    assert post_event(me, ev, "evt_1").json() == {"status": "duplicate"}
    # a different event for the same payment (order.paid after payment.captured) must not double-credit
    assert post_event(me, captured_event(o["order_id"], typ="order.paid"), "evt_2").status_code == 200
    assert balance(me.c, me.uid) == 50000
    # and the checkout callback arriving afterwards is also a no-op
    captured(me, o)
    r = me.c.post(f"{P}/verify", headers=me.h, json={"razorpay_order_id": o["order_id"], "razorpay_payment_id": "pay_1",
                                                    "razorpay_signature": sign(o["order_id"], "pay_1")})
    assert r.json()["outcome"] == "already" and balance(me.c, me.uid) == 50000


def test_webhook_amount_mismatch_never_credits(me):
    o = new_order(me)
    post_event(me, captured_event(o["order_id"], amount=1))
    assert balance(me.c, me.uid) == 0
    with me.c.Session() as db:
        assert db.scalar(select(Payment.status)) == "amount_mismatch"


def test_failed_event_is_forward_only_and_order_stays_payable(me):
    o = new_order(me)
    failed = {"event": "payment.failed", "payload": {"payment": {"entity": {"id": "pay_f", "order_id": o["order_id"],
                                                                            "error_description": "Card declined"}}}}
    post_event(me, failed, "evt_f1")
    with me.c.Session() as db:
        p = db.scalar(select(Payment)); assert p.status == "created" and p.failure_reason == "Card declined"
    post_event(me, captured_event(o["order_id"], "pay_ok"), "evt_c")
    assert balance(me.c, me.uid) == 50000
    post_event(me, failed, "evt_f2")  # late/out-of-order failure must not undo the capture
    with me.c.Session() as db:
        p = db.scalar(select(Payment)); assert p.status == "captured" and p.failure_reason is None
    assert balance(me.c, me.uid) == 50000


def test_unknown_order_ignored_and_failed_processing_is_retried(me, monkeypatch):
    assert post_event(me, captured_event("order_unknown"), "evt_u").json() == {"status": "ignored"}
    o = new_order(me)
    real = svc.settle_captured
    calls = {"n": 0}

    def flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("db hiccup")
        return real(*a, **k)

    monkeypatch.setattr(svc, "settle_captured", flaky)
    assert post_event(me, captured_event(o["order_id"]), "evt_r").status_code == 500  # tells Razorpay to retry
    assert balance(me.c, me.uid) == 0
    assert post_event(me, captured_event(o["order_id"]), "evt_r").json() == {"status": "processed"}  # same event id, redelivered
    assert balance(me.c, me.uid) == 50000
    with me.c.Session() as db:
        e = db.scalar(select(WebhookEvent).where(WebhookEvent.event_id == "evt_r"))
        assert e.status == "processed" and e.attempts == 2 and e.error is None


# ---------- refunds ----------
def paid(me, amount=50000, pay="pay_1"):
    o = new_order(me, amount); captured(me, o, pay)
    me.c.post(f"{P}/verify", headers=me.h, json={"razorpay_order_id": o["order_id"], "razorpay_payment_id": pay,
                                                "razorpay_signature": sign(o["order_id"], pay)})
    with me.c.Session() as db:
        return db.scalar(select(Payment.id).where(Payment.razorpay_payment_id == pay))


def refund(me, admin, pid, amount, key="refund-key-0001", reason="customer request"):
    return me.c.post(f"/api/v1/admin/payments/{pid}/refund", headers=admin, json={
        "amount_paise": amount, "reason": reason, "idempotency_key": key})


def refund_event(rid, typ="refund.processed"):
    return {"event": typ, "payload": {"refund": {"entity": {"id": rid, "payment_id": "pay_1", "status": "processed"}}}}


def test_refund_happy_path(me, admin):
    pid = paid(me)
    assert me.c.post(f"/api/v1/admin/payments/{pid}/refund", headers=me.h, json={}).status_code == 403
    r = refund(me, admin, pid, 20000)
    assert r.status_code == 201 and r.json()["status"] == "processing"
    assert balance(me.c, me.uid) == 30000  # reserved from the wallet before/while Razorpay processes
    assert me.gw.refunds_made[0]["amount"] == 20000
    with me.c.Session() as db:
        rf = db.scalar(select(Refund)); rid = rf.razorpay_refund_id
    assert refund(me, admin, pid, 20000).json()["refund_id"] == r.json()["refund_id"]  # same key: same refund, no 2nd debit
    assert len(me.gw.refunds_made) == 1 and balance(me.c, me.uid) == 30000
    post_event(me, refund_event(rid), "evt_rf")
    with me.c.Session() as db:
        p = db.get(Payment, pid); assert p.status == "partially_refunded" and p.refunded_paise == 20000
        assert db.scalar(select(Refund.status)) == "processed"
        assert db.scalar(select(AuditLog).where(AuditLog.action == "payment.refund")) is not None
    refund(me, admin, pid, 30000, "refund-key-0002")
    with me.c.Session() as db:
        rid2 = db.scalars(select(Refund).order_by(Refund.created_at)).all()[-1].razorpay_refund_id
    post_event(me, refund_event(rid2), "evt_rf2")
    with me.c.Session() as db:
        assert db.get(Payment, pid).status == "refunded"
    assert refund(me, admin, pid, 1, "refund-key-0003").status_code == 409  # nothing left / not refundable


def test_cannot_refund_more_than_paid_or_money_already_spent(me, admin):
    pid = paid(me, 20000)
    assert refund(me, admin, pid, 20001).status_code == 422
    assert refund(me, admin, pid, 0).status_code == 422
    with me.c.Session() as db:  # user spends 15000 of it
        w = db.scalar(select(Wallet)); w.balance_paise = 5000
        db.add(WalletTransaction(wallet_id=w.id, kind="consultation_debit", amount_paise=-15000, balance_after_paise=5000,
                                 idempotency_key="spend-1")); db.commit()
    r = refund(me, admin, pid, 10000)
    assert r.status_code == 409 and not me.gw.refunds_made and balance(me.c, me.uid) == 5000
    assert refund(me, admin, pid, 5000).status_code == 201 and balance(me.c, me.uid) == 0


def test_refund_rejected_by_razorpay_restores_wallet(me, admin):
    pid = paid(me)
    me.gw.refund_error = GatewayError("rejected", definite=True)
    assert refund(me, admin, pid, 10000).status_code == 400
    assert balance(me.c, me.uid) == 50000
    with me.c.Session() as db:
        assert db.scalar(select(Refund.status)) == "failed"
        assert [t.kind for t in db.scalars(select(WalletTransaction).order_by(WalletTransaction.created_at))][-2:] == ["refund", "refund_reversal"]


def test_refund_unknown_outcome_then_reconciliation(me, admin):
    pid = paid(me)
    me.gw.refund_error = GatewayError("timeout", definite=False)
    r = refund(me, admin, pid, 10000)
    assert r.status_code == 201 and r.json()["status"] == "requested" and balance(me.c, me.uid) == 40000
    later = datetime.now(UTC) + timedelta(hours=1)
    with me.c.Session() as db:  # Razorpay never created it -> money returned
        rep = svc.reconcile(db, me.gw, later)
        assert rep["refunds_resolved"] == 1 and db.scalar(select(Refund.status)) == "failed"
    assert balance(me.c, me.uid) == 50000
    # second scenario: Razorpay DID create it
    me.gw.refund_error = None
    r2 = refund(me, admin, pid, 10000, "refund-key-0009")
    with me.c.Session() as db:
        rf = db.get(Refund, uuid.UUID(r2.json()["refund_id"])); rf.status, rf.razorpay_refund_id = "requested", None; db.commit()
    me.gw.listed = [{"id": "rfnd_real", "status": "processed", "notes": {"refund_id": r2.json()["refund_id"]}}]
    with me.c.Session() as db:
        assert svc.reconcile(db, me.gw, later)["refunds_resolved"] == 1
        assert db.get(Refund, uuid.UUID(r2.json()["refund_id"])).status == "processed"
    assert balance(me.c, me.uid) == 40000  # stays debited: the refund really happened


def test_refund_failed_webhook_reverses_once(me, admin):
    pid = paid(me)
    refund(me, admin, pid, 10000)
    with me.c.Session() as db:
        rid = db.scalar(select(Refund.razorpay_refund_id))
    post_event(me, refund_event(rid, "refund.failed"), "evt_x1")
    post_event(me, refund_event(rid, "refund.failed"), "evt_x2")  # redelivered under another event id
    assert balance(me.c, me.uid) == 50000
    post_event(me, refund_event(rid, "refund.processed"), "evt_x3")  # processed after failed must not resurrect it
    with me.c.Session() as db:
        assert db.scalar(select(Refund.status)) == "failed"


# ---------- reconciliation ----------
def test_reconcile_settles_missed_webhook_and_flags_problems(me):
    o = new_order(me); captured(me, o, "pay_missed")  # paid, but neither callback nor webhook ever arrived
    later = datetime.now(UTC) + timedelta(minutes=30)
    with me.c.Session() as db:
        assert svc.reconcile(db, me.gw, datetime.now(UTC))["settled_missed"] == 0  # too fresh: webhook may still come
        rep = svc.reconcile(db, me.gw, later)
        assert rep["settled_missed"] == 1 and rep["ledger_mismatches"] == []
        assert svc.reconcile(db, me.gw, later)["settled_missed"] == 0
    assert balance(me.c, me.uid) == 50000
    with me.c.Session() as db:  # corrupt a balance directly: integrity check must catch it
        w = db.scalar(select(Wallet)); w.balance_paise += 777; db.commit()
        assert svc.reconcile(db, me.gw)["ledger_mismatches"][0]["balance"] - 777 == 50000


def test_admin_endpoints(me, admin):
    paid(me)
    A = "/api/v1/admin/payments"
    assert me.c.get(A, headers=me.h).status_code == 403
    assert me.c.get(A, headers=admin).json()[0]["status"] == "captured"
    assert me.c.get(f"{A}/ledger-integrity", headers=admin).json() == {"ok": True, "mismatches": []}
    assert me.c.post(f"{A}/reconcile", headers=admin).json()["ledger_mismatches"] == []
    post_event(me, captured_event("order_unknown"), "evt_z")
    assert me.c.get(f"{A}/webhook-events", headers=admin).json()[0]["type"] == "payment.captured"
    assert me.c.get(f"{P}", headers=me.h).json()[0]["amount_paise"] == 50000
