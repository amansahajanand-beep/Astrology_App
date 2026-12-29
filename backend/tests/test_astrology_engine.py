from datetime import UTC, datetime, timedelta

import pytest

from app.services.astrology import constants as C
from app.services.astrology.dasha import compute_dasha, current_periods
from app.services.astrology.engine import (compute_chart, dashamsa_sign, dignity, navamsa_sign,
                                           nakshatra_of)

J2000 = datetime(2000, 1, 1, 12, tzinfo=UTC)


def test_nakshatra_boundaries():
    assert nakshatra_of(0)["name"] == "Ashwini" and nakshatra_of(0)["pada"] == 1
    assert nakshatra_of(13.3333)["pada"] == 4
    n = nakshatra_of(13.3334)
    assert n["name"] == "Bharani" and n["pada"] == 1 and n["lord"] == "Venus"
    assert nakshatra_of(359.99)["name"] == "Revati" and nakshatra_of(359.99)["lord"] == "Mercury"
    assert nakshatra_of(120)["name"] == "Magha" and nakshatra_of(120)["lord"] == "Ketu"
    assert nakshatra_of(200)["name"] == "Vishakha" and nakshatra_of(200)["pada"] == 1  # exact boundary


def test_navamsa_rules():
    # Aries 0-3°20' -> Aries; Taurus (fixed) first part -> Capricorn; Gemini (dual) first -> Libra
    assert navamsa_sign(1) == 0
    assert navamsa_sign(30 + 1) == 9
    assert navamsa_sign(60 + 1) == 6
    assert navamsa_sign(90 + 1) == 3          # Cancer (movable) -> Cancer
    assert navamsa_sign(29.9) == 8            # Aries last pada -> Sagittarius


def test_dashamsa_rules():
    assert dashamsa_sign(1) == 0              # Aries (odd) first -> Aries
    assert dashamsa_sign(30 + 1) == 9         # Taurus (even) first -> 9th from Taurus = Capricorn
    assert dashamsa_sign(29.9) == 9           # Aries last part (10th) -> Capricorn


def test_dignity():
    assert dignity("Sun", 5) == "exalted"
    assert dignity("Sun", 185) == "debilitated"
    assert dignity("Moon", 100) == "own"
    assert dignity("Mars", 5) == "moolatrikona"
    assert dignity("Mars", 25) == "own"
    assert dignity("Rahu", 5) is None


def test_j2000_reference_values():
    c = compute_chart(J2000, 28.6139, 77.2090)
    assert c["ayanamsha_deg"] == pytest.approx(23.857, abs=0.01)  # Lahiri at J2000 = 23°51'
    p = c["planets"]
    assert p["Sun"]["sign"] == "Sagittarius" and p["Sun"]["degree_in_sign"] == pytest.approx(16.5, abs=0.2)
    assert p["Moon"]["sign"] == "Libra"
    assert p["Rahu"]["longitude"] == pytest.approx((p["Ketu"]["longitude"] + 180) % 360, abs=1e-4)
    assert p["Rahu"]["retrograde"] and p["Ketu"]["retrograde"]


def test_mesha_sankranti_2024_external_reference():
    """Drik Panchang: Sun enters sidereal Aries 2024-04-13 21:15 IST (15:45 UTC).
    Our Swiss Ephemeris/Lahiri puts it ~11 minutes earlier (0.008 deg); tolerance 0.02 deg (~30 min)."""
    c = compute_chart(datetime(2024, 4, 13, 15, 45, tzinfo=UTC), 28.6, 77.2)
    lon = c["planets"]["Sun"]["longitude"]
    assert min(lon, 360 - lon) < 0.02


def test_houses_whole_sign_and_consistency():
    c = compute_chart(J2000, 28.6139, 77.2090)
    lag = c["ascendant"]["sign_index"]
    assert c["houses"][0]["sign_index"] == lag
    for name, p in c["planets"].items():
        assert p["house"] == (p["sign_index"] - lag) % 12 + 1
    assert sorted(sum((h["occupants"] for h in c["houses"]), [])) == sorted(C.PLANETS)
    assert set(c["divisional"]) == {f"D{n}" for n in (1, 2, 3, 4, 7, 9, 10, 12, 16, 20, 24, 27, 30, 40, 45, 60)}
    assert c["divisional"]["D1"]["ascendant"]["sign_index"] == lag


def test_aspects():
    c = compute_chart(J2000, 28.6139, 77.2090)
    for name, a in c["aspects"].items():
        h = c["planets"][name]["house"]
        assert (h + 5) % 12 + 1 in a["aspects_houses"]  # 7th aspect always present
    assert len(c["aspects"]["Jupiter"]["aspects_houses"]) == 3


