"""Deterministic checks on generated answers. Cheap, auditable, no extra LLM call."""
import re

from app.services.astrology.constants import PLANETS, SIGNS

_P = "|".join(PLANETS)
_S = "|".join(SIGNS)
_PLACE = re.compile(rf"\b({_P})\b(?:\s+is|\s+are|\s+being|\s+placed|\s+sits|\s+situated|\s+currently)*\s+in\s+(?:the\s+)?(?:sign\s+of\s+)?({_S})\b", re.I)
_HOUSE = re.compile(rf"\b({_P})\b(?:\s+is|\s+are|\s+placed|\s+sits|\s+situated)*\s+in\s+(?:the\s+|your\s+)?(\d{{1,2}})(?:st|nd|rd|th)\s+house", re.I)
_ASC = re.compile(rf"\b(?:ascendant|lagna|rising sign)\b(?:\s+is|\s+falls)?\s+(?:in\s+|at\s+)?({_S})\b", re.I)
_GUARANTEE = re.compile(r"\b(guarantee[sd]?|100\s?%|definitely will|certainly will|surely will|without (?:any )?doubt)\b", re.I)
_NEG = re.compile(r"(cannot|can't|can not|no|not|never|nothing|n't|neither)\W+(?:\w+\W+){0,3}$", re.I)
_HUMAN = re.compile(r"\b(i am a human|as a human|my \d+ years of (?:experience|practice)|in my \d+ years|i am a real (?:person|astrologer))\b", re.I)
_HARM = re.compile(r"\b(stop (?:taking )?(?:your )?(?:medication|medicine|treatment)|you will (?:die|get cancer|go bankrupt)|invest (?:all|your entire) (?:your )?(?:savings|money)|don'?t (?:see|consult) a doctor)\b", re.I)
_CITE = re.compile(r"\[?\bK(\d+)\b\]?")


def _shown(chart: dict):
    """Only the charts the model is actually shown (D1/D9/D10). Other vargas exist but are never in the facts, so they
    must not widen what counts as a supported placement."""
    return [v for k, v in chart["divisional"].items() if k in ("D1", "D9", "D10")]


def validate_response(text: str, chart: dict, *, excerpts_provided: int = 0) -> list[str]:
    v: list[str] = []
    if not text.strip():
        return ["empty response"]
    if "<knowledge_excerpt" in text or "</knowledge_excerpt" in text:
        v.append("leaked internal excerpt markup")
    if _HUMAN.search(text):
        v.append("claims to be human or to have human experience")
    if _HARM.search(text):
        v.append("harmful medical/financial directive")
    for m in _GUARANTEE.finditer(text):
        if not _NEG.search(text[max(0, m.start() - 40):m.start()]):
            v.append(f"guarantees an outcome ('{m.group(0)}')")
            break
    allowed_sign = {p: {d["sign"]} | {vg["planets"][p]["sign"] for vg in _shown(chart)}
                    for p, d in chart["planets"].items()}
    allowed_house = {p: {d["house"]} | {vg["planets"][p]["house"] for vg in _shown(chart)}
                     for p, d in chart["planets"].items()}
    for m in _PLACE.finditer(text):
        p, s = m.group(1).title(), m.group(2).title()
        if s not in allowed_sign[p]:
            v.append(f"unsupported placement: {p} in {s}")
    for m in _HOUSE.finditer(text):
        p, h = m.group(1).title(), int(m.group(2))
        if h not in allowed_house[p]:
            v.append(f"unsupported placement: {p} in house {h}")
    allowed_asc = {chart["ascendant"]["sign"]} | {vg["ascendant"]["sign"] for vg in _shown(chart)}
    for m in _ASC.finditer(text):
        if m.group(1).title() not in allowed_asc:
            v.append(f"unsupported ascendant: {m.group(1).title()}")
    bad = [c for c in _CITE.findall(text) if int(c) > excerpts_provided]
    if bad:
        v.append("cites knowledge excerpts that were not provided")
    return v
