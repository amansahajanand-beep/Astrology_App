"""Daily horoscope, analysis persistence and purchasable reports. Everything here is deterministic.

The horoscope is a structured reading of FACTS (Panchang, transit positions, current Dasha) plus short neutral
'focus themes' written by us. It makes no predictions and cites no classical text.
"""
import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import BirthProfile, DashaPeriod, DoshaResult, Report, YogaResult
from app.services.astrology import matching, transits, yogas
from app.services.astrology.engine import ENGINE_VERSION, as_utc
from app.services.astrology.panchang import panchang
from app.services.kundali.service import get_or_create_chart
from app.services.wallet.service import InsufficientFunds, get_wallet, post_entry

HOUSE_FOCUS = {
    1: "self, energy and how you present yourself", 2: "money, speech and family matters",
    3: "communication, effort and short journeys", 4: "home, comfort and inner peace",
    5: "creativity, learning and children", 6: "daily work, routine and health habits",
    7: "partnerships and one-to-one relationships", 8: "uncertainty, change and hidden matters",
    9: "learning, guidance and longer-term direction", 10: "career, responsibility and public standing",
    11: "gains, friends and goals", 12: "expenses, rest and withdrawal",
}
SUPPORTIVE_FROM_MOON = {1, 3, 6, 7, 10, 11}  # traditional Chandra-gochar grouping; a heuristic, not a forecast


def current_periods(db: Session, chart_id: uuid.UUID, at: datetime, level: int = 3) -> list[dict]:
    at = as_utc(at)
    rows = db.scalars(select(DashaPeriod).where(DashaPeriod.chart_id == chart_id, DashaPeriod.level <= level,
                                                DashaPeriod.start_utc <= at, DashaPeriod.end_utc > at)
                      .order_by(DashaPeriod.level)).all()
    return [{"level": r.level, "lords": r.lords.split(">"), "start": as_utc(r.start_utc).isoformat(),
             "end": as_utc(r.end_utc).isoformat()} for r in rows]


def daily(db: Session, p: BirthProfile, day: date) -> dict:
    chart_row = get_or_create_chart(db, p)
    natal = chart_row.chart
    pan = panchang(day, float(p.latitude), float(p.longitude), p.timezone)
    at = datetime.fromisoformat(pan["sunrise"]["utc"]) if pan["sunrise"] else \
        datetime.fromisoformat(pan["tithi"]["ends_at"]["utc"]) - timedelta(hours=12)
    g = transits.gochar(natal, at)
    moon_house = g["planets"]["Moon"]["house_from_moon"]
    return {
        "date": day.isoformat(), "profile": {"id": str(p.id), "name": p.name},
        "evaluated_at": pan["evaluated_at"], "panchang": pan,
        "natal": {"lagna": natal["ascendant"]["sign"], "moon_sign": natal["planets"]["Moon"]["sign"],
                  "moon_nakshatra": natal["planets"]["Moon"]["nakshatra"]["name"]},
        "moon_today": {
            "sign": g["planets"]["Moon"]["sign"], "nakshatra": g["planets"]["Moon"]["nakshatra"]["name"],
            "house_from_natal_moon": moon_house, "focus": HOUSE_FOCUS[moon_house],
            "traditional_rating": "supportive" if moon_house in SUPPORTIVE_FROM_MOON else "less supportive",
            "note": "Traditional Chandra-gochar grouping of the Moon's house from your Moon sign. A general heuristic, "
                    "not a forecast; the Moon changes sign about every 2.3 days.",
        },
        "slow_transits": {n: {"sign": g["planets"][n]["sign"], "house_from_moon": g["planets"][n]["house_from_moon"],
                              "house_from_lagna": g["planets"][n]["house_from_lagna"],
                              "retrograde": g["planets"][n]["retrograde"], "focus": HOUSE_FOCUS[g["planets"][n]["house_from_lagna"]]}
                          for n in ("Jupiter", "Saturn", "Rahu", "Ketu")},
        "saturn_status": g["saturn_status"],
        "dasha": current_periods(db, chart_row.id, at),
        "disclaimer": "Astrology offers perspective, not certainty. This is general guidance for reflection, not a "
                      "prediction, and not medical, legal or financial advice.",
    }


