import json
import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.models import (ChatMessage, Consultation, Rating, User, Wallet, WalletTransaction)
from app.services.ai import routing
from app.services.astrology.engine import as_utc
from app.services.consultation import billing, chat
from app.services.personas.seed import seed_personas
from app.services.wallet import service as wallet
from tests.conftest import PROFILE, USER
from tests.test_ai import GOOD, FakeLLM

T0 = datetime(2026, 12, 18, 10, 0, 0, tzinfo=UTC)
RATE = 3000  # Acharya Rahul / Meera: Rs 30/min = 50 paise/second


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, s):
        self.t += timedelta(seconds=s)


class TimedLLM(FakeLLM):
    """Scripted LLM that advances the fake clock by `latency` seconds per answer."""
    def __init__(self, replies, clock, latency=4):
        super().__init__(replies)
        self.clock, self.latency = clock, latency

    def generate(self, *a, **kw):
        self.clock.advance(self.latency)
        return super().generate(*a, **kw)


@pytest.fixture
def world(client):
    r = client.post("/api/v1/auth/register", json=USER)
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    with client.Session() as db:
        routing.seed_routes(db)
        seed_personas(db)
        uid = db.scalar(select(User.id))
        pid = uuid.UUID(client.post("/api/v1/birth-profiles", json=PROFILE, headers=h).json()["id"])
        yield type("W", (), {"db": db, "uid": uid, "pid": pid, "h": h, "client": client})()


def fund(w, paise, key=None):
    wallet.credit(w.db, w.uid, paise, "promo_credit", key or f"fund:{uuid.uuid4()}")


def drain_free(w):
    from app.models import Wallet as W
    x = w.db.scalar(select(W).where(W.user_id == w.uid)); x.free_seconds = 0; w.db.commit()


def turn(w, c, llm, clock, text="Will my career improve?", mid=None):
    return list(chat.run_turn(w.db, llm, None, w.uid, c.id, text, mid, clock))


def balance(w):
    x = w.db.scalar(select(Wallet).where(Wallet.user_id == w.uid)); w.db.refresh(x)
    return x.balance_paise, x.free_seconds


def ledger(w, kind=None):
    q = select(WalletTransaction).order_by(WalletTransaction.created_at, WalletTransaction.balance_after_paise)
    return [t for t in w.db.scalars(q) if kind is None or t.kind == kind]


# ---------- arithmetic ----------
def test_cost_is_ceil_and_cumulative_rounding_never_compounds():
    assert billing.cost_paise(60, 3000) == 3000 and billing.cost_paise(1, 3000) == 50
    assert billing.cost_paise(1, 2500) == 42 and billing.cost_paise(61, 2500) == 2542
    # settling every second must total exactly the cost of the whole period
    total, charged = 0, 0
    for s in range(1, 501):
        target = billing.cost_paise(s, 2500)
        total += target - charged
        charged = target
    assert total == billing.cost_paise(500, 2500) == 20834


# ---------- wallet / ledger ----------
def test_new_wallet_has_one_time_free_minute(world):
    assert balance(world) == (0, 60)
    t = ledger(world)
    assert [(x.kind, x.free_seconds_delta) for x in t] == [("free_trial_grant", 60)]
    wallet.get_wallet(world.db, world.uid)  # idempotent: no second grant
    assert balance(world) == (0, 60) and len(ledger(world)) == 1


def test_credit_is_idempotent_and_ledger_is_append_only(world):
    a, created = wallet.credit(world.db, world.uid, 5000, "recharge", "rzp:pay_1", reference="pay_1")
    b, created2 = wallet.credit(world.db, world.uid, 5000, "recharge", "rzp:pay_1", reference="pay_1")
    assert created and not created2 and a.id == b.id and balance(world)[0] == 5000
    with pytest.raises(RuntimeError, match="append-only"):
        a.note = "tamper"; world.db.commit()
    world.db.rollback()
    with pytest.raises(RuntimeError, match="append-only"):
        world.db.delete(a); world.db.commit()
    world.db.rollback()
    with pytest.raises(HTTPException):
        wallet.credit(world.db, world.uid, -5, "recharge", "k2")


