"""Gochar (transits): where the planets are on a given instant, and how that relates to a natal chart. Deterministic."""
from datetime import UTC, datetime, timedelta

import swisseph as swe

from app.services.astrology import constants as C
from app.services.astrology.engine import _FLAGS, _PLANET_IDS, as_utc, julian_day, nakshatra_of, sign_of


def sidereal_positions(utc: datetime) -> dict[str, dict]:
    swe.set_sid_mode(swe.SIDM_LAHIRI)
    jd = julian_day(utc)
    raw = {n: swe.calc_ut(jd, pid, _FLAGS)[0] for n, pid in _PLANET_IDS.items()}
    out = {}
    for n, xx in raw.items():
        out[n] = (xx[0] % 360, xx[3])
    out["Ketu"] = ((out["Rahu"][0] + 180) % 360, out["Rahu"][1])
    return {n: {"longitude": round(l, 6), "sign": C.SIGNS[sign_of(l)], "sign_index": sign_of(l),
                "degree_in_sign": round(l % 30, 6), "nakshatra": nakshatra_of(l),
                "retrograde": n in ("Rahu", "Ketu") or s < 0} for n, (l, s) in out.items()}


def gochar(natal: dict, utc: datetime) -> dict:
    """Transit planets with houses counted from the natal Moon sign (traditional gochar) and from the natal Lagna."""
    moon_sign = natal["planets"]["Moon"]["sign_index"]
    lagna_sign = natal["ascendant"]["sign_index"]
    pos = sidereal_positions(utc)
    for p in pos.values():
        p["house_from_moon"] = (p["sign_index"] - moon_sign) % 12 + 1
        p["house_from_lagna"] = (p["sign_index"] - lagna_sign) % 12 + 1
    return {"at": as_utc(utc).isoformat(), "planets": pos, "natal_moon_sign": C.SIGNS[moon_sign],
            "natal_lagna": C.SIGNS[lagna_sign], "saturn_status": saturn_status(moon_sign, pos["Saturn"]["sign_index"])}


def saturn_status(natal_moon_sign: int, saturn_sign: int) -> dict:
    """Sade Sati = Saturn in the 12th, 1st or 2nd sign from the natal Moon sign. Dhaiya (Small Panoti) = 4th or 8th."""
    d = (saturn_sign - natal_moon_sign) % 12 + 1
    phases = {12: "Sade Sati - first phase (Saturn in the 12th from your Moon sign)",
              1: "Sade Sati - second phase (Saturn over your Moon sign)",
              2: "Sade Sati - third phase (Saturn in the 2nd from your Moon sign)",
              4: "Dhaiya (Saturn in the 4th from your Moon sign)", 8: "Dhaiya (Saturn in the 8th from your Moon sign)"}
    return {"house_from_moon": d, "active": d in phases, "label": phases.get(d), "kind": (
        "sade_sati" if d in (12, 1, 2) else "dhaiya" if d in (4, 8) else None)}


def ingress_events(start: datetime, days: int, planets=("Jupiter", "Saturn", "Rahu", "Ketu")) -> list[dict]:
    """Sign changes within [start, start+days]. Steps daily, then bisects each change to about a minute."""
    start = as_utc(start)
    events = []
    prev = sidereal_positions(start)
    t_prev = start
    for i in range(1, days + 1):
        t = start + timedelta(days=i)
        cur = sidereal_positions(t)
        for p in planets:
            if cur[p]["sign_index"] != prev[p]["sign_index"]:
                lo, hi = t_prev, t
                for _ in range(20):
                    mid = lo + (hi - lo) / 2
                    if sidereal_positions(mid)[p]["sign_index"] == prev[p]["sign_index"]:
                        lo = mid
                    else:
                        hi = mid
                events.append({"planet": p, "at": hi.isoformat(), "from_sign": prev[p]["sign"], "to_sign": cur[p]["sign"],
                               "retrograde": cur[p]["retrograde"]})
        prev, t_prev = cur, t
    return sorted(events, key=lambda e: e["at"])
