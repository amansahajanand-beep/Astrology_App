"""Rule-based yoga and dosha indicators on a computed chart. Deterministic; the RULES are interpretive tradition.

Definitions below are the commonly stated Parashari forms. Several have variants (and exceptions/cancellations) that
differ between texts and teachers; each result carries the exact rule applied so a reviewer can judge it. We do not
attach classical citations here because none have been verified against a licensed edition.
"""
from app.services.astrology import constants as C

RULE_VERSION = "1"
KENDRA = {1, 4, 7, 10}
TRIKONA = {1, 5, 9}
SEVEN = ["Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn"]


def _h(chart, p): return chart["planets"][p]["house"]
def _s(chart, p): return chart["planets"][p]["sign_index"]
def _from(sign_a, sign_b): return (sign_a - sign_b) % 12 + 1


def _res(name, kind, present, rule, details=None, note=None):
    return {"name": name, "kind": kind, "present": bool(present), "rule": rule, "details": details or {}, "note": note}


def doshas(chart: dict) -> list[dict]:
    pl, out = chart["planets"], []
    mars_l, mars_m, mars_v = _h(chart, "Mars"), _from(_s(chart, "Mars"), _s(chart, "Moon")), _from(_s(chart, "Mars"), _s(chart, "Venus"))
    bad = {1, 2, 4, 7, 8, 12}
    out.append(_res("Manglik (Mangal) dosha", "dosha", mars_l in bad,
                    "Mars in house 1, 2, 4, 7, 8 or 12 from the Lagna",
                    {"mars_house_from_lagna": mars_l, "mars_house_from_moon": mars_m, "mars_house_from_venus": mars_v,
                     "also_from_moon": mars_m in bad, "also_from_venus": mars_v in bad},
                    "Many teachers also count from the Moon and Venus (shown in details) and apply cancellation rules; "
                    "treat this as an indicator to discuss, not a verdict."))
    # Kaal Sarp: all seven planets on one side of the Rahu-Ketu axis
    rahu = pl["Rahu"]["longitude"]
    arc = lambda p: (pl[p]["longitude"] - rahu) % 360
    side_a = all(0 < arc(p) < 180 for p in SEVEN)
    side_b = all(180 < arc(p) < 360 for p in SEVEN)
    out.append(_res("Kaal Sarp dosha", "dosha", side_a or side_b,
                    "All seven planets (Sun-Saturn) lie within the 180 degrees between Rahu and Ketu on one side",
                    {"between": "Rahu to Ketu" if side_a else "Ketu to Rahu" if side_b else None},
                    "Whether this is a meaningful dosha is disputed between traditions."))
    luminaries = [(l, n) for l in ("Sun", "Moon") for n in ("Rahu", "Ketu") if _s(chart, l) == _s(chart, n)]
    out.append(_res("Grahan (eclipse) dosha", "dosha", bool(luminaries), "Sun or Moon in the same sign as Rahu or Ketu",
                    {"conjunctions": [f"{a}-{b}" for a, b in luminaries]}))
    return out


def yogas(chart: dict) -> list[dict]:
    pl, out = chart["planets"], []
    moon_s = _s(chart, "Moon")
    jup_from_moon = _from(_s(chart, "Jupiter"), moon_s)
    out.append(_res("Gajakesari yoga", "yoga", jup_from_moon in KENDRA,
                    "Jupiter in a kendra (1, 4, 7, 10) from the Moon", {"jupiter_house_from_moon": jup_from_moon}))
    out.append(_res("Budhaditya yoga", "yoga", _s(chart, "Sun") == _s(chart, "Mercury"),
                    "Sun and Mercury in the same sign", {"sign": pl["Sun"]["sign"]},
                    "Mercury is always within about 28 degrees of the Sun; classical texts often ask for a minimum "
                    "separation from combustion. Not checked here."))
    out.append(_res("Chandra-Mangala yoga", "yoga", moon_s == _s(chart, "Mars"), "Moon and Mars in the same sign"))
    mahapurusha = {"Mars": "Ruchaka", "Mercury": "Bhadra", "Jupiter": "Hamsa", "Venus": "Malavya", "Saturn": "Sasa"}
    for planet, yname in mahapurusha.items():
        strong = pl[planet]["dignity"] in ("Exalted", "Own", "exalted", "own") or _s(chart, planet) in C.OWN_SIGNS[planet] \
            or _s(chart, planet) == C.EXALTATION[planet][0]
        out.append(_res(f"{yname} yoga (Pancha Mahapurusha)", "yoga", strong and _h(chart, planet) in KENDRA,
                        f"{planet} in its own or exaltation sign AND in a kendra (1, 4, 7, 10) from the Lagna",
                        {"house": _h(chart, planet), "sign": pl[planet]["sign"]}))
    # Kemadruma: no planet (excluding Sun, Rahu, Ketu) in the 2nd or 12th from the Moon, none with the Moon
    others = ["Mars", "Mercury", "Jupiter", "Venus", "Saturn"]
    near = [p for p in others if _from(_s(chart, p), moon_s) in (1, 2, 12)]
    out.append(_res("Kemadruma yoga", "yoga", not near,
                    "No planet other than Sun/Rahu/Ketu in the 2nd, 12th or same sign as the Moon",
                    {"planets_near_moon": near},
                    "Classical texts list several cancellations (e.g. planets in kendra from Moon or Lagna); "
                    "not applied here, so a positive result needs expert review."))
    # Raja yoga (conjunction form): a kendra lord and a trikona lord in the same sign
    lord_of = {h["house"]: h["lord"] for h in chart["houses"]}
    kl = {lord_of[h] for h in (4, 7, 10)}
    tl = {lord_of[h] for h in (5, 9)}
    pairs = sorted({f"{a}+{b}" for a in kl for b in tl if a != b and _s(chart, a) == _s(chart, b)})
    out.append(_res("Raja yoga (kendra-trikona lord conjunction)", "yoga", bool(pairs),
                    "Lord of 4th/7th/10th and lord of 5th/9th in the same sign (conjunction form only)",
                    {"pairs": pairs}, "Aspect and exchange forms of this yoga are not evaluated."))
    return out


def analyse(chart: dict) -> dict:
    return {"rule_version": RULE_VERSION, "yogas": yogas(chart), "doshas": doshas(chart)}