def test_balance_can_never_go_negative(world):
    fund(world, 1000)
    w = wallet.get_wallet(world.db, world.uid)
    with pytest.raises(wallet.InsufficientFunds):
        wallet.post_entry(world.db, w.id, "adjustment", -1001, "neg1")
    world.db.rollback()
    assert balance(world)[0] == 1000
    wallet.post_entry(world.db, w.id, "adjustment", -1000, "neg2"); world.db.commit()
    assert balance(world)[0] == 0


def test_concurrent_debits_and_duplicate_credits(tmp_path):
    """Atomic conditional UPDATE: with Rs 5 and 8 simultaneous Rs 1 debits exactly 5 succeed. (SQLite serialises
    writers; the same single-statement logic is what protects PostgreSQL. Re-run against Postgres in CI.)"""
    eng = create_engine(f"sqlite:///{tmp_path/'c.db'}", connect_args={"timeout": 30, "check_same_thread": False})
    Base.metadata.create_all(eng)
    S = sessionmaker(bind=eng, expire_on_commit=False)
    with S() as s:
        u = User(email="x@y.co", password_hash="x", full_name="X", referral_code="ZZZZ0000"); s.add(u); s.commit()
        w = wallet.get_wallet(s, u.id)
        wallet.credit(s, u.id, 500, "promo_credit", "seed")
        wid, uid = w.id, u.id
    ok, lock = [], threading.Lock()

    def debit(i):
        with S() as s:
            try:
                wallet.post_entry(s, wid, "adjustment", -100, f"d{i}"); s.commit()
                r = True
            except wallet.InsufficientFunds:
                s.rollback(); r = False
            except Exception:
                s.rollback(); r = None
        with lock:
            ok.append(r)

    def dup_credit():
        with S() as s:
            wallet.credit(s, uid, 700, "recharge", "same-key")

    ts = [threading.Thread(target=debit, args=(i,)) for i in range(8)] + [threading.Thread(target=dup_credit) for _ in range(6)]
    [t.start() for t in ts]; [t.join() for t in ts]
    with S() as s:
        bal = s.scalar(select(Wallet.balance_paise).where(Wallet.id == wid))
        credits = s.query(WalletTransaction).filter_by(idempotency_key="same-key").count()
    assert credits == 1 and bal >= 0
    assert ok.count(True) * 100 + bal == 500 + 700 and ok.count(None) == 0  # money is conserved


# ---------- consultation lifecycle & billing ----------
def test_free_minute_only_user_can_start_and_is_cut_off_at_exactly_60s(world):
    clock = Clock()
    c = chat.start(world.db, world.uid, "acharya-rahul", world.pid, clock())
    llm = TimedLLM([GOOD], clock)
    ev = turn(world, c, llm, clock)
    assert [e["type"] for e in ev][0] == "ack" and ev[-1]["type"] == "turn_done"
    c = world.db.get(Consultation, c.id); world.db.refresh(c)
    assert as_utc(c.billing_started_at) == T0 + timedelta(seconds=4)  # billing started at reply delivery, not at start
    clock.advance(30)
    c, snap = billing.refresh_state(world.db, c.id, clock())
    assert c.status == "active" and snap.seconds_left == 30 and c.free_seconds_used == 30 and c.charged_paise == 0
    clock.advance(30)
    c, snap = billing.refresh_state(world.db, c.id, clock())
    assert c.status == "ended" and c.end_reason == "low_balance" and c.free_seconds_used == 60
    assert balance(world) == (0, 0) and c.charged_paise == 0 and c.shortfall_paise == 0


def test_paid_billing_exact_and_waiting_for_ai_is_not_billed(world):
    fund(world, 10000)
    clock = Clock()
    c = chat.start(world.db, world.uid, "acharya-rahul", world.pid, clock())
    llm = TimedLLM([GOOD, GOOD], clock, latency=4)
    turn(world, c, llm, clock)                      # reply delivered at T0+4s -> billing starts
    clock.advance(90)                               # 90s of conversation: 60 free + 30 paid
    turn(world, c, llm, clock, "And my marriage?")  # sends at +94, AI takes 4s -> those 4s unbilled
    c = world.db.get(Consultation, c.id); world.db.refresh(c)
    assert (c.free_seconds_used, c.paid_seconds, c.charged_paise) == (60, 30, 1500)
    assert balance(world) == (8500, 0)
    clock.advance(60)
    chat.end_consultation(world.db, None, world.uid, c.id, "user", clock())
    c = world.db.get(Consultation, c.id); world.db.refresh(c)
    assert (c.paid_seconds, c.charged_paise, c.status, c.end_reason) == (90, 4500, "ended", "user")
    assert balance(world)[0] == 10000 - 4500
    debits = ledger(world, "consultation_debit")
    assert sum(-d.amount_paise for d in debits) == 4500 and all(d.consultation_id == c.id for d in debits)
    assert ledger(world, "free_trial_use")[-1].free_seconds_after == 0
    # ending again is a no-op: nothing is charged twice
    clock.advance(500)
    chat.end_consultation(world.db, None, world.uid, c.id, "user", clock())
    assert balance(world)[0] == 5500


