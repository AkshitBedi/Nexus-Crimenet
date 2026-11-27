"""Live PostgreSQL 16 integration tests for Investigation Reports & Exports (Milestone 9)."""

import copy
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db.seed import seed_database
from app.domain.enums import AuditDecision
from app.domain.provenance import canonical_report_snapshot_sha256
from app.models import AuditLog, Case, Entity, EvidenceRecord, InvestigationReport, ProvenanceBlock, User
from app.schemas.reports import InvestigationReportDocument, InvestigationReportGenerateRequest
from app.services.report_service import ReportService
from tests.conftest import login_as

pytestmark = pytest.mark.postgres


def test_postgres_report_snapshot_exports_isolation_and_audit(
    pg_client: TestClient,
    pg_db_session: Session,
    pg_passwords: dict[str, str],
) -> None:
    seed_database(
        pg_db_session,
        analyst_password=pg_passwords["Analyst-007"],
        supervisor_password=pg_passwords["Supervisor-01"],
        admin_password=pg_passwords["Admin-01"],
    )

    analyst_token = login_as(pg_client, "Analyst-007", pg_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {analyst_token}"}

    # Generate frozen report on PostgreSQL 16 (JSONB payload + advisory lock version)
    gen_resp = pg_client.post(
        "/api/v1/cases/FIR-402/reports",
        headers=headers,
        json={"analyst_notes": "PG16 integration verification run"},
    )
    assert gen_resp.status_code == 201, gen_resp.text
    report = gen_resp.json()
    assert report["report_version"] == 1
    assert report["provenance_status"] == "VERIFIED"

    # Mutate live case title in PostgreSQL -> existing report v1 stays immutable
    case_402 = pg_db_session.scalar(select(Case).where(Case.case_code == "FIR-402"))
    assert case_402 is not None
    case_402.title = "PG16 Post-Report Title"
    pg_db_session.add(
        Entity(
            case_id=case_402.id,
            entity_type="PERSON",
            canonical_key="person:pg_late_entity",
            display_label="PG Late Entity",
            attributes={},
        )
    )
    pg_db_session.commit()

    refetched = pg_client.get(f"/api/v1/cases/FIR-402/reports/{report['id']}", headers=headers).json()
    assert refetched["document"]["metadata"]["case_title"] != "PG16 Post-Report Title"

    # Export JSON and PDF cleanly on PostgreSQL 16
    ev_before = pg_db_session.query(EvidenceRecord).count()
    prov_before = pg_db_session.query(ProvenanceBlock).count()

    json_resp = pg_client.get(
        f"/api/v1/cases/FIR-402/reports/{report['id']}/export/json",
        headers=headers,
    )
    assert json_resp.status_code == 200
    parsed = InvestigationReportDocument.model_validate_json(json_resp.content)
    assert parsed.report_schema_version == "1.0"

    pdf_resp = pg_client.get(
        f"/api/v1/cases/FIR-402/reports/{report['id']}/export/pdf",
        headers=headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF-1.4")

    # Cross-case 403 blocked on FIR-999
    assert pg_client.post("/api/v1/cases/FIR-999/reports", headers=headers, json={}).status_code == 403

    # Failed generation request logs persistent DENIED audit record despite rollback
    bad_resp = pg_client.post(
        "/api/v1/cases/FIR-402/reports",
        headers=headers,
        json={"focus_source_entity_id": "11111111-1111-1111-1111-111111111111"},
    )
    assert bad_resp.status_code == 422

    pg_db_session.expire_all()
    assert pg_db_session.query(EvidenceRecord).count() == ev_before
    assert pg_db_session.query(ProvenanceBlock).count() == prov_before

    failed_audit = pg_db_session.scalar(
        select(AuditLog).where(
            AuditLog.case_code_requested == "FIR-402",
            AuditLog.action == "REPORT_GENERATE",
            AuditLog.decision == AuditDecision.DENIED,
        )
    )
    assert failed_audit is not None


def test_pg_jsonb_snapshot_tamper_detection_audit_and_concurrency(
    pg_client: TestClient,
    pg_engine,
    pg_db_session: Session,
    pg_passwords: dict[str, str],
) -> None:
    seed_database(
        pg_db_session,
        analyst_password=pg_passwords["Analyst-007"],
        supervisor_password=pg_passwords["Supervisor-01"],
        admin_password=pg_passwords["Admin-01"],
    )

    analyst_token = login_as(pg_client, "Analyst-007", pg_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {analyst_token}"}

    # 1. Verify JSONB canonical SHA-256 deterministic across PG roundtrip
    clean_rep = pg_client.post(
        "/api/v1/cases/FIR-402/reports",
        headers=headers,
        json={"analyst_notes": "PG clean baseline"},
    ).json()
    tampered_rep = pg_client.post(
        "/api/v1/cases/FIR-402/reports",
        headers=headers,
        json={"analyst_notes": "PG note prior to tamper"},
    ).json()
    tampered_id = UUID(tampered_rep["id"])

    row = pg_db_session.scalar(select(InvestigationReport).where(InvestigationReport.id == tampered_id))
    assert row is not None
    assert canonical_report_snapshot_sha256(row.snapshot_payload) == row.snapshot_sha256

    ev_before = {
        r.evidence_code: r.canonical_sha256 for r in pg_db_session.scalars(select(EvidenceRecord)).all()
    }
    blk_before = {
        b.block_index: b.block_hash for b in pg_db_session.scalars(select(ProvenanceBlock)).all()
    }

    # Tamper directly inside PostgreSQL JSONB payload
    mutated = copy.deepcopy(row.snapshot_payload)
    mutated["executive_summary"]["entity_count"] = 9999
    row.snapshot_payload = mutated
    pg_db_session.commit()

    # GET, PDF, and JSON must all reject with 409 REPORT_INTEGRITY_FAILED
    for path in (
        f"/api/v1/cases/FIR-402/reports/{tampered_id}",
        f"/api/v1/cases/FIR-402/reports/{tampered_id}/export/pdf",
        f"/api/v1/cases/FIR-402/reports/{tampered_id}/export/json",
    ):
        resp = pg_client.get(path, headers=headers)
        assert resp.status_code == 409, f"Expected 409 for {path}, got {resp.status_code}"
        assert resp.json()["error"]["code"] == "REPORT_INTEGRITY_FAILED"

    # Untouched report still returns 200 across GET / PDF / JSON
    assert pg_client.get(f"/api/v1/cases/FIR-402/reports/{clean_rep['id']}", headers=headers).status_code == 200
    assert (
        pg_client.get(f"/api/v1/cases/FIR-402/reports/{clean_rep['id']}/export/pdf", headers=headers).status_code
        == 200
    )
    assert (
        pg_client.get(f"/api/v1/cases/FIR-402/reports/{clean_rep['id']}/export/json", headers=headers).status_code
        == 200
    )

    pg_db_session.expire_all()
    for action in ("REPORT_READ", "REPORT_EXPORT_PDF", "REPORT_EXPORT_JSON"):
        aud = pg_db_session.scalar(
            select(AuditLog).where(
                AuditLog.case_code_requested == "FIR-402",
                AuditLog.action == action,
                AuditLog.decision == AuditDecision.DENIED,
            )
        )
        assert aud is not None

    assert {
        r.evidence_code: r.canonical_sha256 for r in pg_db_session.scalars(select(EvidenceRecord)).all()
    } == ev_before
    assert {
        b.block_index: b.block_hash for b in pg_db_session.scalars(select(ProvenanceBlock)).all()
    } == blk_before

    # 2. Verify concurrent PG16 per-case advisory-locked report generation across threads
    case_402 = pg_db_session.scalar(select(Case).where(Case.case_code == "FIR-402"))
    analyst = pg_db_session.scalar(select(User).where(User.username == "Analyst-007"))
    assert case_402 is not None and analyst is not None

    PgSession = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine, expire_on_commit=False)

    def _pg_worker(i: int) -> int:
        with PgSession() as sess:
            c = sess.scalar(select(Case).where(Case.id == case_402.id))
            u = sess.scalar(select(User).where(User.id == analyst.id))
            assert c is not None and u is not None
            rep = ReportService(sess).generate_report(
                case=c,
                actor=u,
                payload=InvestigationReportGenerateRequest(analyst_notes=f"PG concurrent {i}"),
            )
            return rep.report_version

    with ThreadPoolExecutor(max_workers=4) as pool:
        concurrent_versions = sorted(pool.map(_pg_worker, range(4)))
    assert concurrent_versions == [3, 4, 5, 6]

