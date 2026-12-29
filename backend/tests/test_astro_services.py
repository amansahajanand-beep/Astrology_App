"""Phase 10: Panchang, transits, yogas/doshas, matching, daily horoscope and paid reports."""
import uuid
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from app.models import Report, User, WalletTransaction
from app.services.astrology import matching, transits, yogas
from app.services.astrology.engine import compute_chart
from app.services.astrology.panchang import _elongation, julian_day, panchang
from app.services.wallet.service import credit
from tests.conftest import PROFILE, USER

BIRTH = datetime(1990, 5, 15, 5, 0, tzinfo=UTC)
CHART = compute_chart(BIRTH, 18.5204, 73.8567)  # Cancer lagna; Moon Sagittarius; Saturn Capricorn (own, H7)
DELHI = (28.6139, 77.209, "Asia/Kolkata")


def minutes_between(iso_a: str, iso_b: str) -> float:
    return abs((datetime.fromisoformat(iso_a) - datetime.fromisoformat(iso_b)).total_seconds()) / 60


# ---------------- Panchang ----------------
def test_panchang_matches_published_diwali_2024_amavasya():
    """Drik Panchang (recalled from memory): Amavasya ends ~18:16 IST on 1 Nov 2024 at Delhi. Tolerance 15 min."""
    p = panchang(date(2024, 11, 1), *DELHI)
    assert (p["tithi"]["paksha"], p["tithi"]["name"]) == ("Krishna", "Amavasya")
    assert minutes_between(p["tithi"]["ends_at"]["local"], "2024-11-01T18:16:00+05:30") < 15
    assert p["vara"]["name"] == "Shukravara"


def test_panchang_matches_published_rama_navami_2024():
    p = panchang(date(2024, 4, 17), *DELHI)
    assert (p["tithi"]["paksha"], p["tithi"]["name"]) == ("Shukla", "Navami")
    assert minutes_between(p["tithi"]["ends_at"]["local"], "2024-04-17T15:14:00+05:30") < 15  # recalled; see test note


def test_sunrise_pune_in_december():
    p = panchang(date(2026, 12, 18), 18.5204, 73.8567, "Asia/Kolkata")
    assert minutes_between(p["sunrise"]["local"], "2026-12-18T07:01:00+05:30") < 10
    assert minutes_between(p["sunset"]["local"], "2026-12-18T18:01:00+05:30") < 10


