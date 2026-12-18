"""Selects only the chart facts relevant to the question's intent (token-efficient, no full-chart dumps)."""
from datetime import datetime

from app.services.astrology.dasha import compute_dasha, current_periods

# topic -> (houses, extra planets, varga)
INTENTS = {
    "career": ([10, 6, 2, 11], ["Sun", "Saturn", "Mercury"], "D10"),
    "marriage": ([7, 2, 8], ["Venus", "Jupiter", "Mars"], "D9"),
    "business": ([7, 10, 11, 3], ["Mercury", "Saturn"], "D10"),
    "finance": ([2, 11, 5, 9], ["Jupiter", "Venus"], None),
    "family": ([4, 2, 5, 9], ["Moon", "Jupiter"], None),
    "general": ([1, 5, 9], ["Moon", "Sun"], "D9"),
}
KEYWORDS = {
    "career": ["career", "job", "profession", "promotion", "work", "employment", "boss", "office"],
    "marriage": ["marr", "wedding", "wed", "spouse", "husband", "wife", "relationship", "love", "partner", "divorce", "boyfriend", "girlfriend"],
    "business": ["business", "startup", "entrepreneur", "company", "partnership", "trade"],
    "finance": ["money", "wealth", "finance", "income", "investment", "debt", "loan", "savings", "salary"],
    "family": ["family", "mother", "father", "child", "children", "son", "daughter", "sibling", "brother", "sister", "home", "baby"],
}


def detect_intents(question: str) -> list[str]:
    q = question.lower()
    import re
    found = [t for t, kws in KEYWORDS.items() if any(re.search(rf"\b{k}", q) for k in kws)]
    return found or ["general"]


def _p(name, d):
    r = " (retrograde)" if d["retrograde"] else ""
    dig = f", {d['dignity']}" if d.get("dignity") else ""
    return (f"{name}: {d['sign']} {d['degree_in_sign']:.1f}°, house {d['house']}, "
            f"{d['nakshatra']['name']} pada {d['nakshatra']['pada']}{dig}{r}")


def build_chart_facts(chart: dict, birth_utc: datetime, intents: list[str], now: datetime,
                      time_accuracy: str = "exact") -> str:
    pl, asc = chart["planets"], chart["ascendant"]
    houses, planets, vargas = [], [], []
    for t in intents[:3]:
        h, p, v = INTENTS[t]
        houses += [x for x in h if x not in houses]
        planets += [x for x in p if x not in planets]
        if v and v not in vargas:
            vargas.append(v)
    lines = ["Sidereal zodiac, Lahiri ayanamsha, whole-sign houses.",
             f"Ascendant (Lagna): {asc['sign']} {asc['degree_in_sign']:.1f}°, {asc['nakshatra']['name']}"]
    show = list(dict.fromkeys(["Moon"] + planets))
    for h in houses:
        info = chart["houses"][h - 1]
        lord = info["lord"]
        occ = ", ".join(info["occupants"]) or "no planets"
        lines.append(f"House {h}: {info['sign']}, lord {lord} (in {pl[lord]['sign']}, house {pl[lord]['house']}); occupied by {occ}")
        if lord not in show:
            show.append(lord)
    lines += [_p(n, pl[n]) for n in show]
    for v in vargas:
        d = chart["divisional"][v]
        pos = ", ".join(f"{n} {d['planets'][n]['sign']}" for n in show if n in d["planets"])
        lines.append(f"{v} chart: ascendant {d['ascendant']['sign']}; {pos}")
    periods = compute_dasha(pl["Moon"]["longitude"], birth_utc, level=3)
    cur = current_periods(periods, now)
    names = {1: "Mahadasha", 2: "Antardasha", 3: "Pratyantardasha"}
    lines.append("Current Vimshottari periods: " + "; ".join(
        f"{names[l]} {cur[l]['lords'][-1]} (until {cur[l]['end'][:10]})" for l in (1, 2, 3) if l in cur))
    if time_accuracy != "exact":
        lines.append("NOTE: birth time is not exact; Ascendant, houses, D9/D10 and dasha timing are uncertain.")
    return "\n".join(lines)