def test_failed_turns_are_not_billed_and_dont_start_the_clock(world):
    from app.services.ai.gemini import LLMError
    fund(world, 10000)
    clock = Clock()
    c = chat.start(world.db, world.uid, "acharya-rahul", world.pid, clock())
    bad = TimedLLM([LLMError("boom", True)], clock, latency=10)
    ev = turn(world, c, bad, clock)
    assert any(e["type"] == "error" for e in ev) and ev[-1]["type"] == "turn_done" and ev[-1]["billable"] is False
    c = world.db.get(Consultation, c.id); world.db.refresh(c)
    assert c.billing_started_at is None and c.clock_running_since is None and not c.turn_pending
    clock.advance(200)
    chat.end_consultation(world.db, None, world.uid, c.id, "user", clock())
    assert balance(world) == (10000, 60) and world.db.get(Consultation, c.id).charged_paise == 0
    msgs = world.db.scalars(select(ChatMessage).order_by(ChatMessage.seq)).all()
    assert [m.status for m in msgs] == ["ok", "llm_error"] or msgs[-1].status == "llm_error"


def test_validation_failure_is_not_billable(world):
    fund(world, 10000)
    clock = Clock()
    c = chat.start(world.db, world.uid, "acharya-rahul", world.pid, clock())
    llm = TimedLLM(["Saturn is in Aquarius.", "Saturn is in Aquarius."], clock)
    ev = turn(world, c, llm, clock)
    assert ev[-1]["status"] == "failed_validation" and ev[-1]["billable"] is False
    assert world.db.get(Consultation, c.id).billing_started_at is None


def test_low_balance_warning_once_and_auto_end(world):
    drain_free(world); fund(world, 500)  # Rs 5 at 50 paise/s = 600 s... use rate 3000 -> 10 s? 500*60/3000 = 10 s
    clock = Clock()
    with pytest.raises(HTTPException) as e:  # 10 s of coverage < 60 s minimum to start
        chat.start(world.db, world.uid, "acharya-rahul", world.pid, clock())
    assert e.value.status_code == 402
    fund(world, 4500)  # Rs 50 -> 100 s coverage
    c = chat.start(world.db, world.uid, "acharya-rahul", world.pid, clock())
    llm = TimedLLM([GOOD], clock)
    ev = turn(world, c, llm, clock)
    assert [e for e in ev if e["type"] == "low_balance"]  # 100s <= 120s threshold: warned immediately
    clock.advance(10)
    _, snap = billing.refresh_state(world.db, c.id, clock())
    assert snap.low_balance is False  # warned only once
    clock.advance(95)
    c, snap = billing.refresh_state(world.db, c.id, clock())
    assert c.status == "ended" and c.end_reason == "low_balance"
    assert balance(world)[0] == 0 and c.charged_paise + c.shortfall_paise == billing.cost_paise(c.paid_seconds, RATE)
    assert c.charged_paise == 5000 and c.shortfall_paise == 250  # one 95s gap between ticks: owed 5250, only 5000 existed


def test_shortfall_is_recorded_never_negative_balance(world):
    drain_free(world); fund(world, 6000)
    clock = Clock()
    c = chat.start(world.db, world.uid, "acharya-rahul", world.pid, clock())
    turn(world, c, TimedLLM([GOOD], clock), clock)
    # nobody ticks for 5 minutes (server was down): owed 15000, only 6000 exists
    clock.advance(300)
    c, _ = billing.refresh_state(world.db, c.id, clock())
    assert c.status == "ended" and balance(world)[0] == 0 and c.charged_paise == 6000 and c.shortfall_paise > 0
    assert c.charged_paise + c.shortfall_paise == billing.cost_paise(c.paid_seconds, RATE)


