"""Concurrency-safe repository for PostgreSQL SHA-256 hash-chain provenance blocks."""

import threading
import time
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.provenance import compute_provenance_block_hash
from app.models.evidence import EvidenceRecord
from app.models.provenance import ProvenanceBlock

_SQLITE_APPEND_LOCK = threading.Lock()


class ProvenanceRepository:
    """Data access methods for tamper-evident SHA-256 provenance blocks."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_evidence_id(self, case_id: UUID, evidence_id: UUID) -> ProvenanceBlock | None:
        stmt = select(ProvenanceBlock).where(
            ProvenanceBlock.case_id == case_id,
            ProvenanceBlock.evidence_id == evidence_id,
        )
        return self.db.scalar(stmt)

    def list_chain_with_evidence(self) -> list[tuple[ProvenanceBlock, EvidenceRecord]]:
        """Load the full ordered provenance chain joined with evidence records."""
        stmt = (
            select(ProvenanceBlock, EvidenceRecord)
            .join(
                EvidenceRecord,
                (ProvenanceBlock.evidence_id == EvidenceRecord.id)
                & (ProvenanceBlock.case_id == EvidenceRecord.case_id),
            )
            .order_by(ProvenanceBlock.block_index.asc())
        )
        return [(row[0], row[1]) for row in self.db.execute(stmt).all()]

    def append_block_concurrency_safe(
        self,
        *,
        case_id: UUID,
        evidence_id: UUID,
        record_hash: str,
        anchored_at: datetime,
    ) -> ProvenanceBlock:
        """Append a chained ProvenanceBlock safely under concurrent writers.

        - On PostgreSQL: acquires transaction-scoped advisory lock `pg_advisory_xact_lock`
          to serialize tail block_index assignment and prev_block_hash linkage.
        - On SQLite / general dialects: coordinates via process lock + SAVEPOINT retries
          if a concurrent transaction races on unique `block_index`.
        """
        existing = self.get_by_evidence_id(case_id, evidence_id)
        if existing is not None:
            return existing

        dialect_name = self.db.get_bind().dialect.name
        if dialect_name == "postgresql":
            self.db.execute(text("SELECT pg_advisory_xact_lock(9042001)"))
            rechecked = self.get_by_evidence_id(case_id, evidence_id)
            if rechecked is not None:
                return rechecked
            return self._insert_next_block(
                case_id=case_id,
                evidence_id=evidence_id,
                record_hash=record_hash,
                anchored_at=anchored_at,
            )

        with _SQLITE_APPEND_LOCK:
            rechecked = self.get_by_evidence_id(case_id, evidence_id)
            if rechecked is not None:
                return rechecked
            last_exc: Exception | None = None
            for attempt in range(8):
                try:
                    with self.db.begin_nested():
                        return self._insert_next_block(
                            case_id=case_id,
                            evidence_id=evidence_id,
                            record_hash=record_hash,
                            anchored_at=anchored_at,
                        )
                except IntegrityError as exc:
                    last_exc = exc
                    time.sleep(0.01 * (attempt + 1))
            assert last_exc is not None
            raise last_exc

    def _insert_next_block(
        self,
        *,
        case_id: UUID,
        evidence_id: UUID,
        record_hash: str,
        anchored_at: datetime,
    ) -> ProvenanceBlock:
        tail = self.db.scalar(
            select(ProvenanceBlock).order_by(ProvenanceBlock.block_index.desc()).limit(1)
        )
        if tail is None:
            next_index = 0
            prev_hash = "0" * 64
        else:
            next_index = tail.block_index + 1
            prev_hash = tail.block_hash

        block_hash = compute_provenance_block_hash(
            block_index=next_index,
            case_id=str(case_id),
            evidence_id=str(evidence_id),
            record_hash=record_hash,
            prev_block_hash=prev_hash,
            anchored_at=anchored_at,
        )
        block = ProvenanceBlock(
            case_id=case_id,
            block_index=next_index,
            evidence_id=evidence_id,
            record_hash=record_hash,
            prev_block_hash=prev_hash,
            block_hash=block_hash,
            anchored_at=anchored_at,
        )
        self.db.add(block)
        self.db.flush()
        self.db.refresh(block)
        return block
