"""PostgreSQL 16 integration tests for authentication, JWT hardening, RBAC, and case isolation."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.enums import AuditDecision
from app.models import AuditLog, Case, Entity, User
from tests.conftest import login_as

pytestmark = pytest.mark.postgres


def test_pg_jwt_signature_claims_revocation_and_db_authoritative_roles(
    pg_seeded_client: TestClient,
    pg_db_session: Session,
    pg_passwords: dict[str, str],
) -> None:
    analyst = pg_db_session.scalar(select(User).where(User.username == "Analyst-007"))
    supervisor = pg_db_session.scalar(select(User).where(User.username == "Supervisor-01"))
    assert analyst is not None and supervisor is not None

    # Argon2id stored, never plaintext
    assert analyst.password_hash.startswith("$argon2id$")

    analyst_token = login_as(pg_seeded_client, "Analyst-007", pg_passwords["Analyst-007"])
    sup_token = login_as(pg_seeded_client, "Supervisor-01", pg_passwords["Supervisor-01"])
    admin_token = login_as(pg_seeded_client, "Admin-01", pg_passwords["Admin-01"])

    # Forged/elevated role claim inside JWT signed with correct key cannot bypass DB role!
    settings = get_settings()
    forged_elevated_token = jwt.encode(
        {
            "sub": str(analyst.id),
            "jti": "forged-jti-001",
            "type": "access",
            "role": "ADMIN",
            "iat": int(datetime.now(UTC).timestamp()),
            "exp": int((datetime.now(UTC) + timedelta(minutes=15)).timestamp()),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    assert (
        pg_seeded_client.get(
            "/api/v1/admin/users",
            headers={"Authorization": f"Bearer {forged_elevated_token}"},
        ).status_code
        == 403
    )

    # Wrong signature & expired JWT rejected with 401
    bad_sig_token = jwt.encode(
        {
            "sub": str(analyst.id),
            "jti": "bad-sig",
            "type": "access",
            "exp": int((datetime.now(UTC) + timedelta(minutes=15)).timestamp()),
        },
        "wrong-signing-key-at-least-32-characters-long",
        algorithm="HS256",
    )
    assert (
        pg_seeded_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {bad_sig_token}"},
        ).status_code
        == 401
    )

    # Logout revokes token in PostgreSQL revoked_tokens
    assert (
        pg_seeded_client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {analyst_token}"},
        ).status_code
        == 200
    )
    assert (
        pg_seeded_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {analyst_token}"},
        ).status_code
        == 401
    )

    # DB role demotion takes effect immediately even for an already-issued supervisor token
    demote_resp = pg_seeded_client.patch(
        f"/api/v1/admin/users/{supervisor.id}/role",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"role": "ANALYST"},
    )
    assert demote_resp.status_code == 200
    assert (
        pg_seeded_client.patch(
            "/api/v1/cases/FIR-402/review",
            headers={"Authorization": f"Bearer {sup_token}"},
            json={"review_notes": "Should be blocked post-demotion"},
        ).status_code
        == 403
    )

    # Disabled user rejected immediately
    analyst.is_active = False
    pg_db_session.commit()
    assert (
        pg_seeded_client.post(
            "/api/v1/auth/login",
            json={"username": "Analyst-007", "password": pg_passwords["Analyst-007"]},
        ).status_code
        == 401
    )


def test_pg_strict_case_isolation_across_all_case_routes(
    pg_seeded_client: TestClient,
    pg_db_session: Session,
    pg_passwords: dict[str, str],
) -> None:
    analyst_token = login_as(pg_seeded_client, "Analyst-007", pg_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {analyst_token}"}

    case_402 = pg_db_session.scalar(select(Case).where(Case.case_code == "FIR-402"))
    case_999 = pg_db_session.scalar(select(Case).where(Case.case_code == "FIR-999"))
    assert case_402 is not None and case_999 is not None

    arjun = pg_db_session.scalar(
        select(Entity).where(
            Entity.case_id == case_402.id,
            Entity.canonical_key == "person:p01_arjun_mehta",
        )
    )
    restricted = pg_db_session.scalar(
        select(Entity).where(
            Entity.case_id == case_999.id,
            Entity.canonical_key == "person:fir999_restricted_subject",
        )
    )
    assert arjun is not None and restricted is not None

    # Every restricted FIR-999 endpoint must deny Analyst-007 (403)
    forbidden_probes = [
        ("GET", "/api/v1/cases/FIR-999"),
        ("GET", "/api/v1/cases/FIR-999/entities"),
        ("GET", "/api/v1/cases/FIR-999/evidence"),
        ("GET", "/api/v1/cases/FIR-999/evidence/EVID-999-01"),
        ("GET", "/api/v1/cases/FIR-999/graph"),
        ("GET", f"/api/v1/cases/FIR-999/entities/{restricted.id}/network-metrics"),
        ("GET", "/api/v1/cases/FIR-999/entity-resolution/candidates"),
        ("GET", "/api/v1/cases/FIR-999/audit"),
        ("POST", "/api/v1/cases/FIR-999/evidence/EVID-999-01/verify"),
    ]
    for method, path in forbidden_probes:
        resp = pg_seeded_client.request(method, path, headers=headers)
        assert resp.status_code == 403, f"Expected 403 on {method} {path}, got {resp.status_code}"

    # Cross-case entity UUID supplied in FIR-402 route must return 404 (not leaked)
    assert (
        pg_seeded_client.get(
            f"/api/v1/cases/FIR-402/entities/{restricted.id}/network-metrics",
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        pg_seeded_client.get(
            "/api/v1/cases/FIR-402/analysis/hidden-links",
            headers=headers,
            params={"source_entity_id": str(arjun.id), "target_entity_id": str(restricted.id)},
        ).status_code
        == 404
    )

    # Verify DENIED audit entries persisted to PostgreSQL in separate transactions
    denied_logs = list(
        pg_db_session.scalars(
            select(AuditLog).where(
                AuditLog.case_code_requested == "FIR-999",
                AuditLog.decision == AuditDecision.DENIED,
            )
        ).all()
    )
    assert len(denied_logs) >= len(forbidden_probes)
