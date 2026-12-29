"""Phase 12: rate limiting, security headers, body limits, production config, consent, export, erasure."""
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select

from app.core import ratelimit
from app.core.config import Settings, get_settings
from app.models import (AuditLog, BirthProfile, ChatMessage, ConsentRecord, Consultation, User, Wallet,
                        WalletTransaction)
from tests.conftest import PROFILE, USER

A = "/api/v1"


@pytest.fixture
def limits_on():
    s = get_settings()
    s.rate_limit_enabled = True
    ratelimit.get_backend().reset()
    yield s
    s.rate_limit_enabled = False
    ratelimit.get_backend().reset()


# ---------- rate limiting ----------

def test_login_is_rate_limited_per_ip(client, auth, limits_on):
    bad = {"identifier": USER["email"], "password": "wrong-password"}
    codes = [client.post(f"{A}/auth/login", json=bad).status_code for _ in range(12)]
    assert codes[:10] == [401] * 10
    assert 429 in codes[10:]
    r = client.post(f"{A}/auth/login", json=bad)
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1


def test_register_is_rate_limited(client, limits_on):
    codes = []
    for i in range(12):
        codes.append(client.post(f"{A}/auth/register", json={**USER, "email": f"u{i}@example.com", "phone": None}).status_code)
    assert codes[:10] == [201] * 10 and codes[10] == 429


def test_global_limit_and_exemptions(client, limits_on, monkeypatch):
    monkeypatch.setattr(limits_on, "rate_limit_global_per_minute", 5)
    codes = [client.get(f"{A}/astrologers").status_code for _ in range(8)]
    assert codes[:5] == [200] * 5 and set(codes[5:]) == {429}
    # health checks and the payment webhook are never globally throttled
    assert all(client.get(f"{A}/health").status_code == 200 for _ in range(10))
    assert all(client.post(f"{A}/payments/webhook/razorpay", content=b"{}").status_code != 429 for _ in range(10))


def test_memory_backend_window_expires():
    b = ratelimit.MemoryBackend()
    assert [b.hit("k", 2, 1)[0] for _ in range(3)] == [True, True, False]
    import time
    time.sleep(1.1)
    assert b.hit("k", 2, 1)[0] is True


# ---------- headers, body limits, docs ----------

def test_security_headers_and_request_id(client):
    r = client.get(f"{A}/health", headers={"X-Request-Id": "abc123"})
    assert r.headers["x-request-id"] == "abc123"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert client.get(f"{A}/health").headers["x-request-id"]  # generated when absent


