"""Mobile guest identity: device id + server-issued secret instead of email/password."""
DEVICE = {"device_id": "android-abc12345", "accepted_terms": True, "accepted_ai_disclosure": True, "app_version": "1.0.0"}
A = "/api/v1/auth/device"


def _hdr(t):
    return {"Authorization": f"Bearer {t['access_token']}"}


def test_new_device_gets_account_secret_and_free_trial(client):
    r = client.post(A, json=DEVICE)
    assert r.status_code == 200
    t = r.json()
    assert t["is_new"] and len(t["device_secret"]) >= 20 and t["access_token"] and t["refresh_token"]
    me = client.get("/api/v1/users/me", headers=_hdr(t)).json()
    assert me["email"] is None and me["phone"] is None and me["full_name"] == "Guest"
    w = client.get("/api/v1/wallet", headers=_hdr(t)).json()
    assert w["tokens"] == 10 and w["balance_paise"] == 0


def test_returning_device_needs_its_secret_and_keeps_same_user(client):
    first = client.post(A, json=DEVICE).json()
    again = client.post(A, json={"device_id": DEVICE["device_id"], "device_secret": first["device_secret"]})
    assert again.status_code == 200 and again.json()["user_id"] == first["user_id"] and not again.json()["is_new"]
    assert again.json()["device_secret"] is None                       # the secret is only ever shown once
    # a known device id alone is not enough, and a wrong secret is refused
    no_secret = client.post(A, json={"device_id": DEVICE["device_id"]})
    assert no_secret.status_code == 401 and no_secret.json()["detail"] == "device_secret_required"
    assert client.post(A, json={"device_id": DEVICE["device_id"], "device_secret": "x" * 43}).status_code == 401


def test_first_registration_requires_consent_and_valid_ids(client):
    assert client.post(A, json={"device_id": "android-abc12345"}).status_code == 422
    assert client.post(A, json={**DEVICE, "device_id": "short"}).status_code == 422
    assert client.post(A, json={**DEVICE, "device_id": "bad id with spaces!"}).status_code == 422


def test_devices_are_separate_accounts_and_refresh_works(client):
    a = client.post(A, json=DEVICE).json()
    b = client.post(A, json={**DEVICE, "device_id": "android-other-9999"}).json()
    assert a["user_id"] != b["user_id"]
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": a["refresh_token"]})
    assert r.status_code == 200 and r.json()["access_token"]


def test_guest_can_create_profile_and_delete_account_with_device_secret(client):
    t = client.post(A, json=DEVICE).json()
    h = _hdr(t)
    body = {"name": "Guest", "date_of_birth": "1990-05-15", "time_of_birth": "14:30:00", "time_accuracy": "exact",
            "place_name": "Delhi", "latitude": 28.6139, "longitude": 77.209, "timezone": "Asia/Kolkata", "is_default": True}
    assert client.post("/api/v1/birth-profiles", json=body, headers=h).status_code == 201
    # no password exists, so a password cannot be used to erase a guest account
    assert client.post("/api/v1/users/me/delete", json={"password": "whatever123", "confirm": "DELETE"}, headers=h).status_code == 403
    assert client.post("/api/v1/users/me/delete", json={"device_secret": "x" * 43, "confirm": "DELETE"}, headers=h).status_code == 403
    ok = client.post("/api/v1/users/me/delete", json={"device_secret": t["device_secret"], "confirm": "DELETE"}, headers=h)
    assert ok.status_code == 200
    # the device row is gone and the account is inactive: the old secret no longer logs in
    assert client.post(A, json={"device_id": DEVICE["device_id"], "device_secret": t["device_secret"]}).status_code in (401, 422)


# ---- header identity: the mobile app sends X-Device-Id + X-Device-Secret on every call, no tokens at all ----
PROFILE = {"name": "Guest", "date_of_birth": "1990-05-15", "time_of_birth": "14:30:00", "time_accuracy": "exact",
           "place_name": "Delhi", "latitude": 28.6139, "longitude": 77.209, "timezone": "Asia/Kolkata", "is_default": True}


def test_headers_replace_tokens_everywhere(client):
    t = client.post(A, json=DEVICE).json()
    h = {"X-Device-Id": DEVICE["device_id"], "X-Device-Secret": t["device_secret"]}
    assert client.get("/api/v1/users/me", headers=h).json()["id"] == t["user_id"]
    assert client.get("/api/v1/wallet", headers=h).json()["tokens"] == 10
    assert client.post("/api/v1/birth-profiles", json=PROFILE, headers=h).status_code == 201   # the call that returned 401
    assert len(client.get("/api/v1/birth-profiles", headers=h).json()) == 1


