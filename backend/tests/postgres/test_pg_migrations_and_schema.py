"""PostgreSQL 16 schema, Alembic migration, JSONB, constraints, and transaction tests."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from alembic import command
from app.db.seed import seed_database
from app.db.session import create_db_engine
from app.domain.enums import EntityType, EvidenceSourceType, RelationshipType
from app.domain.provenance import hash_canonical_payload
from app.models import Case, Entity, EvidenceRecord, Relationship
from tests.postgres.conftest import _alembic_config, _reset_public_schema

pytestmark = pytest.mark.postgres

EXPECTED_TABLES = {
    "audit_logs",
    "case_assignments",
    "cases",
    "entities",
    "entity_resolution_candidates",
    "evidence_records",
    "ingestion_batches",
    "provenance_blocks",
    "relationships",
    "revoked_tokens",
    "source_records",
    "users",
}


def test_pg_alembic_upgrade_downgrade_roundtrip_and_jsonb_types(pg_test_url: str) -> None:
    """Verify full Alembic upgrade/downgrade/upgrade roundtrip on live PostgreSQL 16."""
    engine = create_db_engine(pg_test_url)
    cfg = _alembic_config(pg_test_url)
    try:
        _reset_public_schema(engine)
        command.upgrade(cfg, "head")

        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert EXPECTED_TABLES.issubset(tables)

        # Verify PostgreSQL JSONB columns use native jsonb rather than text/json
        with engine.connect() as conn:
            jsonb_cols = conn.execute(
                text(
                    """
                    SELECT table_name, column_name, data_type
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND (table_name, column_name) IN (
                        ('entities', 'attributes'),
                        ('evidence_records', 'raw_payload'),
                        ('source_records', 'raw_content'),
                        ('relationships', 'attributes'),
                        ('entity_resolution_candidates', 'feature_breakdown')
                      )
                    """
                )
            ).fetchall()
            assert len(jsonb_cols) == 5
            assert all(row.data_type == "jsonb" for row in jsonb_cols)

        command.downgrade(cfg, "base")
        inspector_after = inspect(engine)
        assert EXPECTED_TABLES.isdisjoint(set(inspector_after.get_table_names()))

        command.upgrade(cfg, "head")
    finally:
        engine.dispose()


def test_pg_jsonb_queries_composite_fks_constraints_and_rollback(
    pg_db_session: Session,
) -> None:
    """Verify JSONB queries, case-consistency composite FKs, checks, and rollback on PostgreSQL 16."""
    case_a = Case(case_code="PG-CASE-A", title="PG Case A", is_synthetic_demo=True)
    case_b = Case(case_code="PG-CASE-B", title="PG Case B", is_synthetic_demo=True)
    pg_db_session.add_all([case_a, case_b])
    pg_db_session.flush()

    now = datetime.now(UTC)
    ent_a = Entity(
        case_id=case_a.id,
        entity_type=EntityType.PERSON,
        canonical_key="person:pg_alpha",
        display_label="Alpha Subject",
        attributes={"city": "Delhi", "tags": ["synthetic", "tier1"]},
    )
    ent_b = Entity(
        case_id=case_b.id,
        entity_type=EntityType.PERSON,
        canonical_key="person:pg_beta",
        display_label="Beta Subject",
        attributes={"city": "Mumbai"},
    )
    pg_db_session.add_all([ent_a, ent_b])
    pg_db_session.flush()

    payload = {"source": "PG_TEST", "nested": {"count": 2}}
    ev_a = EvidenceRecord(
        case_id=case_a.id,
        evidence_code="PG-EV-A1",
        source_type=EvidenceSourceType.CDR,
        source_agency="Synthetic Unit",
        occurred_at=now,
        raw_payload=payload,
        canonical_sha256=hash_canonical_payload(payload),
    )
    pg_db_session.add(ev_a)
    pg_db_session.commit()

    # JSONB containment query (@>) works natively on PostgreSQL
    matched = pg_db_session.execute(
        text("SELECT id FROM entities WHERE attributes @> CAST(:needle AS jsonb)"),
        {"needle": '{"city": "Delhi"}'},
    ).fetchall()
    assert len(matched) == 1
    assert matched[0][0] == ent_a.id

    # Cross-case composite FK rejection (Case A relationship pointing to Case B entity)
    cross_rel = Relationship(
        case_id=case_a.id,
        source_entity_id=ent_a.id,
        target_entity_id=ent_b.id,
        evidence_id=ev_a.id,
        relation_type=RelationshipType.CDR_CALL,
        label="Cross-case illegal link",
        weight=0.5,
        occurred_at=now,
    )
    pg_db_session.add(cross_rel)
    with pytest.raises(IntegrityError):
        pg_db_session.flush()
    pg_db_session.rollback()

    # Self-loop check constraint rejected by PostgreSQL
    self_rel = Relationship(
        case_id=case_a.id,
        source_entity_id=ent_a.id,
        target_entity_id=ent_a.id,
        evidence_id=ev_a.id,
        relation_type=RelationshipType.CDR_CALL,
        label="Self loop",
        weight=0.5,
        occurred_at=now,
    )
    pg_db_session.add(self_rel)
    with pytest.raises(IntegrityError):
        pg_db_session.flush()
    pg_db_session.rollback()

    # Verify rollback did not alter valid baseline state
    assert pg_db_session.scalar(select(Case).where(Case.case_code == "PG-CASE-A")) is not None


def test_pg_seed_database_is_idempotent(
    pg_db_session: Session,
    pg_passwords: dict[str, str],
) -> None:
    """Verify synthetic seeder executes idempotently on PostgreSQL 16."""
    first = seed_database(
        pg_db_session,
        analyst_password=pg_passwords["Analyst-007"],
        supervisor_password=pg_passwords["Supervisor-01"],
        admin_password=pg_passwords["Admin-01"],
    )
    second = seed_database(
        pg_db_session,
        analyst_password=pg_passwords["Analyst-007"],
        supervisor_password=pg_passwords["Supervisor-01"],
        admin_password=pg_passwords["Admin-01"],
    )
    assert first.users_created == 3
    assert first.cases_created == 2
    assert first.entities_created == 27
    assert first.provenance_blocks_created == 11
    assert second.users_created == 0
    assert second.cases_created == 0
    assert second.entities_created == 0
    assert second.provenance_blocks_created == 0
    _ = Engine
