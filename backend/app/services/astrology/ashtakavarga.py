"""Ashtakavarga (Parashari / BPHS): benefic points each planet's position gives to every sign.

Bhinnashtakavarga (BAV): for each of the 7 planets, 12 sign scores (0-8). Sarvashtakavarga (SAV): the sum over the 7 planets
(always 337 in total). Rahu and Ketu take no part. Pure arithmetic on the D1 chart; no interpretation here.
"""
from app.services.astrology import constants as C

PLANETS7 = ["Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn"]
CONTRIBUTORS = PLANETS7 + ["Lagna"]

# TABLE[planet][contributor] = houses (counted from the contributor, 1 = its own sign) in which `planet` receives a point.
TABLE: dict[str, dict[str, list[int]]] = {
    "Sun": {"Sun": [1, 2, 4, 7, 8, 9, 10, 11], "Moon": [3, 6, 10, 11], "Mars": [1, 2, 4, 7, 8, 9, 10, 11],
            "Mercury": [3, 5, 6, 9, 10, 11, 12], "Jupiter": [5, 6, 9, 11], "Venus": [6, 7, 12],
            "Saturn": [1, 2, 4, 7, 8, 9, 10, 11], "Lagna": [3, 4, 6, 10, 11, 12]},
    "Moon": {"Sun": [3, 6, 7, 8, 10, 11], "Moon": [1, 3, 6, 7, 10, 11], "Mars": [2, 3, 5, 6, 9, 10, 11],
             "Mercury": [1, 3, 4, 5, 7, 8, 10, 11], "Jupiter": [1, 4, 7, 8, 10, 11, 12],
             "Venus": [3, 4, 5, 7, 9, 10, 11], "Saturn": [3, 5, 6, 11], "Lagna": [3, 6, 10, 11]},
    "Mars": {"Sun": [3, 5, 6, 10, 11], "Moon": [3, 6, 11], "Mars": [1, 2, 4, 7, 8, 10, 11],
             "Mercury": [3, 5, 6, 11], "Jupiter": [6, 10, 11, 12], "Venus": [6, 8, 11, 12],
             "Saturn": [1, 4, 7, 8, 9, 10, 11], "Lagna": [1, 3, 6, 10, 11]},
    "Mercury": {"Sun": [5, 6, 9, 11, 12], "Moon": [2, 4, 6, 8, 10, 11], "Mars": [1, 2, 4, 7, 8, 9, 10, 11],
                "Mercury": [1, 3, 5, 6, 9, 10, 11, 12], "Jupiter": [6, 8, 11, 12],
                "Venus": [1, 2, 3, 4, 5, 8, 9, 11], "Saturn": [1, 2, 4, 7, 8, 9, 10, 11],
                "Lagna": [1, 2, 4, 6, 8, 10, 11]},
    "Jupiter": {"Sun": [1, 2, 3, 4, 7, 8, 9, 10, 11], "Moon": [2, 5, 7, 9, 11], "Mars": [1, 2, 4, 7, 8, 10, 11],
                "Mercury": [1, 2, 4, 5, 6, 9, 10, 11], "Jupiter": [1, 2, 3, 4, 7, 8, 10, 11],
                "Venus": [2, 5, 6, 9, 10, 11], "Saturn": [3, 5, 6, 12], "Lagna": [1, 2, 4, 5, 6, 7, 9, 10, 11]},
    "Venus": {"Sun": [8, 11, 12], "Moon": [1, 2, 3, 4, 5, 8, 9, 11, 12], "Mars": [3, 4, 6, 9, 11, 12],
              "Mercury": [3, 5, 6, 9, 11], "Jupiter": [5, 8, 9, 10, 11], "Venus": [1, 2, 3, 4, 5, 8, 9, 10, 11],
              "Saturn": [3, 4, 5, 8, 9, 10, 11], "Lagna": [1, 2, 3, 4, 5, 8, 9, 11]},
    "Saturn": {"Sun": [1, 2, 4, 7, 8, 10, 11], "Moon": [3, 6, 11], "Mars": [3, 5, 6, 10, 11, 12],
               "Mercury": [6, 8, 9, 10, 11, 12], "Jupiter": [5, 6, 11, 12], "Venus": [6, 11, 12],
               "Saturn": [3, 5, 6, 11], "Lagna": [1, 3, 4, 6, 10, 11]},
}
EXPECTED_TOTALS = {"Sun": 48, "Moon": 49, "Mars": 39, "Mercury": 54, "Jupiter": 56, "Venus": 52, "Saturn": 39}


def compute_ashtakavarga(planets: dict, lagna_sign: int) -> dict:
    """planets: the chart's `planets` dict (needs sign_index). Returns BAV/SAV by sign (Aries..Pisces) and by house from Lagna."""
    pos = {p: planets[p]["sign_index"] for p in PLANETS7} | {"Lagna": lagna_sign}
    bav: dict[str, list[int]] = {}
    prastara: dict[str, dict[str, list[int]]] = {}  # planet -> contributor -> 12 flags by sign
    for p in PLANETS7:
        prastara[p] = {}
        for c in CONTRIBUTORS:
            houses = TABLE[p][c]
            prastara[p][c] = [1 if ((s - pos[c]) % 12 + 1) in houses else 0 for s in range(12)]
        bav[p] = [sum(prastara[p][c][s] for c in CONTRIBUTORS) for s in range(12)]
    sav = [sum(bav[p][s] for p in PLANETS7) for s in range(12)]
    rot = lambda row: [row[(lagna_sign + h) % 12] for h in range(12)]  # noqa: E731  house 1..12 from Lagna
    return {
        "signs": C.SIGNS, "lagna_sign_index": lagna_sign,
        "bav": bav, "sav": sav, "bav_totals": {p: sum(bav[p]) for p in PLANETS7}, "sav_total": sum(sav),
        "bav_by_house": {p: rot(bav[p]) for p in PLANETS7}, "sav_by_house": rot(sav),
        "prastara": prastara,
    }
