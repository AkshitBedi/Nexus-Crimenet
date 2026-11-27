"""Case-scoped repositories for ingestion batches, source records, entities, and resolution candidates."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.enums import EntityType, ResolutionCandidateStatus
from app.models import (
    Entity,
    EntityResolutionCandidate,
    EvidenceRecord,
    IngestionBatch,
    Relationship,
    SourceRecord,
)


class IngestionRepository:
    """Strictly case-scoped persistence methods for synthetic ingestion and entity resolution."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create_batch(self, batch: IngestionBatch) -> IngestionBatch:
        self.db.add(batch)
        self.db.flush()
        self.db.refresh(batch)
        return batch

    def get_source_record_by_external_id(
        self,
        case_id: UUID,
        external_record_id: str,
    ) -> SourceRecord | None:
        stmt = select(SourceRecord).where(
            SourceRecord.case_id == case_id,
            SourceRecord.external_record_id == external_record_id,
        )
        return self.db.scalar(stmt)

    def create_source_record(self, record: SourceRecord) -> SourceRecord:
        self.db.add(record)
        self.db.flush()
        self.db.refresh(record)
        return record

    def create_evidence_record(self, evidence: EvidenceRecord) -> EvidenceRecord:
        self.db.add(evidence)
        self.db.flush()
        self.db.refresh(evidence)
        return evidence

    def get_entity_by_canonical_key(self, case_id: UUID, canonical_key: str) -> Entity | None:
        stmt = select(Entity).where(
            Entity.case_id == case_id,
            Entity.canonical_key == canonical_key,
        )
        return self.db.scalar(stmt)

    def list_entities_by_type_in_case(self, case_id: UUID, entity_type: EntityType) -> list[Entity]:
        stmt = select(Entity).where(
            Entity.case_id == case_id,
            Entity.entity_type == entity_type,
        )
        return list(self.db.scalars(stmt).all())

    def upsert_exact_entity(
        self,
        *,
        case_id: UUID,
        entity_type: EntityType,
        canonical_key: str,
        display_label: str,
        attributes: dict,
        seen_at: datetime,
    ) -> tuple[Entity, bool]:
        existing = self.get_entity_by_canonical_key(case_id, canonical_key)
        if existing is not None:
            if existing.first_seen_at is None or seen_at < existing.first_seen_at:
                existing.first_seen_at = seen_at
            if existing.last_seen_at is None or seen_at > existing.last_seen_at:
                existing.last_seen_at = seen_at
            self.db.flush()
            return existing, False

        entity = Entity(
            case_id=case_id,
            entity_type=entity_type,
            canonical_key=canonical_key,
            display_label=display_label,
            attributes=attributes,
            first_seen_at=seen_at,
            last_seen_at=seen_at,
        )
        self.db.add(entity)
        self.db.flush()
        self.db.refresh(entity)
        return entity, True

    def create_relationship(self, rel: Relationship) -> Relationship:
        self.db.add(rel)
        self.db.flush()
        return rel

    def upsert_resolution_candidate(
        self,
        *,
        case_id: UUID,
        entity_a_id: UUID,
        entity_b_id: UUID,
        entity_type: EntityType,
        similarity_score: float,
        feature_breakdown: dict,
        explanation: str,
    ) -> tuple[EntityResolutionCandidate, bool]:
        # Order UUID pair canonically so (A, B) and (B, A) cannot duplicate
        src_id, cand_id = (entity_a_id, entity_b_id) if str(entity_a_id) <= str(entity_b_id) else (entity_b_id, entity_a_id)

        existing = self.db.scalar(
            select(EntityResolutionCandidate).where(
                EntityResolutionCandidate.case_id == case_id,
                EntityResolutionCandidate.source_entity_id == src_id,
                EntityResolutionCandidate.candidate_entity_id == cand_id,
            )
        )
        if existing is not None:
            return existing, False

        row = EntityResolutionCandidate(
            case_id=case_id,
            source_entity_id=src_id,
            candidate_entity_id=cand_id,
            entity_type=entity_type,
            similarity_score=similarity_score,
            feature_breakdown=feature_breakdown,
            explanation=explanation,
            status=ResolutionCandidateStatus.PENDING_REVIEW,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row, True

    def list_resolution_candidates(
        self,
        case_id: UUID,
        *,
        status: ResolutionCandidateStatus | None = None,
    ) -> list[EntityResolutionCandidate]:
        stmt = select(EntityResolutionCandidate).where(EntityResolutionCandidate.case_id == case_id)
        if status is not None:
            stmt = stmt.where(EntityResolutionCandidate.status == status)
        stmt = stmt.order_by(EntityResolutionCandidate.similarity_score.desc())
        return list(self.db.scalars(stmt).all())

    def get_resolution_candidate_in_case(
        self,
        case_id: UUID,
        candidate_id: UUID,
    ) -> EntityResolutionCandidate | None:
        stmt = select(EntityResolutionCandidate).where(
            EntityResolutionCandidate.case_id == case_id,
            EntityResolutionCandidate.id == candidate_id,
        )
        return self.db.scalar(stmt)
