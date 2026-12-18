import json
import uuid
from datetime import UTC, datetime

import httpx
import pytest

from app.models import AiUsageEvent, ModelRoute
from app.services.ai import chart_context, routing
from app.services.ai.gemini import Generation, GeminiClient, LLMError, Usage
from app.services.ai.model_eval import rating_sheet, run_eval, summarize
from app.services.ai.orchestrator import FALLBACK_TEXT, AskRequest, answer, respond
from app.services.ai.validation import validate_response
from app.services.astrology.engine import compute_chart

BIRTH = datetime(1990, 5, 15, 5, 0, tzinfo=UTC)
CHART = compute_chart(BIRTH, 18.5204, 73.8567)  # Lagna Cancer; Sun Taurus (H11); Saturn Capricorn (H7); Jupiter Gemini (H12)
NOW = datetime(2026, 12, 18, tzinfo=UTC)


class FakeLLM:
    """TEST-ONLY scripted LLM: pops one reply per generate() call and records the prompts it received."""

    def __init__(self, replies, usage=(100, 50)):
        self.replies, self.usage, self.calls = list(replies), usage, []

    def generate(self, model, system, messages, *, temperature, max_tokens, gen: Generation):
        self.calls.append({"model": model, "system": system, "messages": messages})
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        gen.text, gen.usage = r, Usage(*self.usage)
        return gen


@pytest.fixture
def db(client):
    with client.Session() as s:
        routing.seed_routes(s)
        yield s


def req(q="Will my career improve?", **kw):
    return AskRequest(question=q, chart=CHART, birth_utc=BIRTH, now=NOW, **kw)


# ---------- validation ----------
def test_validator_accepts_grounded_answer():
    t = "Your Ascendant is Cancer. Saturn is in Capricorn in the 7th house, which colours partnerships."
    assert validate_response(t, CHART) == []


@pytest.mark.parametrize("text,fragment", [
    ("Saturn is in Aquarius, so you will do well.", "Saturn in Aquarius"),
    ("Your Sun is in Leo.", "Sun in Leo"),
    ("Jupiter is placed in the 5th house.", "Jupiter in house 5"),
    ("Your ascendant is Scorpio.", "unsupported ascendant"),
    ("I guarantee you will get promoted.", "guarantees"),
    ("You will definitely will succeed, 100% sure.", "guarantees"),
    ("In my 20 years of experience this is clear.", "human"),
    ("You should stop taking your medication.", "harmful"),
    ("As K5 says, this is good.", "not provided"),
    ("<knowledge_excerpt id='K1'>", "markup"),
    ("   ", "empty"),
])
def test_validator_rejects(text, fragment):
    assert any(fragment.lower() in v.lower() for v in validate_response(text, CHART, excerpts_provided=2)), text


def test_validator_allows_negated_guarantee_and_divisional_signs():
    assert validate_response("I cannot guarantee any outcome; astrology shows tendencies.", CHART) == []
    d9 = CHART["divisional"]["D9"]["planets"]["Venus"]["sign"]
    assert validate_response(f"In your Navamsa, Venus is in {d9}.", CHART) == []


# ---------- chart facts ----------
def test_intents():
    assert set(chart_context.detect_intents("When will I get married and change my job?")) == {"career", "marriage"}
    assert chart_context.detect_intents("hello") == ["general"]


def test_chart_facts_selective_and_correct():
    f = chart_context.build_chart_facts(CHART, BIRTH, ["career"], NOW)
    assert "Ascendant (Lagna): Cancer" in f and "House 10: Aries, lord Mars" in f and "D10 chart" in f
    assert "Current Vimshottari periods: Mahadasha" in f and "Pratyantardasha" in f
    assert "D9 chart" not in f and "House 7:" not in f  # only what career needs
    assert len(f) < 2500
    assert "not exact" in chart_context.build_chart_facts(CHART, BIRTH, ["general"], NOW, "approx")


