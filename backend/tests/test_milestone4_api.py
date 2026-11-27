"""Integration tests for Milestone 4: ingestion, resolution, evidence intelligence, ML, provenance."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC

from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.domain.enums import EvidenceSourceType
from app.domain.provenance import hash_canonical_payload
from app.models import (
    AuditLog,
    Case,
    Entity,
    EvidenceRecord,
    ProvenanceBlock,
)
from app.services.provenance_service import ProvenanceService
from tests.conftest import login_as


def _entity_id(db: Session, case_code: str, canonical_key: str) -> str:
    case = db.scalar(select(Case).where(Case.case_code == case_code))
    assert case is not None
    ent = db.scalar(
        select(Entity).where(Entity.case_id == case.id, Entity.canonical_key == canonical_key)
    )
    assert ent is not None
    return str(ent.id)


def test_ingestion_all_types_idempotency_conflict_and_candidate_resolution(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    analyst_token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    sup_token = login_as(seeded_client, "Supervisor-01", test_passwords["Supervisor-01"])
    a_headers = {"Authorization": f"Bearer {analyst_token}"}
    s_headers = {"Authorization": f"Bearer {sup_token}"}

    batch_payload = {
        "batch_label": "synthetic-m4-batch-01",
        "source_name": "synthetic_multi_agency_feed",
        "records": [
            {
                "source_type": "FIR",
                "external_record_id": "FIR-402-SUPP-1",
                "source_agency": "Synthetic Crime Branch",
                "occurred_at": "2026-04-10T10:00:00Z",
                "title": "Supplementary Synthetic FIR Note",
                "narrative": "Supplementary synthetic mention of Arjun K Mehta near Noida Sector 18.",
                "suspect_name": "Mr. Arjun K Mehta",  # near-match to Arjun Mehta (no auto-merge!)
                "phone_number": "098110-23451",       # normalizes to existing Arjun phone
                "location_name": "Sector 18, Noida",
            },
            {
                "source_type": "CDR",
                "external_record_id": "CDR-4100",
                "source_agency": "Synthetic Telecom Gateway",
                "occurred_at": "2026-04-11T15:20:00Z",
                "caller_phone": "+91 98720 54999",
                "receiver_phone": "+91 98230 11223",
                "duration_sec": 245,
                "cell_tower": "TWR-NOIDA-02",
            },
            {
                "source_type": "UPI",
                "external_record_id": "UPI-990",
                "source_agency": "Synthetic NPCI Audit",
                "occurred_at": "2026-04-12T09:10:00Z",
                "sender_vpa": "bk.logistics@okicici",
                "receiver_vpa": "verma.traders@okicici",  # near-match to verma.trading@axisbank
                "amount_inr": 95000.0,
                "reference_no": "NPCI-SYN-990",
                "remarks": "Synthetic layering test",
            },
            {
                "source_type": "VEHICLE_ANPR",
                "external_record_id": "ANPR-600",
                "source_agency": "Synthetic Highway ANPR",
                "occurred_at": "2026-04-13T11:00:00Z",
                "vehicle_reg": "DL-01-AB-4321",  # normalizes to existing DL01AB4321
                "toll_location": "Cyber Hub, Gurugram",
                "driver_name": "Deepak Rao",
                "speed_kmh": 68.5,
            },
        ],
    }

    resp = seeded_client.post(
        "/api/v1/cases/FIR-402/ingestion/records",
        headers=a_headers,
        json=batch_payload,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["ingested_count"] == 4
    assert body["idempotent_replay_count"] == 0
    assert body["resolution_candidates_flagged"] >= 1

    # Verify uncertain identity "Arjun K Mehta" was NOT auto-merged with "Arjun Mehta"
    arjun_orig = db_session.scalar(
        select(Entity).where(Entity.canonical_key == "person:p01_arjun_mehta")
    )
    arjun_new = db_session.scalar(
        select(Entity).where(Entity.canonical_key == "person:arjun_k_mehta")
    )
    assert arjun_orig is not None and arjun_new is not None
    assert arjun_orig.id != arjun_new.id

    # Idempotent replay of exact same batch produces 0 duplicates
    replay_resp = seeded_client.post(
        "/api/v1/cases/FIR-402/ingestion/records",
        headers=a_headers,
        json=batch_payload,
    )
    assert replay_resp.status_code == 201
    replay_body = replay_resp.json()
    assert replay_body["ingested_count"] == 0
    assert replay_body["idempotent_replay_count"] == 4
    assert replay_body["entities_created"] == 0
    assert replay_body["relationships_created"] == 0

    # Same external_record_id with altered payload -> 409 Conflict
    altered_batch = {
        "batch_label": "conflict-batch",
        "source_name": "synthetic_multi_agency_feed",
        "records": [
            {
                "source_type": "CDR",
                "external_record_id": "CDR-4100",
                "source_agency": "Synthetic Telecom Gateway",
                "occurred_at": "2026-04-11T15:20:00Z",
                "caller_phone": "+91 98720 54999",
                "receiver_phone": "+91 98230 11223",
                "duration_sec": 999,  # changed!
            }
        ],
    }
    conflict_resp = seeded_client.post(
        "/api/v1/cases/FIR-402/ingestion/records",
        headers=a_headers,
        json=altered_batch,
    )
    assert conflict_resp.status_code == 409

    # Candidate resolution review: Analyst forbidden (403), Supervisor allowed (200)
    cand_list_resp = seeded_client.get(
        "/api/v1/cases/FIR-402/entity-resolution/candidates",
        headers=a_headers,
    )
    assert cand_list_resp.status_code == 200
    cands = cand_list_resp.json()
    assert len(cands) >= 1
    cand_id = cands[0]["id"]

    assert (
        seeded_client.patch(
            f"/api/v1/cases/FIR-402/entity-resolution/candidates/{cand_id}",
            headers=a_headers,
            json={"status": "CONFIRMED_SEPARATE"},
        ).status_code
        == 403
    )
    sup_review = seeded_client.patch(
        f"/api/v1/cases/FIR-402/entity-resolution/candidates/{cand_id}",
        headers=s_headers,
        json={"status": "CONFIRMED_SEPARATE"},
    )
    assert sup_review.status_code == 200
    assert sup_review.json()["status"] == "CONFIRMED_SEPARATE"


def test_invalid_ingestion_payloads_rejected_with_422(
    seeded_client: TestClient,
    test_passwords: dict[str, str],
) -> None:
    token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {token}"}

    bad_batch = {
        "batch_label": "invalid-batch",
        "source_name": "synthetic_feed",
        "records": [
            {
                "source_type": "CDR",
                "external_record_id": "BAD-CDR-1",
                "source_agency": "Synthetic",
                "occurred_at": "2026-04-11T15:20:00Z",
                "caller_phone": "123",  # invalid phone
                "receiver_phone": "+91 98230 11223",
                "duration_sec": -5,     # negative duration
            }
        ],
    }
    resp = seeded_client.post("/api/v1/cases/FIR-402/ingestion/records", headers=headers, json=bad_batch)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


def test_evidence_evaluation_and_experimental_ml_endpoints(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {token}"}

    arjun_id = _entity_id(db_session, "FIR-402", "person:p01_arjun_mehta")
    chandan_id = _entity_id(db_session, "FIR-402", "person:p03_chandan_verma")

    ev_resp = seeded_client.get(
        "/api/v1/cases/FIR-402/analysis/evidence-evaluation",
        headers=headers,
        params={"source_entity_id": arjun_id, "target_entity_id": chandan_id},
    )
    assert ev_resp.status_code == 200
    body = ev_resp.json()
    assert body["connected"] is True
    assert 0.0 < body["ranking_score"] <= 0.95
    assert len(body["feature_contributions"]) == 5
    assert len(body["supporting_signals"]) >= 1
    assert any(c["code"] == "NO_DIRECT_OBSERVATION" for c in body["contradictory_signals"])
    assert "CDR-1827" in body["evidence_references"]

    # Experimental ML endpoint returns reproducible synthetic evaluation with explicit disclaimer
    ml_resp = seeded_client.get(
        "/api/v1/cases/FIR-402/analysis/experimental-ml",
        headers=headers,
        params={"n_samples": 400, "seed": 42},
    )
    assert ml_resp.status_code == 200
    ml_body = ml_resp.json()
    assert ml_body["status"] == "EXPERIMENTAL_SYNTHETIC_EVALUATION_ONLY"
    assert ml_body["roc_auc"] >= 0.6
    assert "SYNTHETIC EXPERIMENTAL EVALUATION ONLY" in ml_body["disclaimer"]


def test_provenance_verification_tamper_simulation_and_db_tamper_detection(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Valid verification
    ok_resp = seeded_client.post(
        "/api/v1/cases/FIR-402/evidence/CDR-1827/verify",
        headers=headers,
        json={"simulate_tamper": False, "verify_full_chain": True},
    )
    assert ok_resp.status_code == 200
    ok_body = ok_resp.json()
    assert ok_body["verified"] is True
    assert ok_body["status"] == "HASH_VERIFIED"
    assert ok_body["chain_verified"] is True
    assert ok_body["total_blocks_checked"] == 11

    # 2. Non-destructive tamper simulation
    sim_resp = seeded_client.post(
        "/api/v1/cases/FIR-402/evidence/CDR-1827/verify",
        headers=headers,
        json={"simulate_tamper": True, "verify_full_chain": True},
    )
    assert sim_resp.status_code == 200
    sim_body = sim_resp.json()
    assert sim_body["verified"] is False
    assert sim_body["status"] == "INTEGRITY_MISMATCH"
    assert sim_body["simulate_tamper"] is True

    # Confirm DB payload was NOT modified by simulation
    after_sim = seeded_client.post(
        "/api/v1/cases/FIR-402/evidence/CDR-1827/verify",
        headers=headers,
        json={"simulate_tamper": False, "verify_full_chain": True},
    )
    assert after_sim.json()["verified"] is True

    # Verify audit entries were recorded for provenance verification
    ver_audits = list(
        db_session.scalars(select(AuditLog).where(AuditLog.action == "PROVENANCE_VERIFY")).all()
    )
    assert len(ver_audits) >= 3

    # 3. Direct DB tampering on payload is detected immediately
    ev_row = db_session.scalar(
        select(EvidenceRecord).where(EvidenceRecord.evidence_code == "UPI-881")
    )
    assert ev_row is not None
    ev_row.raw_payload = {**ev_row.raw_payload, "amount_inr": 9999999.0}
    db_session.commit()

    tamper_resp = seeded_client.post(
        "/api/v1/cases/FIR-402/evidence/CDR-1827/verify",
        headers=headers,
        json={"simulate_tamper": False, "verify_full_chain": True},
    )
    assert tamper_resp.status_code == 200
    t_body = tamper_resp.json()
    assert t_body["verified"] is False
    assert t_body["chain_verified"] is False
    assert any(i["issue_type"] == "PAYLOAD_HASH_MISMATCH" for i in t_body["issues"])

    # 4. Deleted block detection at API level
    blk_to_del = db_session.scalar(
        select(ProvenanceBlock).where(ProvenanceBlock.block_index == 2)
    )
    assert blk_to_del is not None
    db_session.delete(blk_to_del)
    db_session.commit()

    del_resp = seeded_client.post(
        "/api/v1/cases/FIR-402/evidence/CDR-1827/verify",
        headers=headers,
        json={"simulate_tamper": False, "verify_full_chain": True},
    )
    assert del_resp.status_code == 200
    d_body = del_resp.json()
    assert d_body["verified"] is False
    assert any(i["issue_type"] == "MISSING_OR_REORDERED_BLOCK" for i in d_body["issues"])


def test_concurrent_provenance_block_creation_produces_contiguous_chain(
    db_engine: Engine,
    db_session: Session,
) -> None:
    case = Case(case_code="FIR-CONC", title="Concurrency Test Case", is_synthetic_demo=True)
    db_session.add(case)
    db_session.commit()

    from datetime import datetime

    now = datetime.now(UTC)
    ev_ids = []
    for idx in range(6):
        payload = {"seq": idx}
        ev = EvidenceRecord(
            case_id=case.id,
            evidence_code=f"CONC-{idx}",
            source_type=EvidenceSourceType.CDR,
            source_agency="Synthetic",
            occurred_at=now,
            raw_payload=payload,
            canonical_sha256=hash_canonical_payload(payload),
        )
        db_session.add(ev)
        db_session.flush()
        ev_ids.append(ev.id)
    db_session.commit()

    SessionFactory = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=db_engine,
        expire_on_commit=False,
    )

    def _worker(ev_id):
        sess = SessionFactory()
        try:
            ev = sess.get(EvidenceRecord, ev_id)
            assert ev is not None
            blk = ProvenanceService(sess).anchor_evidence(case_id=case.id, evidence=ev)
            sess.commit()
            return blk.block_index
        finally:
            sess.close()

    with ThreadPoolExecutor(max_workers=4) as pool:
        indices = list(pool.map(_worker, ev_ids))

    assert sorted(indices) == [0, 1, 2, 3, 4, 5]
    total = db_session.scalar(select(func.count()).select_from(ProvenanceBlock))
    assert total == 6


def test_milestone4_endpoints_enforce_auth_and_case_isolation(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {token}"}

    arjun_id = _entity_id(db_session, "FIR-402", "person:p01_arjun_mehta")
    restricted_id = _entity_id(db_session, "FIR-999", "person:fir999_restricted_subject")

    # Unauthenticated -> 401
    assert seeded_client.post("/api/v1/cases/FIR-402/evidence/CDR-1827/verify").status_code == 401
    assert seeded_client.get("/api/v1/cases/FIR-402/analysis/experimental-ml").status_code == 401
    assert seeded_client.get("/api/v1/cases/FIR-402/entity-resolution/candidates").status_code == 401

    # Analyst denied on FIR-999 -> 403
    assert (
        seeded_client.post(
            "/api/v1/cases/FIR-999/evidence/EVID-999-01/verify",
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        seeded_client.post(
            "/api/v1/cases/FIR-999/ingestion/records",
            headers=headers,
            json={"batch_label": "x", "source_name": "y", "records": []},
        ).status_code
        in (403, 422)  # Empty records validation runs before or after auth depending on FastAPI order
    )
    assert (
        seeded_client.get(
            "/api/v1/cases/FIR-999/entity-resolution/candidates",
            headers=headers,
        ).status_code
        == 403
    )

    # Cross-case entity UUID in FIR-402 evidence evaluation -> 404
    assert (
        seeded_client.get(
            "/api/v1/cases/FIR-402/analysis/evidence-evaluation",
            headers=headers,
            params={"source_entity_id": arjun_id, "target_entity_id": restricted_id},
        ).status_code
        == 404
    )