def test_oversized_body_rejected(client, limits_on):
    r = client.post(f"{A}/auth/login", content=b"x" * 2_000_000, headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_cors_only_allows_configured_origin(client):
    ok = client.options(f"{A}/health", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"})
    bad = client.options(f"{A}/health", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert "access-control-allow-origin" not in bad.headers


def test_production_config_is_strict(monkeypatch):
    get_settings.cache_clear()
    try:
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("JWT_SECRET", "x" * 40)
        monkeypatch.setenv("CORS_ORIGINS", "http://insecure.example")
        monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:realpw@db/x")
        with pytest.raises(RuntimeError, match="https"):
            get_settings()
        get_settings.cache_clear()
        monkeypatch.setenv("CORS_ORIGINS", "https://app.example")
        monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:CHANGE_ME@db/x")
        with pytest.raises(RuntimeError, match="CHANGE_ME"):
            get_settings()
        get_settings.cache_clear()
        monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:realpw@db/x")
        monkeypatch.setenv("JWT_SECRET", "short")
        with pytest.raises(RuntimeError, match="JWT_SECRET"):
            get_settings()
        get_settings.cache_clear()
        monkeypatch.setenv("JWT_SECRET", "x" * 40)
        monkeypatch.setenv("PLAY_VERIFY_MODE", "trust")
        with pytest.raises(RuntimeError, match="PLAY_VERIFY_MODE"):
            get_settings()
        get_settings.cache_clear()
        monkeypatch.setenv("PLAY_VERIFY_MODE", "google")
        assert get_settings().app_env == "production"
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
        get_settings().rate_limit_enabled = False


# ---------- authorization sweep ----------

def test_every_non_public_route_requires_auth(client):
    """Anonymous calls to any route outside this allow-list must be refused (401/403), never served."""
    from app.main import app
    public = {"/api/v1/health", "/api/v1/health/db", "/api/v1/astrologers", "/api/v1/auth/register", "/api/v1/auth/login",
              "/api/v1/auth/refresh", "/api/v1/auth/logout", "/api/v1/auth/password-reset/request",
              "/api/v1/auth/password-reset/confirm", "/api/v1/payments/webhook/razorpay"}
    leaks = []
    for route in app.routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api/v1") or path in public or "{" in path and path.startswith("/api/v1/astrologers"):
            continue
        for method in getattr(route, "methods", set()) - {"HEAD", "OPTIONS"}:
            url = path
            for part in ("{astrologer_id}", "{id}", "{profile_id}", "{chart_id}", "{consultation_id}", "{cid}", "{user_id}",
                         "{report_id}", "{payment_id}", "{chunk_id}", "{source_id}", "{flag_id}", "{route_id}", "{seq}"):
                url = url.replace(part, "00000000-0000-0000-0000-000000000000")
            import re
            url = re.sub(r"\{[^}]+\}", "00000000-0000-0000-0000-000000000000", url)
            if getattr(route, "endpoint", None) and "websocket" in type(route).__name__.lower():
                continue
            r = client.request(method, url)
            if r.status_code not in (401, 403, 422):
                leaks.append((method, path, r.status_code))
            if r.status_code == 422:
                # validation ran before auth: acceptable only if auth is also required -> re-check with bad token
                r2 = client.request(method, url, headers={"Authorization": "Bearer invalid"})
                if r2.status_code not in (401, 403, 422):
                    leaks.append((method, path, f"bad-token {r2.status_code}"))
    assert not leaks, leaks


def test_user_cannot_use_admin_routes(client, auth):
    for path in ("/admin/dashboard", "/admin/users", "/admin/audit-logs", "/admin/payments", "/admin/ai/usage"):
        assert client.get(f"{A}{path}", headers=auth).status_code in (403, 404), path


# ---------- consent ----------

def test_signup_requires_and_records_consent(client):
    no = client.post(f"{A}/auth/register", json={"full_name": "N", "email": "n@example.com", "password": "password123"})
    assert no.status_code == 422
    half = client.post(f"{A}/auth/register", json={"full_name": "N", "email": "n@example.com", "password": "password123",
                                                    "accepted_terms": True})
    assert half.status_code == 422
    ok = client.post(f"{A}/auth/register", json={**USER})
    assert ok.status_code == 201
    h = {"Authorization": f"Bearer {ok.json()['access_token']}"}
    cur = client.get(f"{A}/users/me/consents", headers=h).json()["current"]
    assert {"terms", "privacy", "ai_disclosure"} <= set(cur) and all(v["granted"] for v in cur.values())
    assert cur["terms"]["version"] == get_settings().consent_version


def test_consent_withdrawal_rules_and_history(client, auth):
    assert client.post(f"{A}/users/me/consents", json={"purpose": "marketing", "granted": True}, headers=auth).status_code == 200
    assert client.post(f"{A}/users/me/consents", json={"purpose": "marketing", "granted": False}, headers=auth).status_code == 200
    cur = client.get(f"{A}/users/me/consents", headers=auth).json()["current"]
    assert cur["marketing"]["granted"] is False
    assert client.post(f"{A}/users/me/consents", json={"purpose": "terms", "granted": False}, headers=auth).status_code == 409
    assert client.post(f"{A}/users/me/consents", json={"purpose": "nonsense", "granted": True}, headers=auth).status_code == 422
    with client.Session() as s:  # append-only history: both marketing decisions are retained
        assert len(s.scalars(select(ConsentRecord).where(ConsentRecord.purpose == "marketing")).all()) == 2


# ---------- export and erasure ----------

def _profile(client, auth):
    r = client.post(f"{A}/birth-profiles", json=PROFILE, headers=auth)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_export_contains_own_data_only(client, auth):
    pid = _profile(client, auth)
    other = client.post(f"{A}/auth/register", json={**USER, "email": "o@example.com", "phone": None}).json()
    h2 = {"Authorization": f"Bearer {other['access_token']}"}
    client.post(f"{A}/birth-profiles", json={**PROFILE, "name": "Someone Else"}, headers=h2)
    r = client.get(f"{A}/users/me/export", headers=auth)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    body = r.json()
    assert body["account"]["email"] == USER["email"]
    assert [p["id"] for p in body["birth_profiles"]] == [pid]
    assert "Someone Else" not in r.text and "o@example.com" not in r.text
    assert any(t["kind"] == "free_trial_grant" for t in body["wallet_transactions"])
    assert client.get(f"{A}/users/me/export").status_code == 401


def test_erasure_scrubs_personal_data_but_keeps_ledger(client, auth):
    pid = _profile(client, auth)
    client.get(f"{A}/kundali/{pid}", headers=auth)  # creates a chart
    # a finished consultation with chat content
    from app.models import Astrologer
    from app.services.personas.seed import seed_personas
    with client.Session() as s:
        seed_personas(s)
        uid = s.scalar(select(User.id).where(User.email == USER["email"]))
        a = s.scalar(select(Astrologer))
        c = Consultation(user_id=uid, astrologer_id=a.id, birth_profile_id=uuid.UUID(pid), status="ended", rate_paise_per_min=3000,
                         last_activity_at=datetime.now(UTC))
        s.add(c); s.flush()
        s.add(ChatMessage(consultation_id=c.id, seq=1, role="user", content="my secret question about my marriage"))
        s.commit()
        ledger_before = s.scalar(select(func.count(WalletTransaction.id)))

    # guards
    assert client.post(f"{A}/users/me/delete", json={"password": "wrong-password", "confirm": "DELETE"}, headers=auth).status_code == 403
    assert client.post(f"{A}/users/me/delete", json={"password": USER["password"], "confirm": "no"}, headers=auth).status_code == 422
    r = client.post(f"{A}/users/me/delete", json={"password": USER["password"], "confirm": "DELETE"}, headers=auth)
    assert r.status_code == 200, r.text

    with client.Session() as s:
        u = s.scalar(select(User).where(User.id == uid))
        assert u.email is None and u.phone is None and u.full_name == "Deleted user" and not u.is_active
        p = s.scalar(select(BirthProfile).where(BirthProfile.user_id == uid))
        assert p.name == "Deleted" and p.place_name == "" and p.deleted_at is not None
        assert s.scalar(select(ChatMessage.content)) == "[deleted at the user's request]"
        assert s.scalar(select(func.count(WalletTransaction.id))) == ledger_before  # ledger intact
        assert s.scalar(select(Consultation.charged_paise).where(Consultation.user_id == uid)) == 0
        assert s.scalar(select(AuditLog.action).where(AuditLog.action == "account.erase"))
    # cannot log in again, old token no longer works, and the email can be reused
    assert client.post(f"{A}/auth/login", json={"identifier": USER["email"], "password": USER["password"]}).status_code == 401
    assert client.get(f"{A}/users/me", headers=auth).status_code == 401
    assert client.post(f"{A}/auth/register", json=USER).status_code == 201


def test_erasure_blocked_with_money_or_active_consultation(client, auth):
    with client.Session() as s:
        w = s.scalar(select(Wallet))
        w.balance_paise = 5000
        s.commit()
    r = client.post(f"{A}/users/me/delete", json={"password": USER["password"], "confirm": "DELETE"}, headers=auth)
    assert r.status_code == 409 and "refund" in r.json()["detail"].lower()


# ---------- monitoring ----------

def test_billing_health_flags_unsettled_consultations(client, auth):
    from datetime import timedelta
    from app.models import Astrologer
    from app.services.personas.seed import seed_personas
    assert client.get(f"{A}/health/billing").json()["stale"] == 0
    pid = _profile(client, auth)
    with client.Session() as s:
        seed_personas(s)
        uid = s.scalar(select(User.id).where(User.email == USER["email"]))
        now = datetime.now(UTC)
        c = Consultation(user_id=uid, astrologer_id=s.scalar(select(Astrologer.id)), birth_profile_id=uuid.UUID(pid),
                         status="active", rate_paise_per_min=3000, last_activity_at=now,
                         billing_started_at=now - timedelta(minutes=5), clock_running_since=now - timedelta(seconds=30))
        s.add(c); s.commit()
        cid = c.id
    assert client.get(f"{A}/health/billing").status_code == 200  # 30 s old: healthy
    with client.Session() as s:
        s.get(Consultation, cid).clock_running_since = datetime.now(UTC) - timedelta(seconds=200)
        s.commit()
    r = client.get(f"{A}/health/billing")
    assert r.status_code == 503 and "sweeper" in r.json()["detail"]


def test_websocket_rejects_foreign_origin(client, auth):
    from starlette.websockets import WebSocketDisconnect
    from app.main import app
    from app.services.ai.factory import get_llm
    app.dependency_overrides[get_llm] = lambda: None
    cid = "00000000-0000-0000-0000-000000000000"
    with pytest.raises(WebSocketDisconnect) as denied:  # refused during the handshake, before any dependency runs
        with client.websocket_connect(f"{A}/chat/ws/{cid}", headers={"origin": "https://evil.example"}):
            pass
    assert denied.value.code == 4403
    # an allowed origin gets past the origin check (then fails auth with 4401 because we send no token)
    with client.websocket_connect(f"{A}/chat/ws/{cid}", headers={"origin": "http://localhost:3000"}) as ws:
        ws.send_json({"type": "auth", "token": "nope"})
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == 4401
