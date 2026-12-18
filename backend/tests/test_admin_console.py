"""Phase 11: roles/permissions, dashboard, user & consultation management, flagged replies, analytics, audit."""
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.models import AuditLog, Consultation, User, UserSession
from app.services.consultation import chat
from tests.conftest import USER
from tests.test_billing import Clock, TimedLLM, fund, turn, world  # noqa: F401  (world is a fixture)
from tests.test_ai import GOOD

A = "/api/v1/admin"


def staff(client, role, email=None):
    email = email or f"{role}-{uuid.uuid4().hex[:6]}@example.com"
    r = client.post("/api/v1/auth/register", json={"full_name": role.title(), "email": email, "password": "staffpass123", "accepted_terms": True, "accepted_ai_disclosure": True})
    with client.Session() as s:
        u = s.scalar(select(User).where(User.email == email))
        u.role = role
        s.commit()
        uid = u.id
    return {"Authorization": f"Bearer {r.json()['access_token']}"}, uid


def make_consultation(w, price_funds=10000, advance=90):
    """A finished consultation with one delivered reply and real charges. Returns the consultation id."""
    fund(w, price_funds)
    clock = Clock()
    c = chat.start(w.db, w.uid, "acharya-rahul", w.pid, clock())
    llm = TimedLLM([GOOD, GOOD, GOOD], clock, latency=4)
    turn(w, c, llm, clock)
    clock.advance(advance)
    chat.end_consultation(w.db, None, w.uid, c.id, "user", clock())
    return c.id


def audit_actions(w):
    w.db.expire_all()
    return [a.action for a in w.db.scalars(select(AuditLog).order_by(AuditLog.created_at))]


# ---------------- permissions ----------------
def test_role_matrix(world):
    c = world.client
    sup, _ = staff(c, "support")
    rev, _ = staff(c, "reviewer")
    adm, _ = staff(c, "admin")
    plain = world.h
    uid = world.uid
    checks = [  # (method, url, {role: expected_status_class})
        ("get", f"{A}/dashboard", {"plain": 403, "support": 403, "reviewer": 403, "admin": 200}),
        ("get", f"{A}/users", {"plain": 403, "support": 200, "reviewer": 403, "admin": 200}),
        ("get", f"{A}/users/{uid}/birth-profiles", {"plain": 403, "support": 403, "reviewer": 403, "admin": 200}),
        ("get", f"{A}/consultations", {"plain": 403, "support": 200, "reviewer": 403, "admin": 200}),
        ("get", f"{A}/flags", {"plain": 403, "support": 200, "reviewer": 403, "admin": 200}),
        ("get", f"{A}/analytics/ai", {"plain": 403, "support": 403, "reviewer": 403, "admin": 200}),
        ("get", f"{A}/audit-logs", {"plain": 403, "support": 403, "reviewer": 403, "admin": 200}),
        ("get", f"{A}/knowledge/stats", {"plain": 403, "support": 403, "reviewer": 200, "admin": 200}),
        ("get", f"{A}/knowledge/chunks", {"plain": 403, "support": 403, "reviewer": 200, "admin": 200}),
        ("get", f"{A}/astrologers", {"plain": 403, "support": 403, "reviewer": 403, "admin": 200}),
    ]
    heads = {"plain": plain, "support": sup, "reviewer": rev, "admin": adm}
    for method, url, expect in checks:
        for who, status in expect.items():
            got = getattr(c, method)(url, headers=heads[who]).status_code
            assert got == status, f"{who} {url}: {got} != {status}"
    assert c.get(f"{A}/dashboard").status_code == 401
    # reviewers may review knowledge but not create sources (admin-only)
    assert c.post(f"{A}/knowledge/sources", headers=rev, json={}).status_code == 403


