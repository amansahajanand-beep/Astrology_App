"""Conversation summaries: a rolling one (keeps prompts small) and a final one for the user. Best-effort."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ChatMessage, ChatSummary, Consultation
from app.services.ai import routing
from app.services.ai.gemini import Generation, GeminiClient, LLMError
from app.services.ai.usage import estimate_tokens, record_usage

KEEP_RECENT = 6
ROLL_AT = 8
PROMPT = ("Summarise this astrology consultation in at most 120 words, in the third person: the user's main concerns, "
          "the key chart facts the astrologer relied on, and the guidance given. Do not add anything not present.")


def _summarise(db: Session, llm: GeminiClient, c: Consultation, msgs: list[ChatMessage], prior: str | None, purpose: str) -> str | None:
    route = routing.get_route(db, "default")
    if not route or not msgs:
        return None
    convo = "\n".join(f"{'User' if m.role == 'user' else 'Astrologer'}: {m.content}" for m in msgs)
    if prior:
        convo = f"Earlier summary: {prior}\n{convo}"
    gen = Generation()
    try:
        llm.generate(route.model_id, PROMPT, [{"role": "user", "text": convo}], temperature=0.2, max_tokens=300, gen=gen)
    except LLMError:
        return None
    est = gen.usage.input_tokens == 0
    if est:
        gen.usage.input_tokens, gen.usage.output_tokens = estimate_tokens(convo), estimate_tokens(gen.text)
    record_usage(db, kind="generation", provider="gemini", model=route.model_id, input_tokens=gen.usage.input_tokens,
                 output_tokens=gen.usage.output_tokens, estimated=est,
                 price_in_per_million=float(route.input_price_per_million),
                 price_out_per_million=float(route.output_price_per_million),
                 user_id=c.user_id, consultation_id=c.id, purpose=purpose)
    c.ai_cost_usd = float(c.ai_cost_usd or 0) + (gen.usage.input_tokens * float(route.input_price_per_million)
                                                 + gen.usage.output_tokens * float(route.output_price_per_million)) / 1e6
    return gen.text.strip() or None


def maybe_roll(db: Session, llm: GeminiClient, c: Consultation) -> bool:
    last = db.scalar(select(func.max(ChatSummary.upto_seq)).where(ChatSummary.consultation_id == c.id, ChatSummary.kind == "rolling")) or 0
    top = db.scalar(select(func.max(ChatMessage.seq)).where(ChatMessage.consultation_id == c.id)) or 0
    upto = top - KEEP_RECENT
    msgs = db.scalars(select(ChatMessage).where(ChatMessage.consultation_id == c.id, ChatMessage.seq > last,
                                                ChatMessage.seq <= upto, ChatMessage.status == "ok").order_by(ChatMessage.seq)).all()
    if len(msgs) < ROLL_AT:
        return False
    prior = db.scalar(select(ChatSummary.summary).where(ChatSummary.consultation_id == c.id, ChatSummary.kind == "rolling")
                      .order_by(ChatSummary.upto_seq.desc()).limit(1))
    text = _summarise(db, llm, c, msgs, prior, "summary:rolling")
    if not text:
        return False
    db.add(ChatSummary(consultation_id=c.id, kind="rolling", upto_seq=upto, summary=text))
    db.commit()
    return True


def final_summary(db: Session, llm: GeminiClient, c: Consultation) -> str | None:
    if db.scalar(select(ChatSummary.id).where(ChatSummary.consultation_id == c.id, ChatSummary.kind == "final")):
        return None
    msgs = db.scalars(select(ChatMessage).where(ChatMessage.consultation_id == c.id, ChatMessage.status == "ok")
                      .order_by(ChatMessage.seq)).all()
    text = _summarise(db, llm, c, msgs, None, "summary:final")
    if text:
        db.add(ChatSummary(consultation_id=c.id, kind="final", upto_seq=msgs[-1].seq, summary=text))
    db.commit()
    return text
