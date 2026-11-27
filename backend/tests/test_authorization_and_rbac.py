"""RBAC and case-bound authorization regression tests across all protected endpoints."""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User
from tests.conftest import login_as

PROTECTED_GET_ENDPOINTS_402 = [
    "/api/v1/cases",
    "/api/v1/cases/FIR-402",
    "/api/v1/cases/FIR-402/entities",
    "/api/v1/cases/FIR-402/relationships",
    "/api/v1/cases/FIR-402/evidence",
    "/api/v1/cases/FIR-402/evidence/CDR-1827",
    "/api/v1/cases/FIR-402/audit",
    "/api/v1/cases/FIR-402/assignments",
    "/api/v1/admin/users",
]


def test_unauthenticated_access_rejected_across_all_protected_endpoints(
    seeded_client: TestClient,
) -> None:
    for endpoint in PROTECTED_GET_ENDPOINTS_402:
        resp = seeded_client.get(endpoint)
        assert resp.status_code == 401, f"Expected 401 on {endpoint}, got {resp.status_code}"

    assert seeded_client.post("/api/v1/cases", json={"case_code": "FIR-777", "title": "X"}).status_code == 401
    assert seeded_client.patch("/api/v1/cases/FIR-402/review", json={"review_notes": "test"}).status_code == 401
    assert seeded_client.post("/api/v1/admin/users", json={}).status_code == 401


def test_analyst_can_access_fir402_but_denied_fir999_and_supervisor_admin_ops(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {token}"}

    # Allowed on FIR-402
    assert seeded_client.get("/api/v1/cases/FIR-402", headers=headers).status_code == 200
    assert seeded_client.get("/api/v1/cases/FIR-402/entities", headers=headers).status_code == 200
    assert seeded_client.get("/api/v1/cases/FIR-402/relationships", headers=headers).status_code == 200
    assert seeded_client.get("/api/v1/cases/FIR-402/evidence", headers=headers).status_code == 200
    assert seeded_client.get("/api/v1/cases/FIR-402/evidence/CDR-1827", headers=headers).status_code == 200

    # Denied on unassigned FIR-999 across every investigative route
    for path in [
        "/api/v1/cases/FIR-999",
        "/api/v1/cases/FIR-999/entities",
        "/api/v1/cases/FIR-999/relationships",
        "/api/v1/cases/FIR-999/evidence",
        "/api/v1/cases/FIR-999/evidence/EVID-999-01",
    ]:
        resp = seeded_client.get(path, headers=headers)
        assert resp.status_code == 403, f"Expected 403 on {path}, got {resp.status_code}"
        assert resp.json()["error"]["code"] == "CASE_ACCESS_DENIED"

    # Denied supervisor & admin operations
    analyst = db_session.scalar(select(User).where(User.username == "Analyst-007"))
    assert analyst is not None

    assert (
        seeded_client.patch(
            "/api/v1/cases/FIR-402/review",
            headers=headers,
            json={"review_notes": "Attempted unauthorized review"},
        ).status_code
        == 403
    )
    assert seeded_client.get("/api/v1/cases/FIR-402/assignments", headers=headers).status_code == 403
    assert (
        seeded_client.post(
            "/api/v1/cases/FIR-402/assignments",
            headers=headers,
            json={"user_id": str(analyst.id), "access_level": "ADMIN"},
        ).status_code
        == 403
    )
    assert seeded_client.get("/api/v1/cases/FIR-402/audit", headers=headers).status_code == 403
    assert seeded_client.get("/api/v1/admin/users", headers=headers).status_code == 403
    assert (
        seeded_client.post(
            "/api/v1/cases",
            headers=headers,
            json={"case_code": "FIR-800", "title": "Unauthorized create"},
        ).status_code
        == 403
    )


def test_supervisor_permissions_and_boundaries(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    sup_token = login_as(seeded_client, "Supervisor-01", test_passwords["Supervisor-01"])
    headers = {"Authorization": f"Bearer {sup_token}"}

    # Supervisor can review assigned case FIR-402 and view its audit logs
    review_resp = seeded_client.patch(
        "/api/v1/cases/FIR-402/review",
        headers=headers,
        json={"review_notes": "Reviewed multi-hop CDR/UPI evidence chain"},
    )
    assert review_resp.status_code == 200
    assert review_resp.json()["review_notes"] == "Reviewed multi-hop CDR/UPI evidence chain"

    assert seeded_client.get("/api/v1/cases/FIR-402/audit", headers=headers).status_code == 200
    assert seeded_client.get("/api/v1/cases/FIR-402/assignments", headers=headers).status_code == 200

    # Supervisor CANNOT access unassigned FIR-999 or admin user/case creation
    assert seeded_client.get("/api/v1/cases/FIR-999", headers=headers).status_code == 403
    assert seeded_client.get("/api/v1/admin/users", headers=headers).status_code == 403
    assert (
        seeded_client.post(
            "/api/v1/cases",
            headers=headers,
            json={"case_code": "FIR-801", "title": "Supervisor cannot create case"},
        ).status_code
        == 403
    )

    # Supervisor can manage assignments on FIR-402 (revoke & restore Analyst-007)
    analyst = db_session.scalar(select(User).where(User.username == "Analyst-007"))
    assert analyst is not None
    del_resp = seeded_client.delete(
        f"/api/v1/cases/FIR-402/assignments/{analyst.id}",
        headers=headers,
    )
    assert del_resp.status_code == 204

    add_resp = seeded_client.post(
        "/api/v1/cases/FIR-402/assignments",
        headers=headers,
        json={"user_id": str(analyst.id), "access_level": "ANALYZE"},
    )
    assert add_resp.status_code == 201


def test_administrator_permissions_work_without_public_registration(
    seeded_client: TestClient,
    test_passwords: dict[str, str],
) -> None:
    admin_token = login_as(seeded_client, "Admin-01", test_passwords["Admin-01"])
    headers = {"Authorization": f"Bearer {admin_token}"}

    users_resp = seeded_client.get("/api/v1/admin/users", headers=headers)
    assert users_resp.status_code == 200
    assert len(users_resp.json()) == 3

    new_user_resp = seeded_client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "Analyst-009",
            "full_name": "Junior Analyst",
            "password": "ephemeral-test-password-99",
            "role": "ANALYST",
        },
    )
    assert new_user_resp.status_code == 201
    new_user_id = new_user_resp.json()["id"]
    assert "password_hash" not in new_user_resp.json()

    role_resp = seeded_client.patch(
        f"/api/v1/admin/users/{new_user_id}/role",
        headers=headers,
        json={"role": "SUPERVISOR"},
    )
    assert role_resp.status_code == 200
    assert role_resp.json()["role"] == "SUPERVISOR"

    # Admin can manage assignments on FIR-999 via explicit administrative permission
    assign_resp = seeded_client.post(
        "/api/v1/cases/FIR-999/assignments",
        headers=headers,
        json={"user_id": new_user_id, "access_level": "READ"},
    )
    assert assign_resp.status_code == 201
