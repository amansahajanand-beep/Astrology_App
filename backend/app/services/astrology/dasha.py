"""Vimshottari dasha: Mahadasha, Antardasha, Pratyantardasha from the Moon's sidereal longitude."""
from datetime import UTC, datetime, timedelta

from app.services.astrology import constants as C
from app.services.astrology.engine import nakshatra_fraction, nakshatra_of

LEVELS = {"maha": 1, "antar": 2, "pratyantar": 3}


def _span(start: datetime, days: float) -> tuple[datetime, datetime]:
    return start, start + timedelta(days=days)


def _children(lord: str, start: datetime, days: float) -> list[tuple[str, datetime, datetime, float]]:
    i = C.DASHA_ORDER.index(lord)
    out, t = [], start
    for k in range(9):
        sub = C.DASHA_ORDER[(i + k) % 9]
        d = days * C.DASHA_YEARS[sub] / C.DASHA_TOTAL_YEARS
        out.append((sub, *_span(t, d), d))
        t += timedelta(days=d)
    return out


def compute_dasha(moon_longitude: float, birth_utc: datetime, level: int = 2) -> list[dict]:
    """Flat list of periods down to `level` (1 maha, 2 antar, 3 pratyantar).

    The first Mahadasha starts before birth (its elapsed part is real, only the balance remains).
    """
    birth_utc = birth_utc.astimezone(UTC)
    lord = nakshatra_of(moon_longitude)["lord"]
    elapsed_frac = nakshatra_fraction(moon_longitude)
    first_days = C.DASHA_YEARS[lord] * C.DASHA_YEAR_DAYS
    start = birth_utc - timedelta(days=first_days * elapsed_frac)

    periods: list[dict] = []

    def walk(items, depth, parent):
        for sub, s, e, d in items:
            periods.append({"level": depth, "lords": parent + [sub], "start": s.isoformat(),
                            "end": e.isoformat(), "days": round(d, 4)})
            if depth < level:
                walk(_children(sub, s, d), depth + 1, parent + [sub])

    walk(_maha_sequence(lord, start), 1, [])
    return periods


def _maha_sequence(first: str, start: datetime):
    i = C.DASHA_ORDER.index(first)
    t = start
    for k in range(9):
        lord = C.DASHA_ORDER[(i + k) % 9]
        d = C.DASHA_YEARS[lord] * C.DASHA_YEAR_DAYS
        yield lord, t, t + timedelta(days=d), d
        t += timedelta(days=d)


def current_periods(periods: list[dict], at: datetime) -> dict[int, dict]:
    at_iso = at.astimezone(UTC).isoformat()
    return {p["level"]: p for p in periods if p["start"] <= at_iso < p["end"]}
