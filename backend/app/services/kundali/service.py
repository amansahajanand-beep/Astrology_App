"""Compute-once, reuse-forever Kundali per birth profile (saves cost and keeps results auditable)."""
import hashlib
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import BirthProfile, DashaPeriod, KundliChart
from app.services.astrology.dasha import compute_dasha
from app.services.astrology.engine import ENGINE_VERSION, as_utc, compute_chart, nakshatra_fraction


def _input_hash(p: BirthProfile) -> str:
    key = f"{as_utc(p.birth_datetime_utc).isoformat()}|{float(p.latitude):.6f}|{float(p.longitude):.6f}"
    return hashlib.sha256(key.encode()).hexdigest()


def warnings_for(p: BirthProfile, chart: dict) -> list[str]:
    w = []
    if p.time_accuracy != "exact":
        w.append("Birth time is not exact: Ascendant, houses, D9 and D10 and Dasha timing may be unreliable.")
    frac = nakshatra_fraction(chart["planets"]["Moon"]["longitude"])
    if min(frac, 1 - frac) < 0.5 / (360 / 27):
        w.append("Moon is near a nakshatra boundary; the Dasha sequence is sensitive to birth time.")
    return w


def _find_chart(db: Session, p: BirthProfile, h: str) -> KundliChart | None:
    return db.scalar(select(KundliChart).where(
        KundliChart.birth_profile_id == p.id, KundliChart.input_hash == h,
        KundliChart.engine_version == ENGINE_VERSION))


def get_or_create_chart(db: Session, p: BirthProfile) -> KundliChart:
    h = _input_hash(p)
    row = _find_chart(db, p, h)
    if row:
        return row
    chart = compute_chart(as_utc(p.birth_datetime_utc), float(p.latitude), float(p.longitude))
    row = KundliChart(birth_profile_id=p.id, input_hash=h, engine_version=ENGINE_VERSION,
                      config=chart["config"], chart=chart)
    try:
        db.add(row)
        db.flush()
        for d in compute_dasha(chart["planets"]["Moon"]["longitude"], as_utc(p.birth_datetime_utc), level=3):
            db.add(DashaPeriod(chart_id=row.id, level=d["level"], lords=">".join(d["lords"]),
                               start_utc=datetime.fromisoformat(d["start"]), end_utc=datetime.fromisoformat(d["end"])))
        db.commit()
    except IntegrityError:
        # A concurrent request (the Kundali page fires several at once) created the same chart first. Use theirs.
        db.rollback()
        existing = _find_chart(db, p, h)
        if existing is None:
            raise
        return existing
    return row
