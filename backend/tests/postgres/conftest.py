"""Isolated PostgreSQL 16 integration test fixtures.

SAFETY INVARIANT:
- Never targets the local development database (`nexus_crimenet`).
- Uses a dedicated isolated test database (`nexus_crimenet_test` locally or
  `POSTGRES_TEST_URL` / CI `nexus_crimenet_ci`).
"""

import os
from collections.abc import Generator
from pathlib import Path

import psycopg
import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from psycopg import sql
from sqlalchemy import Engine, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.db.seed import seed_database
from app.db.session import create_db_engine, get_db
from app.main import create_app

DEFAULT_PG_TEST_URL = (
    "postgresql+psycopg://nexus:nexus_dev_password_change_me@127.0.0.1:5432/nexus_crimenet_test"
)


def _resolve_pg_test_url() -> str:
    url = os.environ.get("POSTGRES_TEST_URL")
    if url:
        return url
    db_url = os.environ.get("DATABASE_URL")
    if db_url and db_url.startswith("postgresql") and not db_url.endswith("/nexus_crimenet"):
        return db_url
    return DEFAULT_PG_TEST_URL


def _assert_safe_test_database_name(db_url: str) -> str:
    parsed = make_url(db_url)
    db_name = (parsed.database or "").strip()
    if not db_name or db_name == "nexus_crimenet":
        raise RuntimeError(
            f"Refusing to run destructive PostgreSQL tests against database '{db_name or '<empty>'}'. "
            "Set POSTGRES_TEST_URL to an isolated test database (e.g. nexus_crimenet_test)."
        )
    if not (db_name.endswith("_test") or db_name.endswith("_ci")):
        raise RuntimeError(
            f"POSTGRES_TEST_URL database '{db_name}' must end with '_test' or '_ci' to protect non-test data."
        )
    return db_name


def _ensure_postgres_test_db_exists(db_url: str) -> None:
    db_name = _assert_safe_test_database_name(db_url)
    admin_url = make_url(db_url).set(
        drivername="postgresql",
        database="postgres",
    ).render_as_string(hide_password=False)

    with psycopg.connect(admin_url, autocommit=True, connect_timeout=4) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s",
            (db_name,),
        ).fetchone()
        if exists is None:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name)))


def _alembic_config(db_url: str) -> Config:
    backend_dir = Path(__file__).resolve().parents[2]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def _reset_public_schema(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))


@pytest.fixture(scope="session")
def pg_test_url() -> str:
    """Resolve and validate connectivity to an isolated PostgreSQL 16 test database."""
    url = _resolve_pg_test_url()
    require_pg = os.environ.get("REQUIRE_POSTGRES_TESTS", "0") == "1"
    try:
        _ensure_postgres_test_db_exists(url)
    except Exception as exc:
        if require_pg:
            raise RuntimeError(
                f"PostgreSQL 16 test database unavailable at '{make_url(url).render_as_string(hide_password=True)}': {exc}"
            ) from exc
        pytest.skip(f"PostgreSQL 16 test database unavailable: {exc}")
    return url


@pytest.fixture(scope="session")
def pg_session_engine(pg_test_url: str) -> Generator[Engine, None, None]:
    """Session-scoped PostgreSQL engine initialized cleanly via Alembic migrations."""
    engine = create_db_engine(pg_test_url)
    try:
        _reset_public_schema(engine)
        command.upgrade(_alembic_config(pg_test_url), "head")
        yield engine
    finally:
        _reset_public_schema(engine)
        engine.dispose()


@pytest.fixture()
def pg_engine(pg_session_engine: Engine, pg_test_url: str) -> Engine:
    """Reset PostgreSQL tables between integration tests so every test runs isolated."""
    with pg_session_engine.begin() as conn:
        conn.execute(
            text(
                """
                TRUNCATE TABLE
                    provenance_blocks,
                    audit_logs,
                    revoked_tokens,
                    evidence_reviews,
                    case_supervisor_reviews,
                    investigation_tasks,
                    case_assignment_history,
                    investigation_reports,
                    relationships,
                    entity_resolution_candidates,
                    evidence_records,
                    source_records,
                    ingestion_batches,
                    entities,
                    case_assignments,
                    cases,
                    users
                RESTART IDENTITY CASCADE
                """
            )
        )
    _ = pg_test_url
    return pg_session_engine


@pytest.fixture()
def pg_db_session(pg_engine: Engine) -> Generator[Session, None, None]:
    """Provide an isolated SQLAlchemy Session bound to the PostgreSQL test engine."""
    PgSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=pg_engine,
        expire_on_commit=False,
    )
    session = PgSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def pg_client(pg_engine: Engine) -> Generator[TestClient, None, None]:
    """FastAPI TestClient backed by live PostgreSQL 16."""
    PgSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=pg_engine,
        expire_on_commit=False,
    )
    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        db = PgSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture()
def pg_passwords() -> dict[str, str]:
    """Synthetic credentials used only inside isolated PostgreSQL integration tests."""
    return {
        "Analyst-007": "pg-test-analyst-secret-01",
        "Supervisor-01": "pg-test-supervisor-secret-02",
        "Admin-01": "pg-test-admin-secret-03",
    }


@pytest.fixture()
def pg_seeded_client(
    pg_client: TestClient,
    pg_db_session: Session,
    pg_passwords: dict[str, str],
) -> TestClient:
    """PostgreSQL TestClient seeded idempotently with FIR-402 and FIR-999."""
    seed_database(
        pg_db_session,
        analyst_password=pg_passwords["Analyst-007"],
        supervisor_password=pg_passwords["Supervisor-01"],
        admin_password=pg_passwords["Admin-01"],
    )
    return pg_client