def test_headers_are_rejected_when_incomplete_or_wrong(client):
    t = client.post(A, json=DEVICE).json()
    assert client.get("/api/v1/users/me").status_code == 401
    assert client.get("/api/v1/users/me", headers={"X-Device-Id": DEVICE["device_id"]}).status_code == 401           # id alone is not enough
    assert client.get("/api/v1/users/me", headers={"X-Device-Id": DEVICE["device_id"], "X-Device-Secret": "x" * 43}).status_code == 401
    assert client.get("/api/v1/users/me", headers={"X-Device-Id": "android-other-9999", "X-Device-Secret": t["device_secret"]}).status_code == 401


def test_each_device_only_sees_its_own_data(client):
    a = client.post(A, json=DEVICE).json()
    b = client.post(A, json={**DEVICE, "device_id": "android-other-9999"}).json()
    ha = {"X-Device-Id": DEVICE["device_id"], "X-Device-Secret": a["device_secret"]}
    hb = {"X-Device-Id": "android-other-9999", "X-Device-Secret": b["device_secret"]}
    pid = client.post("/api/v1/birth-profiles", json=PROFILE, headers=ha).json()["id"]
    assert client.get("/api/v1/birth-profiles", headers=hb).json() == []
    assert client.get(f"/api/v1/birth-profiles/{pid}", headers=hb).status_code == 404


def test_new_device_gets_welcome_tokens(client):
    r = client.post("/api/v1/auth/device", json={"device_id": "welcome-tokens-1", "accepted_terms": True,
                                                   "accepted_ai_disclosure": True})
    assert r.status_code == 200, r.text
    h = {"X-Device-Id": "welcome-tokens-1", "X-Device-Secret": r.json()["device_secret"]}
    w = client.get("/api/v1/wallet", headers=h).json()
    assert w["tokens"] == 10 and w["tokens_per_reply"] == 10 and w["free_seconds"] == 60 and w["balance_paise"] == 0
    tx = client.get("/api/v1/wallet/transactions", headers=h).json()
    assert tx[0]["kind"] == "free_trial_grant" and tx[0]["tokens_delta"] == 10


def test_failed_wallet_creation_leaves_no_half_account(client, monkeypatch):
    from app.services.auth import service as auth_service
    def boom(*a, **k):
        raise RuntimeError("db down")
    monkeypatch.setattr(auth_service, "get_wallet", boom)
    body = {"device_id": "half-account-1", "accepted_terms": True, "accepted_ai_disclosure": True}
    try:
        client.post("/api/v1/auth/device", json=body)
    except RuntimeError:
        pass
    monkeypatch.undo()
    r = client.post("/api/v1/auth/device", json=body)   # the device can simply retry and register cleanly
    assert r.status_code == 200 and r.json()["is_new"] and r.json()["device_secret"], r.text


def test_device_endpoint_accepts_secret_from_headers(client):
    body = {"device_id": "header-secret-1", "accepted_terms": True, "accepted_ai_disclosure": True}
    secret = client.post("/api/v1/auth/device", json=body).json()["device_secret"]
    assert client.post("/api/v1/auth/device", json=body).status_code == 401           # no secret anywhere
    r = client.post("/api/v1/auth/device", json=body, headers={"X-Device-Id": "header-secret-1", "X-Device-Secret": secret})
    assert r.status_code == 200 and r.json()["is_new"] is False
    r = client.post("/api/v1/auth/device", json=body, headers={"X-Device-Id": "other", "X-Device-Secret": secret})
    assert r.status_code == 401                                                       # the header id must match


def test_reinstall_reclaim_gives_new_secret_when_enabled(client):
    from app.core.config import get_settings
    s = get_settings()
    body = {"device_id": "reinstall-device-1", "accepted_terms": True, "accepted_ai_disclosure": True}
    first = client.post("/api/v1/auth/device", json=body).json()
    old = s.device_allow_reclaim
    try:
        s.device_allow_reclaim = False
        assert client.post("/api/v1/auth/device", json=body).status_code == 401       # default: no recovery
        s.device_allow_reclaim = True
        r = client.post("/api/v1/auth/device", json=body)                              # app reinstalled: no secret
        assert r.status_code == 200 and r.json()["is_new"] is False, r.text
        new = r.json()["device_secret"]
        assert new and new != first["device_secret"] and r.json()["user_id"] == first["user_id"]
        h = {"X-Device-Id": "reinstall-device-1", "X-Device-Secret": new}
        assert client.get("/api/v1/wallet", headers=h).status_code == 200              # same account, new secret works
        h_old = {"X-Device-Id": "reinstall-device-1", "X-Device-Secret": first["device_secret"]}
        assert client.get("/api/v1/wallet", headers=h_old).status_code == 401          # the old secret is dead
    finally:
        s.device_allow_reclaim = old


def test_production_refuses_trust_mode_for_play_purchases(monkeypatch):
    import pytest
    from app.core import config
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("JWT_SECRET", "x" * 40)
    monkeypatch.setenv("CORS_ORIGINS", "https://example.com")
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("PLAY_VERIFY_MODE", "trust")
    config.get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="PLAY_VERIFY_MODE"):
            config.get_settings()
    finally:
        monkeypatch.undo()
        config.get_settings.cache_clear()
