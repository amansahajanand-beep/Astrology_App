"""Deterministic Vedic chart calculation (Swiss Ephemeris, sidereal/Lahiri, whole-sign houses).

No AI is involved anywhere in this module. Astronomical facts come from Swiss Ephemeris;
dignity/aspect/relationship tables in constants.py are interpretive tradition.
"""
from datetime import UTC, datetime

import swisseph as swe

from app.services.astrology import constants as C

ENGINE_VERSION = "1.0.0"
CALC_CONFIG = {
    "zodiac": "sidereal", "ayanamsha": "lahiri", "house_system": "whole_sign",
    "node_type": "mean", "ephemeris": "swiss_ephemeris (Moshier built-in unless SE files are installed)",
    "dasha": "vimshottari", "dasha_year_days": C.DASHA_YEAR_DAYS, "swisseph_version": swe.version,
}
_FLAGS = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED
_PLANET_IDS = {"Sun": swe.SUN, "Moon": swe.MOON, "Mars": swe.MARS, "Mercury": swe.MERCURY,
               "Jupiter": swe.JUPITER, "Venus": swe.VENUS, "Saturn": swe.SATURN, "Rahu": swe.MEAN_NODE}
NAK_SPAN = 360 / 27


def nakshatra_fraction(lon: float) -> float:
    """Fraction (0..1) of the current nakshatra already traversed."""
    pos = (lon % 360) * 27 / 360
    return pos - int(pos)


def as_utc(dt: datetime) -> datetime:
    """Naive datetimes (e.g. read back from SQLite) are UTC by contract, never the machine's local zone."""
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def julian_day(utc: datetime) -> float:
    utc = as_utc(utc)
    h = utc.hour + utc.minute / 60 + (utc.second + utc.microsecond / 1e6) / 3600
    return swe.julday(utc.year, utc.month, utc.day, h)


def sign_of(lon: float) -> int:
    return int(lon // 30) % 12


def nakshatra_of(lon: float) -> dict:
    # Multiply first: lon * 27 / 360 is exact at boundaries, lon // (360/27) is not (120 // 13.33.. == 8).
    pos = lon * 27 / 360
    idx = int(pos) % 27
    pada = int((pos - int(pos)) * 4) + 1
    return {"name": C.NAKSHATRAS[idx], "index": idx, "pada": pada,
            "lord": C.DASHA_ORDER[idx % 9]}


def navamsa_sign(lon: float) -> int:
    sign, deg = sign_of(lon), lon % 30
    part = int(deg // (30 / 9))
    start = {0: sign, 1: sign + 8, 2: sign + 4}[sign % 3]  # movable / fixed / dual
    return (start + part) % 12


def dashamsa_sign(lon: float) -> int:
    sign, deg = sign_of(lon), lon % 30
    part = int(deg // 3)
    start = sign if sign % 2 == 0 else sign + 8  # odd signs (Aries=0 is odd-numbered 1st) start from self
    return (start + part) % 12


def varga_sign(lon: float, varga: str) -> int:
    return {"D1": sign_of, "D9": navamsa_sign, "D10": dashamsa_sign}[varga](lon)


def dignity(planet: str, lon: float) -> str | None:
    if planet not in C.EXALTATION:
        return None
    sign, deg = sign_of(lon), lon % 30
    if C.EXALTATION[planet][0] == sign:
        return "exalted"
    if C.DEBILITATION[planet][0] == sign:
        return "debilitated"
    mt = C.MOOLATRIKONA.get(planet)
    if mt and mt[0] == sign and mt[1] <= deg < mt[2]:
        return "moolatrikona"
    if sign in C.OWN_SIGNS[planet]:
        return "own"
    lord = C.SIGN_LORDS[sign]
    if lord in C.FRIENDS[planet]:
        return "friendly"
    if lord in C.ENEMIES[planet]:
        return "enemy"
    return "neutral"


def compute_chart(utc: datetime, lat: float, lon: float) -> dict:
    swe.set_sid_mode(swe.SIDM_LAHIRI)
    jd = julian_day(utc)
    ayanamsha = swe.get_ayanamsa_ut(jd)

    cusps, ascmc = swe.houses_ex(jd, lat, lon, b"W", swe.FLG_SIDEREAL)
    asc_lon = ascmc[0] % 360
    lagna_sign = sign_of(asc_lon)

    raw: dict[str, dict] = {}
    for name, pid in _PLANET_IDS.items():
        xx, _ = swe.calc_ut(jd, pid, _FLAGS)
        raw[name] = {"lon": xx[0] % 360, "speed": xx[3], "lat": xx[1]}
    raw["Ketu"] = {"lon": (raw["Rahu"]["lon"] + 180) % 360, "speed": raw["Rahu"]["speed"], "lat": -raw["Rahu"]["lat"]}

    planets = {}
    for name in C.PLANETS:
        r = raw[name]
        s = sign_of(r["lon"])
        planets[name] = {
            "longitude": round(r["lon"], 6),
            "sign": C.SIGNS[s], "sign_index": s,
            "degree_in_sign": round(r["lon"] % 30, 6),
            "house": (s - lagna_sign) % 12 + 1,
            "nakshatra": nakshatra_of(r["lon"]),
            "retrograde": name in ("Rahu", "Ketu") or r["speed"] < 0,
            "speed": round(r["speed"], 6),
            "dignity": dignity(name, r["lon"]),
            "sign_lord": C.SIGN_LORDS[s],
        }

    houses = [{"house": i + 1, "sign": C.SIGNS[(lagna_sign + i) % 12],
               "sign_index": (lagna_sign + i) % 12, "lord": C.SIGN_LORDS[(lagna_sign + i) % 12]}
              for i in range(12)]
    for h in houses:
        h["occupants"] = [p for p, d in planets.items() if d["house"] == h["house"]]

    ascendant = {"longitude": round(asc_lon, 6), "sign": C.SIGNS[lagna_sign], "sign_index": lagna_sign,
                 "degree_in_sign": round(asc_lon % 30, 6), "nakshatra": nakshatra_of(asc_lon)}

    vargas = {}
    for v in C.VARGAS:
        lag = varga_sign(asc_lon, v)
        pl = {}
        for name in C.PLANETS:
            s = varga_sign(raw[name]["lon"], v)
            pl[name] = {"sign": C.SIGNS[s], "sign_index": s, "house": (s - lag) % 12 + 1}
        vargas[v] = {"ascendant": {"sign": C.SIGNS[lag], "sign_index": lag}, "planets": pl}

    return {
        "engine_version": ENGINE_VERSION, "config": CALC_CONFIG,
        "julian_day_ut": jd, "ayanamsha_deg": round(ayanamsha, 6),
        "ascendant": ascendant, "planets": planets, "houses": houses,
        "aspects": compute_aspects(planets), "divisional": vargas,
        "relationships": {p: {"friends": C.FRIENDS[p], "enemies": C.ENEMIES[p]} for p in C.FRIENDS},
    }


def compute_aspects(planets: dict) -> dict:
    """Graha drishti by house: which planets each planet aspects (sign-based, full aspect only)."""
    out = {}
    for name, d in planets.items():
        houses = [(d["house"] + n - 2) % 12 + 1 for n in C.ASPECT_HOUSES[name]]
        out[name] = {"aspects_houses": houses,
                     "aspects_planets": [p for p, pd in planets.items() if p != name and pd["house"] in houses]}
    return out
