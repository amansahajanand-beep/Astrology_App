"""Ashtakoota (Guna Milan) marriage matching, 36 points. Deterministic.

IMPORTANT: Ashtakoota has several published variants (especially Vashya, Gana and the exact scoring of Yoni). The tables
here are ONE commonly used variant and are labelled as such in every result. Scores are a traditional heuristic for
discussion, not a verdict on a relationship. The scoring is directional (groom/bride roles); users may assign roles
either way to compare.
"""
from app.services.astrology import constants as C

TABLE_VARIANT = "common-north-indian-v1"

VARNA_RANK = {"Brahmin": 4, "Kshatriya": 3, "Vaishya": 2, "Shudra": 1}
VARNA_OF_SIGN = ["Kshatriya", "Vaishya", "Shudra", "Brahmin", "Kshatriya", "Vaishya", "Shudra", "Brahmin",
                 "Kshatriya", "Vaishya", "Shudra", "Brahmin"]

VASHYA_GROUPS = ["Chatushpada", "Manav", "Jalachara", "Vanachara", "Keeta"]
VASHYA_MATRIX = {  # [groom][bride]
    "Chatushpada": {"Chatushpada": 2, "Manav": 1, "Jalachara": 1, "Vanachara": 0, "Keeta": 1},
    "Manav": {"Chatushpada": 1, "Manav": 2, "Jalachara": 0.5, "Vanachara": 0, "Keeta": 1},
    "Jalachara": {"Chatushpada": 1, "Manav": 0.5, "Jalachara": 2, "Vanachara": 1, "Keeta": 1},
    "Vanachara": {"Chatushpada": 0, "Manav": 0, "Jalachara": 0, "Vanachara": 2, "Keeta": 0},
    "Keeta": {"Chatushpada": 1, "Manav": 1, "Jalachara": 1, "Vanachara": 0, "Keeta": 2},
}


def vashya_group(sign_index: int, degree_in_sign: float) -> str:
    if sign_index in (0, 1): return "Chatushpada"
    if sign_index == 2 or sign_index == 5 or sign_index == 6 or sign_index == 10: return "Manav"
    if sign_index == 3 or sign_index == 11: return "Jalachara"
    if sign_index == 4: return "Vanachara"
    if sign_index == 7: return "Keeta"
    if sign_index == 8: return "Manav" if degree_in_sign < 15 else "Chatushpada"
    return "Chatushpada" if degree_in_sign < 15 else "Jalachara"  # Capricorn


YONI_ANIMALS = ["Horse", "Elephant", "Sheep", "Serpent", "Dog", "Cat", "Rat", "Cow", "Buffalo", "Tiger", "Deer",
                "Monkey", "Mongoose", "Lion"]
YONI_OF_NAKSHATRA = ["Horse", "Elephant", "Sheep", "Serpent", "Serpent", "Dog", "Cat", "Sheep", "Cat", "Rat", "Rat",
                     "Cow", "Buffalo", "Tiger", "Buffalo", "Tiger", "Deer", "Deer", "Dog", "Monkey", "Mongoose",
                     "Monkey", "Lion", "Horse", "Lion", "Cow", "Elephant"]
YONI_MATRIX = [
    [4, 2, 2, 3, 2, 2, 2, 1, 0, 1, 3, 3, 2, 1],
    [2, 4, 3, 3, 2, 2, 2, 2, 3, 1, 2, 3, 2, 0],
    [2, 3, 4, 2, 1, 2, 1, 3, 3, 1, 2, 0, 3, 1],
    [3, 3, 2, 4, 2, 1, 1, 1, 1, 2, 2, 2, 0, 2],
    [2, 2, 1, 2, 4, 2, 1, 2, 2, 1, 0, 2, 1, 1],
    [2, 2, 2, 1, 2, 4, 0, 2, 2, 1, 3, 3, 2, 1],
    [2, 2, 1, 1, 1, 0, 4, 2, 2, 2, 2, 2, 1, 2],
    [1, 2, 3, 1, 2, 2, 2, 4, 3, 0, 3, 2, 2, 1],
    [0, 3, 3, 1, 2, 2, 2, 3, 4, 1, 2, 2, 2, 1],
    [1, 1, 1, 2, 1, 1, 2, 0, 1, 4, 1, 1, 2, 1],
    [3, 2, 2, 2, 0, 3, 2, 3, 2, 1, 4, 2, 2, 1],
    [3, 3, 0, 2, 2, 3, 2, 2, 2, 1, 2, 4, 3, 2],
    [2, 2, 3, 0, 1, 2, 1, 2, 2, 2, 2, 3, 4, 2],
    [1, 0, 1, 2, 1, 1, 2, 1, 1, 1, 1, 2, 2, 4],
]

GANA_OF_NAKSHATRA = ["Deva", "Manushya", "Rakshasa", "Manushya", "Deva", "Manushya", "Deva", "Deva", "Rakshasa",
                     "Rakshasa", "Manushya", "Manushya", "Deva", "Rakshasa", "Deva", "Rakshasa", "Deva", "Rakshasa",
                     "Rakshasa", "Manushya", "Manushya", "Deva", "Rakshasa", "Rakshasa", "Manushya", "Manushya", "Deva"]
