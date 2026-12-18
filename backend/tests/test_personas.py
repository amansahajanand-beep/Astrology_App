import json

import pytest

from app.models import Astrologer, AuditLog, PersonaSettings
from app.services.ai.orchestrator import AskRequest, answer
from app.services.personas.seed import PERSONAS, seed_personas
from app.services.personas.service import DEFAULT_DISCLOSURE, request_fields
from tests.test_ai import BIRTH, CHART, GOOD, FakeLLM

P, A = "/api/v1/astrologers", "/api/v1/admin/astrologers"


@pytest.fixture
def seeded(client):
    with client.Session() as s:
        assert seed_personas(s) == 5 and seed_personas(s) == 0  # idempotent
    return client


def test_marketplace_public_and_safe(seeded):
    r = seeded.get(P)  # no auth needed
    assert r.status_code == 200
    items = r.json()
    assert [a["name"] for a in items] == ["Acharya Rahul", "Acharya Meera", "Acharya Dev", "Acharya Priya", "Acharya Vedant"]
    for a in items:
        assert a["is_ai"] is True and "AI" in a["ai_disclosure"] and a["languages"] and a["specializations"]
        assert a["price_per_minute_inr"] == a["price_per_minute_paise"] / 100 > 0
        assert "instructions" not in a and "preferred_topics" not in a and "model_tier" not in a
    one = seeded.get(f"{P}/acharya-rahul").json()
    assert one["name"] == "Acharya Rahul" and not {"instructions", "preferred_topics", "model_tier"} & set(one)
    assert [a["slug"] for a in seeded.get(f"{P}?specialization=career").json()] == ["acharya-rahul"]
    assert seeded.get(f"{P}/nobody").status_code == 404


def test_every_seed_persona_is_valid():
    from app.services.personas.service import check_instructions, check_topics
    for p in PERSONAS:
        check_instructions(p["inst"]); check_topics(p["topics"])
        assert p["price"] > 0 and not p["inst"].lower().count("guarantee")


def test_disabled_and_offline_status(seeded, admin):
    rahul = next(a for a in seeded.get(A, headers=admin).json() if a["slug"] == "acharya-rahul")
    assert seeded.patch(f"{A}/{rahul['id']}", headers=admin, json={"status": "offline"}).json()["status"] == "offline"
    assert next(a for a in seeded.get(P).json() if a["slug"] == "acharya-rahul")["status"] == "offline"
    seeded.patch(f"{A}/{rahul['id']}", headers=admin, json={"is_active": False})
    assert "acharya-rahul" not in [a["slug"] for a in seeded.get(P).json()]
    assert seeded.get(f"{P}/acharya-rahul").status_code == 404


def test_admin_requires_role(seeded, auth):
    assert seeded.get(A, headers=auth).status_code == 403
    assert seeded.get(A).status_code == 401


NEW = {"slug": "acharya-test", "name": "Acharya Test", "title": "Testing", "description": "A test persona for checks.",
       "specializations": ["Testing"], "languages": ["en"], "intro": "Namaste, I am an AI astrologer.",
       "ai_disclosure": DEFAULT_DISCLOSURE, "price_per_minute_paise": 1500,
       "instructions": "Focus: testing. Tone: calm and clear. Use only the chart facts.", "preferred_topics": ["career"]}


def test_create_validations(client, admin):
    assert client.post(A, headers=admin, json=NEW).status_code == 201
    assert client.post(A, headers=admin, json=NEW).status_code == 409  # duplicate slug
    base = {**NEW, "slug": "acharya-x2"}
    assert client.post(A, headers=admin, json={**base, "ai_disclosure": "I am a wise astrologer with lots of experience."}).status_code == 422
    assert client.post(A, headers=admin, json={**base, "instructions": "You are a human astrologer with 20 years of experience helping people."}).status_code == 422
    assert client.post(A, headers=admin, json={**base, "instructions": "Focus: testing. Tell users to recharge now for premium report access."}).status_code == 422
    assert client.post(A, headers=admin, json={**base, "preferred_topics": ["bogus"]}).status_code == 422
    assert client.post(A, headers=admin, json={**base, "price_per_minute_paise": -5}).status_code == 422
    assert client.post(A, headers=admin, json={**base, "slug": "Bad Slug"}).status_code == 422