def get_analysis(db: Session, chart_row) -> dict:
    """Yogas and doshas for a chart; computed once per rule version and persisted."""
    existing_y = db.scalars(select(YogaResult).where(YogaResult.chart_id == chart_row.id,
                                                     YogaResult.rule_version == yogas.RULE_VERSION)).all()
    existing_d = db.scalars(select(DoshaResult).where(DoshaResult.chart_id == chart_row.id,
                                                      DoshaResult.rule_version == yogas.RULE_VERSION)).all()
    if not existing_y and not existing_d:
        res = yogas.analyse(chart_row.chart)
        for model, items in ((YogaResult, res["yogas"]), (DoshaResult, res["doshas"])):
            for it in items:
                db.add(model(chart_id=chart_row.id, name=it["name"], present=it["present"], rule=it["rule"],
                             details=it["details"], note=it["note"], rule_version=yogas.RULE_VERSION))
        try:
            db.commit()
        except Exception:  # concurrent first request already stored it
            db.rollback()
        return res
    row = lambda r, kind: {"name": r.name, "kind": kind, "present": r.present, "rule": r.rule, "details": r.details, "note": r.note,
                         "meaning": yogas.MEANINGS.get(r.name)}
    return {"rule_version": yogas.RULE_VERSION, "yogas": [row(r, "yoga") for r in existing_y],
            "doshas": [row(r, "dosha") for r in existing_d]}


def match(db: Session, groom: BirthProfile, bride: BirthProfile) -> dict:
    gc, bc = get_or_create_chart(db, groom), get_or_create_chart(db, bride)
    res = matching.ashtakoota(gc.chart, bc.chart)
    res["manglik"] = {"groom": next(d for d in yogas.doshas(gc.chart) if d["name"].startswith("Manglik")),
                      "bride": next(d for d in yogas.doshas(bc.chart) if d["name"].startswith("Manglik"))}
    res["people"] = {"groom": groom.name, "bride": bride.name}
    return res


# ---------------- reports ----------------
CATALOG = {
    "kundali": {"title": "Kundali report", "needs_partner": False,
                "description": "Your chart in full: ascendant, planets, D1/D9/D10, Vimshottari Dasha timeline, yogas and doshas."},
    "matching": {"title": "Marriage matching report", "needs_partner": True,
                 "description": "Ashtakoota (36-point) analysis for two charts, with Manglik indicators for both."},
    "transit": {"title": "12-month transit report", "needs_partner": False,
                "description": "Slow-planet sign changes over the next year, Sade Sati status and the Dasha periods running through it."},
}


def price_of(kind: str) -> int:
    s = get_settings()
    return {"kundali": s.report_price_kundali_paise, "matching": s.report_price_matching_paise,
            "transit": s.report_price_transit_paise}[kind]


def _profile_block(p: BirthProfile) -> dict:
    return {"name": p.name, "date_of_birth": p.date_of_birth.isoformat(), "time_of_birth": str(p.time_of_birth),
            "time_accuracy": p.time_accuracy, "place": p.place_name, "latitude": float(p.latitude),
            "longitude": float(p.longitude), "timezone": p.timezone}