GANA_MATRIX = {"Deva": {"Deva": 6, "Manushya": 6, "Rakshasa": 0},       # [groom][bride]
               "Manushya": {"Deva": 5, "Manushya": 6, "Rakshasa": 0},
               "Rakshasa": {"Deva": 1, "Manushya": 0, "Rakshasa": 6}}

NADI_PATTERN = ["Adi", "Madhya", "Antya", "Antya", "Madhya", "Adi"]  # repeats every 6 nakshatras


def _rel(a: str, b: str) -> str:
    if a == b: return "friend"
    if b in C.FRIENDS.get(a, []): return "friend"
    if b in C.ENEMIES.get(a, []): return "enemy"
    return "neutral"


def _koota(name, max_pts, got, detail, note=None):
    return {"name": name, "max": max_pts, "score": got, "detail": detail, "note": note}


def moon_facts(chart: dict) -> dict:
    m = chart["planets"]["Moon"]
    return {"sign_index": m["sign_index"], "sign": m["sign"], "degree": m["degree_in_sign"],
            "nak_index": m["nakshatra"]["index"], "nakshatra": m["nakshatra"]["name"], "pada": m["nakshatra"]["pada"]}


def ashtakoota(groom_chart: dict, bride_chart: dict) -> dict:
    g, b = moon_facts(groom_chart), moon_facts(bride_chart)
    ks = []
    gv, bv = VARNA_OF_SIGN[g["sign_index"]], VARNA_OF_SIGN[b["sign_index"]]
    ks.append(_koota("Varna", 1, 1 if VARNA_RANK[gv] >= VARNA_RANK[bv] else 0, f"Groom {gv}, bride {bv}",
                     "Scores 1 when the groom's varna is equal to or higher than the bride's."))
    gg, bg = vashya_group(g["sign_index"], g["degree"]), vashya_group(b["sign_index"], b["degree"])
    ks.append(_koota("Vashya", 2, VASHYA_MATRIX[gg][bg], f"Groom {gg}, bride {bg}",
                     "Least standardised koota across traditions; treat as indicative."))
    n_gb = (g["nak_index"] - b["nak_index"]) % 27 + 1   # count from bride's nakshatra to groom's
    n_bg = (b["nak_index"] - g["nak_index"]) % 27 + 1
    ok = lambda n: (n % 9) not in (3, 5, 7)
    tara = (1.5 if ok(n_gb) else 0) + (1.5 if ok(n_bg) else 0)
    ks.append(_koota("Tara", 3, tara, f"Count bride-to-groom {n_gb}, groom-to-bride {n_bg} (remainder mod 9; 3, 5, 7 are inauspicious)"))
    ga, ba = YONI_OF_NAKSHATRA[g["nak_index"]], YONI_OF_NAKSHATRA[b["nak_index"]]
    ks.append(_koota("Yoni", 4, YONI_MATRIX[YONI_ANIMALS.index(ga)][YONI_ANIMALS.index(ba)], f"Groom {ga}, bride {ba}"))
    gl, bl = C.SIGN_LORDS[g["sign_index"]], C.SIGN_LORDS[b["sign_index"]]
    r1, r2 = _rel(gl, bl), _rel(bl, gl)
    pair = {r1, r2}
    gm = (5 if pair == {"friend"} else 4 if pair == {"friend", "neutral"} else 3 if pair == {"neutral"} else
          1 if pair == {"friend", "enemy"} else 0.5 if pair == {"neutral", "enemy"} else 0)
    ks.append(_koota("Graha Maitri", 5, gm, f"Moon-sign lords: groom {gl}, bride {bl} ({r1} / {r2})"))
    gn, bn = GANA_OF_NAKSHATRA[g["nak_index"]], GANA_OF_NAKSHATRA[b["nak_index"]]
    ks.append(_koota("Gana", 6, GANA_MATRIX[gn][bn], f"Groom {gn}, bride {bn}"))
    d = (g["sign_index"] - b["sign_index"]) % 12 + 1
    bad = d in (2, 12, 5, 9, 6, 8)
    ks.append(_koota("Bhakoot", 7, 0 if bad else 7,
                     "Same Moon sign" if d == 1 else f"Groom's Moon sign is the {d}th from the bride's (and she is the {(-(d - 1)) % 12 + 1}th from his)",
                     "2/12, 5/9 and 6/8 positions score 0. Texts list exceptions (e.g. same sign lord); not applied."))
    nd, nb = NADI_PATTERN[g["nak_index"] % 6], NADI_PATTERN[b["nak_index"] % 6]
    ks.append(_koota("Nadi", 8, 0 if nd == nb else 8, f"Groom {nd}, bride {nb}",
                     "Same nadi scores 0 (nadi dosha); texts list exceptions that are not applied here."))
    total = sum(k["score"] for k in ks)
    band = ("below the commonly cited acceptable level (18)" if total < 18 else
            "acceptable range (18-24)" if total < 25 else "good range (25-32)" if total < 33 else "very high (33+)")
    return {"table_variant": TABLE_VARIANT, "total": total, "max": 36, "band": band, "kootas": ks,
            "groom_moon": {k: g[k] for k in ("sign", "nakshatra", "pada")},
            "bride_moon": {k: b[k] for k in ("sign", "nakshatra", "pada")},
            "notes": ["Ashtakoota is a traditional heuristic with several published variants; this is one common variant.",
                      "A score does not decide whether a relationship will succeed. Use it as a conversation starter."]}