def test_price_change_audited_and_prompt_versions(seeded, admin):
    a = seeded.get(A, headers=admin).json()[0]
    r = seeded.patch(f"{A}/{a['id']}", headers=admin, json={"price_per_minute_paise": 4200})
    assert r.json()["price_per_minute_paise"] == 4200 and r.json()["price_per_minute_inr"] == 42
    with seeded.Session() as s:
        log = s.query(AuditLog).filter_by(action="persona.update").one()
        assert log.details["old"]["price_per_minute_paise"] == 3000 and log.details["new"]["price_per_minute_paise"] == 4200
    assert seeded.post(f"{A}/{a['id']}/prompts", headers=admin, json={"instructions": "I am a human with years of experience, trust me completely."}).status_code == 422
    assert seeded.post(f"{A}/{a['id']}/prompts", headers=admin, json={"instructions": "Focus: careers. Be brief and practical in every reply."}).json()["version"] == 2
    vs = seeded.get(f"{A}/{a['id']}/prompts", headers=admin).json()
    assert [v["is_active"] for v in vs] == [False, True]
    assert seeded.post(f"{A}/{a['id']}/prompts/1/activate", headers=admin).json()["active_version"] == 1
    assert [v["is_active"] for v in seeded.get(f"{A}/{a['id']}/prompts", headers=admin).json()] == [True, False]
    assert seeded.post(f"{A}/{a['id']}/prompts/9/activate", headers=admin).status_code == 404
    # model tier can be set and cleared
    assert seeded.patch(f"{A}/{a['id']}", headers=admin, json={"model_tier": "escalation"}).json()["model_tier"] == "escalation"
    assert seeded.patch(f"{A}/{a['id']}", headers=admin, json={"model_tier": None}).json()["model_tier"] is None


def test_persona_reaches_the_model_and_changes_retrieval_topics(seeded, client):
    from tests.test_ai import NOW
    with client.Session() as s:
        from app.services.ai import routing
        routing.seed_routes(s)
        meera = s.query(Astrologer).filter_by(slug="acharya-meera").one()
        fields = request_fields(s, meera)
        assert fields["persona_topics"] == ["marriage", "family"] and fields["persona_tier"] is None
        llm = FakeLLM([GOOD])
        answer(s, llm, None, AskRequest(question="Tell me about my chart", chart=CHART, birth_utc=BIRTH, now=NOW, **fields))
        sysmsg = llm.calls[0]["system"]
        assert "You are Acharya Meera, an AI astrologer" in sysmsg and "7th house" in sysmsg
        assert "Chart facts:" in sysmsg and "an AI, not a human" in sysmsg  # base safety rules still apply
        # a different persona yields different instructions over the same engine and chart
        rahul = request_fields(s, s.query(Astrologer).filter_by(slug="acharya-rahul").one())
        assert rahul["persona_instructions"] != fields["persona_instructions"]


def test_admin_ask_with_persona(seeded, admin):
    from app.main import app
    from app.services.ai.factory import get_llm
    llm = FakeLLM([GOOD])
    app.dependency_overrides[get_llm] = lambda: llm
    seeded.post("/api/v1/birth-profiles", headers=admin, json={
        "name": "A", "date_of_birth": "1990-05-15", "time_of_birth": "10:30:00", "place_name": "Pune",
        "latitude": 18.5204, "longitude": 73.8567, "timezone": "Asia/Kolkata"})
    body = {"question": "Will I marry soon?", "astrologer_slug": "acharya-meera"}
    r = seeded.post("/api/v1/admin/ai/ask", headers=admin, json=body)
    assert r.status_code == 200 and "Acharya Meera" in llm.calls[0]["system"]
    assert seeded.post("/api/v1/admin/ai/ask", headers=admin, json={**body, "astrologer_slug": "zzz"}).status_code == 404
