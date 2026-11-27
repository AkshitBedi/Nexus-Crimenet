"""Integration tests for the protected Case API endpoints."""

from fastapi.testclient import TestClient

from tests.conftest import login_as


def test_admin_create_and_list_and_analyst_get_assigned_case(
    seeded_client: TestClient,
    test_passwords: dict[str, str],
) -> None:
    admin_token = login_as(seeded_client, "Admin-01", test_passwords["Admin-01"])
    analyst_token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])

    create_resp = seeded_client.post(
        "/api/v1/cases",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "case_code": "FIR-505",
            "title": "Synthetic Cyber Fraud Ring",
            "description": "Created by admin in integration test",
            "is_synthetic_demo": True,
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["case_code"] == "FIR-505"
    assert created["status"] == "ACTIVE"

    # Analyst sees only assigned cases (FIR-402)
    analyst_list = seeded_client.get(
        "/api/v1/cases",
        headers={"Authorization": f"Bearer {analyst_token}"},
    )
    assert analyst_list.status_code == 200
    assert [c["case_code"] for c in analyst_list.json()] == ["FIR-402"]

    get_resp = seeded_client.get(
        "/api/v1/cases/FIR-402",
        headers={"Authorization": f"Bearer {analyst_token}"},
    )
    assert get_resp.status_code == 200
    assert get_resp.json()["case_code"] == "FIR-402"


def test_duplicate_case_returns_409_conflict_envelope(
    seeded_client: TestClient,
    test_passwords: dict[str, str],
) -> None:
    admin_token = login_as(seeded_client, "Admin-01", test_passwords["Admin-01"])
    dup_resp = seeded_client.post(
        "/api/v1/cases",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"case_code": "FIR-402", "title": "Duplicate", "is_synthetic_demo": True},
    )
    assert dup_resp.status_code == 409
    err = dup_resp.json()["error"]
    assert err["code"] == "CONFLICT"
    assert err["details"]["case_code"] == "FIR-402"


def test_missing_case_returns_404_envelope(
    seeded_client: TestClient,
    test_passwords: dict[str, str],
) -> None:
    analyst_token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    resp = seeded_client.get(
        "/api/v1/cases/FIR-DOES-NOT-EXIST",
        headers={"Authorization": f"Bearer {analyst_token}"},
    )
    assert resp.status_code == 404
    err = resp.json()["error"]
    assert err["code"] == "NOT_FOUND"


def test_invalid_case_code_returns_422_validation_error(
    seeded_client: TestClient,
    test_passwords: dict[str, str],
) -> None:
    admin_token = login_as(seeded_client, "Admin-01", test_passwords["Admin-01"])
    resp = seeded_client.post(
        "/api/v1/cases",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"case_code": "invalid lowercase!", "title": "Bad Case"},
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
