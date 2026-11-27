"""Case-scoped repository for InvestigationReport snapshots and bounded bulk loading."""

import threading
import time
from collections.abc import Callable
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.entity import Entity
from app.models.entity_resolution import EntityResolutionCandidate
from app.models.evidence import EvidenceRecord
from app.models.provenance import ProvenanceBlock
from app.models.relationship import Relationship
from app.models.report import InvestigationReport

_SQLITE_REPORT_LOCK = threading.Lock()


class ReportRepository:
    """Strictly case-scoped persistence operations for investigation reports."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_by_case(
        self,
        case_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[InvestigationReport]:
        stmt = (
            select(InvestigationReport)
            .where(InvestigationReport.case_id == case_id)
            .order_by(InvestigationReport.report_version.desc(), InvestigationReport.generated_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

    def get_by_id_in_case(self, case_id: UUID, report_id: UUID) -> InvestigationReport | None:
        stmt = select(InvestigationReport).where(
            InvestigationReport.case_id == case_id,
            InvestigationReport.id == report_id,
        )
        return self.db.scalar(stmt)

    def create_versioned_report_concurrency_safe(
        self,
        *,
        case_id: UUID,
        builder: Callable[[int], InvestigationReport],
    ) -> InvestigationReport:
        """Persist an InvestigationReport with monotonic per-case report_version."""
        dialect_name = self.db.get_bind().dialect.name
        if dialect_name == "postgresql":
            self.db.execute(
                text("SELECT pg_advisory_xact_lock(9042, hashtext(CAST(:case_id AS text)))"),
                {"case_id": str(case_id)},
            )
            next_version = self._next_version_for_case(case_id)
            report = builder(next_version)
            self.db.add(report)
            self.db.flush()
            return report

        with _SQLITE_REPORT_LOCK:
            last_exc: Exception | None = None
            for attempt in range(8):
                next_version = self._next_version_for_case(case_id)
                report = builder(next_version)
                try:
                    with self.db.begin_nested():
                        self.db.add(report)
                        self.db.flush()
                    return report
                except IntegrityError as exc:
                    last_exc = exc
                    time.sleep(0.01 * (attempt + 1))
            assert last_exc is not None
            raise last_exc

    def _next_version_for_case(self, case_id: UUID) -> int:
        current_max = self.db.scalar(
            select(func.max(InvestigationReport.report_version)).where(
                InvestigationReport.case_id == case_id
            )
        )
        return int(current_max or 0) + 1

    def count_case_records(self, case_id: UUID) -> dict[str, int]:
        """Execute single-scalar counts strictly scoped to case_id."""
        entity_count = int(
            self.db.scalar(select(func.count(Entity.id)).where(Entity.case_id == case_id)) or 0
        )
        rel_count = int(
            self.db.scalar(select(func.count(Relationship.id)).where(Relationship.case_id == case_id))
            or 0
        )
        evidence_count = int(
            self.db.scalar(
                select(func.count(EvidenceRecord.id)).where(EvidenceRecord.case_id == case_id)
            )
            or 0
        )
        block_count = int(
            self.db.scalar(
                select(func.count(ProvenanceBlock.id)).where(ProvenanceBlock.case_id == case_id)
            )
            or 0
        )
        return {
            "entities": entity_count,
            "relationships": rel_count,
            "evidence": evidence_count,
            "provenance_blocks": block_count,
        }

    def list_bounded_entities(self, case_id: UUID, *, limit: int) -> list[Entity]:
        stmt = (
            select(Entity)
            .where(Entity.case_id == case_id)
            .order_by(Entity.entity_type.asc(), Entity.display_label.asc())
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

    def list_bounded_evidence_with_blocks(
        self,
        case_id: UUID,
        *,
        limit: int,
    ) -> list[tuple[EvidenceRecord, ProvenanceBlock | None]]:
        stmt = (
            select(EvidenceRecord, ProvenanceBlock)
            .outerjoin(
                ProvenanceBlock,
                (EvidenceRecord.id == ProvenanceBlock.evidence_id)
                & (EvidenceRecord.case_id == ProvenanceBlock.case_id),
            )
            .where(EvidenceRecord.case_id == case_id)
            .order_by(EvidenceRecord.occurred_at.asc(), EvidenceRecord.evidence_code.asc())
            .limit(limit)
        )
        return [(row[0], row[1]) for row in self.db.execute(stmt).all()]

    def list_case_resolution_candidates(
        self,
        case_id: UUID,
        *,
        limit: int,
    ) -> list[EntityResolutionCandidate]:
        stmt = (
            select(EntityResolutionCandidate)
            .where(EntityResolutionCandidate.case_id == case_id)
            .order_by(EntityResolutionCandidate.similarity_score.desc())
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())
