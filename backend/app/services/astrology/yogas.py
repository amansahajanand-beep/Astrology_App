"""Rule-based yoga and dosha indicators on a computed chart. Deterministic; the RULES are interpretive tradition.

Definitions below are the commonly stated Parashari forms. Several have variants (and exceptions/cancellations) that
differ between texts and teachers; each result carries the exact rule applied so a reviewer can judge it. We do not
attach classical citations here because none have been verified against a licensed edition.
"""
from app.services.astrology import constants as C

RULE_VERSION = "2"  # 2: more yogas/doshas, Kaal Sarp type, Manglik detail, plain-language meanings
KENDRA = {1, 4, 7, 10}
TRIKONA = {1, 5, 9}
SEVEN = ["Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn"]


def _h(chart, p): return chart["planets"][p]["house"]
def _s(chart, p): return chart["planets"][p]["sign_index"]
def _from(sign_a, sign_b): return (sign_a - sign_b) % 12 + 1


KAAL_SARP_TYPES = ["Anant", "Kulik", "Vasuki", "Shankhpal", "Padma", "Mahapadma",
                   "Takshak", "Karkotak", "Shankhchud", "Ghatak", "Vishdhar", "Sheshnag"]  # by Rahu's house, 1..12

_PM = "Tradition associates a Pancha Mahapurusha yoga with {0}. It needs the planet strong in its own/exaltation sign and in a kendra."
MEANINGS = {
    "Gajakesari yoga": "Traditionally linked with good reputation, wisdom and lasting support from others. Its strength depends on how well Jupiter and the Moon are placed otherwise.",
    "Budhaditya yoga": "Traditionally linked with sharp intellect, communication skill and analytical ability. Very common, so usually read as mild unless Mercury is well placed.",
    "Chandra-Mangala yoga": "Traditionally linked with drive and earning ability through enterprise, with some emotional intensity.",
    "Ruchaka yoga (Pancha Mahapurusha)": _PM.format("courage, leadership and a strong, competitive nature (Mars)"),
    "Bhadra yoga (Pancha Mahapurusha)": _PM.format("intelligence, speech and business skill (Mercury)"),
    "Hamsa yoga (Pancha Mahapurusha)": _PM.format("wisdom, ethics and respect from others (Jupiter)"),
    "Malavya yoga (Pancha Mahapurusha)": _PM.format("comfort, charm, artistic taste and a harmonious relationships life (Venus)"),
    "Sasa yoga (Pancha Mahapurusha)": _PM.format("discipline, authority and success through sustained effort (Saturn)"),
    "Kemadruma yoga": "Traditionally linked with periods of emotional isolation or financial ups and downs. Many cancellations exist, so a positive result needs expert reading.",
    "Raja yoga (kendra-trikona lord conjunction)": "Traditionally linked with rise in status, authority and recognition, especially during the Dashas of the planets involved.",
    "Sunapha yoga": "Traditionally linked with self-earned resources, intelligence and a good name.",
    "Anapha yoga": "Traditionally linked with a pleasant personality, comfort and good health habits.",
    "Durudhara yoga": "Traditionally linked with material comfort, generosity and support from both sides of life (a planet before and after the Moon).",
    "Dhana yoga (2nd and 11th lords)": "Traditionally linked with the ability to accumulate wealth and steady income, particularly in the planets' Dasha periods.",
    "Vipareeta Raja yoga": "Traditionally linked with gains that come out of setbacks: success after difficulty, litigation or loss.",
    "Neecha Bhanga (cancellation of debilitation)": "Traditionally read as a weak planet being rescued: early struggle in that planet's matters followed by strength.",
    "Manglik (Mangal) dosha": "Traditionally considered when assessing marriage compatibility: Mars' fiery energy may bring friction in partnership unless balanced. Commonly addressed by matching with another Manglik chart or by cancellation rules.",
    "Kaal Sarp dosha": "Traditionally said to bring delays and a feeling of life being 'fated', with sudden turning points. Many astrologers dispute its importance.",
    "Grahan (eclipse) dosha": "Traditionally linked with clouded self-confidence (Sun) or restless emotions (Moon), depending on the node involved.",
    "Guru Chandal dosha": "Traditionally linked with unconventional beliefs, doubts about teachers or tradition, and a need to apply wisdom carefully.",
    "Shrapit dosha": "Traditionally linked with recurring delays and old patterns that return until addressed, as the Saturn-Rahu pairing intensifies karmic themes.",
    "Angarak dosha": "Traditionally linked with a short temper, impulsiveness and risk-taking; care with anger and accidents.",
    "Pitru dosha": "Traditionally linked with family or ancestral burdens and obstacles around the father or the 9th-house matters (luck, guidance).",
}


