"""PostgreSQL 16 integration tests for Phase 12A isolated benchmark ingestion & evaluation."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.benchmark.generator import generate_synthetic_dataset
from app.benchmark.metrics import PredictedEntityPair, evaluate_entity_resolution
from app.benchmark.persistence import ingest_benchmark_observations_into_case
from app.benchmark.schemas import BenchmarkGeneratorConfig
from app.core.security import hash_password
from app.domain.enums import UserRole
from app.models import (
    Case,
    Entity,
    EntityResolutionCandidate,
    EvidenceRecord,
    ProvenanceBlock,
    Relationship,
    User,
)
from app.services.graph_service import GraphIntelligenceService
from app.services.provenance_service import ProvenanceService


@pytest.mark.postgres
def test_pg_isolated_benchmark_ingestion_provenance_and_er_evaluation(
    pg_db_session: Session,
) -> None:
    """Ingest unlabelled synthetic benchmark observations into nexus_crimenet_test cleanly."""
    actor = User(
        username="BenchRunner-PG",
        full_name="Benchmark Runner (Synthetic Test)",
        password_hash=hash_password("isolated-pg-bench-test-secret"),
        role=UserRole.ANALYST,
        is_active=True,
    )
    pg_db_session.add(actor)
    pg_db_session.commit()
    pg_db_session.refresh(actor)

    bundle = generate_synthetic_dataset(
        BenchmarkGeneratorConfig(
            seed=77,
            target_entities=80,
            target_observations=220,
            scenario_a_clusters=2,
            scenario_b_episodes=2,
            scenario_c_groups=6,
        )
    )

    # Focus slice covering Scenarios A, B, C & duplicate replay without mutating nexus_crimenet
    slice_obs = bundle.source_observations[:160]
    summary = ingest_benchmark_observations_into_case(
        pg_db_session,
        case_code="BENCH-PG-S77",
        actor=actor,
        observations=slice_obs,
        batch_size=50,
    )

    assert summary["batches"] == 4
    assert summary["ingested"] > 0
    assert summary["entities_created"] > 20
    assert summary["relationships_created"] > 20

    case_row = pg_db_session.scalar(select(Case).where(Case.case_code == "BENCH-PG-S77"))
    assert case_row is not None

    ev_count = pg_db_session.scalar(
        select(func.count()).select_from(EvidenceRecord).where(EvidenceRecord.case_id == case_row.id)
    )
    prov_count = pg_db_session.scalar(
        select(func.count()).select_from(ProvenanceBlock).where(ProvenanceBlock.case_id == case_row.id)
    )
    assert ev_count == prov_count == summary["ingested"]

    rel_count = pg_db_session.scalar(
        select(func.count()).select_from(Relationship).where(Relationship.case_id == case_row.id)
    )
    assert (rel_count or 0) == summary["relationships_created"]

    # Verify PostgreSQL SHA-256 hash chain over all benchmark evidence records
    first_ev = pg_db_session.scalar(
        select(EvidenceRecord).where(EvidenceRecord.case_id == case_row.id).limit(1)
    )
    assert first_ev is not None
    prov_svc = ProvenanceService(pg_db_session)
    ver = prov_svc.verify_evidence_in_case(
        case=case_row,
        actor=actor,
        evidence_code=first_ev.evidence_code,
        verify_full_chain=True,
    )
    assert ver.verified is True
    assert ver.chain_verified is True
    assert ver.total_blocks_checked == summary["ingested"]

    # Build temporal graph analytics strictly from unlabelled persisted records
    graph_svc = GraphIntelligenceService(pg_db_session)
    graph_resp = graph_svc.get_temporal_graph(case=case_row)
    assert graph_resp.node_count > 20
    assert graph_resp.observation_count == summary["relationships_created"]

    # Evaluate DB-surfaced EntityResolutionCandidate pairs against isolated GroundTruthBundle
    cands = pg_db_session.scalars(select(EntityResolutionCandidate)).all()
    entities_by_id = {
        e.id: e.canonical_key for e in pg_db_session.scalars(select(Entity)).all()
    }
    pred_pairs = [
        PredictedEntityPair(
            surface_key_a=entities_by_id[c.source_entity_id],
            surface_key_b=entities_by_id[c.candidate_entity_id],
            score=c.similarity_score,
        )
        for c in cands
        if c.source_entity_id in entities_by_id and c.candidate_entity_id in entities_by_id
    ]
    er_eval = evaluate_entity_resolution(pred_pairs, bundle.ground_truth)
    assert er_eval.total_predicted_pairs == len(pred_pairs)
    assert er_eval.precision >= 0.0
