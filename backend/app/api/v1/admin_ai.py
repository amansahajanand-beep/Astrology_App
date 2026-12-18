import json
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.services.knowledge.service import audit
from app.models import Astrologer, AiUsageEvent, BirthProfile, ModelRoute, PromptTemplate, User
from app.services.ai import routing
from app.services.ai.factory import get_llm, try_get_embedder
from app.services.ai.gemini import GeminiClient, LLMError
from app.services.ai.orchestrator import AskRequest, respond
from app.services.kundali.service import get_or_create_chart
from app.services.personas.service import request_fields

router = APIRouter(prefix="/admin/ai", tags=["admin-ai"])


class RoutePatch(BaseModel):
    model_id: str | None = Field(default=None, max_length=80)
    input_price_per_million: float | None = Field(default=None, ge=0)
    output_price_per_million: float | None = Field(default=None, ge=0)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_output_tokens: int | None = Field(default=None, ge=50, le=8192)
    enabled: bool | None = None


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    profile_id: uuid.UUID | None = None
    astrologer_slug: str | None = None


class PromptIn(BaseModel):
    content: str = Field(min_length=50)


def _route_out(r: ModelRoute) -> dict:
    return {"tier": r.tier, "model_id": r.model_id, "input_price_per_million": float(r.input_price_per_million),
            "output_price_per_million": float(r.output_price_per_million), "temperature": float(r.temperature),
            "max_output_tokens": r.max_output_tokens, "enabled": r.enabled, "verified_at": r.verified_at}


@router.get("/routes")
def list_routes(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    routing.seed_routes(db)
    return [_route_out(r) for r in db.scalars(select(ModelRoute).order_by(ModelRoute.tier))]


@router.patch("/routes/{tier}")
def patch_route(tier: str, data: RoutePatch, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    r = db.scalar(select(ModelRoute).where(ModelRoute.tier == tier))
    if not r:
        raise HTTPException(404, "Route not found")
    changes = data.model_dump(exclude_unset=True)
    before = {k: (float(getattr(r, k)) if k.endswith("million") or k == "temperature" else getattr(r, k)) for k in changes}
    for k, v in changes.items():
        setattr(r, k, v)
    if "model_id" in changes:
        r.verified_at = None  # a new model id must be re-verified
    audit(db, admin, "ai_route.update", "model_route", r.id, tier=tier, before=before, after=changes)
    db.commit()
    return _route_out(r)


@router.post("/check-models")
def check_models(_: User = Depends(require_admin), db: Session = Depends(get_db), llm: GeminiClient = Depends(get_llm)):
    """Ask Google which models this key can use and mark configured routes verified/unverified."""
    try:
        available = set(llm.list_models())
    except LLMError as e:
        raise HTTPException(502, str(e))
    return {"routes": routing.mark_verified(db, available), "available_count": len(available)}


@router.post("/ask")
def ask(data: AskIn, admin: User = Depends(require_admin), db: Session = Depends(get_db),
        llm: GeminiClient = Depends(get_llm)):
    """Admin test harness: stream a validated answer about the admin's own birth profile (SSE)."""
    q = select(BirthProfile).where(BirthProfile.user_id == admin.id, BirthProfile.deleted_at.is_(None))
    q = q.where(BirthProfile.id == data.profile_id) if data.profile_id else q.where(BirthProfile.is_default.is_(True))
    p = db.scalar(q)
    if not p:
        raise HTTPException(404, "Create a birth profile for this admin account first")
    chart = get_or_create_chart(db, p).chart
    persona = {}
    if data.astrologer_slug:
        a = db.scalar(select(Astrologer).where(Astrologer.slug == data.astrologer_slug))
        if not a:
            raise HTTPException(404, "Astrologer not found")
        persona = request_fields(db, a)
    req = AskRequest(question=data.question, chart=chart, birth_utc=p.birth_datetime_utc,
                     time_accuracy=p.time_accuracy, user_id=admin.id, **persona)
    embedder = try_get_embedder()

    def events():
        for ev in respond(db, llm, embedder, req):
            if ev["type"] == "done":
                r = ev["result"]
                ev = {"type": "done", "status": r.status, "billable": r.billable, "tier": r.tier, "model": r.model,
                      "attempts": r.attempts, "violations": r.violations, "sources": r.sources,
                      "input_tokens": r.input_tokens, "output_tokens": r.output_tokens, "cost_usd": round(r.cost_usd, 6)}
            yield f"data: {json.dumps(ev, default=str)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@router.get("/usage")
def usage(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.execute(select(AiUsageEvent.kind, AiUsageEvent.model, AiUsageEvent.purpose, func.count(),
                             func.sum(AiUsageEvent.input_tokens), func.sum(AiUsageEvent.output_tokens),
                             func.sum(AiUsageEvent.cost_usd)).group_by(AiUsageEvent.kind, AiUsageEvent.model,
                                                                       AiUsageEvent.purpose)).all()
    return [{"kind": k, "model": m, "purpose": p, "calls": n, "input_tokens": int(i or 0),
             "output_tokens": int(o or 0), "cost_usd": float(c or 0)} for k, m, p, n, i, o, c in rows]


@router.get("/prompts/{name}")
def prompt_versions(name: str, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(PromptTemplate).where(PromptTemplate.name == name).order_by(PromptTemplate.version)).all()
    return [{"version": r.version, "is_active": r.is_active, "content": r.content, "created_at": r.created_at} for r in rows]


@router.post("/prompts/{name}", status_code=201)
def new_prompt_version(name: str, data: PromptIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Create and activate a new prompt version (old versions are kept for audit/rollback)."""
    last = db.scalar(select(func.max(PromptTemplate.version)).where(PromptTemplate.name == name)) or 0
    for r in db.scalars(select(PromptTemplate).where(PromptTemplate.name == name, PromptTemplate.is_active.is_(True))):
        r.is_active = False
    db.add(PromptTemplate(name=name, version=last + 1, content=data.content, is_active=True, created_by=admin.id))
    db.commit()
    return {"name": name, "version": last + 1}
