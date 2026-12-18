import hashlib
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (AuditLog, KnowledgeChunk, KnowledgeConflict, KnowledgeDocument, KnowledgeReview,
                        KnowledgeSource, KnowledgeVersion, User)
from app.models.knowledge import LICENSE_USABLE
from app.services.knowledge.chunking import chunk_text
from app.services.knowledge.extraction import ExtractionError, extract_text
from app.services.knowledge.taxonomy import TOPICS, suggest_tags, suggest_topic

REVIEW_STATUSES = ("pending", "approved", "rejected", "disputed")
TRANSITIONS = {
    "pending": {"approved", "rejected", "disputed"},
    "approved": {"disputed", "rejected"},
    "rejected": {"pending"},
    "disputed": {"approved", "rejected"},
}
LICENSE_STATUSES = ("unverified", "permitted", "public_domain_verified", "restricted", "rejected")
CONTENT_FIELDS = ("text", "interpretation", "applicability_conditions", "source_reference", "topic", "tags")


def audit(db: Session, actor: User, action: str, entity: str, entity_id, **details) -> None:
    db.add(AuditLog(actor_id=actor.id, action=action, entity=entity, entity_id=str(entity_id), details=details))


def _sha(s: str | bytes) -> str:
    return hashlib.sha256(s if isinstance(s, bytes) else s.encode()).hexdigest()


def get_or_404(db: Session, model, id_: uuid.UUID, name: str):
    row = db.get(model, id_)
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{name} not found")
    return row


def set_license(db: Session, actor: User, source: KnowledgeSource, new_status: str,
                basis: str | None, evidence: str | None) -> KnowledgeSource:
    if new_status not in LICENSE_STATUSES:
        raise HTTPException(422, f"license_status must be one of {LICENSE_STATUSES}")
    if new_status in LICENSE_USABLE and not (basis and basis.strip() and evidence and evidence.strip()):
        raise HTTPException(422, "A usable license status requires both license_basis and license_evidence_ref")
    old = source.license_status
    source.license_status, source.license_basis, source.license_evidence_ref = new_status, basis, evidence
    source.license_verified_by, source.license_verified_at = actor.id, datetime.now(UTC)
    audit(db, actor, "source.license", "knowledge_source", source.id, old=old, new=new_status,
          basis=basis, evidence=evidence)
    db.commit()
    return source


def ingest_document(db: Session, actor: User, source: KnowledgeSource, filename: str, data: bytes,
                    title: str, language: str, default_topic: str | None) -> KnowledgeDocument:
    if source.license_status not in LICENSE_USABLE:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Source license status is '{source.license_status}'. Verify rights before ingesting.")
    if default_topic and default_topic not in TOPICS:
        raise HTTPException(422, f"default_topic must be one of {TOPICS}")
    try:
        text = extract_text(filename, data)
    except ExtractionError as e:
        raise HTTPException(422, str(e))
    chunks = chunk_text(text)
    if not chunks:
        raise HTTPException(422, "No text content found")
    doc = KnowledgeDocument(source_id=source.id, title=title, filename=filename[:300], language=language,
                            content_hash=_sha(data), char_count=len(text), default_topic=default_topic,
                            uploaded_by=actor.id)
    db.add(doc)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This file was already ingested for this source")
    for i, c in enumerate(chunks):
        db.add(KnowledgeChunk(
            document_id=doc.id, source_id=source.id, ordinal=i, section_heading=(c.heading or None) and c.heading[:300],
            text=c.text, topic=suggest_topic(f"{c.heading or ''} {c.text}", default_topic),
            tags=suggest_tags(c.text), language=language, tradition=source.tradition,
            content_hash=_sha(c.text)))
    audit(db, actor, "document.ingest", "knowledge_document", doc.id, chunks=len(chunks), filename=filename)
    db.commit()
    return doc


def review_chunk(db: Session, actor: User, chunk: KnowledgeChunk, to_status: str, notes: str | None) -> KnowledgeChunk:
    if to_status not in TRANSITIONS.get(chunk.review_status, set()):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Cannot move from '{chunk.review_status}' to '{to_status}'")
    if to_status in ("rejected", "disputed") and not (notes and notes.strip()):
        raise HTTPException(422, "Notes are required when rejecting or disputing")
    if to_status == "approved":
        src = db.get(KnowledgeSource, chunk.source_id)
        if src.license_status not in LICENSE_USABLE:
            raise HTTPException(status.HTTP_409_CONFLICT, "Source license is not verified; cannot approve")
    db.add(KnowledgeReview(chunk_id=chunk.id, chunk_version=chunk.version, reviewer_id=actor.id,
                           from_status=chunk.review_status, to_status=to_status, notes=notes))
    chunk.review_status = to_status
    db.commit()
    return chunk


def edit_chunk(db: Session, actor: User, chunk: KnowledgeChunk, changes: dict) -> KnowledgeChunk:
    if "topic" in changes and changes["topic"] not in TOPICS:
        raise HTTPException(422, f"topic must be one of {TOPICS}")
    changed = {k: v for k, v in changes.items() if k in CONTENT_FIELDS and getattr(chunk, k) != v}
    if not changed:
        return chunk
    db.add(KnowledgeVersion(chunk_id=chunk.id, version=chunk.version, changed_by=actor.id,
                            snapshot={f: getattr(chunk, f) for f in CONTENT_FIELDS} | {"review_status": chunk.review_status}))
    for k, v in changed.items():
        setattr(chunk, k, v)
    if "text" in changed:
        chunk.content_hash = _sha(chunk.text)
    chunk.version += 1
    if chunk.review_status in ("approved", "rejected"):
        # Edited content was not what the reviewer saw: it must be reviewed again.
        db.add(KnowledgeReview(chunk_id=chunk.id, chunk_version=chunk.version, reviewer_id=actor.id,
                               from_status=chunk.review_status, to_status="pending",
                               notes="Auto-reset: content edited"))
        chunk.review_status = "pending"
    audit(db, actor, "chunk.edit", "knowledge_chunk", chunk.id, fields=sorted(changed), version=chunk.version)
    db.commit()
    return chunk


def create_conflict(db: Session, actor: User, a: KnowledgeChunk, b: KnowledgeChunk, description: str) -> KnowledgeConflict:
    if a.id == b.id:
        raise HTTPException(422, "A conflict needs two different chunks")
    c = KnowledgeConflict(chunk_a_id=a.id, chunk_b_id=b.id, description=description, created_by=actor.id)
    db.add(c)
    for ch in (a, b):  # both stay in the store but are excluded from retrieval until a human decides
        if ch.review_status == "approved":
            db.add(KnowledgeReview(chunk_id=ch.id, chunk_version=ch.version, reviewer_id=actor.id,
                                   from_status="approved", to_status="disputed",
                                   notes=f"Conflict raised: {description[:200]}"))
            ch.review_status = "disputed"
    audit(db, actor, "conflict.create", "knowledge_conflict", c.id, chunks=[str(a.id), str(b.id)])
    db.commit()
    return c


def resolve_conflict(db: Session, actor: User, c: KnowledgeConflict, resolution: str) -> KnowledgeConflict:
    if c.status == "resolved":
        raise HTTPException(status.HTTP_409_CONFLICT, "Conflict already resolved")
    c.status, c.resolution, c.resolved_by = "resolved", resolution, actor.id
    audit(db, actor, "conflict.resolve", "knowledge_conflict", c.id)
    db.commit()
    return c


def approved_chunks_query():
    """The only chunks retrieval (Phase 5) may ever use."""
    return select(KnowledgeChunk).where(KnowledgeChunk.review_status == "approved")
