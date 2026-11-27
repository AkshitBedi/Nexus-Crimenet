"""Audit persistence tests including rollback survival and secret redaction."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AuthorizationDeniedError
from app.domain.enums import AuditDecision
from app.domain.permissions import Permission
from app.models.audit import AuditLog
from app.models.user import User
from app.services.authorization_service import AuthorizationService
from tests.conftest import login_as


def test_login_and_case_access_allow_and_deny_are_audited(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    # 1. Failed login
    bad_pw = "super-secret-wrong-password-123"
    assert (
        seeded_client.post(
            "/api/v1/auth/login",
            json={"username": "Analyst-007", "password": bad_pw},
        ).status_code
        == 401
    )

    # 2. Successful login
    token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {token}"}

    # 3. Authorized evidence access
    assert (
        seeded_client.get(
            "/api/v1/cases/FIR-402/evidence/CDR-1827",
            headers=headers,
        ).status_code
        == 200
    )

    # 4. Denied FIR-999 access (HTTP 403)
    assert (
        seeded_client.get(
            "/api/v1/cases/FIR-999/entities",
            headers=headers,
        ).status_code
        == 403
    )

    logs = list(db_session.scalars(select(AuditLog).order_by(AuditLog.created_at.asc())).all())
    actions = [(log.action, log.case_code_requested, log.decision) for log in logs]

    assert ("LOGIN_FAILED", "SYSTEM", AuditDecision.DENIED) in actions
    assert ("LOGIN_SUCCESS", "SYSTEM", AuditDecision.AUTHORIZED) in actions
    assert ("EVIDENCE_ACCESS", "FIR-402", AuditDecision.AUTHORIZED) in actions
    assert ("CASE_ENTITY_LIST", "FIR-999", AuditDecision.DENIED) in actions

    # Ensure passwords, JWTs, and raw evidence payloads never appear in audit logs
    for log in logs:
        serialized = f"{log.query_summary} {log.decision_reason} {log.resource}"
        assert bad_pw not in serialized
        assert test_passwords["Analyst-007"] not in serialized
        assert token not in serialized
        assert "TWR-DL-CP-42" not in serialized


def test_denied_audit_record_survives_request_session_rollback(
    seeded_client: TestClient,
    db_session: Session,
) -> None:
    analyst = db_session.scalar(select(User).where(User.username == "Analyst-007"))
    assert analyst is not None

    authz = AuthorizationService(db_session)
    with pytest.raises(AuthorizationDeniedError):
        authz.authorize_case_access(
            user=analyst,
            case_code="FIR-999",
            permission=Permission.CASE_ENTITY_READ,
            action="ROLLBACK_SURVIVAL_PROBE",
            resource="/api/v1/cases/FIR-999/entities",
        )

    # Explicitly roll back the caller's session as FastAPI / error paths would do
    db_session.rollback()

    persisted = db_session.scalar(
        select(AuditLog).where(AuditLog.action == "ROLLBACK_SURVIVAL_PROBE")
    )
    assert persisted is not None
    assert persisted.decision == AuditDecision.DENIED
    assert persisted.case_code_requested == "FIR-999"
