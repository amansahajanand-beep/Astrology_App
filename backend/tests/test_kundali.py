import uuid

from tests.conftest import PROFILE


def test_chart_creation_race_returns_existing_chart(client, auth, monkeypatch):
    """The Kundali page fires /kundali and /dasha together. If another request created the chart first,
    the loser must return that chart instead of failing on the unique constraint."""
    from app.models import BirthProfile
    from app.services.kundali import service

    pid = client.post("/api/v1/birth-profiles", headers=auth, json=PROFILE).json()["id"]
    assert client.get(f"/api/v1/kundali/{pid}", headers=auth).status_code == 200  # chart now exists

    real_find, calls = service._find_chart, []

    def blind_first_lookup(db, p, h):  # simulate: our lookup ran before the other request committed
        calls.append(1)
        return None if len(calls) == 1 else real_find(db, p, h)

    monkeypatch.setattr(service, "_find_chart", blind_first_lookup)
    with client.Session() as db:
        prof = db.get(BirthProfile, uuid.UUID(pid))
        chart = service.get_or_create_chart(db, prof)
        assert chart.birth_profile_id == prof.id and len(calls) == 2
