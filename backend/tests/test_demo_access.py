"""Tests for public recruiter demo provisioning, login, case isolation, and read-only restrictions."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db import seed as seed_module
from app.db.seed import seed_database, seed_demo_account
from app.domain.enums import AccessLevel, UserRole
from app.models import Case, CaseAssignment, Entity, User
from tests.conftest import login_as


def test_demo_seeding_is_idempotent_and_creates_only_read_only_analyst(
    db_session: Session,
) -> None:
    first = seed_demo_account(db_session, demo_password="DemoRecruiterPass!2026")
    assert first.users_created == 1
    assert first.cases_created == 1
    assert first.assignments_created == 1
    assert first.entities_created > 0
    assert first.evidence_created > 0

    # Never creates ADMIN or SUPERVISOR accounts
    users = list(db_session.scalars(select(User)))
    assert len(users) == 1
    assert users[0].username == "Demo-Analyst"
    assert users[0].role == UserRole.ANALYST

    # Assignment is strictly READ on FIR-402
    case_402 = db_session.scalar(select(Case).where(Case.case_code == "FIR-402"))
    assert case_402 is not None
    assert case_402.is_synthetic_demo is True
    assign = db_session.scalar(
        select(CaseAssignment).where(
            CaseAssignment.user_id == users[0].id,
            CaseAssignment.case_id == case_402.id,
        )
    )
    assert assign is not None
    assert assign.access_level == AccessLevel.READ

    # Even if assignment was elevated, re-running seed_demo_account enforces READ and is idempotent
    assign.access_level = AccessLevel.ANALYZE
    db_session.commit()

    second = seed_demo_account(db_session, demo_password="DemoRecruiterPass!2026")
    assert second.users_created == 0
    assert second.cases_created == 0
    assert second.assignments_created == 0
    assert second.entities_created == 0
    assert second.evidence_created == 0
    db_session.refresh(assign)
    assert assign.access_level == AccessLevel.READ


def test_demo_account_login_case_isolation_and_read_only_restrictions(
    client: TestClient,
    db_session: Session,
) -> None:
    seed_database(
        db_session,
        analyst_password="AnalystPass!2026",
        supervisor_password="SupervisorPass!2026",
        admin_password="AdminPass!2026",
    )
    demo_pwd = "DemoRecruiterPass!2026"
    seed_demo_account(db_session, demo_password=demo_pwd)

    token = login_as(client, "Demo-Analyst", demo_pwd)
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Lists only assigned synthetic case FIR-402, never FIR-999
    cases_resp = client.get("/api/v1/cases", headers=headers)
    assert cases_resp.status_code == 200
    assert [c["case_code"] for c in cases_resp.json()] == ["FIR-402"]

    # 2. Read-only investigative & analytical inspection endpoints succeed
    assert client.get("/api/v1/cases/FIR-402", headers=headers).status_code == 200
    assert client.get("/api/v1/cases/FIR-402/graph", headers=headers).status_code == 200
    assert client.get("/api/v1/cases/FIR-402/reports", headers=headers).status_code == 200
    assert client.get("/api/v1/cases/FIR-402/workflow/tasks", headers=headers).status_code == 200

    p01 = db_session.scalar(select(Entity).where(Entity.canonical_key == "person:p01_arjun_mehta"))
    p02 = db_session.scalar(select(Entity).where(Entity.canonical_key == "person:p02_bilal_khan"))
    assert p01 is not None and p02 is not None
    assert (
        client.get(
            f"/api/v1/cases/FIR-402/analysis/hidden-links?source_entity_id={p01.id}&target_entity_id={p02.id}",
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/cases/FIR-402/analysis/evidence-evaluation?source_entity_id={p01.id}&target_entity_id={p02.id}",
            headers=headers,
        ).status_code
        == 200
    )
    assert client.post("/api/v1/cases/FIR-402/evidence/FIR-402/verify", headers=headers).status_code == 200

    # 3. Strict case isolation: cannot access FIR-999
    assert client.get("/api/v1/cases/FIR-999", headers=headers).status_code == 403
    assert client.get("/api/v1/cases/FIR-999/graph", headers=headers).status_code == 403

    # 4. Mutating / destructive / admin actions are strictly blocked (403)
    assert (
        client.post(
            "/api/v1/cases/FIR-402/ingestion/records",
            headers=headers,
            json={"source_type": "FIR", "records": []},
        ).status_code
        == 403
    )
    assert client.post("/api/v1/cases/FIR-402/reports", headers=headers, json={}).status_code == 403
    assert (
        client.post(
            "/api/v1/cases/FIR-402/workflow/tasks",
            headers=headers,
            json={"title": "Should be blocked", "priority": "LOW"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/cases/FIR-402/workflow/lifecycle",
            headers=headers,
            json={"target_status": "UNDER_REVIEW"},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/cases/FIR-402/audit", headers=headers).status_code == 403
    assert client.get("/api/v1/admin/users", headers=headers).status_code == 403
    assert (
        client.post(
            "/api/v1/cases",
            headers=headers,
            json={"case_code": "FIR-777", "title": "Unauthorized"},
        ).status_code
        == 403
    )


def test_production_demo_seeding_requires_seed_demo_password(
    db_session: Session,
    monkeypatch,
) -> None:
    prod_settings = Settings(
        environment="production",
        jwt_secret_key="a-very-strong-unique-production-signing-secret-value",
        cors_origins=["https://intel.example.gov"],
    )
    monkeypatch.setattr(seed_module, "get_settings", lambda: prod_settings)
    try:
        with pytest.raises(RuntimeError, match="SEED_DEMO_PASSWORD"):
            seed_demo_account(db_session)
    finally:
        get_settings.cache_clear()
