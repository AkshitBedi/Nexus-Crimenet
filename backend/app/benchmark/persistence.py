"""Explicit opt-in isolated database loader for benchmark ingestion testing.

SAFETY INVARIANT:
- Never modifies or writes synthetic benchmark datasets into the development database (`nexus_crimenet`).
- Never stores ground-truth labels inside application Case / Evidence / Entity tables.
"""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.benchmark.schemas import GeneratedSourceObservation
from app.domain.enums import AccessLevel, CaseStatus, UserRole
from app.models import Case, CaseAssignment, User
from app.schemas.milestone4 import IngestionBatchRequest
from app.services.ingestion_service import IngestionService


def assert_isolated_benchmark_db(db: Session) -> str:
    """Refuse execution if connected to the local development database `nexus_crimenet`."""
    bind = db.get_bind()
    url_str = str(bind.url)
    db_name = (bind.url.database or "").strip()
    if db_name == "nexus_crimenet":
        raise RuntimeError(
            "Refusing to ingest benchmark dataset into development database 'nexus_crimenet'. "
            "Connect to an isolated '*_test' or '*_benchmark' database explicitly."
        )
    if url_str.startswith("postgresql") and not (
        db_name.endswith("_test") or db_name.endswith("_benchmark") or db_name.endswith("_ci")
    ):
        raise RuntimeError(
            f"Benchmark persistence requires PostgreSQL database ending in '_test', '_benchmark', or '_ci' (got '{db_name}')."
        )
    return db_name or url_str


def ingest_benchmark_observations_into_case(
    db: Session,
    *,
    case_code: str,
    actor: User,
    observations: Sequence[GeneratedSourceObservation],
    batch_size: int = 100,
) -> dict[str, int]:
    """Ingest unlabelled Layer 1 synthetic observations through production IngestionService in chunks."""
    if not 1 <= batch_size <= 100:
        raise ValueError("batch_size must be between 1 and 100 to match IngestionBatchRequest constraints")
    assert_isolated_benchmark_db(db)

    case = db.scalar(select(Case).where(Case.case_code == case_code))
    if case is None:
        case = Case(
            case_code=case_code,
            title=f"Synthetic Benchmark Evaluation Case ({case_code})",
            description="Isolated benchmark observation ingestion case (ground truth excluded).",
            status=CaseStatus.ACTIVE,
            is_synthetic_demo=True,
        )
        db.add(case)
        db.flush()

    if actor.role != UserRole.ADMIN:
        existing_assign = db.scalar(
            select(CaseAssignment).where(
                CaseAssignment.user_id == actor.id,
                CaseAssignment.case_id == case.id,
            )
        )
        if existing_assign is None:
            db.add(
                CaseAssignment(
                    user_id=actor.id,
                    case_id=case.id,
                    access_level=AccessLevel.ANALYZE,
                    granted_by=actor.id,
                )
            )
            db.flush()
    db.commit()

    service = IngestionService(db)
    summary = {
        "batches": 0,
        "ingested": 0,
        "replays": 0,
        "entities_created": 0,
        "relationships_created": 0,
        "resolution_candidates_flagged": 0,
    }

    for idx in range(0, len(observations), batch_size):
        chunk = observations[idx : idx + batch_size]
        req = IngestionBatchRequest(
            batch_label=f"{case_code.lower()}-chunk-{idx // batch_size + 1:04d}",
            source_name="benchmark_generator_v1",
            records=[item.record for item in chunk],
        )
        resp = service.ingest_batch(case=case, actor=actor, payload=req)
        summary["batches"] += 1
        summary["ingested"] += resp.ingested_count
        summary["replays"] += resp.idempotent_replay_count
        summary["entities_created"] += resp.entities_created
        summary["relationships_created"] += resp.relationships_created
        summary["resolution_candidates_flagged"] += resp.resolution_candidates_flagged

    return summary
