"""Tests for deterministic idempotent seeding and strict cross-case isolation."""

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.seed import seed_database
from app.models import (
    Case,
    CaseAssignment,
    Entity,
    EvidenceRecord,
    ProvenanceBlock,
    Relationship,
    User,
)
from tests.conftest import login_as


def test_seeder_is_idempotent_and_preserves_dated_relationships(
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    first = seed_database(
        db_session,
        analyst_password=test_passwords["Analyst-007"],
        supervisor_password=test_passwords["Supervisor-01"],
        admin_password=test_passwords["Admin-01"],
    )
    assert first.users_created == 3
    assert first.cases_created == 2
    assert first.assignments_created == 2
    assert first.entities_created == 27
    assert first.evidence_created == 11
    assert first.relationships_created == 23
    assert first.provenance_blocks_created == 11

    # Running seeder a second time must create zero duplicates
    second = seed_database(
        db_session,
        analyst_password=test_passwords["Analyst-007"],
        supervisor_password=test_passwords["Supervisor-01"],
        admin_password=test_passwords["Admin-01"],
    )
    assert second.users_created == 0
    assert second.cases_created == 0
    assert second.assignments_created == 0
    assert second.entities_created == 0
    assert second.evidence_created == 0
    assert second.relationships_created == 0
    assert second.provenance_blocks_created == 0

    assert db_session.scalar(select(func.count()).select_from(User)) == 3
    assert db_session.scalar(select(func.count()).select_from(Case)) == 2
    assert db_session.scalar(select(func.count()).select_from(CaseAssignment)) == 2
    assert db_session.scalar(select(func.count()).select_from(Entity)) == 27
    assert db_session.scalar(select(func.count()).select_from(EvidenceRecord)) == 11
    assert db_session.scalar(select(func.count()).select_from(Relationship)) == 23
    assert db_session.scalar(select(func.count()).select_from(ProvenanceBlock)) == 11

    # Verify BOTH Feb and Apr Bilal->Chandan UPI observations are preserved separately
    case_402 = db_session.scalar(select(Case).where(Case.case_code == "FIR-402"))
    assert case_402 is not None
    bilal_chandan_edges = list(
        db_session.scalars(
            select(Relationship).where(
                Relationship.case_id == case_402.id,
                Relationship.label.in_(["UPI Transfer ₹1.5L", "Recurring Transfer ₹1.8L"]),
            )
        ).all()
    )
    assert len(bilal_chandan_edges) == 2


def test_zero_cross_case_leakage_and_assignment_manipulation_blocked(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    analyst_token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    sup_token = login_as(seeded_client, "Supervisor-01", test_passwords["Supervisor-01"])
    analyst_headers = {"Authorization": f"Bearer {analyst_token}"}
    sup_headers = {"Authorization": f"Bearer {sup_token}"}

    # 1. Entities in FIR-402 must never include FIR-999 subjects
    ent_resp = seeded_client.get("/api/v1/cases/FIR-402/entities", headers=analyst_headers)
    assert ent_resp.status_code == 200
    ent_keys = {e["canonical_key"] for e in ent_resp.json()}
    assert "person:p01_arjun_mehta" in ent_keys
    assert "person:fir999_restricted_subject" not in ent_keys

    # 2. Evidence in FIR-402 must never return FIR-999 evidence
    ev_list_resp = seeded_client.get("/api/v1/cases/FIR-402/evidence", headers=analyst_headers)
    assert ev_list_resp.status_code == 200
    ev_codes = {ev["evidence_code"] for ev in ev_list_resp.json()}
    assert "CDR-1827" in ev_codes
    assert "EVID-999-01" not in ev_codes

    cross_ev = seeded_client.get(
        "/api/v1/cases/FIR-402/evidence/EVID-999-01",
        headers=analyst_headers,
    )
    assert cross_ev.status_code == 404

    # 3. Relationships in FIR-402 must equal strictly 22 FIR-402 observations
    rel_resp = seeded_client.get("/api/v1/cases/FIR-402/relationships", headers=analyst_headers)
    assert rel_resp.status_code == 200
    assert len(rel_resp.json()) == 22

    # 4. Neither Analyst-007 nor unassigned Supervisor-01 can manipulate FIR-999 assignments
    analyst = db_session.scalar(select(User).where(User.username == "Analyst-007"))
    assert analyst is not None
    for hdrs in (analyst_headers, sup_headers):
        resp = seeded_client.post(
            "/api/v1/cases/FIR-999/assignments",
            headers=hdrs,
            json={"user_id": str(analyst.id), "access_level": "ANALYZE"},
        )
        assert resp.status_code == 403
