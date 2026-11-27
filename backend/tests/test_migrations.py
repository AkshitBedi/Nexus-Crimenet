"""Tests verifying Alembic migrations apply and rollback cleanly."""

from pathlib import Path

from alembic.config import Config
from sqlalchemy import inspect

from alembic import command
from app.db.session import create_db_engine

EXPECTED_TABLES = {
    "audit_logs",
    "case_assignment_history",
    "case_assignments",
    "case_supervisor_reviews",
    "cases",
    "entities",
    "entity_resolution_candidates",
    "evidence_records",
    "evidence_reviews",
    "ingestion_batches",
    "investigation_reports",
    "investigation_tasks",
    "provenance_blocks",
    "relationships",
    "revoked_tokens",
    "source_records",
    "users",
}


def test_alembic_upgrade_and_downgrade_roundtrip(tmp_path: Path) -> None:
    db_path = tmp_path / "alembic_test.db"
    db_url = f"sqlite:///{db_path}"

    backend_dir = Path(__file__).resolve().parent.parent
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "head")

    engine = create_db_engine(db_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert EXPECTED_TABLES.issubset(tables)
    finally:
        engine.dispose()

    command.downgrade(alembic_cfg, "base")

    engine = create_db_engine(db_url)
    try:
        tables_after_downgrade = set(inspect(engine).get_table_names())
        assert EXPECTED_TABLES.isdisjoint(tables_after_downgrade)
    finally:
        engine.dispose()

    command.upgrade(alembic_cfg, "head")
