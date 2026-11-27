"""Pytest fixtures for isolated database, FastAPI client, and seeded demo fixtures."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.seed import seed_database
from app.db.session import create_db_engine, get_db
from app.main import create_app
from app.models import Base


@pytest.fixture()
def db_engine(tmp_path: Path) -> Generator[Engine, None, None]:
    """Create an isolated SQLite test database with foreign keys enforced."""
    db_path = tmp_path / "test_nexus.db"
    engine = create_db_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(bind=engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def db_session(db_engine: Engine) -> Generator[Session, None, None]:
    """Provide a transactional SQLAlchemy session for model/service tests."""
    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=db_engine,
        expire_on_commit=False,
    )
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_engine: Engine) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the isolated test DB."""
    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=db_engine,
        expire_on_commit=False,
    )
    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def test_passwords() -> dict[str, str]:
    """Test-only synthetic credentials passed explicitly into seed_database."""
    return {
        "Analyst-007": "test-analyst-secret-01",
        "Supervisor-01": "test-supervisor-secret-02",
        "Admin-01": "test-admin-secret-03",
    }


@pytest.fixture()
def seeded_client(
    client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> TestClient:
    """TestClient pre-populated with deterministic synthetic users, cases, and records."""
    seed_database(
        db_session,
        analyst_password=test_passwords["Analyst-007"],
        supervisor_password=test_passwords["Supervisor-01"],
        admin_password=test_passwords["Admin-01"],
    )
    return client


def login_as(client: TestClient, username: str, password: str) -> str:
    """Helper to authenticate and return a Bearer access token."""
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return str(resp.json()["access_token"])
