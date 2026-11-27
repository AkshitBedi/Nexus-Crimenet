"""Unit and API tests for Investigation Reports & Evidence Export (Milestone 9)."""

import copy
import re
import zlib
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.domain.enums import AccessLevel, AuditDecision, CaseStatus
from app.domain.provenance import canonical_report_snapshot_sha256, hash_canonical_payload
from app.models import (
    AuditLog,
    Case,
    CaseAssignment,
    Entity,
    EvidenceRecord,
    InvestigationReport,
    ProvenanceBlock,
    User,
)
from app.schemas.reports import InvestigationReportDocument, InvestigationReportGenerateRequest
from app.services.report_service import ReportService
from tests.conftest import login_as


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    assert pdf_bytes.startswith(b"%PDF-1.4")
    assert b"xref" in pdf_bytes
    assert b"trailer" in pdf_bytes
    assert pdf_bytes.rstrip().endswith(b"%%EOF")
    chunks: list[str] = []
    for match in re.finditer(rb"<< /Length (\d+) /Filter /FlateDecode >>\r?\nstream\r?\n", pdf_bytes):
        length = int(match.group(1))
        raw_stream = pdf_bytes[match.end() : match.end() + length]
        decompressed = zlib.decompress(raw_stream).decode("latin-1", errors="replace")
        for tj in re.finditer(r"\(((?:\\.|[^\\)])*)\)\s*Tj", decompressed):
            chunks.append(tj.group(1).replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\"))
    assert chunks, "Expected at least one extracted PDF text stream"
    return " ".join(chunks)


def test_generate_preview_and_export_report_for_authorized_case(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {token}"}

    # Generate report snapshot
    gen_resp = seeded_client.post(
        "/api/v1/cases/FIR-402/reports",
        headers=headers,
        json={"analyst_notes": "Verify Bilal UPI relay against bank statement."},
    )
    assert gen_resp.status_code == 201, gen_resp.text
    report = gen_resp.json()
    report_id = report["id"]
    report_code = report["report_code"]
    assert report["case_code"] == "FIR-402"
    assert report["report_version"] == 1
    assert report["report_schema_version"] == "1.0"
    assert report["provenance_status"] == "VERIFIED"

    doc = InvestigationReportDocument.model_validate(report["document"])
    assert doc.metadata.generated_by.username == "Analyst-007"
    assert doc.metadata.is_synthetic_demo is True
    assert "synthetic" in doc.metadata.synthetic_disclaimer.lower()
    assert doc.executive_summary.entity_count > 0
    assert doc.executive_summary.evidence_count > 0
    assert "not probabilities" in doc.network_analysis.scoring_restraint_notice.lower()
    assert "never" in doc.temporal_analysis.continuity_hypothesis_disclaimer.lower()
    assert doc.limitations_and_notes.analyst_notes == "Verify Bilal UPI relay against bank statement."

    # List & fetch saved report
    list_resp = seeded_client.get("/api/v1/cases/FIR-402/reports", headers=headers)
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1
    assert list_resp.json()[0]["report_code"] == report_code

    get_resp = seeded_client.get(f"/api/v1/cases/FIR-402/reports/{report_id}", headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["snapshot_sha256"] == report["snapshot_sha256"]

    # JSON export validates cleanly against schema and includes version field
    json_resp = seeded_client.get(
        f"/api/v1/cases/FIR-402/reports/{report_id}/export/json",
        headers=headers,
    )
    assert json_resp.status_code == 200
    assert json_resp.headers["content-type"].startswith("application/json")
    assert f"FIR-402_{report_code}.json" in json_resp.headers["content-disposition"]
    exported_doc = InvestigationReportDocument.model_validate_json(json_resp.content)
    assert exported_doc.report_schema_version == "1.0"
    assert exported_doc.metadata.report_code == report_code

    # PDF export renders valid compressed multi-page PDF with page numbers and sections
    pdf_resp = seeded_client.get(
        f"/api/v1/cases/FIR-402/reports/{report_id}/export/pdf",
        headers=headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert f"FIR-402_{report_code}.pdf" in pdf_resp.headers["content-disposition"]
    pdf_text = _extract_pdf_text(pdf_resp.content)
    assert "NEXUS-CRIMENET 2.0 | INVESTIGATION REPORT" in pdf_text
    assert report_code in pdf_text
    assert "Table of Contents" in pdf_text
    assert "Section A. Report Metadata" in pdf_text
    assert "Section F. Evidence Assessment & Provenance Verification" in pdf_text
    assert "Page 1 of " in pdf_text
    assert "NOT probabilities of criminality" in pdf_text

    # Audit trail records generate + export events with actor, case, report code & AUTHORIZED
    sup_token = login_as(seeded_client, "Supervisor-01", test_passwords["Supervisor-01"])
    audit_resp = seeded_client.get(
        "/api/v1/cases/FIR-402/audit",
        headers={"Authorization": f"Bearer {sup_token}"},
    )
    assert audit_resp.status_code == 200
    actions = {item["action"] for item in audit_resp.json()}
    assert "REPORT_GENERATE" in actions
    assert "REPORT_EXPORT_JSON" in actions
    assert "REPORT_EXPORT_PDF" in actions
    assert not any("\\" in str(val) or "C:" in str(val) for val in pdf_resp.headers.values())


def test_empty_case_and_missing_provenance_handled_gracefully(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    admin_token = login_as(seeded_client, "Admin-01", test_passwords["Admin-01"])
    sup_token = login_as(seeded_client, "Supervisor-01", test_passwords["Supervisor-01"])

    # Create empty synthetic case FIR-700 and assign Analyst-007
    create_case = seeded_client.post(
        "/api/v1/cases",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"case_code": "FIR-700", "title": "Empty Onboarding Case", "description": "Zero records yet"},
    )
    assert create_case.status_code == 201
    analyst = db_session.scalar(select(User).where(User.username == "Analyst-007"))
    assert analyst is not None
    assign = seeded_client.post(
        "/api/v1/cases/FIR-700/assignments",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"user_id": str(analyst.id), "access_level": "ANALYZE"},
    )
    assert assign.status_code == 201

    analyst_token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {analyst_token}"}

    empty_resp = seeded_client.post("/api/v1/cases/FIR-700/reports", headers=headers, json={})
    assert empty_resp.status_code == 201, empty_resp.text
    empty_doc = empty_resp.json()["document"]
    assert empty_doc["executive_summary"]["entity_count"] == 0
    assert empty_doc["executive_summary"]["evidence_count"] == 0
    assert empty_doc["evidence_assessment"]["provenance_verification"]["status"] == "UNAVAILABLE"
    assert empty_doc["temporal_analysis"]["status"] == "UNAVAILABLE"

    # Empty PDF must also render valid PDF without failing
    pdf_resp = seeded_client.get(
        f"/api/v1/cases/FIR-700/reports/{empty_resp.json()['id']}/export/pdf",
        headers=headers,
    )
    assert pdf_resp.status_code == 200
    assert "UNAVAILABLE" in _extract_pdf_text(pdf_resp.content)

    # Partial evidence without provenance block -> provenance_status == FAILED
    case_700 = db_session.scalar(select(Case).where(Case.case_code == "FIR-700"))
    assert case_700 is not None
    from datetime import UTC, datetime

    partial_ev = EvidenceRecord(
        case_id=case_700.id,
        evidence_code="UNANCHORED-01",
        source_type="FIR",
        source_agency="Test Unit",
        occurred_at=datetime(2026, 2, 1, tzinfo=UTC),
        raw_payload={"note": "missing block"},
        canonical_sha256=hash_canonical_payload({"note": "missing block"}),
    )
    db_session.add(partial_ev)
    db_session.commit()

    # Wait - reassign Supervisor-01 on FIR-700 as well to verify cross-role access
    sup = db_session.scalar(select(User).where(User.username == "Supervisor-01"))
    assert sup is not None
    db_session.add(
        CaseAssignment(case_id=case_700.id, user_id=sup.id, access_level=AccessLevel.ANALYZE)
    )
    db_session.commit()

    fail_prov_resp = seeded_client.post(
        "/api/v1/cases/FIR-700/reports",
        headers={"Authorization": f"Bearer {sup_token}"},
        json={},
    )
    assert fail_prov_resp.status_code == 201
    assert fail_prov_resp.json()["provenance_status"] == "FAILED"
    issues = fail_prov_resp.json()["document"]["evidence_assessment"]["provenance_verification"]["issues"]
    assert any(i["issue_type"] == "MISSING_PROVENANCE_BLOCK" for i in issues)


def test_frozen_snapshot_stays_reproducible_after_case_mutation(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {token}"}

    v1 = seeded_client.post("/api/v1/cases/FIR-402/reports", headers=headers, json={}).json()
    v1_entity_count = v1["document"]["executive_summary"]["entity_count"]
    v1_sha = v1["snapshot_sha256"]

    # Mutate FIR-402 underlying case & add a new entity after v1 was generated
    case_402 = db_session.scalar(select(Case).where(Case.case_code == "FIR-402"))
    assert case_402 is not None
    case_402.title = "Modified Post-Report Title"
    case_402.status = CaseStatus.ARCHIVED
    db_session.add(
        Entity(
            case_id=case_402.id,
            entity_type="PERSON",
            canonical_key="person:post_snapshot_entity",
            display_label="Post Snapshot Suspect",
            attributes={},
        )
    )
    db_session.commit()

    # Fetching or exporting v1 MUST return the frozen snapshot, NOT the mutated live data
    v1_refetch = seeded_client.get(f"/api/v1/cases/FIR-402/reports/{v1['id']}", headers=headers).json()
    assert v1_refetch["snapshot_sha256"] == v1_sha
    assert v1_refetch["document"]["executive_summary"]["entity_count"] == v1_entity_count
    assert v1_refetch["document"]["metadata"]["case_title"] != "Modified Post-Report Title"

    v1_json = seeded_client.get(f"/api/v1/cases/FIR-402/reports/{v1['id']}/export/json", headers=headers).json()
    assert v1_json["executive_summary"]["entity_count"] == v1_entity_count

    # Generating v2 captures the new entity count and increments report_version
    v2 = seeded_client.post("/api/v1/cases/FIR-402/reports", headers=headers, json={}).json()
    assert v2["report_version"] == 2
    assert v2["document"]["executive_summary"]["entity_count"] == v1_entity_count + 1


def test_rbac_case_isolation_and_failed_generation_audit_integrity(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    analyst_token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    sup_token = login_as(seeded_client, "Supervisor-01", test_passwords["Supervisor-01"])
    admin_token = login_as(seeded_client, "Admin-01", test_passwords["Admin-01"])

    # Unauthenticated blocked
    assert seeded_client.post("/api/v1/cases/FIR-402/reports", json={}).status_code == 401
    assert seeded_client.get("/api/v1/cases/FIR-402/reports").status_code == 401

    # Generate a report on FIR-402 as Analyst-007
    r402 = seeded_client.post(
        "/api/v1/cases/FIR-402/reports",
        headers={"Authorization": f"Bearer {analyst_token}"},
        json={},
    ).json()

    # Cross-case access blocked (FIR-999)
    assert (
        seeded_client.post(
            "/api/v1/cases/FIR-999/reports",
            headers={"Authorization": f"Bearer {analyst_token}"},
            json={},
        ).status_code
        == 403
    )
    assert (
        seeded_client.get(
            f"/api/v1/cases/FIR-999/reports/{r402['id']}",
            headers={"Authorization": f"Bearer {analyst_token}"},
        ).status_code
        == 403
    )

    # Admin separation of duties: Admin cannot read/generate investigative case reports (403)
    assert (
        seeded_client.get(
            "/api/v1/cases/FIR-402/reports",
            headers={"Authorization": f"Bearer {admin_token}"},
        ).status_code
        == 403
    )

    # Invalid UUID route parameter blocked safely with 422 (no path traversal)
    assert (
        seeded_client.get(
            "/api/v1/cases/FIR-402/reports/..%2Fetc%2Fpasswd/export/pdf",
            headers={"Authorization": f"Bearer {analyst_token}"},
        ).status_code
        in (404, 422)
    )

    # Case mismatch: unknown report_id under FIR-402 returns 404
    assert (
        seeded_client.get(
            f"/api/v1/cases/FIR-402/reports/{uuid4()}",
            headers={"Authorization": f"Bearer {analyst_token}"},
        ).status_code
        == 404
    )

    # Downgrade Analyst-007 to READ on FIR-402 -> can export existing report, CANNOT generate new one
    analyst = db_session.scalar(select(User).where(User.username == "Analyst-007"))
    case_402 = db_session.scalar(select(Case).where(Case.case_code == "FIR-402"))
    assert analyst is not None and case_402 is not None
    assign = db_session.scalar(
        select(CaseAssignment).where(
            CaseAssignment.user_id == analyst.id,
            CaseAssignment.case_id == case_402.id,
        )
    )
    assert assign is not None
    assign.access_level = AccessLevel.READ
    db_session.commit()

    assert (
        seeded_client.get(
            f"/api/v1/cases/FIR-402/reports/{r402['id']}/export/json",
            headers={"Authorization": f"Bearer {analyst_token}"},
        ).status_code
        == 200
    )
    assert (
        seeded_client.post(
            "/api/v1/cases/FIR-402/reports",
            headers={"Authorization": f"Bearer {analyst_token}"},
            json={},
        ).status_code
        == 403
    )

    # Trigger failed generation as Supervisor-01 (invalid partial temporal window -> 422)
    ev_count_before = db_session.query(EvidenceRecord).count()
    prov_count_before = db_session.query(ProvenanceBlock).count()
    fail_gen = seeded_client.post(
        "/api/v1/cases/FIR-402/reports",
        headers={"Authorization": f"Bearer {sup_token}"},
        json={"baseline_start": "2026-01-01T00:00:00Z"},
    )
    assert fail_gen.status_code == 422

    # Evidence & provenance untouched, AND failed audit event persisted in isolated transaction!
    assert db_session.query(EvidenceRecord).count() == ev_count_before
    assert db_session.query(ProvenanceBlock).count() == prov_count_before
    failed_audit = db_session.scalar(
        select(AuditLog)
        .where(AuditLog.action == "REPORT_GENERATE", AuditLog.decision == AuditDecision.DENIED)
        .order_by(AuditLog.created_at.desc())
    )
    assert failed_audit is not None


def test_direct_db_snapshot_tampering_detected_on_get_pdf_and_json_and_audited(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    analyst_token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {analyst_token}"}

    # Generate two reports: report_ok remains untouched, report_tampered is altered directly in DB
    report_ok = seeded_client.post(
        "/api/v1/cases/FIR-402/reports",
        headers=headers,
        json={"analyst_notes": "Untouched baseline report"},
    ).json()
    report_tampered = seeded_client.post(
        "/api/v1/cases/FIR-402/reports",
        headers=headers,
        json={"analyst_notes": "Clean pre-tamper note"},
    ).json()
    tampered_uuid = UUID(report_tampered["id"])

    # Verify deterministic key-reordered canonical serialization produces identical digest
    row_tampered = db_session.scalar(
        select(InvestigationReport).where(InvestigationReport.id == tampered_uuid)
    )
    assert row_tampered is not None
    reordered = {
        k: copy.deepcopy(row_tampered.snapshot_payload[k])
        for k in reversed(list(row_tampered.snapshot_payload.keys()))
    }
    assert canonical_report_snapshot_sha256(reordered) == row_tampered.snapshot_sha256

    ev_digests_before = {
        r.evidence_code: r.canonical_sha256 for r in db_session.scalars(select(EvidenceRecord)).all()
    }
    block_hashes_before = {
        b.block_index: b.block_hash for b in db_session.scalars(select(ProvenanceBlock)).all()
    }

    # Directly tamper with stored snapshot_payload in DB WITHOUT updating snapshot_sha256
    mutated = copy.deepcopy(row_tampered.snapshot_payload)
    mutated["limitations_and_notes"]["analyst_notes"] = "FORGED_AFTER_GENERATION"
    row_tampered.snapshot_payload = mutated
    db_session.commit()

    # 1. GET report must reject tampered snapshot cleanly and never expose forged text
    get_resp = seeded_client.get(
        f"/api/v1/cases/FIR-402/reports/{tampered_uuid}",
        headers=headers,
    )
    assert get_resp.status_code == 409
    assert get_resp.json()["error"]["code"] == "REPORT_INTEGRITY_FAILED"
    assert "FORGED_AFTER_GENERATION" not in get_resp.text

    # 2. PDF export must reject tampered snapshot cleanly and never stream PDF bytes
    pdf_resp = seeded_client.get(
        f"/api/v1/cases/FIR-402/reports/{tampered_uuid}/export/pdf",
        headers=headers,
    )
    assert pdf_resp.status_code == 409
    assert pdf_resp.json()["error"]["code"] == "REPORT_INTEGRITY_FAILED"
    assert not pdf_resp.content.startswith(b"%PDF")

    # 3. JSON export must reject tampered snapshot cleanly and never expose forged text
    json_resp = seeded_client.get(
        f"/api/v1/cases/FIR-402/reports/{tampered_uuid}/export/json",
        headers=headers,
    )
    assert json_resp.status_code == 409
    assert json_resp.json()["error"]["code"] == "REPORT_INTEGRITY_FAILED"
    assert "FORGED_AFTER_GENERATION" not in json_resp.text

    # 4. Valid untouched snapshot still retrieves and exports cleanly
    assert (
        seeded_client.get(
            f"/api/v1/cases/FIR-402/reports/{report_ok['id']}",
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        seeded_client.get(
            f"/api/v1/cases/FIR-402/reports/{report_ok['id']}/export/pdf",
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        seeded_client.get(
            f"/api/v1/cases/FIR-402/reports/{report_ok['id']}/export/json",
            headers=headers,
        ).status_code
        == 200
    )

    # 5. Audit logs record integrity denials for GET, PDF export, and JSON export
    db_session.expire_all()
    for expected_action in ("REPORT_READ", "REPORT_EXPORT_PDF", "REPORT_EXPORT_JSON"):
        denied_entry = db_session.scalar(
            select(AuditLog)
            .where(
                AuditLog.case_code_requested == "FIR-402",
                AuditLog.action == expected_action,
                AuditLog.decision == AuditDecision.DENIED,
            )
            .order_by(AuditLog.created_at.desc())
        )
        assert denied_entry is not None, f"Missing DENIED audit entry for {expected_action}"
        assert "integrity verification failed" in denied_entry.decision_reason.lower()

    # 6. Evidence records and provenance blocks remain completely untouched
    ev_digests_after = {
        r.evidence_code: r.canonical_sha256 for r in db_session.scalars(select(EvidenceRecord)).all()
    }
    block_hashes_after = {
        b.block_index: b.block_hash for b in db_session.scalars(select(ProvenanceBlock)).all()
    }
    assert ev_digests_after == ev_digests_before
    assert block_hashes_after == block_hashes_before


def test_concurrent_report_generation_produces_unique_versions_with_valid_digests(
    seeded_client: TestClient,
    db_engine,
    db_session: Session,
) -> None:
    _ = seeded_client
    case_402 = db_session.scalar(select(Case).where(Case.case_code == "FIR-402"))
    analyst = db_session.scalar(select(User).where(User.username == "Analyst-007"))
    assert case_402 is not None and analyst is not None

    SessionFactory = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=db_engine,
        expire_on_commit=False,
    )

    def _worker(idx: int) -> tuple[int, str]:
        with SessionFactory() as sess:
            c = sess.scalar(select(Case).where(Case.id == case_402.id))
            u = sess.scalar(select(User).where(User.id == analyst.id))
            assert c is not None and u is not None
            rep = ReportService(sess).generate_report(
                case=c,
                actor=u,
                payload=InvestigationReportGenerateRequest(analyst_notes=f"Concurrent worker {idx}"),
            )
            return rep.report_version, rep.snapshot_sha256

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_worker, range(4)))

    versions = sorted(v for v, _sha in results)
    assert versions == [1, 2, 3, 4]
    assert len({sha for _v, sha in results}) == 4

    with SessionFactory() as check_sess:
        c = check_sess.scalar(select(Case).where(Case.id == case_402.id))
        u = check_sess.scalar(select(User).where(User.id == analyst.id))
        assert c is not None and u is not None
        rows = ReportService(check_sess).list_reports(case=c)
        assert len(rows) == 4
        for item in rows:
            verified = ReportService(check_sess).get_report(case=c, actor=u, report_id=item.id)
            assert verified.snapshot_sha256 == item.snapshot_sha256

