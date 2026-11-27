"""Tests for health probe, middleware, and error envelopes."""

from fastapi.testclient import TestClient

from app.api.v1 import health as health_module


def test_health_check_returns_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert "X-Request-ID" in response.headers

    body = response.json()
    assert body["status"] == "ok"
    assert body["app_name"] == "Nexus-CrimeNet"
    assert body["version"] == "2.0.0"
    assert body["database"]["connected"] is True
    assert body["database"]["detail"] is None


def test_health_check_returns_503_when_db_unhealthy(
    client: TestClient,
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        health_module,
        "check_database_health",
        lambda _db: (False, "connection refused"),
    )

    response = client.get("/api/v1/health")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["database"]["connected"] is False
    assert body["database"]["detail"] == "connection refused"