# ---------------- dashboard ----------------
def test_dashboard_numbers_add_up(world):
    adm, _ = staff(world.client, "admin")
    cid = make_consultation(world, price_funds=30000)
    w = world
    cons = w.db.get(Consultation, cid)
    w.db.refresh(cons)
    assert cons.charged_paise == 1500                                  # 94 s elapsed: 60 free + 30 paid at 50 paise/s
    pid = str(w.pid)
    assert w.client.post("/api/v1/reports", headers=w.h, json={"type": "kundali", "profile_id": pid, "idempotency_key": "dash-key-0001"}).status_code == 201
    d = w.client.get(f"{A}/dashboard", headers=adm).json()
    assert d["users"]["total"] == 1                                   # staff accounts are not counted as customers
    assert d["consultations"]["total"] == 1 and d["consultations"]["active_now"] == 0
    m = d["money_paise"]
    assert m["consultation_revenue"] == 1500 and m["report_revenue"] == 9900
    assert m["recognised_revenue_in_window"] == 1500 + 9900
    assert m["wallet_liability"] == 30000 - 1500 - 9900                # money still owed to users
    assert d["popular_personas"][0]["name"] == "Acharya Rahul"
    assert "definitions" in d and d["free_trial_seconds_outstanding"] == 0


# ---------------- users ----------------
def test_user_management_and_audit(world):
    c = world.client
    adm, admin_id = staff(c, "admin")
    sup, _ = staff(c, "support")
    uid = str(world.uid)
    assert any(u["id"] == uid for u in c.get(f"{A}/users?q=asha", headers=sup).json())
    assert c.get(f"{A}/users?q=zzz-nobody", headers=sup).json() == []
    detail = c.get(f"{A}/users/{uid}", headers=sup).json()
    assert detail["wallet"]["free_seconds"] == 60 and detail["birth_profile_count"] == 1
    assert "date_of_birth" not in str(detail)                        # birth data is not in the general view

    # support cannot change accounts; admin needs a reason; cannot self-edit
    assert c.patch(f"{A}/users/{uid}", headers=sup, json={"is_active": False, "reason": "testing"}).status_code == 403
    assert c.patch(f"{A}/users/{uid}", headers=adm, json={"is_active": False}).status_code == 422
    assert c.patch(f"{A}/users/{admin_id}", headers=adm, json={"role": "user", "reason": "self demote"}).status_code == 422

    # deactivation revokes sessions and locks the user out immediately
    assert c.get("/api/v1/users/me", headers=world.h).status_code == 200
    r = c.patch(f"{A}/users/{uid}", headers=adm, json={"is_active": False, "reason": "abuse report #12"})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert c.get("/api/v1/users/me", headers=world.h).status_code == 401
    world.db.expire_all()
    assert all(s.revoked_at is not None for s in world.db.scalars(select(UserSession).where(UserSession.user_id == world.uid)))
    assert c.post("/api/v1/auth/login", json={"identifier": USER["email"], "password": USER["password"]}).status_code in (401, 403)
    # role change works and is audited with the reason
    assert c.patch(f"{A}/users/{uid}", headers=adm, json={"is_active": True, "role": "reviewer", "reason": "joins review team"}).json()["role"] == "reviewer"
    log = c.get(f"{A}/audit-logs?action=user.update", headers=adm).json()
    assert {e["details"]["reason"] for e in log} == {"abuse report #12", "joins review team"} and log[0]["actor"] == "Admin"


def test_birth_data_access_is_audited(world):
    adm, _ = staff(world.client, "admin")
    r = world.client.get(f"{A}/users/{world.uid}/birth-profiles", headers=adm)
    assert r.status_code == 200 and r.json()[0]["place_name"]
    assert "user.view_birth_data" in audit_actions(world)


