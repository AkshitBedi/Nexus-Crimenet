"""PostgreSQL 16 integration tests for multi-source ingestion, rollback atomicity, and candidate resolution."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Case,
    Entity,
    EntityResolutionCandidate,
    EvidenceRecord,
    IngestionBatch,
    ProvenanceBlock,
    Relationship,
    SourceRecord,
)
from tests.conftest import login_as

pytestmark = pytest.mark.postgres


def test_pg_ingestion_types_idempotency_conflict_rollback_and_human_review(
    pg_seeded_client: TestClient,
    pg_db_session: Session,
    pg_passwords: dict[str, str],
) -> None:
    analyst_token = login_as(pg_seeded_client, "Analyst-007", pg_passwords["Analyst-007"])
    sup_token = login_as(pg_seeded_client, "Supervisor-01", pg_passwords["Supervisor-01"])
    a_headers = {"Authorization": f"Bearer {analyst_token}"}
    s_headers = {"Authorization": f"Bearer {sup_token}"}

    batch_payload = {
        "batch_label": "pg-batch-01",
        "source_name": "synthetic_pg_feed",
        "records": [
            {
                "source_type": "FIR",
                "external_record_id": "PG-FIR-101",
                "source_agency": "Synthetic Crime Unit",
                "occurred_at": "2026-04-10T09:00:00Z",
                "title": "PG FIR Integration Record",
                "narrative": "Synthetic sighting involving Arjun K Mehta.",
                "suspect_name": "Mr. Arjun K Mehta",
                "phone_number": "+91 98110 23451",
                "location_name": "Sector 18, Noida",
            },
            {
                "source_type": "CDR",
                "external_record_id": "PG-CDR-102",
                "source_agency": "Synthetic Telecom",
                "occurred_at": "2026-04-11T11:30:00Z",
                "caller_phone": "+91 98720 54999",
                "receiver_phone": "+91 98230 11223",
                "duration_sec": 180,
                "cell_tower": "TWR-PG-01",
            },
            {
                "source_type": "UPI",
                "external_record_id": "PG-UPI-103",
                "source_agency": "Synthetic NPCI",
                "occurred_at": "2026-04-12T13:15:00Z",
                "sender_vpa": "bk.logistics@okicici",
                "receiver_vpa": "verma.traders@okicici",
                "amount_inr": 45000.0,
                "reference_no": "PG-NPCI-103",
            },
            {
                "source_type": "VEHICLE_ANPR",
                "external_record_id": "PG-ANPR-104",
                "source_agency": "Synthetic Toll",
                "occurred_at": "2026-04-13T16:45:00Z",
                "vehicle_reg": "DL-01-AB-4321",
                "toll_location": "DND Flyway",
                "driver_name": "Deepak Rao",
                "speed_kmh": 72.0,
            },
        ],
    }

    ok_resp = pg_seeded_client.post(
        "/api/v1/cases/FIR-402/ingestion/records",
        headers=a_headers,
        json=batch_payload,
    )
    assert ok_resp.status_code == 201, ok_resp.text
    assert ok_resp.json()["ingested_count"] == 4

    # Idempotent replay
    replay = pg_seeded_client.post(
        "/api/v1/cases/FIR-402/ingestion/records",
        headers=a_headers,
        json=batch_payload,
    )
    assert replay.status_code == 201
    assert replay.json()["idempotent_replay_count"] == 4
    assert replay.json()["ingested_count"] == 0

    # Snapshot counts before failing atomic batch
    before_ev = pg_db_session.scalar(select(func.count()).select_from(EvidenceRecord))
    before_src = pg_db_session.scalar(select(func.count()).select_from(SourceRecord))
    before_blk = pg_db_session.scalar(select(func.count()).select_from(ProvenanceBlock))
    before_rel = pg_db_session.scalar(select(func.count()).select_from(Relationship))
    before_batch = pg_db_session.scalar(select(func.count()).select_from(IngestionBatch))

    # Mid-batch failure: record 1 valid new ID + record 2 conflicting existing ID -> 409 and FULL rollback
    atomic_fail_batch = {
        "batch_label": "pg-atomic-fail",
        "source_name": "synthetic_pg_feed",
        "records": [
            {
                "source_type": "CDR",
                "external_record_id": "PG-CDR-SHOULD-ROLLBACK",
                "source_agency": "Synthetic Telecom",
                "occurred_at": "2026-04-14T10:00:00Z",
                "caller_phone": "+91 98720 54999",
                "receiver_phone": "+91 98230 11223",
                "duration_sec": 60,
            },
            {
                "source_type": "CDR",
                "external_record_id": "PG-CDR-102",
                "source_agency": "Synthetic Telecom",
                "occurred_at": "2026-04-11T11:30:00Z",
                "caller_phone": "+91 98720 54999",
                "receiver_phone": "+91 98230 11223",
                "duration_sec": 999,  # conflict triggers rollback!
            },
        ],
    }
    fail_resp = pg_seeded_client.post(
        "/api/v1/cases/FIR-402/ingestion/records",
        headers=a_headers,
        json=atomic_fail_batch,
    )
    assert fail_resp.status_code == 409

    # Zero partial data committed from failing batch
    pg_db_session.expire_all()
    assert pg_db_session.scalar(select(func.count()).select_from(EvidenceRecord)) == before_ev
    assert pg_db_session.scalar(select(func.count()).select_from(SourceRecord)) == before_src
    assert pg_db_session.scalar(select(func.count()).select_from(ProvenanceBlock)) == before_blk
    assert pg_db_session.scalar(select(func.count()).select_from(Relationship)) == before_rel
    assert pg_db_session.scalar(select(func.count()).select_from(IngestionBatch)) == before_batch
    assert (
        pg_db_session.scalar(
            select(SourceRecord).where(
                SourceRecord.external_record_id == "PG-CDR-SHOULD-ROLLBACK"
            )
        )
        is None
    )

    # Resolution candidates remain PENDING_REVIEW (no auto-merge) until human review
    case_402 = pg_db_session.scalar(select(Case).where(Case.case_code == "FIR-402"))
    assert case_402 is not None
    cands = list(
        pg_db_session.scalars(
            select(EntityResolutionCandidate).where(
                EntityResolutionCandidate.case_id == case_402.id
            )
        ).all()
    )
    assert len(cands) >= 1
    assert all(c.status.value == "PENDING_REVIEW" for c in cands)
    assert (
        pg_db_session.scalar(
            select(Entity).where(
                Entity.case_id == case_402.id,
                Entity.canonical_key == "person:arjun_k_mehta",
            )
        )
        is not None
    )

    cand_id = str(cands[0].id)
    assert (
        pg_seeded_client.patch(
            f"/api/v1/cases/FIR-402/entity-resolution/candidates/{cand_id}",
            headers=a_headers,
            json={"status": "CONFIRMED_SEPARATE"},
        ).status_code
        == 403
    )
    sup_patch = pg_seeded_client.patch(
        f"/api/v1/cases/FIR-402/entity-resolution/candidates/{cand_id}",
        headers=s_headers,
        json={"status": "CONFIRMED_SEPARATE"},
    )
    assert sup_patch.status_code == 200
    assert sup_patch.json()["status"] == "CONFIRMED_SEPARATE"
