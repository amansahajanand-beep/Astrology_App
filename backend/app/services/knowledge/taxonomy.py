"""Knowledge taxonomy and deterministic (keyword) tag suggestion. No AI involved."""
import re

from app.services.astrology.constants import NAKSHATRAS, PLANETS, SIGNS

TOPICS = ["general", "planets", "houses", "signs", "nakshatras", "aspects", "relationships",
          "divisional_charts", "dasha", "yogas", "doshas", "career", "marriage", "business",
          "finance", "family", "transits", "remedies"]

TOPIC_KEYWORDS = {
    "planets": ["planet", "graha", "significator", "karaka"],
    "houses": ["bhava", "houses", "lagna", "ascendant"],
    "signs": ["rashi", "zodiac sign", "movable sign", "fixed sign", "dual sign"],
    "nakshatras": ["nakshatra", "pada", "lunar mansion"],
    "aspects": ["aspect", "drishti", "glance"],
    "relationships": ["friend", "enemy", "neutral", "friendship"],
    "divisional_charts": ["navamsa", "dashamsa", "varga", "divisional", "amsha"],
    "dasha": ["dasha", "antardasha", "mahadasha", "vimshottari", "bhukti"],
    "yogas": ["yoga", "raja yoga", "dhana yoga", "combination"],
    "doshas": ["dosha", "mangal", "manglik", "kala sarpa", "affliction", "kemadruma"],
    "career": ["career", "profession", "livelihood", "occupation", "tenth house", "10th house"],
    "marriage": ["marriage", "spouse", "wife", "husband", "seventh house", "7th house", "wedding"],
    "business": ["business", "trade", "commerce", "partnership"],
    "finance": ["wealth", "finance", "income", "money", "second house", "eleventh house", "2nd house", "11th house"],
    "family": ["family", "mother", "father", "children", "sibling", "progeny", "fourth house", "4th house"],
    "transits": ["transit", "gochar", "sade sati", "ingress"],
    "remedies": ["remedy", "remedies", "mantra", "gemstone", "charity", "puja", "fasting"],
}

_ORD = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth",
        "tenth", "eleventh", "twelfth"]
_HOUSE_NUM = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)\s+house\b", re.I)
_HOUSE_WORD = re.compile(r"\b(" + "|".join(_ORD) + r")\s+house\b", re.I)


def _contains(text_l: str, word: str) -> bool:
    return re.search(rf"\b{re.escape(word.lower())}\b", text_l) is not None


def suggest_tags(text: str) -> dict:
    t = text.lower()
    houses = {int(m) for m in _HOUSE_NUM.findall(text) if 1 <= int(m) <= 12}
    houses |= {_ORD.index(m.lower()) + 1 for m in _HOUSE_WORD.findall(text)}
    tags = {
        "planets": [p for p in PLANETS if _contains(t, p)],
        "signs": [s for s in SIGNS if _contains(t, s)],
        "houses": sorted(houses),
        "nakshatras": [n for n in NAKSHATRAS if _contains(t, n)],
    }
    return {k: v for k, v in tags.items() if v}


def suggest_topic(text: str, default: str | None = None) -> str:
    """Highest keyword-hit topic; falls back to the document's declared topic, then 'general'."""
    t = text.lower()
    scores = {topic: sum(len(re.findall(rf"\b{re.escape(k)}", t)) for k in kws)
              for topic, kws in TOPIC_KEYWORDS.items()}
    best, n = max(scores.items(), key=lambda kv: kv[1])
    if n > 0:
        return best
    return default or "general"
