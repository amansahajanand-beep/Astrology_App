"""One consultation turn: intent -> chart facts -> RAG -> route -> generate -> validate -> (retry) -> stream.

Answers are validated BEFORE they are streamed to the client, so a response that invents a placement
or guarantees an outcome is never shown. The cost is that streaming starts after generation completes.
"""
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Iterator

from sqlalchemy.orm import Session

from app.services.ai import chart_context, prompts, routing
from app.services.ai.gemini import Generation, GeminiClient, LLMError
from app.services.ai.usage import estimate_tokens, record_usage
from app.services.ai.validation import validate_response
from app.services.rag.context import build_context
from app.services.rag.embeddings import EmbeddingProvider
from app.services.rag.retrieval import retrieve

FALLBACK_TEXT = ("I'm sorry, I couldn't put together a reliable answer to that just now. "
                 "Could you rephrase your question or ask it a little more specifically?")
HISTORY_TURNS = 6
STREAM_CHUNK = 40


@dataclass
class AskRequest:
    question: str
    chart: dict
    birth_utc: datetime
    time_accuracy: str = "exact"
    history: list[dict] = field(default_factory=list)  # [{"role": "user"|"model", "text": str}]
    summary: str | None = None
    persona_instructions: str | None = None
    persona_topics: list[str] = field(default_factory=list)
    persona_tier: str | None = None
    language: str | None = None
    user_id: uuid.UUID | None = None
    consultation_id: uuid.UUID | None = None
    now: datetime | None = None


@dataclass
class AskResult:
    text: str = ""
    status: str = "ok"  # ok | failed_validation | llm_error
    billable: bool = True  # False when the user must not be charged for this turn
    tier: str = "default"
    model: str = ""
    attempts: int = 0
    violations: list[str] = field(default_factory=list)
    intents: list[str] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    knowledge_used: bool = False
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    route_reasons: list[str] = field(default_factory=list)


def _gen_cost(route, gen: Generation) -> float:
    return (gen.usage.input_tokens * float(route.input_price_per_million)
            + gen.usage.output_tokens * float(route.output_price_per_million)) / 1_000_000


def respond(db: Session, llm: GeminiClient, embedder: EmbeddingProvider | None, req: AskRequest) -> Iterator[dict]:
    res = AskResult()
    now = req.now or datetime.now(UTC)
    res.intents = chart_context.detect_intents(req.question)

    default_route = routing.get_route(db, "default")
    if default_route is None:
        res.status, res.billable = "llm_error", False
        yield {"type": "error", "message": "No AI model is configured"}
        yield {"type": "done", "result": res}
        return
    esc_route = routing.get_route(db, "escalation")
    decision = routing.choose_tier(req.question, res.intents, esc_route is not None, req.persona_tier, len(req.history))
    res.route_reasons = decision.reasons

    facts = chart_context.build_chart_facts(req.chart, req.birth_utc, res.intents, now, req.time_accuracy,
                                           req.question)

    context_text, used = "", []
    if embedder is not None:
        try:
            found = retrieve(db, embedder, req.question, k=4, preferred_topics=res.intents + req.persona_topics,
                             user_id=req.user_id, consultation_id=req.consultation_id)
            context_text, used = build_context(found, max_chars=3500)
        except Exception:  # retrieval must never take the consultation down; answer without excerpts
            context_text, used = "", []
    res.knowledge_used = bool(used)
    res.sources = [{"chunk_id": str(c.chunk_id), "source": c.source_title, "reference": c.source_reference} for c in used]

    base, _ = prompts.get_base_prompt(db)
    system = prompts.compose_system_prompt(base, req.persona_instructions, facts, context_text, req.summary)
    messages = [*req.history[-HISTORY_TURNS:], {"role": "user", "text": req.question}]

    tier = decision.tier
    final_text, feedback = None, None
    for attempt in (1, 2):
        route = esc_route if (tier == "escalation" and esc_route) else default_route
        res.attempts, res.tier, res.model = attempt, "escalation" if route is esc_route else "default", route.model_id
        sys_prompt = system if not feedback else (
            system + "\n\nYour previous draft was rejected for: " + "; ".join(feedback) +
            ". Rewrite it fixing these problems, using only the Chart facts.")
        gen = Generation()
        try:
            llm.generate(route.model_id, sys_prompt, messages, temperature=float(route.temperature),
                         max_tokens=route.max_output_tokens, gen=gen)
        except LLMError as e:
            _record(db, req, route, gen, res, f"attempt{attempt}")
            res.status, res.billable = "llm_error", False
            yield {"type": "error", "message": str(e)}
            yield {"type": "done", "result": res}
            return
        _record(db, req, route, gen, res, f"attempt{attempt}")
        violations = validate_response(gen.text, req.chart, excerpts_provided=len(used))
        if not violations:
            final_text = gen.text.strip()
            res.violations = []
            break
        res.violations, feedback = violations, violations
        tier = "escalation" if esc_route else "default"  # second attempt: stronger model if we have one

    yield {"type": "meta", "tier": res.tier, "model": res.model, "intents": res.intents,
           "knowledge_used": res.knowledge_used, "reasons": res.route_reasons}
    if final_text is None:
        res.status, res.billable, res.text = "failed_validation", False, FALLBACK_TEXT
    else:
        res.text = final_text
    for i in range(0, len(res.text), STREAM_CHUNK):
        yield {"type": "delta", "text": res.text[i:i + STREAM_CHUNK]}
    yield {"type": "done", "result": res}


def _record(db: Session, req: AskRequest, route, gen: Generation, res: AskResult, purpose: str) -> None:
    est = gen.usage.input_tokens == 0 and gen.usage.output_tokens == 0
    if est:  # provider reported nothing: estimate so the cost is not silently zero
        gen.usage.output_tokens = estimate_tokens(gen.text)
    record_usage(db, kind="generation", provider="gemini", model=route.model_id,
                 input_tokens=gen.usage.input_tokens, output_tokens=gen.usage.output_tokens, estimated=est,
                 price_in_per_million=float(route.input_price_per_million),
                 price_out_per_million=float(route.output_price_per_million),
                 user_id=req.user_id, consultation_id=req.consultation_id, purpose=f"{route.tier}:{purpose}")
    db.commit()
    res.input_tokens += gen.usage.input_tokens
    res.output_tokens += gen.usage.output_tokens
    res.cost_usd += _gen_cost(route, gen)


def answer(db: Session, llm: GeminiClient, embedder: EmbeddingProvider | None, req: AskRequest) -> AskResult:
    result = None
    for ev in respond(db, llm, embedder, req):
        if ev["type"] == "done":
            result = ev["result"]
    return result
