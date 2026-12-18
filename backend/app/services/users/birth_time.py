"""Convert local birth date/time + IANA zone to UTC, honouring historical offsets and DST."""
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo


class BirthTimeError(ValueError):
    pass


def to_utc(dob: date, tob: time, tz_name: str, fold: int | None = None) -> tuple[datetime, int]:
    """Return (utc_datetime, utc_offset_minutes_in_force_at_birth)."""
    tz = ZoneInfo(tz_name)
    naive = datetime.combine(dob, tob.replace(tzinfo=None))
    a = naive.replace(tzinfo=tz, fold=0)
    b = naive.replace(tzinfo=tz, fold=1)
    off_a, off_b = a.utcoffset(), b.utcoffset()
    if off_a != off_b:
        # DST transition. Distinguish a gap (time never existed) from an overlap (occurred twice).
        utc_a = a.astimezone(UTC).astimezone(tz).replace(tzinfo=None)
        if utc_a != naive:
            raise BirthTimeError(
                "This local time did not exist in that timezone (clocks moved forward). Check the time."
            )
        if fold is None:
            raise BirthTimeError(
                "This local time occurred twice (clocks moved back). Set ambiguous_time_fold to 0 (first) or 1 (second)."
            )
        chosen = b if fold == 1 else a
    else:
        chosen = a
    off = chosen.utcoffset() or timedelta(0)
    return chosen.astimezone(UTC), int(off.total_seconds() // 60)
