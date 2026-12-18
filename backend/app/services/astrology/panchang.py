"""Panchang (tithi, nakshatra, yoga, karana, vara) for a date and place. Deterministic, Swiss Ephemeris only.

Convention: elements are evaluated at LOCAL SUNRISE of the requested date (the traditional Vedic day starts at sunrise),
and each element's end time is found by bisection on the actual Sun/Moon longitudes. No AI, no lookup tables of dates.
"""
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import swisseph as swe

from app.services.astrology import constants as C
from app.services.astrology.engine import _FLAGS, as_utc, julian_day, nakshatra_of, sign_of

TITHI_NAMES = ["Pratipada", "Dwitiya", "Tritiya", "Chaturthi", "Panchami", "Shashthi", "Saptami", "Ashtami", "Navami",
               "Dashami", "Ekadashi", "Dwadashi", "Trayodashi", "Chaturdashi"]
YOGA_NAMES = ["Vishkambha", "Priti", "Ayushman", "Saubhagya", "Shobhana", "Atiganda", "Sukarma", "Dhriti", "Shula",
              "Ganda", "Vriddhi", "Dhruva", "Vyaghata", "Harshana", "Vajra", "Siddhi", "Vyatipata", "Variyana", "Parigha",
              "Shiva", "Siddha", "Sadhya", "Shubha", "Shukla", "Brahma", "Indra", "Vaidhriti"]
MOVABLE_KARANAS = ["Bava", "Balava", "Kaulava", "Taitila", "Gara", "Vanija", "Vishti (Bhadra)"]
VARA = [("Somavara", "Moon"), ("Mangalavara", "Mars"), ("Budhavara", "Mercury"), ("Guruvara", "Jupiter"),
        ("Shukravara", "Venus"), ("Shanivara", "Saturn"), ("Ravivara", "Sun")]  # indexed by Python weekday (Mon=0)
YOGA_SPAN = 360 / 27


def _sun_moon(jd: float) -> tuple[float, float]:
    swe.set_sid_mode(swe.SIDM_LAHIRI)
    return swe.calc_ut(jd, swe.SUN, _FLAGS)[0][0] % 360, swe.calc_ut(jd, swe.MOON, _FLAGS)[0][0] % 360


def _elongation(jd): s, m = _sun_moon(jd); return (m - s) % 360
def _moon(jd): return _sun_moon(jd)[1]
def _sun_plus_moon(jd): s, m = _sun_moon(jd); return (s + m) % 360


def _jd_to_utc(jd: float) -> datetime:
    y, mo, d, h = swe.revjul(jd)
    return datetime(y, mo, d, tzinfo=UTC) + timedelta(hours=h)


def _crossing(f, jd_start: float, boundary: float, window_days: float = 1.6) -> float:
    """First time after jd_start at which angle f(jd) reaches `boundary` (increasing through it). Bisection to ~1 s."""
    g = lambda t: ((f(t) - boundary + 180) % 360) - 180  # <0 before the boundary, >=0 just after it
    lo, hi = jd_start, jd_start + window_days
    for _ in range(24):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if g(mid) < 0 else (lo, mid)
    return hi


def sunrise_sunset(date_local, lat: float, lon: float, tz: str) -> tuple[datetime | None, datetime | None]:
    zone = ZoneInfo(tz)
    midnight_utc = datetime(date_local.year, date_local.month, date_local.day, tzinfo=zone).astimezone(UTC)
    jd0 = julian_day(midnight_utc)
    out = []
    for flag in (swe.CALC_RISE, swe.CALC_SET):
        res, tret = swe.rise_trans(jd0, swe.SUN, flag, (lon, lat, 0.0), 1013.25, 15.0)
        out.append(_jd_to_utc(tret[0]) if res == 0 else None)
    return out[0], out[1]


def panchang(date_local, lat: float, lon: float, tz: str) -> dict:
    """date_local: datetime.date in the place's own timezone."""
    zone = ZoneInfo(tz)
    rise, sset = sunrise_sunset(date_local, lat, lon, tz)
    sunrise_known = rise is not None
    ref = rise or datetime(date_local.year, date_local.month, date_local.day, 6, tzinfo=zone).astimezone(UTC)
    jd = julian_day(ref)
    sun, moon = _sun_moon(jd)

    elong = (moon - sun) % 360
    t_idx = int(elong // 12)                                  # 0..29
    tithi_ends = _crossing(_elongation, jd, (t_idx + 1) * 12 % 360)
    tithi_name = ("Purnima" if t_idx == 14 else "Amavasya" if t_idx == 29 else TITHI_NAMES[t_idx % 15])

    nak = nakshatra_of(moon)
    nak_ends = _crossing(_moon, jd, ((nak["index"] + 1) * C_NAK) % 360)

    y_idx = int(((sun + moon) % 360) // YOGA_SPAN)
    yoga_ends = _crossing(_sun_plus_moon, jd, ((y_idx + 1) * YOGA_SPAN) % 360)

    k = int(elong // 6)                                       # 0..59 half-tithis
    karana = ("Kimstughna" if k == 0 else "Shakuni" if k == 57 else "Chatushpada" if k == 58 else "Naga" if k == 59
              else MOVABLE_KARANAS[(k - 1) % 7])
    karana_ends = _crossing(_elongation, jd, (k + 1) * 6 % 360)

    vara, vara_lord = VARA[date_local.weekday()]
    iso = lambda u: {"utc": u.isoformat(), "local": u.astimezone(zone).isoformat()}
    return {
        "date": date_local.isoformat(), "timezone": tz, "latitude": lat, "longitude": lon,
        "evaluated_at": "local sunrise" if sunrise_known else "06:00 local (no sunrise at this latitude/date)",
        "sunrise": iso(rise) if rise else None, "sunset": iso(sset) if sset else None,
        "vara": {"name": vara, "lord": vara_lord},
        "tithi": {"number": t_idx + 1, "name": tithi_name, "paksha": "Shukla" if t_idx < 15 else "Krishna",
                  "ends_at": iso(_jd_to_utc(tithi_ends))},
        "nakshatra": {"name": nak["name"], "pada": nak["pada"], "lord": nak["lord"], "ends_at": iso(_jd_to_utc(nak_ends))},
        "yoga": {"number": y_idx + 1, "name": YOGA_NAMES[y_idx], "ends_at": iso(_jd_to_utc(yoga_ends))},
        "karana": {"name": karana, "ends_at": iso(_jd_to_utc(karana_ends))},
        "sun_sign": C.SIGNS[sign_of(sun)], "moon_sign": C.SIGNS[sign_of(moon)],
        "moon_longitude": round(moon, 4), "sun_longitude": round(sun, 4),
    }


C_NAK = 360 / 27