# ---------------- consultations ----------------
def test_consultations_listing_transcript_and_force_end(world):
    c = world.client
    sup, _ = staff(c, "support")
    adm, _ = staff(c, "admin")
    cid = make_consultation(world)
    rows = c.get(f"{A}/consultations?status=ended", headers=sup).json()
    assert [r["id"] for r in rows] == [str(cid)] and rows[0]["charged_paise"] == 1500 and rows[0]["astrologer"] == "Acharya Rahul"
    assert c.get(f"{A}/consultations?status=active", headers=sup).json() == []
    plain = c.get(f"{A}/consultations/{cid}", headers=sup).json()
    assert "messages" not in plain                                   # transcript only on explicit request
    t = c.get(f"{A}/consultations/{cid}?include_transcript=true", headers=sup).json()
    assert [m["role"] for m in t["messages"]] == ["user", "astrologer"]
    assert "consultation.view_transcript" in audit_actions(world)
    rev, _ = staff(c, "reviewer")
    assert c.get(f"{A}/consultations/{cid}?include_transcript=true", headers=rev).status_code == 403

    # force-end a live consultation: bills exactly what was used
    w = world
    from app.models import Wallet
    fund(w, 5000)
    clock = Clock()
    live = chat.start(w.db, w.uid, "acharya-meera", w.pid, clock())
    turn(w, live, TimedLLM([GOOD], clock, latency=2), clock)
    r = c.post(f"{A}/consultations/{live.id}/end", headers=sup)
    assert r.status_code == 200 and r.json()["status"] == "ended" and r.json()["end_reason"] == "admin"
    assert c.post(f"{A}/consultations/{live.id}/end", headers=sup).status_code == 200      # idempotent
    assert audit_actions(w).count("consultation.force_end") == 1
    assert c.post(f"{A}/consultations/{uuid.uuid4()}/end", headers=sup).status_code == 404


# ---------------- flagged replies ----------------
def test_flag_flow(world):
    c = world.client
    cid = make_consultation(world)
    base = f"/api/v1/consultations/{cid}/messages"
    sup, _ = staff(c, "support")
    assert c.post(f"{base}/1/flag", headers=world.h, json={"reason": "inaccurate"}).status_code == 404   # seq 1 is the user's own message
    assert c.post(f"{base}/2/flag", headers=world.h, json={"reason": "bogus"}).status_code == 422
    r = c.post(f"{base}/2/flag", headers=world.h, json={"reason": "inaccurate", "comment": "Said Saturn is in Aquarius"})
    assert r.status_code == 201
    assert c.post(f"{base}/2/flag", headers=world.h, json={"reason": "other"}).status_code == 409
    other = c.post("/api/v1/auth/register", json={**USER, "email": "x@example.com", "phone": "+919000000009"}).json()
    assert c.post(f"{base}/2/flag", headers={"Authorization": f"Bearer {other['access_token']}"}, json={"reason": "other"}).status_code == 404

    flags = c.get(f"{A}/flags", headers=sup).json()
    assert len(flags) == 1 and flags[0]["reply"] == GOOD and flags[0]["reason"] == "inaccurate"
    fid = flags[0]["id"]
    assert c.post(f"{A}/flags/{fid}/review", headers=sup, json={"status": "actioned", "note": "x"}).status_code == 422  # note too short
    assert c.post(f"{A}/flags/{fid}/review", headers=sup, json={"status": "actioned", "note": "Confirmed; prompt updated"}).status_code == 200
    assert c.post(f"{A}/flags/{fid}/review", headers=sup, json={"status": "dismissed", "note": "second try"}).status_code == 409
    assert c.get(f"{A}/flags", headers=sup).json() == []
    assert len(c.get(f"{A}/flags?status=actioned", headers=sup).json()) == 1
    assert "flag.review" in audit_actions(world)


# ---------------- analytics ----------------
def test_ai_analytics(world):
    adm, _ = staff(world.client, "admin")
    make_consultation(world)
    d = world.client.get(f"{A}/analytics/ai", headers=adm).json()
    assert d["per_consultation"]["count"] == 1
    assert d["by_persona"][0]["persona"] == "Acharya Rahul" and d["by_persona"][0]["consultations"] == 1
    assert d["replies"]["by_status"].get("ok") == 1 and "note" in d
    assert d["replies"]["validation_failure_rate"] == 0.0


def test_model_route_changes_are_audited(world):
    adm, _ = staff(world.client, "admin")
    world.client.get(f"{A}/ai/routes", headers=adm)  # seeds routes
    r = world.client.patch(f"{A}/ai/routes/default", headers=adm, json={"output_price_per_million": 2.5})
    assert r.status_code == 200
    log = world.client.get(f"{A}/audit-logs?action=ai_route.update", headers=adm).json()
    assert len(log) == 1 and log[0]["details"]["after"] == {"output_price_per_million": 2.5}