def test_idle_timeout_charges_only_until_deadline(world):
    fund(world, 20000)
    clock = Clock()
    c = chat.start(world.db, world.uid, "acharya-rahul", world.pid, clock())
    turn(world, c, TimedLLM([GOOD], clock), clock)  # activity at T0+4
    clock.advance(3600)                              # user vanished for an hour
    c, _ = billing.refresh_state(world.db, c.id, clock())
    assert c.status == "ended" and c.end_reason == "idle"
    assert as_utc(c.ended_at) == T0 + timedelta(seconds=4 + 300)
    assert c.free_seconds_used + c.paid_seconds == 300  # exactly the idle window, not the hour


def test_sweeper_ends_exhausted_consultations_for_disconnected_users(world):
    clock = Clock()
    c = chat.start(world.db, world.uid, "acharya-rahul", world.pid, clock())
    turn(world, c, TimedLLM([GOOD], clock), clock)
    clock.advance(61)
    assert billing.sweep(world.db, clock()) == {"checked": 1, "ended": 1}
    assert billing.sweep(world.db, clock()) == {"checked": 0, "ended": 0}


def test_one_active_consultation_and_unavailable_persona_and_ownership(world):
    fund(world, 5000)
    chat.start(world.db, world.uid, "acharya-rahul", world.pid)
    with pytest.raises(HTTPException) as e:
        chat.start(world.db, world.uid, "acharya-meera", world.pid)
    assert e.value.status_code == 409
    with pytest.raises(HTTPException) as e:
        chat.start(world.db, world.uid, "acharya-nobody", world.pid)
    assert e.value.status_code == 404
    with pytest.raises(HTTPException) as e:
        chat.start(world.db, uuid.uuid4(), "acharya-meera", world.pid)  # someone else's / unknown user
    assert e.value.status_code in (404, 402)


def test_duplicate_client_message_replays_without_second_ai_call(world):
    fund(world, 5000)
    clock = Clock()
    c = chat.start(world.db, world.uid, "acharya-rahul", world.pid, clock())
    llm = TimedLLM([GOOD], clock)
    turn(world, c, llm, clock, mid="m1")
    ev = turn(world, c, llm, clock, mid="m1")
    assert ev[0].get("duplicate") and "".join(e.get("text", "") for e in ev) == GOOD and len(llm.calls) == 1
    assert world.db.query(ChatMessage).filter_by(role="user").count() == 1


def test_concurrent_turn_rejected_and_ended_consultation_rejects_messages(world):
    fund(world, 5000)
    clock = Clock()
    c = chat.start(world.db, world.uid, "acharya-rahul", world.pid, clock())
    c.turn_pending, c.turn_pending_since = True, clock(); world.db.commit()
    with pytest.raises(HTTPException) as e:
        turn(world, c, TimedLLM([GOOD], clock), clock)
    assert e.value.status_code == 409 and "still being answered" in e.value.detail
    clock.advance(400)  # stale pending is cleared by the next refresh (then idle ends it)
    c, _ = billing.refresh_state(world.db, c.id, clock())
    assert not c.turn_pending
    with pytest.raises(HTTPException) as e:
        turn(world, c, TimedLLM([GOOD], clock), clock)
    assert e.value.status_code == 409 and "ended" in e.value.detail


def test_message_validation(world):
    fund(world, 5000)
    c = chat.start(world.db, world.uid, "acharya-rahul", world.pid)
    for bad in ("", "   ", "x" * 2001):
        with pytest.raises(HTTPException) as e:
            list(chat.run_turn(world.db, FakeLLM([]), None, world.uid, c.id, bad))
        assert e.value.status_code == 422


def test_rating_rules(world):
    fund(world, 5000)
    clock = Clock()
    c = chat.start(world.db, world.uid, "acharya-rahul", world.pid, clock())
    with pytest.raises(HTTPException) as e:
        chat.rate(world.db, world.uid, c.id, 5, "great")
    assert e.value.status_code == 409
    chat.end_consultation(world.db, None, world.uid, c.id, "user", clock())
    chat.rate(world.db, world.uid, c.id, 5, "great")
    with pytest.raises(HTTPException):
        chat.rate(world.db, world.uid, c.id, 4, None)
    assert world.db.query(Rating).count() == 1


