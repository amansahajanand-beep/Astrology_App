from sqlalchemy import func, select

from app.models import DashaPeriod, KundliChart
from tests.conftest import PROFILE

K = "/api/v1/kundali"


def _pid(client, auth, **over):
    return client.post("/api/v1/birth-profiles", json={**PROFILE, **over}, headers=auth).json()["id"]


def test_kundali_generate_and_cache(client, auth):
    pid = _pid(client, auth)
    r = client.get(f"{K}/{pid}", headers=auth)
    assert r.status_code == 200
    body = r.json()
    assert body["chart"]["ascendant"]["sign"] and not any("not exact" in w for w in body["warnings"])
    assert body["chart"]["config"]["ayanamsha"] == "lahiri"
    assert client.get(f"{K}/{pid}", headers=auth).json()["chart_id"] == body["chart_id"]  # reused, not recomputed


def test_dasha_endpoint(client, auth):
    pid = _pid(client, auth)
    d = client.get(f"{K}/{pid}/dasha?level=2", headers=auth).json()["periods"]
    assert len([p for p in d if p["level"] == 1]) == 9 and len([p for p in d if p["level"] == 2]) == 81
    cur = client.get(f"{K}/{pid}/dasha?level=3&current_only=true", headers=auth).json()["periods"]
    assert sorted(p["level"] for p in cur) == [1, 2, 3]


def test_uncertain_time_warning(client, auth):
    pid = _pid(client, auth, time_accuracy="approx")
    assert any("not exact" in w for w in client.get(f"{K}/{pid}", headers=auth).json()["warnings"])


def test_profile_edit_creates_new_chart(client, auth):
    pid = _pid(client, auth)
    a = client.get(f"{K}/{pid}", headers=auth).json()["chart_id"]
    client.put(f"/api/v1/birth-profiles/{pid}", json={**PROFILE, "time_of_birth": "22:00:00"}, headers=auth)
    assert client.get(f"{K}/{pid}", headers=auth).json()["chart_id"] != a


def test_access_control(client, auth):
    pid = _pid(client, auth)
    other = client.post("/api/v1/auth/register", json={
        "full_name": "X", "email": "o@example.com", "password": "password123",
        "accepted_terms": True, "accepted_ai_disclosure": True}).json()
    h2 = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get(f"{K}/{pid}", headers=h2).status_code == 404
    assert client.get(f"{K}/{pid}/dasha", headers=h2).status_code == 404
    assert client.get(f"{K}/{pid}").status_code == 401