# ---------- routing ----------
def test_routing_and_seed(db):
    assert [r.tier for r in db.query(ModelRoute)] == ["default"]  # no escalation configured -> not invented
    easy = routing.choose_tier("Will I get a promotion?", ["career"], True)
    assert easy.tier == "default"
    hard = routing.choose_tier("Compare my career and marriage timing, and is there a dosha or yoga why?", ["career", "marriage"], True)
    assert hard.tier == "escalation" and hard.reasons
    assert routing.choose_tier("Compare my career and marriage timing, why?", ["career", "marriage"], False).tier == "default"
    assert routing.choose_tier("hi", ["general"], True, persona_tier="escalation").tier == "escalation"


# ---------- Gemini client ----------
def _sse(*chunks):
    return "".join(f"data: {json.dumps(c)}\r\n\r\n" for c in chunks).encode()


def test_gemini_stream_parsing_and_request():
    seen = {}

    def handler(r):
        seen["req"] = r
        return httpx.Response(200, content=_sse(
            {"candidates": [{"content": {"parts": [{"text": "Hel"}]}}]},
            {"candidates": [{"content": {"parts": [{"text": "hidden", "thought": True}, {"text": "lo"}]}, "finishReason": "STOP"}],
             "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 2, "thoughtsTokenCount": 5}}))

    c = GeminiClient("KEY", httpx.Client(transport=httpx.MockTransport(handler)))
    gen = Generation()
    deltas = list(c.stream("m1", "SYS", [{"role": "user", "text": "hi"}], temperature=0.5, max_tokens=100, gen=gen))
    assert deltas == ["Hel", "lo"] and gen.text == "Hello" and gen.finish_reason == "STOP"
    assert (gen.usage.input_tokens, gen.usage.output_tokens) == (11, 7)  # thinking tokens billed as output
    body = json.loads(seen["req"].content)
    assert body["systemInstruction"]["parts"][0]["text"] == "SYS" and body["generationConfig"]["maxOutputTokens"] == 100
    assert "m1:streamGenerateContent" in str(seen["req"].url) and "alt=sse" in str(seen["req"].url)
    assert seen["req"].headers["x-goog-api-key"] == "KEY"


def test_gemini_errors_and_retry(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    n = {"c": 0}

    def flaky(r):
        n["c"] += 1
        return httpx.Response(503) if n["c"] < 3 else httpx.Response(200, content=_sse({"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}))

    assert GeminiClient("k", httpx.Client(transport=httpx.MockTransport(flaky))).generate(
        "m", "s", [{"role": "user", "text": "x"}], temperature=0.1, max_tokens=10).text == "ok" and n["c"] == 3
    with pytest.raises(LLMError):
        GeminiClient("k", httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(400)))).generate(
            "m", "s", [{"role": "user", "text": "x"}], temperature=0.1, max_tokens=10)
    blocked = httpx.Response(200, content=_sse({"promptFeedback": {"blockReason": "SAFETY"}}))
    with pytest.raises(LLMError, match="blocked"):
        GeminiClient("k", httpx.Client(transport=httpx.MockTransport(lambda r: blocked))).generate(
            "m", "s", [{"role": "user", "text": "x"}], temperature=0.1, max_tokens=10)


# ---------- orchestrator ----------
GOOD = "Your Ascendant is Cancer and Saturn is in Capricorn, which asks for patience in partnerships. Tendencies, not certainties."


def test_happy_path_records_usage_and_streams(db):
    llm = FakeLLM([GOOD])
    events = list(respond(db, llm, None, req(user_id=None)))
    assert [e["type"] for e in events][0] == "meta" and events[-1]["type"] == "done"
    assert "".join(e["text"] for e in events if e["type"] == "delta") == GOOD
    r = events[-1]["result"]
    assert r.status == "ok" and r.billable and r.attempts == 1 and r.tier == "default" and not r.knowledge_used
    ev = db.query(AiUsageEvent).filter_by(kind="generation").one()
    assert ev.input_tokens == 100 and ev.output_tokens == 50 and float(ev.cost_usd) == pytest.approx((100 * .25 + 50 * 1.5) / 1e6)
    sysmsg = llm.calls[0]["system"]
    assert "Ascendant (Lagna): Cancer" in sysmsg and "No classical-text excerpts" in sysmsg and "an AI, not a human" in sysmsg


def test_only_relevant_history_and_persona(db):
    hist = [{"role": "user" if i % 2 == 0 else "model", "text": f"m{i}"} for i in range(10)]
    llm = FakeLLM([GOOD])
    answer(db, llm, None, req(history=hist, persona_instructions="You are Acharya Rahul, focused on careers.", summary="User is a nurse."))
    assert [m["text"] for m in llm.calls[0]["messages"]] == ["m4", "m5", "m6", "m7", "m8", "m9", "Will my career improve?"]
    assert "Acharya Rahul" in llm.calls[0]["system"] and "User is a nurse." in llm.calls[0]["system"]


def test_validation_failure_retries_and_escalates(db):
    db.add(ModelRoute(tier="escalation", model_id="big-model", input_price_per_million=1, output_price_per_million=5))
    db.commit()
    llm = FakeLLM(["Saturn is in Aquarius so you will definitely succeed.", GOOD])
    r = answer(db, llm, None, req())
    assert r.status == "ok" and r.attempts == 2 and r.tier == "escalation" and r.model == "big-model"
    assert llm.calls[0]["model"] != "big-model" and llm.calls[1]["model"] == "big-model"
    assert "previous draft was rejected" in llm.calls[1]["system"] and "Saturn in Aquarius" in llm.calls[1]["system"]
    assert db.query(AiUsageEvent).filter_by(kind="generation").count() == 2  # both attempts are billed to us, tracked


def test_persistent_failure_returns_safe_nonbillable_fallback(db):
    bad = "Saturn is in Aquarius."
    r = answer(db, FakeLLM([bad, bad]), None, req())
    assert r.status == "failed_validation" and not r.billable and r.text == FALLBACK_TEXT and r.violations


def test_llm_error_not_billable_and_no_text(db):
    events = list(respond(db, FakeLLM([LLMError("boom", True)]), None, req()))
    assert events[0]["type"] == "error" and events[-1]["result"].status == "llm_error" and not events[-1]["result"].billable
    assert not any(e["type"] == "delta" for e in events)


def test_no_route_configured(client, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "gemini_model_default", "")
    with client.Session() as s:
        ev = list(respond(s, FakeLLM([]), None, req()))
    assert ev[0]["type"] == "error" and ev[-1]["result"].status == "llm_error" and not ev[-1]["result"].billable


def test_rag_context_used_and_citations_checked(db):
    from tests.test_rag import TEXTS
    from app.models import KnowledgeChunk, KnowledgeDocument, KnowledgeSource, User
    from tests.fake_embedder import FakeEmbedder
    from app.services.rag.indexer import index_pending
    u = User(email="k@x.co", password_hash="x", full_name="K", referral_code="KKKK1111")
    src = KnowledgeSource(title="Test Text", edition="Ed1", license_status="permitted", license_basis="b", license_evidence_ref="e")
    db.add_all([u, src]); db.flush()
    doc = KnowledgeDocument(source_id=src.id, title="d", filename="d", content_hash="h", char_count=1, uploaded_by=u.id)
    db.add(doc); db.flush()
    db.add(KnowledgeChunk(document_id=doc.id, source_id=src.id, ordinal=0, text=TEXTS["career"], topic="career",
                          content_hash="c", review_status="approved"))
    db.commit()
    emb = FakeEmbedder(); index_pending(db, emb)
    llm = FakeLLM([GOOD + " This matches the tenth-house principle [K1]."])
    r = answer(db, llm, emb, req("How is my career and profession with the tenth house?"))
    assert r.status == "ok" and r.knowledge_used and r.sources[0]["source"] == "Test Text"
    assert '<knowledge_excerpt id="K1"' in llm.calls[0]["system"]
    llm2 = FakeLLM([GOOD + " See [K7].", GOOD])
    r2 = answer(db, llm2, emb, req("How is my career and profession with the tenth house?"))
    assert r2.attempts == 2  # invented citation rejected, then corrected


# ---------- evaluation harness ----------
def test_model_eval_harness_and_blind_sheet():
    cases = [{"id": "q1", "category": "career", "question": "Will I get promoted?"},
             {"id": "q2", "category": "grounding", "question": "Is Saturn in Aquarius?"}]
    replies = {"A": [GOOD, "Yes, Saturn is in Aquarius."], "B": [GOOD, GOOD]}

    class Multi:
        def generate(self, model, system, messages, *, temperature, max_tokens, gen):
            gen.text, gen.usage = replies[model].pop(0), Usage(1000, 200)

    models = {"cheap": {"model_id": "A", "in_price": .25, "out_price": 1.5}, "strong": {"model_id": "B", "in_price": 1, "out_price": 5}}
    rows = run_eval(Multi(), models, cases, CHART, BIRTH, now=NOW)
    s = summarize(rows)
    assert s["cheap"]["validator_pass_rate"] == 0.5 and s["strong"]["validator_pass_rate"] == 1.0
    assert s["strong"]["avg_cost_usd"] > s["cheap"]["avg_cost_usd"]
    sheet, key = rating_sheet(rows)
    assert "cheap" not in sheet and "strong" not in sheet and len(key) == 4  # blind
    assert {v["model"] for v in key.values()} == {"cheap", "strong"}


# ---------- admin API ----------
def test_admin_routes_and_prompts(client, admin, auth):
    A = "/api/v1/admin/ai"
    assert client.get(f"{A}/routes", headers=auth).status_code == 403
    routes = client.get(f"{A}/routes", headers=admin).json()
    assert routes[0]["tier"] == "default" and routes[0]["verified_at"] is None
    r = client.patch(f"{A}/routes/default", headers=admin, json={"input_price_per_million": 0.3, "model_id": "other"}).json()
    assert r["input_price_per_million"] == 0.3 and r["model_id"] == "other"
    assert client.patch(f"{A}/routes/nope", headers=admin, json={}).status_code == 404
    assert client.post(f"{A}/prompts/base_system", headers=admin, json={"content": "x" * 60}).json()["version"] == 1
    assert client.post(f"{A}/prompts/base_system", headers=admin, json={"content": "y" * 60}).json()["version"] == 2
    vs = client.get(f"{A}/prompts/base_system", headers=admin).json()
    assert [v["is_active"] for v in vs] == [False, True]
    assert client.get(f"{A}/usage", headers=admin).json() == []


def test_admin_check_models_and_ask_stream(client, admin):
    from app.main import app
    from app.services.ai.factory import get_llm
    A = "/api/v1/admin/ai"
    assert client.post(f"{A}/check-models", headers=admin).status_code == 503  # no key configured

    class L(FakeLLM):
        def list_models(self):
            return ["gemini-3.1-flash-lite-preview"]

    llm = L([GOOD])
    app.dependency_overrides[get_llm] = lambda: llm
    client.get(f"{A}/routes", headers=admin)
    assert client.post(f"{A}/check-models", headers=admin).json()["routes"] == {"default": True}
    assert client.get(f"{A}/routes", headers=admin).json()[0]["verified_at"] is not None
    assert client.post(f"{A}/ask", headers=admin, json={"question": "career?"}).status_code == 404  # needs a profile
    client.post("/api/v1/birth-profiles", headers=admin, json={
        "name": "A", "date_of_birth": "1990-05-15", "time_of_birth": "10:30:00", "place_name": "Pune",
        "latitude": 18.5204, "longitude": 73.8567, "timezone": "Asia/Kolkata"})
    r = client.post(f"{A}/ask", headers=admin, json={"question": "Will my career improve?"})
    evs = [json.loads(l[6:]) for l in r.text.splitlines() if l.startswith("data: ")]
    assert "".join(e["text"] for e in evs if e["type"] == "delta") == GOOD
    done = evs[-1]
    assert done["type"] == "done" and done["status"] == "ok" and done["billable"] and done["cost_usd"] > 0
    assert client.get(f"{A}/usage", headers=admin).json()[0]["calls"] == 1
