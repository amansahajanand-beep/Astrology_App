import uuid
from datetime import datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    size: int


class _ORM(BaseModel):
    model_config = {"from_attributes": True}


class SourceIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    traditional_author: str | None = None
    edition: str | None = Field(default=None, max_length=300)
    language: str = Field(default="en", max_length=10)
    tradition: str = Field(default="parashari", max_length=40)
    notes: str | None = None


class LicenseIn(BaseModel):
    license_status: Literal["unverified", "permitted", "public_domain_verified", "restricted", "rejected"]
    license_basis: str | None = None
    license_evidence_ref: str | None = Field(default=None, max_length=500)


class SourceOut(_ORM):
    id: uuid.UUID
    title: str
    traditional_author: str | None
    edition: str | None
    language: str
    tradition: str
    notes: str | None
    license_status: str
    license_basis: str | None
    license_evidence_ref: str | None
    license_verified_at: datetime | None


class DocumentOut(_ORM):
    id: uuid.UUID
    source_id: uuid.UUID
    title: str
    filename: str
    language: str
    char_count: int
    default_topic: str | None
    created_at: datetime


class IngestOut(BaseModel):
    document: DocumentOut
    chunk_count: int


class ChunkOut(_ORM):
    id: uuid.UUID
    document_id: uuid.UUID
    source_id: uuid.UUID
    ordinal: int
    section_heading: str | None
    text: str
    topic: str
    tags: dict
    language: str
    tradition: str
    source_reference: str | None
    interpretation: str | None
    applicability_conditions: str | None
    review_status: str
    version: int


class ChunkPatch(BaseModel):
    text: str | None = Field(default=None, min_length=1)
    topic: str | None = None
    tags: dict | None = None
    source_reference: str | None = Field(default=None, max_length=300)
    interpretation: str | None = None
    applicability_conditions: str | None = None


class ReviewIn(BaseModel):
    status: Literal["pending", "approved", "rejected", "disputed"]
    notes: str | None = None


class ReviewOut(_ORM):
    chunk_version: int
    reviewer_id: uuid.UUID
    from_status: str
    to_status: str
    notes: str | None
    created_at: datetime


class ConflictIn(BaseModel):
    chunk_a_id: uuid.UUID
    chunk_b_id: uuid.UUID
    description: str = Field(min_length=5)


class ConflictResolveIn(BaseModel):
    resolution: str = Field(min_length=5)


class ConflictOut(_ORM):
    id: uuid.UUID
    chunk_a_id: uuid.UUID
    chunk_b_id: uuid.UUID
    description: str
    status: str
    resolution: str | None
    created_at: datetime