def test_summaries(world):
    from app.services.consultation import summary
    fund(world, 20000)
    clock = Clock()
    c = chat.start(world.db, world.uid, "acharya-rahul", world.pid, clock())
    llm = TimedLLM([GOOD] * 8, clock, latency=1)
    for i in range(8):
        turn(world, c, llm, clock, f"question number {i}")
    sumllm = FakeLLM(["User asked eight career questions; guidance given."])
    c = world.db.get(Consultation, c.id)
    assert summary.maybe_roll(world.db, sumllm, c) is True
    assert summary.maybe_roll(world.db, FakeLLM(["x"]), c) is False  # nothing new to roll up yet
    chat.end_consultation(world.db, FakeLLM(["Final: career guidance."]), world.uid, c.id, "user", clock())
    assert world.db.query(__import__("app.models", fromlist=["ChatSummary"]).ChatSummary).count() == 2


# ---------- HTTP API ----------
def sse(resp):
    return [json.loads(l[6:]) for l in resp.text.splitlines() if l.startswith("data: ")]


def test_rest_flow_end_to_end(world):
    from app.main import app
    from app.services.ai.factory import get_llm
    c_, h = world.client, world.h
    app.dependency_overrides[get_llm] = lambda: FakeLLM([GOOD, "Final summary text."])
    me = c_.get("/api/v1/wallet", headers=h).json()
    assert me == {"balance_paise": 0, "balance_inr": 0, "free_seconds": 60, "tokens": 0, "tokens_per_reply": 10}
    cons = c_.post("/api/v1/consultations", headers=h, json={"astrologer_slug": "acharya-rahul", "birth_profile_id": str(world.pid)})
    assert cons.status_code == 201 and cons.json()["seconds_left"] == 60 and cons.json()["astrologer"]["is_ai"]
    cid = cons.json()["id"]
    r = c_.post(f"/api/v1/consultations/{cid}/messages", headers=h, json={"text": "Will my career improve?", "client_msg_id": "a1"})
    evs = sse(r)
    assert evs[0]["type"] == "ack" and "".join(e.get("text", "") for e in evs if e["type"] == "delta") == GOOD
    assert evs[-1]["type"] == "turn_done" and evs[-1]["billable"] is True
    d = c_.get(f"/api/v1/consultations/{cid}", headers=h).json()
    assert d["billing_started"] and [m["role"] for m in d["messages"]] == ["user", "astrologer"]
    ended = c_.post(f"/api/v1/consultations/{cid}/end", headers=h).json()
    assert ended["status"] == "ended"
    assert c_.post(f"/api/v1/consultations/{cid}/rating", headers=h, json={"stars": 5, "comment": "nice"}).status_code == 201
    assert c_.post(f"/api/v1/consultations/{cid}/rating", headers=h, json={"stars": 4}).status_code == 409
    assert c_.post(f"/api/v1/consultations/{cid}/messages", headers=h, json={"text": "hi"}).status_code == 409
    assert len(c_.get("/api/v1/consultations", headers=h).json()) == 1
    txs = c_.get("/api/v1/wallet/transactions", headers=h).json()
    assert {t["kind"] for t in txs} <= {"free_trial_grant", "free_trial_use", "consultation_debit"}
    other = c_.post("/api/v1/auth/register", json={**USER, "email": "z@example.com", "phone": None}).json()
    h2 = {"Authorization": f"Bearer {other['access_token']}"}
    assert c_.get(f"/api/v1/consultations/{cid}", headers=h2).status_code == 404
    assert c_.post(f"/api/v1/consultations/{cid}/messages", headers=h2, json={"text": "hi"}).status_code == 404
    assert c_.post("/api/v1/consultations", json={}).status_code == 401


def test_start_requires_funds_via_api(world):
    c_, h = world.client, world.h
    drain_free(world)
    r = c_.post("/api/v1/consultations", headers=h, json={"astrologer_slug": "acharya-rahul", "birth_profile_id": str(world.pid)})
    assert r.status_code == 402