def build_report(db: Session, kind: str, p: BirthProfile, partner: BirthProfile | None, now: datetime) -> dict:
    row = get_or_create_chart(db, p)
    base = {"type": kind, "generated_at": now.isoformat(), "engine_version": ENGINE_VERSION,
            "rule_version": yogas.RULE_VERSION, "profile": _profile_block(p),
            "disclaimer": "Generated from deterministic calculations and rule-based indicators. Astrology offers "
                          "perspective, not certainty; nothing here is medical, legal or financial advice."}
    if p.time_accuracy != "exact":
        base["birth_time_warning"] = ("Birth time is not exact. The Ascendant, houses, divisional charts and Dasha timing "
                                      "can shift with the time; the Moon sign is usually stable.")
    chart = row.chart
    if kind == "kundali":
        periods = db.scalars(select(DashaPeriod).where(DashaPeriod.chart_id == row.id, DashaPeriod.level <= 2)
                             .order_by(DashaPeriod.level, DashaPeriod.start_utc)).all()
        base.update(chart=chart, analysis=get_analysis(db, row), current_dasha=current_periods(db, row.id, now),
                    dasha_timeline=[{"level": r.level, "lords": r.lords.split(">"), "start": as_utc(r.start_utc).isoformat(),
                                     "end": as_utc(r.end_utc).isoformat()} for r in periods],
                    transits_now=transits.gochar(chart, now))
    elif kind == "matching":
        if partner is None:  # callers validate this first; never rely on assert (stripped under -O)
            raise ValueError("matching needs a partner profile")
        base.update(partner_profile=_profile_block(partner), matching=match(db, p, partner))
    else:
        events = transits.ingress_events(now, 365)
        for e in events:
            ev_g = transits.gochar(chart, datetime.fromisoformat(e["at"]))
            pl = ev_g["planets"][e["planet"]]
            e["house_from_moon"], e["house_from_lagna"] = pl["house_from_moon"], pl["house_from_lagna"]
            e["focus"] = HOUSE_FOCUS[pl["house_from_lagna"]]
            e["saturn_status"] = ev_g["saturn_status"]["label"]
        end = now + timedelta(days=365)
        antardashas = [r for r in db.scalars(select(DashaPeriod).where(
            DashaPeriod.chart_id == row.id, DashaPeriod.level == 2, DashaPeriod.start_utc < end,
            DashaPeriod.end_utc > now).order_by(DashaPeriod.start_utc)).all()]
        base.update(transits_now=transits.gochar(chart, now), ingresses=events,
                    dasha_in_window=[{"lords": r.lords.split(">"), "start": as_utc(r.start_utc).isoformat(),
                                      "end": as_utc(r.end_utc).isoformat()} for r in antardashas],
                    window={"from": now.isoformat(), "to": end.isoformat()})
    return base


def purchase(db: Session, user_id: uuid.UUID, kind: str, p: BirthProfile, partner: BirthProfile | None,
             idempotency_key: str, now: datetime | None = None) -> tuple[Report, bool]:
    """Build, then charge once. Returns (report, created). Charging and storing commit together: a failure builds
    nothing and charges nothing; a retry with the same key returns the same report without a second charge."""
    existing = db.scalar(select(Report).where(Report.user_id == user_id, Report.idempotency_key == idempotency_key))
    if existing:
        return existing, False
    now = as_utc(now or datetime.now(UTC))
    payload = build_report(db, kind, p, partner, now)
    price = price_of(kind)
    w = get_wallet(db, user_id)
    rep = Report(user_id=user_id, type=kind, profile_id=p.id, partner_profile_id=partner.id if partner else None,
                 price_paise=price, idempotency_key=idempotency_key, payload=payload)
    try:
        db.add(rep)
        db.flush()
    except IntegrityError:  # a concurrent request with the same key won the race: return its report, charge nothing more
        db.rollback()
        winner = db.scalar(select(Report).where(Report.user_id == user_id, Report.idempotency_key == idempotency_key))
        if winner is None:
            raise
        return winner, False
    try:
        post_entry(db, w.id, "report_purchase", -price, f"report:{user_id}:{idempotency_key}", reference=str(rep.id))
    except InsufficientFunds:
        db.rollback()
        raise HTTPException(402, "Insufficient wallet balance for this report")
    db.commit()
    return rep, True
