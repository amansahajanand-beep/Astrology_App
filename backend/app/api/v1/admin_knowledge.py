import uuid

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin, require_permission
from app.core.database import get_db
from app.models import (KnowledgeChunk, KnowledgeConflict, KnowledgeDocument, KnowledgeReview,
                        KnowledgeSource, User)
from app.schemas.knowledge import (ChunkOut, ChunkPatch, ConflictIn, ConflictOut, ConflictResolveIn,
                                   DocumentOut, IngestOut, LicenseIn, Page, ReviewIn, ReviewOut,
                                   SourceIn, SourceOut)
from app.services.knowledge import service as svc
from app.services.knowledge.extraction import MAX_BYTES
from app.services.knowledge.taxonomy import TOPICS

router = APIRouter(prefix="/admin/knowledge", tags=["admin-knowledge"])


def _page(db: Session, q, page: int, size: int, model_out):
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.limit(size).offset((page - 1) * size)).all()
    return {"items": [model_out.model_validate(r) for r in rows], "total": total, "page": page, "size": size}


@router.get("/taxonomy")
def taxonomy(_: User = Depends(require_permission("knowledge.read"))):
    return {"topics": TOPICS, "review_statuses": list(svc.REVIEW_STATUSES),
            "license_statuses": list(svc.LICENSE_STATUSES)}


# ---- sources & licensing ----
@router.post("/sources", response_model=SourceOut, status_code=201)
def create_source(data: SourceIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    s = KnowledgeSource(**data.model_dump())
    db.add(s)
    svc.audit(db, admin, "source.create", "knowledge_source", s.id, title=data.title)
    db.commit()
    return s


@router.get("/sources", response_model=Page[SourceOut])
def list_sources(page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=200),
                 _: User = Depends(require_permission("knowledge.read")), db: Session = Depends(get_db)):
    return _page(db, select(KnowledgeSource).order_by(KnowledgeSource.title), page, size, SourceOut)


@router.post("/sources/{source_id}/license", response_model=SourceOut)
def set_license(source_id: uuid.UUID, data: LicenseIn, admin: User = Depends(require_admin),
                db: Session = Depends(get_db)):
    s = svc.get_or_404(db, KnowledgeSource, source_id, "Source")
    return svc.set_license(db, admin, s, data.license_status, data.license_basis, data.license_evidence_ref)


# ---- documents ----
@router.post("/sources/{source_id}/documents", response_model=IngestOut, status_code=201)
async def upload_document(source_id: uuid.UUID, file: UploadFile = File(...), title: str = Form(...),
                          language: str = Form("en"), default_topic: str | None = Form(None),
                          admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    s = svc.get_or_404(db, KnowledgeSource, source_id, "Source")
    data = await file.read(MAX_BYTES + 1)
    doc = svc.ingest_document(db, admin, s, file.filename or "upload", data, title, language, default_topic)
    n = db.scalar(select(func.count()).select_from(KnowledgeChunk).where(KnowledgeChunk.document_id == doc.id))
    return {"document": DocumentOut.model_validate(doc), "chunk_count": n}


# ---- chunks & review ----
@router.get("/chunks", response_model=Page[ChunkOut])
def list_chunks(review_status: str | None = None, topic: str | None = None, source_id: uuid.UUID | None = None,
                document_id: uuid.UUID | None = None, page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=200),
                _: User = Depends(require_permission("knowledge.read")), db: Session = Depends(get_db)):
    q = select(KnowledgeChunk)
    for col, val in ((KnowledgeChunk.review_status, review_status), (KnowledgeChunk.topic, topic),
                     (KnowledgeChunk.source_id, source_id), (KnowledgeChunk.document_id, document_id)):
        if val is not None:
            q = q.where(col == val)
    return _page(db, q.order_by(KnowledgeChunk.document_id, KnowledgeChunk.ordinal), page, size, ChunkOut)


@router.get("/chunks/{chunk_id}", response_model=ChunkOut)
def get_chunk(chunk_id: uuid.UUID, _: User = Depends(require_permission("knowledge.read")), db: Session = Depends(get_db)):
    return svc.get_or_404(db, KnowledgeChunk, chunk_id, "Chunk")


@router.patch("/chunks/{chunk_id}", response_model=ChunkOut)
def patch_chunk(chunk_id: uuid.UUID, data: ChunkPatch, admin: User = Depends(require_admin),
                db: Session = Depends(get_db)):
    c = svc.get_or_404(db, KnowledgeChunk, chunk_id, "Chunk")
    return svc.edit_chunk(db, admin, c, data.model_dump(exclude_unset=True))


@router.post("/chunks/{chunk_id}/review", response_model=ChunkOut)
def review(chunk_id: uuid.UUID, data: ReviewIn, admin: User = Depends(require_permission("knowledge.review")), db: Session = Depends(get_db)):
    c = svc.get_or_404(db, KnowledgeChunk, chunk_id, "Chunk")
    return svc.review_chunk(db, admin, c, data.status, data.notes)


@router.get("/chunks/{chunk_id}/reviews", response_model=list[ReviewOut])
def review_history(chunk_id: uuid.UUID, _: User = Depends(require_permission("knowledge.read")), db: Session = Depends(get_db)):
    return db.scalars(select(KnowledgeReview).where(KnowledgeReview.chunk_id == chunk_id)
                      .order_by(KnowledgeReview.created_at)).all()


# ---- conflicts ----
@router.post("/conflicts", response_model=ConflictOut, status_code=201)
def create_conflict(data: ConflictIn, admin: User = Depends(require_permission("knowledge.review")), db: Session = Depends(get_db)):
    a = svc.get_or_404(db, KnowledgeChunk, data.chunk_a_id, "Chunk A")
    b = svc.get_or_404(db, KnowledgeChunk, data.chunk_b_id, "Chunk B")
    return svc.create_conflict(db, admin, a, b, data.description)


@router.get("/conflicts", response_model=Page[ConflictOut])
def list_conflicts(status: str | None = None, page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=200),
                   _: User = Depends(require_permission("knowledge.read")), db: Session = Depends(get_db)):
    q = select(KnowledgeConflict)
    if status:
        q = q.where(KnowledgeConflict.status == status)
    return _page(db, q.order_by(KnowledgeConflict.created_at), page, size, ConflictOut)


@router.post("/conflicts/{conflict_id}/resolve", response_model=ConflictOut)
def resolve(conflict_id: uuid.UUID, data: ConflictResolveIn, admin: User = Depends(require_permission("knowledge.review")),
            db: Session = Depends(get_db)):
    c = svc.get_or_404(db, KnowledgeConflict, conflict_id, "Conflict")
    return svc.resolve_conflict(db, admin, c, data.resolution)


@router.get("/stats")
def stats(_: User = Depends(require_permission("knowledge.read")), db: Session = Depends(get_db)):
    rows = db.execute(select(KnowledgeChunk.review_status, func.count()).group_by(KnowledgeChunk.review_status)).all()
    return {"chunks_by_status": {s: n for s, n in rows}}