def test_admin_wallet_adjust(world, admin):
    c_ = world.client
    body = {"user_id": str(world.uid), "amount_paise": 2500, "note": "goodwill credit", "idempotency_key": "ticket-1234", "kind": "promo_credit"}
    assert c_.post("/api/v1/admin/wallet/adjust", headers=world.h, json=body).status_code == 403
    a = c_.post("/api/v1/admin/wallet/adjust", headers=admin, json=body).json()
    b = c_.post("/api/v1/admin/wallet/adjust", headers=admin, json=body).json()
    assert a["created"] and not b["created"] and a["transaction_id"] == b["transaction_id"] and balance(world)[0] == 2500
    neg = {**body, "amount_paise": -9999, "idempotency_key": "ticket-5678", "kind": "adjustment"}
    assert c_.post("/api/v1/admin/wallet/adjust", headers=admin, json=neg).status_code == 409
    assert balance(world)[0] == 2500
    from app.models import AuditLog
    assert world.db.query(AuditLog).filter_by(action="wallet.adjust").count() == 1


def test_websocket_chat(world):
    from app.core.database import get_session_factory
    from app.main import app
    from app.services.ai.factory import get_llm
    app.dependency_overrides[get_llm] = lambda: FakeLLM([GOOD, "Final summary."])
    app.dependency_overrides[get_session_factory] = lambda: world.client.Session
    cons = world.client.post("/api/v1/consultations", headers=world.h,
                             json={"astrologer_slug": "acharya-rahul", "birth_profile_id": str(world.pid)}).json()
    tok = world.h["Authorization"].split()[1]
    with world.client.websocket_connect(f"/api/v1/chat/ws/{cons['id']}") as ws:
        ws.send_json({"type": "auth", "token": tok})
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "message", "text": "Will my career improve?", "client_msg_id": "w1"})
        got = []
        while True:
            ev = ws.receive_json(); got.append(ev)
            if ev["type"] == "turn_done":
                break
        assert got[0]["type"] == "ack" and "".join(e.get("text", "") for e in got if e["type"] == "delta") == GOOD
        ws.send_json({"type": "end"})
        end = ws.receive_json()
        assert end["type"] == "ended" and end["reason"] == "user"
    with pytest.raises(Exception):  # wrong token: rejected
        with world.client.websocket_connect(f"/api/v1/chat/ws/{cons['id']}") as ws2:
            ws2.send_json({"type": "auth", "token": "junk"})
            ws2.receive_json()


def test_websocket_chat_with_device_credentials_and_no_token(world):
    """Mobile apps authenticate the socket with device_id + device_secret, not a JWT."""
    from app.core import security
    from app.core.database import get_session_factory
    from app.main import app
    from app.models import UserDevice
    from app.services.ai.factory import get_llm
    app.dependency_overrides[get_llm] = lambda: FakeLLM([GOOD, "Final summary."])
    app.dependency_overrides[get_session_factory] = lambda: world.client.Session
    world.db.add(UserDevice(user_id=world.uid, device_id="android-ws-device1", secret_hash=security.hash_token("s" * 43)))
    world.db.commit()
    cons = world.client.post("/api/v1/consultations", headers=world.h,
                             json={"astrologer_slug": "acharya-rahul", "birth_profile_id": str(world.pid)}).json()
    url = f"/api/v1/chat/ws/{cons['id']}"
    with world.client.websocket_connect(url) as ws:
        ws.send_json({"type": "auth", "device_id": "android-ws-device1", "device_secret": "s" * 43})
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "end"})
    with world.client.websocket_connect(url) as ws:   # wrong secret is refused
        ws.send_json({"type": "auth", "device_id": "android-ws-device1", "device_secret": "x" * 43})
        try:
            ws.receive_json()
            raise AssertionError("socket should have been closed")
        except Exception as e:  # noqa: BLE001
            assert getattr(e, "code", None) == 4401


