"""Tests verifying SQLAlchemy 2 models, constraints, and case-consistency invariants."""

import hashlib
from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.enums import (
    AccessLevel,
    AuditDecision,
    BatchStatus,
    EntityType,
    EvidenceSourceType,
    RelationshipType,
    UserRole,
)
from app.models import (
    AuditLog,
    Case,
    CaseAssignment,
    Entity,
    EvidenceRecord,
    IngestionBatch,
    ProvenanceBlock,
    Relationship,
    SourceRecord,
    User,
)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_all_entities_and_case_consistency_constraints(db_session: Session) -> None:
    now = datetime.now(UTC)

    user = User(
        username="analyst_007",
        full_name="Synthetic Crime Analyst",
        password_hash="not-for-login-placeholder",
        role=UserRole.ANALYST,
    )
    case_a = Case(case_code="FIR-402", title="Case A", is_synthetic_demo=True)
    case_b = Case(case_code="FIR-999", title="Case B", is_synthetic_demo=True)
    db_session.add_all([user, case_a, case_b])
    db_session.flush()

    assignment = CaseAssignment(
        user_id=user.id,
        case_id=case_a.id,
        access_level=AccessLevel.ANALYZE,
        granted_by=user.id,
    )
    batch = IngestionBatch(
        case_id=case_a.id,
        source_name="synthetic_cdr_feed",
        batch_label="batch-001",
        status=BatchStatus.COMPLETED,
        record_count=1,
        created_by=user.id,
    )
    db_session.add_all([assignment, batch])
    db_session.flush()

    src_rec = SourceRecord(
        case_id=case_a.id,
        batch_id=batch.id,
        external_record_id="CDR-1827",
        source_type=EvidenceSourceType.CDR,
        raw_content={"caller": "P01", "callee": "P02"},
        content_sha256=_sha256("CDR-1827"),
    )
    db_session.add(src_rec)
    db_session.flush()

    ev_a = EvidenceRecord(
        case_id=case_a.id,
        source_record_id=src_rec.id,
        evidence_code="CDR-1827",
        source_type=EvidenceSourceType.CDR,
        source_agency="Synthetic Telecom",
        occurred_at=now,
        raw_payload={"caller": "P01", "callee": "P02"},
        canonical_sha256=_sha256("ev-a"),
    )
    ent_a1 = Entity(
        case_id=case_a.id,
        entity_type=EntityType.PERSON,
        canonical_key="person:arjun_mehta",
        display_label="Arjun Mehta",
    )
    ent_a2 = Entity(
        case_id=case_a.id,
        entity_type=EntityType.PERSON,
        canonical_key="person:bilal_khan",
        display_label="Bilal Khan",
    )
    ent_b1 = Entity(
        case_id=case_b.id,
        entity_type=EntityType.PERSON,
        canonical_key="person:external_subject",
        display_label="External Subject",
    )
    db_session.add_all([ev_a, ent_a1, ent_a2, ent_b1])
    db_session.flush()

    # Valid relationship & provenance block within case_a
    rel = Relationship(
        case_id=case_a.id,
        source_entity_id=ent_a1.id,
        target_entity_id=ent_a2.id,
        evidence_id=ev_a.id,
        relation_type=RelationshipType.CDR_CALL,
        label="Outbound CDR Call",
        weight=0.9,
        occurred_at=now,
    )
    block = ProvenanceBlock(
        case_id=case_a.id,
        block_index=0,
        evidence_id=ev_a.id,
        record_hash=ev_a.canonical_sha256,
        prev_block_hash="0" * 64,
        block_hash=_sha256("block-0"),
    )
    audit = AuditLog(
        audit_code="AUD-0001",
        user_id=user.id,
        case_id=None,
        case_code_requested="FIR-999",
        action="QUERY_GRAPH",
        resource="/api/v1/cases/FIR-999/graph",
        query_summary="Attempted query on unassigned case",
        decision=AuditDecision.DENIED,
        decision_reason="No active CaseAssignment for FIR-999",
        entry_hash=_sha256("AUD-0001"),
    )
    db_session.add_all([rel, block, audit])
    db_session.commit()

    # Cross-case relationship MUST be rejected by composite FK constraint
    cross_case_rel = Relationship(
        case_id=case_a.id,
        source_entity_id=ent_a1.id,
        target_entity_id=ent_b1.id,  # belongs to case_b!
        evidence_id=ev_a.id,
        relation_type=RelationshipType.CDR_CALL,
        label="Illegal cross-case edge",
        weight=0.5,
        occurred_at=now,
    )
    db_session.add(cross_case_rel)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    # Self-loop relationship MUST be rejected by CheckConstraint
    self_loop = Relationship(
        case_id=case_a.id,
        source_entity_id=ent_a1.id,
        target_entity_id=ent_a1.id,
        evidence_id=ev_a.id,
        relation_type=RelationshipType.CDR_CALL,
        label="Self loop",
        weight=0.5,
        occurred_at=now,
    )
    db_session.add(self_loop)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
