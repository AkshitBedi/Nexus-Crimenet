"""Strictly case-scoped repositories for investigative data."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.enums import EntityType, RelationshipType
from app.models.entity import Entity
from app.models.evidence import EvidenceRecord
from app.models.provenance import ProvenanceBlock
from app.models.relationship import Relationship


class EntityRepository:
    """Case-scoped access to Entity records."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_by_case(
        self,
        case_id: UUID,
        *,
        query: str | None = None,
        entity_type: EntityType | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Entity]:
        stmt = select(Entity).where(Entity.case_id == case_id)
        if entity_type is not None:
            stmt = stmt.where(Entity.entity_type == entity_type)
        if query:
            pattern = f"%{query.strip()}%"
            stmt = stmt.where(
                Entity.display_label.ilike(pattern) | Entity.canonical_key.ilike(pattern)
            )
        stmt = stmt.order_by(Entity.display_label.asc()).offset(offset).limit(limit)
        return list(self.db.scalars(stmt).all())

    def list_all_for_case(
        self,
        case_id: UUID,
        *,
        entity_types: set[EntityType] | None = None,
    ) -> list[Entity]:
        stmt = select(Entity).where(Entity.case_id == case_id)
        if entity_types:
            stmt = stmt.where(Entity.entity_type.in_(entity_types))
        stmt = stmt.order_by(Entity.canonical_key.asc())
        return list(self.db.scalars(stmt).all())

    def get_by_id_in_case(self, case_id: UUID, entity_id: UUID) -> Entity | None:
        stmt = select(Entity).where(Entity.case_id == case_id, Entity.id == entity_id)
        return self.db.scalar(stmt)


class RelationshipRepository:
    """Case-scoped access to individual dated Relationship observations."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_by_case(
        self,
        case_id: UUID,
        *,
        limit: int = 200,
        offset: int = 0,
    ) -> list[Relationship]:
        stmt = (
            select(Relationship)
            .where(Relationship.case_id == case_id)
            .order_by(Relationship.occurred_at.asc())
            .offset(offset)
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

    def list_graph_observations(
        self,
        case_id: UUID,
        *,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
        relation_types: set[RelationshipType] | None = None,
    ) -> list[tuple[Relationship, EvidenceRecord, ProvenanceBlock | None]]:
        """Bulk-load dated observations joined with EvidenceRecord and ProvenanceBlock (no N+1)."""
        stmt = (
            select(Relationship, EvidenceRecord, ProvenanceBlock)
            .join(
                EvidenceRecord,
                (Relationship.evidence_id == EvidenceRecord.id)
                & (Relationship.case_id == EvidenceRecord.case_id),
            )
            .outerjoin(
                ProvenanceBlock,
                (EvidenceRecord.id == ProvenanceBlock.evidence_id)
                & (EvidenceRecord.case_id == ProvenanceBlock.case_id),
            )
            .where(Relationship.case_id == case_id)
        )
        if start_at is not None:
            stmt = stmt.where(Relationship.occurred_at >= start_at)
        if end_at is not None:
            stmt = stmt.where(Relationship.occurred_at <= end_at)
        if relation_types:
            stmt = stmt.where(Relationship.relation_type.in_(relation_types))

        stmt = stmt.order_by(Relationship.occurred_at.asc(), Relationship.id.asc())
        return [(row[0], row[1], row[2]) for row in self.db.execute(stmt).all()]


class EvidenceRepository:
    """Case-scoped access to EvidenceRecord rows."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_by_case(
        self,
        case_id: UUID,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[EvidenceRecord]:
        stmt = (
            select(EvidenceRecord)
            .where(EvidenceRecord.case_id == case_id)
            .order_by(EvidenceRecord.occurred_at.asc())
            .offset(offset)
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

    def get_by_code_in_case(self, case_id: UUID, evidence_code: str) -> EvidenceRecord | None:
        stmt = select(EvidenceRecord).where(
            EvidenceRecord.case_id == case_id,
            EvidenceRecord.evidence_code == evidence_code,
        )
        return self.db.scalar(stmt)