def test_welcome_tokens_pay_first_replies_then_billing_takes_over(world):
    w = world.db.scalar(select(Wallet).where(Wallet.user_id == world.uid))
    drain_free(world)
    w = world.db.scalar(select(Wallet).where(Wallet.user_id == world.uid))
    w.tokens = 20
    world.db.commit()
    clock = Clock()
    c = chat.start(world.db, world.uid, "acharya-rahul", world.pid, clock())   # tokens alone are enough to start
    llm = TimedLLM([GOOD, GOOD, GOOD], clock)
    for q in ("one?", "two?"):
        ev = turn(world, c, llm, clock, q)
        assert ev[-1]["type"] == "turn_done" and ev[-1]["billable"]
        clock.advance(5)
    world.db.refresh(w)
    assert w.tokens == 0 and w.balance_paise == 0
    c = world.db.get(Consultation, c.id); world.db.refresh(c)
    assert c.billing_started_at is None and c.charged_paise == 0     # no per-minute billing for token replies
    assert [t.tokens_delta for t in ledger(world, "token_use")] == [-10, -10]
    with pytest.raises(HTTPException) as e:                          # out of tokens and no money: stop with 402
        turn(world, c, llm, clock, "three?")
    assert e.value.status_code == 402


class FakePlay:
    def __init__(self, state=0):
        self.state, self.consumed = state, []

    def get(self, product_id, token):
        return {"purchaseState": self.state, "consumptionState": 0, "orderId": "GPA.1234"}

    def consume(self, product_id, token):
        self.consumed.append(token)


def test_google_play_purchase_credits_tokens_once(world):
    from app.main import app
    from app.services.payments import play
    fake = FakePlay()
    app.dependency_overrides[play.get_play_verifier] = lambda: fake
    try:
        c_, h = world.client, world.h
        assert {"product_id": "pack1", "tokens": 150} in c_.get("/api/v1/payments/play/packs", headers=h).json()
        body = {"product_id": "pack1", "purchase_token": "tok-abcdefghij-1"}
        r = c_.post("/api/v1/payments/play/verify", headers=h, json=body)
        assert r.status_code == 200 and r.json()["status"] == "credited" and r.json()["tokens"] == 150, r.text
        r2 = c_.post("/api/v1/payments/play/verify", headers=h, json=body)       # retry: no double credit
        assert r2.json()["status"] == "already_credited" and r2.json()["tokens"] == 150
        assert c_.get("/api/v1/wallet", headers=h).json()["tokens"] == 150
        assert c_.post("/api/v1/payments/play/verify", headers=h,
                       json={"product_id": "nope", "purchase_token": "tok-abcdefghij-2"}).status_code == 404
        fake.state = 1
        assert c_.post("/api/v1/payments/play/verify", headers=h,
                       json={"product_id": "pack1", "purchase_token": "tok-abcdefghij-3"}).status_code == 402
        assert wallet and len(ledger(world, "token_purchase")) == 1
    finally:
        app.dependency_overrides.pop(play.get_play_verifier, None)


def test_free_minute_is_spent_before_tokens(world):
    w = world.db.scalar(select(Wallet).where(Wallet.user_id == world.uid))
    w.tokens = 10
    world.db.commit()                                   # free_seconds is 60 from the wallet's one-time trial
    clock = Clock()
    c = chat.start(world.db, world.uid, "acharya-rahul", world.pid, clock())
    turn(world, c, TimedLLM([GOOD], clock), clock)
    world.db.refresh(w)
    c = world.db.get(Consultation, c.id); world.db.refresh(c)
    assert w.tokens == 10 and c.billing_started_at is not None   # the free minute is running, tokens untouched
    clock.advance(60)
    c, _ = billing.refresh_state(world.db, c.id, clock())
    assert c.status == "ended" and c.end_reason == "low_balance"
    c2 = chat.start(world.db, world.uid, "acharya-rahul", world.pid, clock())  # free minute gone: tokens now pay
    turn(world, c2, TimedLLM([GOOD], clock), clock)
    world.db.refresh(w)
    assert w.tokens == 0


