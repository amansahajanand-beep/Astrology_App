import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.models import Astrologer, AstrologerPrompt, PersonaSettings, User
from app.schemas.persona import AstrologerIn, AstrologerPatch, AstrologerPublic, PromptIn
from app.services.knowledge.service import audit
from app.services.personas import service as svc

router = APIRouter(prefix="/admin/astrologers", tags=["admin-personas"])


def _full(db: Session, a: Astrologer) -> dict:
    st = db.get(PersonaSettings, a.id)
    out = AstrologerPublic.model_validate(a).model_dump()
    out |= {"is_active": a.is_active, "sort_order": a.sort_order,
            "preferred_topics": st.preferred_topics if st else [], "model_tier": st.model_tier if st else None,
            "instructions": svc.active_instructions(db, a.id)}
    return out


def _get(db: Session, id_: uuid.UUID) -> Astrologer:
    a = db.get(Astrologer, id_)
    if not a:
        raise HTTPException(404, "Astrologer not found")
    return a


@router.get("")
def list_all(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [_full(db, a) for a in db.scalars(select(Astrologer).order_by(Astrologer.sort_order))]


@router.post("", status_code=201)
def create(data: AstrologerIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    svc.check_disclosure(data.ai_disclosure)
    svc.check_topics(data.preferred_topics)
    a = Astrologer(**data.model_dump(exclude={"instructions", "preferred_topics", "model_tier"}))
    db.add(a)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Slug already exists")
    db.add(PersonaSettings(astrologer_id=a.id, preferred_topics=data.preferred_topics, model_tier=data.model_tier))
    svc.add_prompt_version(db, a.id, data.instructions, admin.id)
    audit(db, admin, "persona.create", "astrologer", a.id, slug=a.slug)
    db.commit()
    return _full(db, a)


@router.patch("/{astrologer_id}")
def update(astrologer_id: uuid.UUID, data: AstrologerPatch, admin: User = Depends(require_admin),
           db: Session = Depends(get_db)):
    a = _get(db, astrologer_id)
    ch = data.model_dump(exclude_unset=True)
    if "ai_disclosure" in ch:
        svc.check_disclosure(ch["ai_disclosure"])
    if "preferred_topics" in ch:
        svc.check_topics(ch["preferred_topics"])
    st = db.get(PersonaSettings, a.id) or PersonaSettings(astrologer_id=a.id, preferred_topics=[])
    db.add(st)
    old = {k: getattr(a, k) for k in ("price_per_minute_paise", "is_active", "status") if k in ch}
    for k, v in ch.items():
        if k in ("preferred_topics", "model_tier"):
            setattr(st, k, v)
        elif v is not None or k == "avatar_url":
            setattr(a, k, v)
    if old:
        audit(db, admin, "persona.update", "astrologer", a.id, old=old, new={k: ch[k] for k in old})
    db.commit()
    return _full(db, a)


@router.get("/{astrologer_id}/prompts")
def prompts(astrologer_id: uuid.UUID, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    _get(db, astrologer_id)
    rows = db.scalars(select(AstrologerPrompt).where(AstrologerPrompt.astrologer_id == astrologer_id)
                      .order_by(AstrologerPrompt.version)).all()
    return [{"version": r.version, "is_active": r.is_active, "instructions": r.instructions,
             "created_at": r.created_at} for r in rows]


@router.post("/{astrologer_id}/prompts", status_code=201)
def new_prompt(astrologer_id: uuid.UUID, data: PromptIn, admin: User = Depends(require_admin),
               db: Session = Depends(get_db)):
    a = _get(db, astrologer_id)
    v = svc.add_prompt_version(db, a.id, data.instructions, admin.id)
    audit(db, admin, "persona.prompt", "astrologer", a.id, version=v)
    db.commit()
    return {"version": v}


@router.post("/{astrologer_id}/prompts/{version}/activate")
def rollback(astrologer_id: uuid.UUID, version: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(AstrologerPrompt).where(AstrologerPrompt.astrologer_id == astrologer_id)).all()
    target = next((r for r in rows if r.version == version), None)
    if not target:
        raise HTTPException(404, "Prompt version not found")
    for r in rows:
        r.is_active = r.version == version
    audit(db, admin, "persona.prompt.activate", "astrologer", astrologer_id, version=version)
    db.commit()
    return {"active_version": version}
