"""PostgreSQL 16 concurrency & tamper-evidence tests for SHA-256 hash-chain provenance."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.domain.enums import EvidenceSourceType
from app.domain.provenance import hash_canonical_payload
from app.models import AuditLog, Case, EvidenceRecord, ProvenanceBlock
from app.services.provenance_service import ProvenanceService
from tests.conftest import login_as

pytestmark = pytest.mark.postgres


def test_pg_concurrent_provenance_anchoring_produces_contiguous_chain(
    pg_engine: Engine,
    pg_db_session: Session,
) -> None:
    """Stress-test real PostgreSQL pg_advisory_xact_lock across concurrent writer threads."""
    case = Case(case_code="PG-CONC-1", title="PG Concurrency Case", is_synthetic_demo=True)
    pg_db_session.add(case)
    pg_db_session.flush()

    now = datetime.now(UTC)
    ev_ids = []
    for idx in range(10):
        payload = {"seq": idx, "feed": "PG_CONCURRENCY"}
        ev = EvidenceRecord(
            case_id=case.id,
            evidence_code=f"PG-CONC-{idx:02d}",
            source_type=EvidenceSourceType.CDR,
            source_agency="Synthetic PG Unit",
            occurred_at=now,
            raw_payload=payload,
            canonical_sha256=hash_canonical_payload(payload),
        )
        pg_db_session.add(ev)
        pg_db_session.flush()
        ev_ids.append(ev.id)
    pg_db_session.commit()

    PgSessionFactory = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=pg_engine,
        expire_on_commit=False,
    )

    def _anchor_worker(ev_id):
        sess = PgSessionFactory()
        try:
            ev = sess.get(EvidenceRecord, ev_id)
            assert ev is not None
            blk = ProvenanceService(sess).anchor_evidence(case_id=case.id, evidence=ev)
            sess.commit()
            return blk.block_index
        finally:
            sess.close()

    with ThreadPoolExecutor(max_workers=8) as pool:
        indices = list(pool.map(_anchor_worker, ev_ids))

    assert sorted(indices) == list(range(10))

    blocks = list(
        pg_db_session.scalars(
            select(ProvenanceBlock).order_by(ProvenanceBlock.block_index.asc())
        ).all()
    )
    assert len(blocks) == 10
    assert blocks[0].prev_block_hash == "0" * 64
    for idx in range(1, len(blocks)):
        assert blocks[idx].block_index == idx
        assert blocks[idx].prev_block_hash == blocks[idx - 1].block_hash

    # Same evidence_id anchored concurrently across 4 threads must be race-free idempotent
    target_ev_id = ev_ids[0]
    with ThreadPoolExecutor(max_workers=4) as pool:
        dup_indices = list(pool.map(_anchor_worker, [target_ev_id] * 4))
    assert len(set(dup_indices)) == 1
    assert pg_db_session.scalar(select(func.count()).select_from(ProvenanceBlock)) == 10


def test_pg_provenance_rollback_and_tamper_reorder_delete_detection(
    pg_seeded_client: TestClient,
    pg_db_session: Session,
    pg_passwords: dict[str, str],
) -> None:
    """Verify rollback safety, tamper/delete/reorder detection, and audit logging on PostgreSQL."""
    token = login_as(pg_seeded_client, "Analyst-007", pg_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {token}"}

    # Simulate an aborted transaction holding pg_advisory_xact_lock
    case_402 = pg_db_session.scalar(select(Case).where(Case.case_code == "FIR-402"))
    assert case_402 is not None
    aborted_payload = {"abort": True}
    aborted_ev = EvidenceRecord(
        case_id=case_402.id,
        evidence_code="PG-ABORT-EV",
        source_type=EvidenceSourceType.FIR,
        source_agency="Synthetic",
        occurred_at=datetime.now(UTC),
        raw_payload=aborted_payload,
        canonical_sha256=hash_canonical_payload(aborted_payload),
    )
    pg_db_session.add(aborted_ev)
    pg_db_session.flush()
    ProvenanceService(pg_db_session).anchor_evidence(case_id=case_402.id, evidence=aborted_ev)
    pg_db_session.rollback()

    # Chain remains healthy after rollback
    ok_resp = pg_seeded_client.post(
        "/api/v1/cases/FIR-402/evidence/CDR-1827/verify",
        headers=headers,
        json={"simulate_tamper": False, "verify_full_chain": True},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["verified"] is True
    assert ok_resp.json()["total_blocks_checked"] == 11

    # Tampered PostgreSQL JSONB payload detected
    upi_ev = pg_db_session.scalar(
        select(EvidenceRecord).where(EvidenceRecord.evidence_code == "UPI-881")
    )
    assert upi_ev is not None
    upi_ev.raw_payload = {**upi_ev.raw_payload, "amount_inr": 1234567.0}
    pg_db_session.commit()

    tamper_resp = pg_seeded_client.post(
        "/api/v1/cases/FIR-402/evidence/CDR-1827/verify",
        headers=headers,
        json={"simulate_tamper": False, "verify_full_chain": True},
    )
    assert tamper_resp.status_code == 200
    assert tamper_resp.json()["verified"] is False
    assert any(
        i["issue_type"] == "PAYLOAD_HASH_MISMATCH" for i in tamper_resp.json()["issues"]
    )

    # Reordered/gapped block index detected
    blk3 = pg_db_session.scalar(select(ProvenanceBlock).where(ProvenanceBlock.block_index == 3))
    assert blk3 is not None
    blk3.block_index = 99
    pg_db_session.commit()

    reorder_resp = pg_seeded_client.post(
        "/api/v1/cases/FIR-402/evidence/CDR-1827/verify",
        headers=headers,
        json={"simulate_tamper": False, "verify_full_chain": True},
    )
    assert reorder_resp.status_code == 200
    assert reorder_resp.json()["verified"] is False
    assert any(
        i["issue_type"] == "MISSING_OR_REORDERED_BLOCK" for i in reorder_resp.json()["issues"]
    )

    # Verify verification outcomes were persisted to audit_logs
    audits = list(
        pg_db_session.scalars(
            select(AuditLog).where(AuditLog.action == "PROVENANCE_VERIFY")
        ).all()
    )
    assert len(audits) >= 3
