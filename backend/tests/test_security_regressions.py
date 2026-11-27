"""Regression tests for Milestone 2 security review fixes."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.seed import write_local_dev_credentials
from app.domain.enums import AccessLevel, AuditDecision
from app.models import AuditLog, Case, CaseAssignment, User
from tests.conftest import login_as


def test_supervisor_cannot_grant_admin_or_exceed_own_case_authority(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    sup_token = login_as(seeded_client, "Supervisor-01", test_passwords["Supervisor-01"])
    admin_token = login_as(seeded_client, "Admin-01", test_passwords["Admin-01"])

    analyst = db_session.scalar(select(User).where(User.username == "Analyst-007"))
    supervisor = db_session.scalar(select(User).where(User.username == "Supervisor-01"))
    admin = db_session.scalar(select(User).where(User.username == "Admin-01"))
    case_402 = db_session.scalar(select(Case).where(Case.case_code == "FIR-402"))
    assert analyst and supervisor and admin and case_402

    # 1. Supervisor (ANALYZE level) cannot grant ADMIN level -> 403 + persistent audit
    esc_resp = seeded_client.post(
        "/api/v1/cases/FIR-402/assignments",
        headers={"Authorization": f"Bearer {sup_token}"},
        json={"user_id": str(analyst.id), "access_level": "ADMIN"},
    )
    assert esc_resp.status_code == 403
    assert "Only administrators" in esc_resp.json()["error"]["message"]

    denied_audit = db_session.scalar(
        select(AuditLog).where(
            AuditLog.action == "CASE_ASSIGNMENT_GRANT",
            AuditLog.decision == AuditDecision.DENIED,
        )
    )
    assert denied_audit is not None

    # 2. Admin grants ADMIN-level case access to Admin-01; Supervisor cannot modify or revoke it
    admin_grant = seeded_client.post(
        "/api/v1/cases/FIR-402/assignments",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"user_id": str(admin.id), "access_level": "ADMIN"},
    )
    assert admin_grant.status_code == 201

    sup_overwrite = seeded_client.post(
        "/api/v1/cases/FIR-402/assignments",
        headers={"Authorization": f"Bearer {sup_token}"},
        json={"user_id": str(admin.id), "access_level": "READ"},
    )
    assert sup_overwrite.status_code == 403

    sup_revoke_admin = seeded_client.delete(
        f"/api/v1/cases/FIR-402/assignments/{admin.id}",
        headers={"Authorization": f"Bearer {sup_token}"},
    )
    assert sup_revoke_admin.status_code == 403

    # 3. Downgrade Supervisor's assignment to READ and ensure Supervisor cannot grant ANALYZE
    sup_assignment = db_session.scalar(
        select(CaseAssignment).where(
            CaseAssignment.user_id == supervisor.id,
            CaseAssignment.case_id == case_402.id,
        )
    )
    assert sup_assignment is not None
    sup_assignment.access_level = AccessLevel.READ
    db_session.commit()

    exceed_resp = seeded_client.post(
        "/api/v1/cases/FIR-402/assignments",
        headers={"Authorization": f"Bearer {sup_token}"},
        json={"user_id": str(analyst.id), "access_level": "ANALYZE"},
    )
    assert exceed_resp.status_code == 403


def test_authorization_uses_db_role_immediately_even_with_previously_issued_jwt(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    sup_token = login_as(seeded_client, "Supervisor-01", test_passwords["Supervisor-01"])
    admin_token = login_as(seeded_client, "Admin-01", test_passwords["Admin-01"])

    supervisor = db_session.scalar(select(User).where(User.username == "Supervisor-01"))
    assert supervisor is not None

    # Confirm supervisor review works before demotion
    ok_resp = seeded_client.patch(
        "/api/v1/cases/FIR-402/review",
        headers={"Authorization": f"Bearer {sup_token}"},
        json={"review_notes": "Initial review"},
    )
    assert ok_resp.status_code == 200

    # Admin demotes Supervisor-01 -> ANALYST in DB
    demote_resp = seeded_client.patch(
        f"/api/v1/admin/users/{supervisor.id}/role",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"role": "ANALYST"},
    )
    assert demote_resp.status_code == 200
    assert demote_resp.json()["role"] == "ANALYST"

    # Using the SAME pre-demotion JWT must immediately be rejected on supervisor endpoints
    denied_resp = seeded_client.patch(
        "/api/v1/cases/FIR-402/review",
        headers={"Authorization": f"Bearer {sup_token}"},
        json={"review_notes": "Stale token review attempt"},
    )
    assert denied_resp.status_code == 403

    # Deactivating the user in DB must immediately reject the existing JWT with 401
    supervisor_row = db_session.get(User, supervisor.id)
    assert supervisor_row is not None
    supervisor_row.is_active = False
    db_session.commit()

    inactive_resp = seeded_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {sup_token}"},
    )
    assert inactive_resp.status_code == 401


def test_login_rate_limiting_returns_429_and_persists_audit_event(
    seeded_client: TestClient,
    db_session: Session,
) -> None:
    limit = get_settings().login_rate_limit_attempts
    for _ in range(limit):
        resp = seeded_client.post(
            "/api/v1/auth/login",
            json={"username": "Analyst-007", "password": "wrong-password"},
        )
        assert resp.status_code == 401

    throttled = seeded_client.post(
        "/api/v1/auth/login",
        json={"username": "Analyst-007", "password": "wrong-password"},
    )
    assert throttled.status_code == 429
    assert throttled.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    assert int(throttled.headers["Retry-After"]) >= 1

    rl_audit = db_session.scalar(
        select(AuditLog).where(AuditLog.action == "LOGIN_RATE_LIMITED")
    )
    assert rl_audit is not None
    assert rl_audit.decision == AuditDecision.DENIED


def test_dev_credentials_writer_refuses_production_and_works_in_dev(
    tmp_path: Path,
    monkeypatch,
) -> None:
    cred_file = tmp_path / ".dev-credentials.json"
    written = write_local_dev_credentials({"Analyst-007": "ephemeral-dev-pw"}, target_path=cred_file)
    assert written.exists()
    assert "ephemeral-dev-pw" in written.read_text(encoding="utf-8")

    # Refuse in production
    settings = get_settings()
    monkeypatch.setattr(settings, "environment", "production")
    with pytest.raises(RuntimeError, match="production"):
        write_local_dev_credentials({"Analyst-007": "x"}, target_path=cred_file)