def _res(name, kind, present, rule, details=None, note=None):
    return {"name": name, "kind": kind, "present": bool(present), "rule": rule, "details": details or {}, "note": note,
            "meaning": MEANINGS.get(name)}


def _lord(chart, house): return next(h["lord"] for h in chart["houses"] if h["house"] == house)


def doshas(chart: dict) -> list[dict]:
    pl, out = chart["planets"], []
    mars_l, mars_m, mars_v = _h(chart, "Mars"), _from(_s(chart, "Mars"), _s(chart, "Moon")), _from(_s(chart, "Mars"), _s(chart, "Venus"))
    bad = {1, 2, 4, 7, 8, 12}
    out.append(_res("Manglik (Mangal) dosha", "dosha", mars_l in bad,
                    "Mars in house 1, 2, 4, 7, 8 or 12 from the Lagna",
                    {"mars_house_from_lagna": mars_l, "mars_house_from_moon": mars_m, "mars_house_from_venus": mars_v,
                     "also_from_moon": mars_m in bad, "also_from_venus": mars_v in bad,
                     "reference_points_affected": sum(x in bad for x in (mars_l, mars_m, mars_v)),
                     "mars_in_own_or_exalted_sign": _s(chart, "Mars") in (0, 7, 9),
                     "possible_cancellation": "Mars in its own or exaltation sign is commonly said to soften the dosha" if _s(chart, "Mars") in (0, 7, 9) else None},
                    "Many teachers also count from the Moon and Venus (shown in details) and apply cancellation rules; "
                    "treat this as an indicator to discuss, not a verdict."))
    # Kaal Sarp: all seven planets on one side of the Rahu-Ketu axis
    rahu = pl["Rahu"]["longitude"]
    arc = lambda p: (pl[p]["longitude"] - rahu) % 360
    side_a = all(0 < arc(p) < 180 for p in SEVEN)
    side_b = all(180 < arc(p) < 360 for p in SEVEN)
    out.append(_res("Kaal Sarp dosha", "dosha", side_a or side_b,
                    "All seven planets (Sun-Saturn) lie within the 180 degrees between Rahu and Ketu on one side",
                    {"between": "Rahu to Ketu" if side_a else "Ketu to Rahu" if side_b else None,
                     "type": KAAL_SARP_TYPES[_h(chart, "Rahu") - 1] if (side_a or side_b) else None, "rahu_house": _h(chart, "Rahu")},
                    "Whether this is a meaningful dosha is disputed between traditions."))
    luminaries = [(l, n) for l in ("Sun", "Moon") for n in ("Rahu", "Ketu") if _s(chart, l) == _s(chart, n)]
    out.append(_res("Grahan (eclipse) dosha", "dosha", bool(luminaries), "Sun or Moon in the same sign as Rahu or Ketu",
                    {"conjunctions": [f"{a}-{b}" for a, b in luminaries]}))
    out.append(_res("Guru Chandal dosha", "dosha", _s(chart, "Jupiter") == _s(chart, "Rahu"),
                    "Jupiter and Rahu in the same sign", {"sign": pl["Jupiter"]["sign"], "house": _h(chart, "Jupiter")},
                    "Some teachers also count Jupiter with Ketu; only the Rahu form is evaluated here."))
    out.append(_res("Shrapit dosha", "dosha", _s(chart, "Saturn") == _s(chart, "Rahu"),
                    "Saturn and Rahu in the same sign", {"sign": pl["Saturn"]["sign"], "house": _h(chart, "Saturn")}))
    out.append(_res("Angarak dosha", "dosha", _s(chart, "Mars") == _s(chart, "Rahu"),
                    "Mars and Rahu in the same sign", {"sign": pl["Mars"]["sign"], "house": _h(chart, "Mars")}))
    pitru = [f"Sun with {n}" for n in ("Rahu", "Ketu", "Saturn") if _s(chart, "Sun") == _s(chart, n)] + \
            [f"{n} in the 9th house" for n in ("Rahu", "Ketu") if _h(chart, n) == 9]
    out.append(_res("Pitru dosha", "dosha", bool(pitru), "Sun in the same sign as Rahu, Ketu or Saturn, or Rahu/Ketu in the 9th house",
                    {"indicators": pitru}, "Definitions vary widely between teachers; treat as one indicator among several."))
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
    pool = ["Mars", "Mercury", "Jupiter", "Venus", "Saturn"]
    second = [p for p in pool if _from(_s(chart, p), moon_s) == 2]
    twelfth = [p for p in pool if _from(_s(chart, p), moon_s) == 12]
    out.append(_res("Sunapha yoga", "yoga", second and not twelfth,
                    "A planet (not Sun, Rahu, Ketu) in the 2nd sign from the Moon, none in the 12th", {"planets": second}))
    out.append(_res("Anapha yoga", "yoga", twelfth and not second,
                    "A planet (not Sun, Rahu, Ketu) in the 12th sign from the Moon, none in the 2nd", {"planets": twelfth}))
    out.append(_res("Durudhara yoga", "yoga", second and twelfth,
                    "Planets (not Sun, Rahu, Ketu) in both the 2nd and 12th signs from the Moon",
                    {"second_from_moon": second, "twelfth_from_moon": twelfth}))
    l2, l11 = _lord(chart, 2), _lord(chart, 11)
    out.append(_res("Dhana yoga (2nd and 11th lords)", "yoga", _s(chart, l2) == _s(chart, l11),
                    "Lord of the 2nd and lord of the 11th house in the same sign",
                    {"lords": [l2, l11], "sign": pl[l2]["sign"]}, "Other wealth combinations (e.g. 5th/9th lords) are not evaluated here."))
    vip = [f"{_lord(chart, h)} (lord of {h}) in house {_h(chart, _lord(chart, h))}" for h in (6, 8, 12)
           if _h(chart, _lord(chart, h)) in (6, 8, 12)]
    out.append(_res("Vipareeta Raja yoga", "yoga", bool(vip),
                    "Lord of the 6th, 8th or 12th house placed in the 6th, 8th or 12th house", {"placements": vip},
                    "Teachers differ on whether the lord must sit away from its own house; the broad form is used here."))
    nb = []
    for p in SEVEN:
        if p in C.DEBILITATION and _s(chart, p) == C.DEBILITATION[p][0]:
            disp = C.SIGN_LORDS[_s(chart, p)]
            if _h(chart, disp) in KENDRA or _from(_s(chart, disp), moon_s) in KENDRA:
                nb.append(f"{p} debilitated in {pl[p]['sign']}; its sign lord {disp} is in a kendra from the Lagna or Moon")
    out.append(_res("Neecha Bhanga (cancellation of debilitation)", "yoga", bool(nb),
                    "A debilitated planet whose sign lord is in a kendra (1, 4, 7, 10) from the Lagna or the Moon",
                    {"planets": nb}, "Only this one common cancellation rule is applied."))
    return out


def analyse(chart: dict) -> dict:
    return {"rule_version": RULE_VERSION, "yogas": yogas(chart), "doshas": doshas(chart)}