def test_dasha_structure():
    birth = datetime(1990, 5, 15, 5, 0, tzinfo=UTC)
    moon = 200 + 20 / 3  # exactly halfway through Vishakha (lord Jupiter)
    periods = compute_dasha(moon, birth, level=3)
    maha = [p for p in periods if p["level"] == 1]
    assert len(maha) == 9 and maha[0]["lords"] == ["Jupiter"] and maha[1]["lords"] == ["Saturn"]
    total = sum(p["days"] for p in maha)
    assert total == pytest.approx(120 * C.DASHA_YEAR_DAYS, rel=1e-9)
    assert len([p for p in periods if p["level"] == 2]) == 81
    assert len([p for p in periods if p["level"] == 3]) == 729
    # antardashas tile their mahadasha exactly; first antar lord = maha lord
    first = [p for p in periods if p["level"] == 2][:9]
    assert first[0]["lords"] == ["Jupiter", "Jupiter"] and first[0]["start"] == maha[0]["start"]
    assert first[-1]["end"] == maha[0]["end"]
    # balance at birth: Moon 200° is 6.6667° into Vishakha (half) -> 8 of Jupiter's 16 years remain
    end = datetime.fromisoformat(maha[0]["end"])
    assert (end - birth).days / C.DASHA_YEAR_DAYS == pytest.approx(8.0, abs=0.01)
    cur = current_periods(periods, birth)
    assert cur[1]["lords"] == ["Jupiter"] and cur[2]["lords"][0] == "Jupiter"
    assert datetime.fromisoformat(maha[-1]["end"]) - datetime.fromisoformat(maha[0]["start"]) == \
        timedelta(days=120 * C.DASHA_YEAR_DAYS)


def test_naive_datetime_is_treated_as_utc_not_local_time():
    """Regression: SQLite returns naive datetimes; astimezone() would apply the machine's zone."""
    aware = datetime(1990, 5, 15, 5, 0, tzinfo=UTC)
    naive = aware.replace(tzinfo=None)
    a, b = compute_chart(aware, 18.5204, 73.8567), compute_chart(naive, 18.5204, 73.8567)
    assert a["ascendant"] == b["ascendant"] and a["julian_day_ut"] == b["julian_day_ut"]
    # independent reference: Pune 10:30 IST on 1990-05-15 has a Cancer (sidereal) ascendant, Sun in the 11th
    assert a["ascendant"]["sign"] == "Cancer" and a["planets"]["Sun"]["house"] == 11
    assert compute_dasha(a["planets"]["Moon"]["longitude"], naive)[0]["start"] == \
        compute_dasha(a["planets"]["Moon"]["longitude"], aware)[0]["start"]


def test_hora_d2_is_always_leo_or_cancer_by_parashari_rule():
    from app.services.astrology.engine import hora_sign
    LEO, CANCER = 4, 3
    assert hora_sign(5) == LEO and hora_sign(20) == CANCER      # Aries (odd sign): Sun then Moon
    assert hora_sign(35) == CANCER and hora_sign(50) == LEO     # Taurus (even sign): Moon then Sun
    assert {hora_sign(x / 2) for x in range(720)} == {LEO, CANCER}


def test_further_vargas_follow_the_parashari_rules():
    from app.services.astrology import engine as E
    assert [E.drekkana_sign(x) for x in (5, 15, 25)] == [0, 4, 8]            # D3: self, 5th, 9th
    assert E.chaturthamsa_sign(8) == 3 and E.chaturthamsa_sign(29) == 9       # D4: 1st, 4th, 7th, 10th
    assert E.saptamsa_sign(0) == 0 and E.saptamsa_sign(30) == 7               # D7: odd from self, even from the 7th
    assert E.dwadasamsa_sign(0) == 0 and E.dwadasamsa_sign(2.6) == 1 and E.dwadasamsa_sign(29.9) == 11
    assert [E.trimsamsa_sign(x) for x in (3, 7, 15, 20, 28)] == [0, 10, 8, 2, 6]                    # odd sign: Mars..Venus
    assert [E.trimsamsa_sign(30 + x) for x in (2, 8, 15, 22, 27)] == [1, 5, 11, 9, 7]               # even sign: Venus..Mars
    assert E.shashtyamsa_sign(0.2) == 0 and E.shashtyamsa_sign(0.6) == 1 and E.shashtyamsa_sign(29.9) == 11
    for lon in (0.0, 11.3, 29.99, 100.5, 359.99):                                                    # always a valid sign
        for v in E._VARGA_FUNCS:
            assert 0 <= E.varga_sign(lon, v) < 12


def test_ashtakavarga_totals_are_the_classical_numbers():
    from app.services.astrology.ashtakavarga import EXPECTED_TOTALS
    c = compute_chart(J2000, 28.6139, 77.2090)
    a = c["ashtakavarga"]
    assert a["bav_totals"] == EXPECTED_TOTALS and a["sav_total"] == 337 == sum(a["sav"])
    assert all(0 <= x <= 8 for row in a["bav"].values() for x in row)
    assert all(sum(a["bav"][p][s] for p in a["bav"]) == a["sav"][s] for s in range(12))
    lag = a["lagna_sign_index"]
    assert a["sav_by_house"] == [a["sav"][(lag + h) % 12] for h in range(12)]
    assert set(a["prastara"]["Sun"]) == {"Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Lagna"}
