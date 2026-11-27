"""Entity, Relationship, Ingestion, Evidence, Provenance, and Audit schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import (
    AuditDecision,
    BatchStatus,
    EntityType,
    EvidenceSourceType,
    RelationshipType,
)


class EntityRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_id: UUID
    entity_type: EntityType
    canonical_key: str
    display_label: str
    attributes: dict[str, Any]
    first_seen_at: datetime | None
    last_seen_at: datetime | None
    created_at: datetime


class IngestionBatchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_id: UUID
    source_name: str
    batch_label: str
    status: BatchStatus
    record_count: int
    created_at: datetime


class SourceRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_id: UUID
    batch_id: UUID
    external_record_id: str
    source_type: EvidenceSourceType
    content_sha256: str = Field(min_length=64, max_length=64)
    received_at: datetime


class EvidenceRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_id: UUID
    source_record_id: UUID | None
    evidence_code: str
    source_type: EvidenceSourceType
    source_agency: str
    occurred_at: datetime
    raw_payload: dict[str, Any]
    canonical_sha256: str = Field(min_length=64, max_length=64)
    ingested_at: datetime


class RelationshipRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_id: UUID
    source_entity_id: UUID
    target_entity_id: UUID
    evidence_id: UUID
    relation_type: RelationshipType
    label: str
    weight: float = Field(ge=0.0, le=1.0)
    occurred_at: datetime
    attributes: dict[str, Any]


class ProvenanceBlockRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_id: UUID
    block_index: int = Field(ge=0)
    evidence_id: UUID
    record_hash: str = Field(min_length=64, max_length=64)
    prev_block_hash: str = Field(min_length=64, max_length=64)
    block_hash: str = Field(min_length=64, max_length=64)
    anchored_at: datetime


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    audit_code: str
    user_id: UUID | None
    case_id: UUID | None
    case_code_requested: str
    action: str
    resource: str
    query_summary: str
    decision: AuditDecision
    decision_reason: str
    entry_hash: str = Field(min_length=64, max_length=64)
    created_at: datetime