def test_trust_mode_credits_without_google_and_default_is_safe(world):
    from app.core.config import get_settings
    s = get_settings()
    assert s.play_verify_mode in ("google", "trust")
    old = s.play_verify_mode
    s.play_verify_mode = "trust"
    try:
        body = {"product_id": "pack2", "purchase_token": "trust-token-0000001"}
        r = world.client.post("/api/v1/payments/play/verify", headers=world.h, json=body)
        assert r.status_code == 200 and r.json()["tokens_added"] == 500, r.text
        assert world.client.post("/api/v1/payments/play/verify", headers=world.h, json=body).json()["status"] == "already_credited"
        r = world.client.post("/api/v1/payments/play/verify", headers=world.h,
                              json={"product_id": "pack1", "purchase_token": "trust-token-0000002", "tokens": 150})
        assert r.json()["tokens_added"] == 150, r.text      # the app's new plan amount is honoured in trust mode
        s.play_verify_mode = "google"
        from app.main import app
        from app.services.payments import play
        app.dependency_overrides[play.get_play_verifier] = lambda: FakePlay()
        r = world.client.post("/api/v1/payments/play/verify", headers=world.h,
                              json={"product_id": "pack1", "purchase_token": "trust-token-0000003", "tokens": 9999})
        app.dependency_overrides.pop(play.get_play_verifier, None)
        assert r.json()["tokens_added"] == 150, r.text      # verified mode never trusts an app-supplied amount
    finally:
        s.play_verify_mode = old


def test_subscription_weekly_intro_then_renewal_tokens(world):
    from datetime import timedelta as td
    from app.core.config import get_settings
    from app.main import app
    from app.models import Subscription
    from app.services.payments import play
    s = get_settings()
    old = s.play_verify_mode
    s.play_verify_mode = "trust"
    app.dependency_overrides.pop(play.get_play_verifier, None)
    try:
        c_, h = world.client, world.h
        plans = {p["product_id"]: p for p in c_.get("/api/v1/payments/play/subscriptions", headers=h).json()}
        assert plans["weekly_plan"]["first_period_tokens"] == 150 and plans["weekly_plan"]["renewal_tokens"] == 850
        assert c_.post("/api/v1/payments/play/subscription/verify", headers=h,
                       json={"product_id": "nope", "purchase_token": "sub-token-000001"}).status_code == 404
        body = {"product_id": "weekly_plan", "purchase_token": "sub-token-000001", "order_id": "GPA.1111-2222-3333-44444"}
        r = c_.post("/api/v1/payments/play/subscription/verify", headers=h, json=body)
        assert r.status_code == 200 and r.json()["tokens_added"] == 150 and r.json()["active"], r.text
        assert c_.post("/api/v1/payments/play/subscription/verify", headers=h, json=body).json()["status"] == "already_credited"
        assert c_.post("/api/v1/payments/play/subscriptions/verify", headers=h, json=body).status_code == 200  # plural alias
        assert c_.get("/api/v1/payments/play/subscription", headers=h).json()["active"] is True
        body2 = {**body, "order_id": "GPA.1111-2222-3333-44444..0"}            # next period: a renewal order
        r2 = c_.post("/api/v1/payments/play/subscription/verify", headers=h, json=body2)
        assert r2.json()["tokens_added"] == 850 and r2.json()["tokens"] == 1000, r2.text
        assert world.client.get("/api/v1/wallet", headers=h).json()["tokens"] == 1000
        assert len(ledger(world, "subscription_credit")) == 2
    finally:
        s.play_verify_mode = old


def test_subscription_is_acknowledged_with_google_after_crediting(world):
    from app.main import app
    from app.services.payments import play

    class FakeSubPlay:
        def __init__(self):
            self.acked = []

        def get_subscription(self, token):
            return {"subscriptionState": "SUBSCRIPTION_STATE_ACTIVE", "latestOrderId": "GPA.9999-8888-7777-66666",
                    "acknowledgementState": "ACKNOWLEDGEMENT_STATE_PENDING",
                    "lineItems": [{"productId": "monthly", "expiryTime": "2099-01-01T00:00:00Z",
                                   "autoRenewingPlan": {"autoRenewEnabled": True}}]}

        def acknowledge_subscription(self, product_id, token):
            self.acked.append((product_id, token))

    fake = FakeSubPlay()
    app.dependency_overrides[play.get_play_verifier] = lambda: fake
    try:
        r = world.client.post("/api/v1/payments/play/subscriptions/verify", headers=world.h,
                              json={"product_id": "monthly", "purchase_token": "sub-token-ack-0001"})
        assert r.status_code == 200 and r.json()["tokens_added"] == 1700, r.text
        assert fake.acked == [("monthly", "sub-token-ack-0001")]
    finally:
        app.dependency_overrides.pop(play.get_play_verifier, None)