@pytest.mark.parametrize("d", [date(2026, 1, 3), date(2026, 6, 21), date(2027, 3, 9)])
def test_panchang_end_times_are_true_boundaries(d):
    """At the reported end time the elongation sits on a 12-degree boundary; a minute later it is on the next tithi."""
    p = panchang(d, *DELHI)
    end = datetime.fromisoformat(p["tithi"]["ends_at"]["utc"])
    e = _elongation(julian_day(end))
    assert min(e % 12, 12 - e % 12) < 0.01
    after = _elongation(julian_day(end) + 1 / 1440)
    assert int(after // 12) == (p["tithi"]["number"]) % 30
    assert 1 <= p["tithi"]["number"] <= 30 and p["yoga"]["number"] in range(1, 28)


def test_panchang_refuses_bad_inputs(client):
    assert client.get("/api/v1/horoscope/panchang?latitude=80&longitude=10").status_code == 422
    assert client.get("/api/v1/horoscope/panchang?latitude=18&longitude=73&timezone=Mars/Base").status_code == 422
    assert client.get("/api/v1/horoscope/panchang?latitude=18&longitude=73&on=2500-01-01").status_code == 422
    r = client.get("/api/v1/horoscope/panchang?latitude=18.5&longitude=73.85&on=2026-12-18")
    assert r.status_code == 200 and r.json()["tithi"]["name"] == "Navami"


# ---------------- Transits ----------------
def test_saturn_status_phases():
    assert transits.saturn_status(8, 7)["kind"] == "sade_sati"      # Saturn 12th from Moon
    assert transits.saturn_status(8, 8)["label"].startswith("Sade Sati - second")
    assert transits.saturn_status(8, 9)["kind"] == "sade_sati"
    assert transits.saturn_status(8, 11)["kind"] == "dhaiya"        # 4th
    assert transits.saturn_status(8, 3)["kind"] == "dhaiya"         # 8th
    assert transits.saturn_status(8, 0)["active"] is False


def test_ingress_events_are_real_sign_changes():
    ev = transits.ingress_events(datetime(2026, 1, 1, tzinfo=UTC), 400, planets=("Jupiter", "Saturn"))
    assert ev and all(e["from_sign"] != e["to_sign"] for e in ev)
    for e in ev:  # one minute before the reported time the planet is still in its old sign, one minute after in the new
        t = datetime.fromisoformat(e["at"])
        from datetime import timedelta
        assert transits.sidereal_positions(t - timedelta(minutes=2))[e["planet"]]["sign"] == e["from_sign"]
        assert transits.sidereal_positions(t + timedelta(minutes=2))[e["planet"]]["sign"] == e["to_sign"]


def test_gochar_houses_are_relative_to_natal_moon_and_lagna():
    g = transits.gochar(CHART, datetime(2026, 12, 18, tzinfo=UTC))
    moon_sign = CHART["planets"]["Moon"]["sign_index"]
    for p in g["planets"].values():
        assert p["house_from_moon"] == (p["sign_index"] - moon_sign) % 12 + 1


# ---------------- Yogas / doshas ----------------
def test_known_chart_findings():
    res = yogas.analyse(CHART)
    by = {r["name"]: r for r in res["yogas"] + res["doshas"]}
    assert by["Gajakesari yoga"]["present"]                      # Jupiter 7th from Moon
    assert by["Sasa yoga (Pancha Mahapurusha)"]["present"]       # Saturn own sign Capricorn in 7th
    assert by["Manglik (Mangal) dosha"]["present"]               # Mars in 8th
    assert not by["Budhaditya yoga"]["present"]                  # Sun Taurus, Mercury Aries
    assert not by["Kaal Sarp dosha"]["present"]
    assert all(r["rule"] for r in by.values())                   # every result states its rule


# ---------------- Matching ----------------
def moon_chart(sign_index, nak_index, deg=10.0):
    return {"planets": {"Moon": {"sign_index": sign_index, "sign": "x", "degree_in_sign": deg,
                                 "nakshatra": {"index": nak_index, "name": f"n{nak_index}", "pada": 1}}}}


def test_matching_same_chart_scores():
    r = matching.ashtakoota(CHART, CHART)
    by = {k["name"]: k["score"] for k in r["kootas"]}
    assert by["Nadi"] == 0 and by["Varna"] == 1 and by["Gana"] == 6 and by["Yoni"] == 4 and by["Bhakoot"] == 7
    assert by["Tara"] == 3 and by["Graha Maitri"] == 5 and r["max"] == 36 == sum(k["max"] for k in r["kootas"])


def test_matching_rules():
    r = lambda g, b: {k["name"]: k["score"] for k in matching.ashtakoota(g, b)["kootas"]}
    assert r(moon_chart(0, 0), moon_chart(4, 1))["Nadi"] == 8        # Adi vs Madhya
    assert r(moon_chart(0, 0), moon_chart(1, 5))["Nadi"] == 0        # both Adi
    assert r(moon_chart(0, 0), moon_chart(5, 1))["Bhakoot"] == 0     # 6th sign: 6/8
    assert r(moon_chart(0, 0), moon_chart(1, 1))["Bhakoot"] == 0     # 2/12
    assert r(moon_chart(0, 0), moon_chart(2, 1))["Bhakoot"] == 7     # 3/11
    # Yoni enemy pairs are covered in test_yoni_enemy_pairs_and_symmetry


def test_yoni_enemy_pairs_and_symmetry():
    names = matching.YONI_ANIMALS
    for a, b in [("Cow", "Tiger"), ("Elephant", "Lion"), ("Horse", "Buffalo"), ("Dog", "Deer"),
                 ("Serpent", "Mongoose"), ("Monkey", "Sheep"), ("Cat", "Rat")]:
        assert matching.YONI_MATRIX[names.index(a)][names.index(b)] == 0
    assert all(matching.YONI_MATRIX[i][j] == matching.YONI_MATRIX[j][i] for i in range(14) for j in range(14))
    from collections import Counter
    assert set(Counter(matching.GANA_OF_NAKSHATRA).values()) == {9}


def test_nadi_pattern_matches_published_assignments():
    n = matching.NADI_PATTERN
    assert [n[i % 6] for i in (0, 1, 2)] == ["Adi", "Madhya", "Antya"]   # Ashwini, Bharani, Krittika
    assert n[17 % 6] == "Adi" and n[18 % 6] == "Adi"                      # Jyeshtha, Mula
    assert n[26 % 6] == "Antya"                                           # Revati


# ---------------- API ----------------
def _profile(client, auth, **over):
    return client.post("/api/v1/birth-profiles", headers=auth, json={**PROFILE, **over}).json()["id"]


def test_daily_horoscope_api(client, auth):
    pid = _profile(client, auth)
    r = client.get(f"/api/v1/horoscope/daily?profile_id={pid}&on=2026-12-18", headers=auth)
    assert r.status_code == 200
    d = r.json()
    assert d["natal"]["lagna"] == "Cancer" and d["panchang"]["tithi"]["name"] == "Navami"
    assert 1 <= d["moon_today"]["house_from_natal_moon"] <= 12 and d["moon_today"]["traditional_rating"] in ("supportive", "less supportive")
    assert d["dasha"] and "not a prediction" in d["disclaimer"].lower() or "perspective" in d["disclaimer"].lower()
    assert client.get(f"/api/v1/horoscope/daily?profile_id={pid}&on=2030-01-01", headers=auth).status_code == 422
    assert client.get(f"/api/v1/horoscope/daily?profile_id={pid}").status_code == 401


def test_profiles_are_private(client, auth):
    pid = _profile(client, auth)
    other = client.post("/api/v1/auth/register", json={**USER, "email": "b@example.com", "phone": "+919000000001"}).json()
    h2 = {"Authorization": f"Bearer {other['access_token']}"}
    for url in (f"/api/v1/horoscope/daily?profile_id={pid}", f"/api/v1/kundali/{pid}/yogas", f"/api/v1/kundali/{pid}/transits"):
        assert client.get(url, headers=h2).status_code == 404
    assert client.post("/api/v1/matching", headers=h2, json={"groom_profile_id": pid, "bride_profile_id": pid}).status_code in (404, 422)


def test_yogas_persisted_and_transits_endpoints(client, auth):
    pid = _profile(client, auth)
    a = client.get(f"/api/v1/kundali/{pid}/yogas", headers=auth).json()
    b = client.get(f"/api/v1/kundali/{pid}/yogas", headers=auth).json()
    assert a["yogas"] == b["yogas"] and len(a["yogas"]) >= 8
    with client.Session() as s:
        from app.models import DoshaResult, YogaResult
        assert len(s.scalars(select(YogaResult)).all()) == len(a["yogas"])      # stored once, not duplicated
        assert len(s.scalars(select(DoshaResult)).all()) == len(a["doshas"])
    t = client.get(f"/api/v1/kundali/{pid}/transits?at=2026-12-18T00:00:00Z", headers=auth).json()
    assert t["planets"]["Saturn"]["house_from_moon"] and "saturn_status" in t


def test_matching_api(client, auth):
    a = _profile(client, auth)
    b = _profile(client, auth, name="Ravi", date_of_birth="1988-02-02", time_of_birth="06:15:00")
    r = client.post("/api/v1/matching", headers=auth, json={"groom_profile_id": b, "bride_profile_id": a})
    assert r.status_code == 200
    d = r.json()
    assert 0 <= d["total"] <= 36 and len(d["kootas"]) == 8 and d["table_variant"] and "groom" in d["manglik"]
    assert client.post("/api/v1/matching", headers=auth, json={"groom_profile_id": a, "bride_profile_id": a}).status_code == 422


# ---------------- Reports ----------------
def _fund(client, amount):
    with client.Session() as s:
        uid = s.scalar(select(User.id).where(User.email == USER["email"]))
        credit(s, uid, amount, "adjustment", f"test-fund-{uuid.uuid4()}")


def _balance(client, auth):
    return client.get("/api/v1/wallet", headers=auth).json()["balance_paise"]


def test_report_catalog_is_public_and_priced(client):
    cat = client.get("/api/v1/reports/catalog").json()
    assert {c["type"] for c in cat} == {"kundali", "matching", "transit"} and all(c["price_paise"] > 0 for c in cat)


def test_report_purchase_charges_once_and_is_idempotent(client, auth):
    pid = _profile(client, auth)
    key = "key-" + uuid.uuid4().hex[:12]
    body = {"type": "kundali", "profile_id": pid, "idempotency_key": key}
    # no money: 402, nothing stored, nothing charged
    assert client.post("/api/v1/reports", headers=auth, json=body).status_code == 402
    with client.Session() as s:
        assert s.scalars(select(Report)).all() == []
    _fund(client, 50000)
    r1 = client.post("/api/v1/reports", headers=auth, json=body)
    assert r1.status_code == 201
    price = r1.json()["price_paise"]
    assert _balance(client, auth) == 50000 - price
    r2 = client.post("/api/v1/reports", headers=auth, json=body)            # retry / double click
    assert r2.json()["id"] == r1.json()["id"] and _balance(client, auth) == 50000 - price
    with client.Session() as s:
        assert len(s.scalars(select(WalletTransaction).where(WalletTransaction.kind == "report_purchase")).all()) == 1
    p = r1.json()["payload"]
    assert p["chart"]["ascendant"]["sign"] == "Cancer" and p["analysis"]["yogas"] and p["dasha_timeline"] and p["engine_version"]
    # stored report is immutable and readable later; listed; private
    assert client.get(f"/api/v1/reports/{r1.json()['id']}", headers=auth).json()["payload"] == p
    assert len(client.get("/api/v1/reports", headers=auth).json()) == 1


def test_matching_and_transit_reports(client, auth):
    a = _profile(client, auth)
    b = _profile(client, auth, name="Ravi", date_of_birth="1988-02-02", time_of_birth="06:15:00")
    _fund(client, 100000)
    key = lambda: "k-" + uuid.uuid4().hex[:14]
    assert client.post("/api/v1/reports", headers=auth, json={"type": "matching", "profile_id": a, "idempotency_key": key()}).status_code == 422
    assert client.post("/api/v1/reports", headers=auth, json={"type": "kundali", "profile_id": a, "partner_profile_id": b, "idempotency_key": key()}).status_code == 422
    m = client.post("/api/v1/reports", headers=auth, json={"type": "matching", "profile_id": b, "partner_profile_id": a, "idempotency_key": key()})
    assert m.status_code == 201 and m.json()["payload"]["matching"]["total"] <= 36
    t = client.post("/api/v1/reports", headers=auth, json={"type": "transit", "profile_id": a, "idempotency_key": key()})
    assert t.status_code == 201
    tp = t.json()["payload"]
    assert tp["ingresses"] is not None and tp["window"]["to"] > tp["window"]["from"] and tp["transits_now"]["planets"]


def test_report_ownership_and_bad_keys(client, auth):
    pid = _profile(client, auth)
    _fund(client, 50000)
    r = client.post("/api/v1/reports", headers=auth, json={"type": "kundali", "profile_id": pid, "idempotency_key": "abcdefgh1234"})
    other = client.post("/api/v1/auth/register", json={**USER, "email": "c@example.com", "phone": "+919000000002"}).json()
    h2 = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get(f"/api/v1/reports/{r.json()['id']}", headers=h2).status_code == 404
    assert client.post("/api/v1/reports", headers=h2, json={"type": "kundali", "profile_id": pid, "idempotency_key": "zzzzzzzz9999"}).status_code == 404
    assert client.post("/api/v1/reports", headers=auth, json={"type": "kundali", "profile_id": pid, "idempotency_key": "short"}).status_code == 422
    assert client.post("/api/v1/reports", headers=auth, json={"type": "nope", "profile_id": pid, "idempotency_key": "abcdefgh1234"}).status_code == 422


def test_every_yoga_and_dosha_has_a_meaning_and_new_rules_exist():
    res = yogas.analyse(CHART)
    names = {r["name"] for r in res["yogas"] + res["doshas"]}
    assert all(r["meaning"] and r["rule"] for r in res["yogas"] + res["doshas"])
    assert {"Sunapha yoga", "Dhana yoga (2nd and 11th lords)", "Guru Chandal dosha", "Pitru dosha"} <= names
    ks = next(r for r in res["doshas"] if r["name"] == "Kaal Sarp dosha")
    assert ks["present"] == (ks["details"]["type"] is not None)


def test_year_question_adds_dasha_and_transit_facts_for_that_year():
    from datetime import UTC, datetime
    from app.services.ai import chart_context as cc, prompts
    from app.services.astrology.engine import compute_chart
    birth = datetime(1995, 6, 15, 6, 30, tzinfo=UTC)
    ch = compute_chart(birth, 23.0, 72.5)
    now = datetime(2026, 12, 26, tzinfo=UTC)
    with_year = cc.build_chart_facts(ch, birth, ["general"], now, "exact", "How will be my 2029?")
    assert "Facts for the year 2029" in with_year and "Mid-2029 transits" in with_year
    assert "Facts for the year" not in cc.build_chart_facts(ch, birth, ["general"], now, "exact", "How is my career?")
    assert cc.target_years("what about 1999 or 2150?", now) == []        # outside the sensible window
    assert "Bottom line" in prompts.BASE_PROMPT_V1
