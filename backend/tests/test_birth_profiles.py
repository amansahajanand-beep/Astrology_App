from datetime import date, time

import pytest

from app.services.users.birth_time import BirthTimeError, to_utc
from tests.conftest import PROFILE, USER

B = "/api/v1/birth-profiles"


def test_to_utc_simple():
    utc, off = to_utc(date(1990, 5, 15), time(10, 30), "Asia/Kolkata")
    assert (utc.hour, utc.minute, off) == (5, 0, 330)


def test_to_utc_historical_india_wartime():
    # India observed +06:30 during WWII; modern +05:30 would be wrong.
    utc, off = to_utc(date(1943, 6, 1), time(12, 0), "Asia/Kolkata")
    assert off == 390 and utc.hour == 5 and utc.minute == 30


def test_dst_gap_rejected():
    with pytest.raises(BirthTimeError, match="did not exist"):
        to_utc(date(2021, 3, 14), time(2, 30), "America/New_York")


def test_dst_overlap_needs_fold():
    with pytest.raises(BirthTimeError, match="twice"):
        to_utc(date(2021, 11, 7), time(1, 30), "America/New_York")
    assert to_utc(date(2021, 11, 7), time(1, 30), "America/New_York", 0)[1] == -240
    assert to_utc(date(2021, 11, 7), time(1, 30), "America/New_York", 1)[1] == -300


def test_crud_and_default(client, auth):
    r = client.post(B, json=PROFILE, headers=auth)
    assert r.status_code == 201
    p1 = r.json()
    assert p1["is_default"] is True and p1["utc_offset_minutes"] == 330
    assert p1["birth_datetime_utc"].startswith("1990-05-15T05:00:00")
    p2 = client.post(B, json={**PROFILE, "name": "Ravi", "is_default": True}, headers=auth).json()
    lst = {p["id"]: p for p in client.get(B, headers=auth).json()}
    assert lst[p2["id"]]["is_default"] and not lst[p1["id"]]["is_default"]
    upd = client.put(f"{B}/{p2['id']}", json={**PROFILE, "name": "Ravi K", "time_of_birth": "23:15:00"}, headers=auth)
    assert upd.json()["name"] == "Ravi K" and upd.json()["birth_datetime_utc"].startswith("1990-05-15T17:45")
    assert client.delete(f"{B}/{p2['id']}", headers=auth).status_code == 204
    lst = client.get(B, headers=auth).json()
    assert len(lst) == 1 and lst[0]["is_default"] is True  # default reassigned
    assert client.get(f"{B}/{p2['id']}", headers=auth).status_code == 404


def test_validation(client, auth):
    for bad in ({"timezone": "Mars/Base"}, {"latitude": 91}, {"longitude": -181},
                {"date_of_birth": "2999-01-01"}, {"time_of_birth": "25:00:00"}):
        assert client.post(B, json={**PROFILE, **bad}, headers=auth).status_code == 422
    gap = {**PROFILE, "date_of_birth": "2021-03-14", "time_of_birth": "02:30:00", "timezone": "America/New_York"}
    assert client.post(B, json=gap, headers=auth).status_code == 422


def test_ownership_isolation(client, auth):
    pid = client.post(B, json=PROFILE, headers=auth).json()["id"]
    other = client.post("/api/v1/auth/register", json={**USER, "email": "x@example.com", "phone": None}).json()
    h2 = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get(B, headers=h2).json() == []
    assert client.get(f"{B}/{pid}", headers=h2).status_code == 404
    assert client.put(f"{B}/{pid}", json=PROFILE, headers=h2).status_code == 404
    assert client.delete(f"{B}/{pid}", headers=h2).status_code == 404
    assert client.get(B).status_code == 401
