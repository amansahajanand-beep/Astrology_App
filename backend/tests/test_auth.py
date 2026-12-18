from tests.conftest import USER

A = "/api/v1/auth"


def test_register_login_me(client):
    assert client.post(f"{A}/register", json=USER).status_code == 201
    r = client.post(f"{A}/login", json={"identifier": "ASHA@example.com", "password": USER["password"]})
    assert r.status_code == 200
    me = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.json()["email"] == "asha@example.com" and me.json()["role"] == "user"
    assert "password" not in me.text
    r = client.post(f"{A}/login", json={"identifier": USER["phone"], "password": USER["password"]})
    assert r.status_code == 200


def test_duplicate_and_bad_login(client):
    client.post(f"{A}/register", json=USER)
    assert client.post(f"{A}/register", json=USER).status_code == 409
    assert client.post(f"{A}/login", json={"identifier": USER["email"], "password": "wrong"}).status_code == 401
    assert client.post(f"{A}/login", json={"identifier": "no@one.com", "password": "x"}).status_code == 401


def test_validation(client):
    assert client.post(f"{A}/register", json={**USER, "email": None, "phone": None}).status_code == 422
    assert client.post(f"{A}/register", json={**USER, "password": "short"}).status_code == 422
    assert client.post(f"{A}/register", json={**USER, "phone": "98765"}).status_code == 422


def test_me_requires_auth(client):
    assert client.get("/api/v1/users/me").status_code == 401
    assert client.get("/api/v1/users/me", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_refresh_rotation_and_reuse_detection(client):
    t1 = client.post(f"{A}/register", json=USER).json()
    t2 = client.post(f"{A}/refresh", json={"refresh_token": t1["refresh_token"]}).json()
    assert t2["refresh_token"] != t1["refresh_token"]
    # replaying the old token fails and revokes the whole family
    assert client.post(f"{A}/refresh", json={"refresh_token": t1["refresh_token"]}).status_code == 401
    assert client.post(f"{A}/refresh", json={"refresh_token": t2["refresh_token"]}).status_code == 401


def test_logout_revokes(client):
    t = client.post(f"{A}/register", json=USER).json()
    client.post(f"{A}/logout", json={"refresh_token": t["refresh_token"]})
    assert client.post(f"{A}/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401


def test_referral(client):
    code = client.get("/api/v1/users/me", headers={"Authorization": "Bearer " + client.post(
        f"{A}/register", json=USER).json()["access_token"]}).json()["referral_code"]
    other = {**USER, "email": "b@example.com", "phone": None, "referral_code": code}
    assert client.post(f"{A}/register", json=other).status_code == 201
    bad = {**USER, "email": "c@example.com", "phone": None, "referral_code": "ZZZZZZZZ"}
    assert client.post(f"{A}/register", json=bad).status_code == 422


def test_otp_verify_flow(client, auth):
    assert client.post(f"{A}/otp/send", json={"channel": "email"}, headers=auth).status_code == 200
    _, purpose, code = client.otps[-1]
    assert purpose == "verify"
    wrong = "000000" if code != "000000" else "111111"
    assert client.post(f"{A}/otp/verify", json={"channel": "email", "code": wrong}, headers=auth).status_code == 400
    assert client.post(f"{A}/otp/verify", json={"channel": "email", "code": code}, headers=auth).status_code == 200
    assert client.get("/api/v1/users/me", headers=auth).json()["email_verified"] is True
    # code is single-use
    assert client.post(f"{A}/otp/verify", json={"channel": "email", "code": code}, headers=auth).status_code == 400


def test_otp_attempt_limit_and_rate_limit(client, auth):
    client.post(f"{A}/otp/send", json={"channel": "email"}, headers=auth)
    code = client.otps[-1][2]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        client.post(f"{A}/otp/verify", json={"channel": "email", "code": wrong}, headers=auth)
    # even the right code is now rejected
    assert client.post(f"{A}/otp/verify", json={"channel": "email", "code": code}, headers=auth).status_code == 400
    codes = [client.post(f"{A}/otp/send", json={"channel": "email"}, headers=auth).status_code for _ in range(6)]
    assert 429 in codes


def test_password_reset(client):
    t = client.post(f"{A}/register", json=USER).json()
    assert client.post(f"{A}/password-reset/request", json={"identifier": "ghost@example.com"}).status_code == 200
    assert client.otps == []  # no code for unknown accounts, same response
    client.post(f"{A}/password-reset/request", json={"identifier": USER["email"]})
    code = client.otps[-1][2]
    body = {"identifier": USER["email"], "code": code, "new_password": "brandnewpass1"}
    assert client.post(f"{A}/password-reset/confirm", json=body).status_code == 200
    assert client.post(f"{A}/login", json={"identifier": USER["email"], "password": USER["password"]}).status_code == 401
    assert client.post(f"{A}/login", json={"identifier": USER["email"], "password": "brandnewpass1"}).status_code == 200
    assert client.post(f"{A}/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401
