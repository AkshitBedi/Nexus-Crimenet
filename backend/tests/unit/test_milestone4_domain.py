"""Unit tests for Part 0 graph refinements, entity resolution, evidence restraint, ML eval, and hash chain."""

from datetime import UTC, datetime

import pytest

from app.domain.entity_resolution import (
    compute_candidate_match,
    normalize_indian_phone,
    normalize_location,
    normalize_person_name,
    normalize_upi_vpa,
    normalize_vehicle_reg,
)
from app.domain.enums import EntityType, EvidenceSourceType, RelationshipType
from app.domain.evidence_intelligence import evaluate_evidence_between_entities
from app.domain.experimental_ml import run_experimental_ml_evaluation
from app.domain.graph_builder import build_temporal_graph
from app.domain.graph_models import GraphEntityNode, GraphObservationEdge
from app.domain.graph_projection import build_analytical_projection
from app.domain.path_discovery import discover_hidden_paths
from app.domain.provenance import (
    ChainBlockInput,
    compute_provenance_block_hash,
    hash_canonical_payload,
    verify_provenance_chain,
)
from app.domain.temporal_analysis import compare_temporal_windows


def _dt(day: int, month: int = 1) -> datetime:
    return datetime(2026, month, day, 12, 0, tzinfo=UTC)


def _node(eid: str, label: str, etype: EntityType = EntityType.PERSON) -> GraphEntityNode:
    return GraphEntityNode(
        entity_id=eid,
        entity_type=etype,
        canonical_key=f"{etype.value.lower()}:{eid}",
        display_label=label,
    )


def _obs(
    oid: str,
    src: str,
    tgt: str,
    *,
    day: int = 10,
    month: int = 1,
    weight: float = 0.85,
    src_rec_id: str | None = None,
    src_type: EvidenceSourceType = EvidenceSourceType.CDR,
    rel_type: RelationshipType = RelationshipType.CDR_CALL,
) -> GraphObservationEdge:
    return GraphObservationEdge(
        observation_id=oid,
        source_entity_id=src,
        target_entity_id=tgt,
        relation_type=rel_type,
        label=f"{rel_type.value}:{oid}",
        weight=weight,
        occurred_at=_dt(day, month),
        evidence_id=f"ev-{oid}",
        evidence_code=f"EV-{oid}",
        source_type=src_type,
        source_agency="Synthetic Agency",
        source_record_id=src_rec_id,
    )


def test_deterministic_entity_normalization() -> None:
    assert normalize_indian_phone("098110-23451").canonical_key == "phone:+919811023451"
    assert normalize_indian_phone("+91 98110 23451").display_label == "+91 98110 23451"
    assert normalize_vehicle_reg("dl-01 ab 4321").normalized_value == "DL01AB4321"
    assert normalize_upi_vpa("  Mehta.Arjun@OKHDFC ").canonical_key == "upi:mehta.arjun@okhdfc"
    assert normalize_person_name("Mr. Arjun   Mehta").canonical_key == "person:arjun_mehta"
    assert normalize_location("  Sector 18,   Noida ").canonical_key == "location:sector_18_noida"

    with pytest.raises(ValueError):
        normalize_indian_phone("12345")
    with pytest.raises(ValueError):
        normalize_vehicle_reg("INVALID")
    with pytest.raises(ValueError):
        normalize_upi_vpa("not-a-vpa")


def test_candidate_entity_resolution_surfaces_without_auto_merge() -> None:
    match_person = compute_candidate_match(
        EntityType.PERSON,
        label_a="Arjun Mehta",
        canonical_a="person:arjun_mehta",
        label_b="Arjun K Mehta",
        canonical_b="person:arjun_k_mehta",
    )
    assert match_person is not None
    assert match_person.similarity_score >= 0.70
    assert match_person.feature_breakdown["last_name_match"] is True

    match_upi = compute_candidate_match(
        EntityType.FINANCIAL_ACCOUNT,
        label_a="verma.trading@axisbank",
        canonical_a="upi:verma.trading@axisbank",
        label_b="verma.traders@okicici",
        canonical_b="upi:verma.traders@okicici",
    )
    assert match_upi is not None
    assert match_upi.similarity_score >= 0.65

    unrelated = compute_candidate_match(
        EntityType.PERSON,
        label_a="Arjun Mehta",
        canonical_a="person:arjun_mehta",
        label_b="Esha Singh",
        canonical_b="person:esha_singh",
    )
    assert unrelated is None


def test_evidence_evaluation_restraint_and_single_modality_flag() -> None:
    nodes = [_node("A", "Alpha"), _node("B", "Beta"), _node("C", "Gamma"), _node("Z", "Isolated")]
    # Multi-hop A -> B -> C backed by only ONE source_record_id => triggers restraint!
    obs = [
        _obs("1", "A", "B", src_rec_id="single-src", src_type=EvidenceSourceType.CDR),
        _obs("2", "B", "C", src_rec_id="single-src", src_type=EvidenceSourceType.CDR),
    ]
    snap = build_temporal_graph(nodes, obs, include_isolated=True)
    proj = build_analytical_projection(snap.multi_graph)

    restrained = evaluate_evidence_between_entities(
        snap,
        proj,
        source_entity_id="A",
        target_entity_id="C",
        source_label="Alpha",
        target_label="Gamma",
    )
    assert restrained.connected is True
    assert restrained.restraint_applied is True
    assert restrained.restraint_status == "INSUFFICIENT_EVIDENCE_RESTRAINED"
    assert "Insufficient evidence" in restrained.assessment_summary

    # Unconnected node Z => triggers restraint
    unconnected = evaluate_evidence_between_entities(
        snap,
        proj,
        source_entity_id="A",
        target_entity_id="Z",
        source_label="Alpha",
        target_label="Isolated",
    )
    assert unconnected.connected is False
    assert unconnected.restraint_applied is True
    assert unconnected.ranking_score == 0.0

    # Two distinct sources but single modality => SINGLE_MODALITY_RELIANCE contradiction flagged
    obs_single_mod = [
        _obs("10", "A", "B", src_rec_id="src-1", src_type=EvidenceSourceType.CDR),
        _obs("11", "B", "C", src_rec_id="src-2", src_type=EvidenceSourceType.CDR),
    ]
    snap2 = build_temporal_graph(nodes, obs_single_mod)
    proj2 = build_analytical_projection(snap2.multi_graph)
    paths = discover_hidden_paths(snap2, proj2, source_entity_id="A", target_entity_id="C")
    assert any(c.code == "SINGLE_MODALITY_RELIANCE" for c in paths[0].contradictory_signals)


def test_part0_path_truncation_fix_and_jaccard_low_support_caution() -> None:
    # Create a direct edge S-T (distance > 25 parallel 2-hop detours S-Mi-T so distance-only
    # ordering places all 25 detours before S-T). Our union with all_simple_paths keeps S-T!
    nodes = [_node("S", "S"), _node("T", "T")]
    obs = [_obs("direct", "S", "T", weight=0.40, src_rec_id="s-direct")]
    for i in range(25):
        mi = f"M{i}"
        nodes.append(_node(mi, mi))
        obs.append(_obs(f"sm{i}", "S", mi, weight=0.99, src_rec_id=f"sm{i}"))
        obs.append(_obs(f"mt{i}", mi, "T", weight=0.99, src_rec_id=f"mt{i}"))

    snap = build_temporal_graph(nodes, obs)
    proj = build_analytical_projection(snap.multi_graph)
    paths = discover_hidden_paths(snap, proj, source_entity_id="S", target_entity_id="T", max_hops=2, max_paths=30)
    assert any(p.path_entity_ids == ["S", "T"] for p in paths)

    # Low-degree single-neighbor Jaccard caution
    c_nodes = [
        _node("H", "Common Hub"),
        _node("PH_A", "Old Phone", EntityType.PHONE),
        _node("PH_B", "New Phone", EntityType.PHONE),
    ]
    c_obs = [
        _obs("c1", "H", "PH_A", day=5, month=1),
        _obs("c2", "H", "PH_B", day=5, month=4),
    ]
    base_s = build_temporal_graph(c_nodes, c_obs, start_at=_dt(1, 1), end_at=_dt(31, 1))
    comp_s = build_temporal_graph(c_nodes, c_obs, start_at=_dt(1, 4), end_at=_dt(30, 4))
    diff = compare_temporal_windows(
        all_entities={n.entity_id: n for n in c_nodes},
        baseline_snapshot=base_s,
        baseline_projection=build_analytical_projection(base_s.multi_graph),
        comparison_snapshot=comp_s,
        comparison_projection=build_analytical_projection(comp_s.multi_graph),
    )
    assert len(diff.continuity_candidates) == 1
    assert diff.continuity_candidates[0].low_support_caution is True
    assert "single-neighbor" in diff.continuity_candidates[0].assessment.lower()


def test_experimental_ml_reproducibility_and_evaluation_metrics() -> None:
    run1 = run_experimental_ml_evaluation(n_samples=500, seed=42)
    run2 = run_experimental_ml_evaluation(n_samples=500, seed=42)
    run_diff = run_experimental_ml_evaluation(n_samples=500, seed=99)

    assert run1 == run2
    assert run1.roc_auc != run_diff.roc_auc or run1.f1 != run_diff.f1
    assert run1.status == "EXPERIMENTAL_SYNTHETIC_EVALUATION_ONLY"
    assert 0.0 <= run1.precision <= 1.0
    assert 0.0 <= run1.recall <= 1.0
    assert 0.0 <= run1.f1 <= 1.0
    assert 0.5 <= run1.roc_auc <= 1.0
    assert 0.0 <= run1.brier_score <= 1.0
    assert len(run1.calibration_bins) >= 2
    assert len(run1.feature_importances) == 7
    assert "SYNTHETIC EXPERIMENTAL EVALUATION ONLY" in run1.disclaimer


def test_provenance_chain_detects_missing_reordered_and_altered_blocks() -> None:
    t0 = _dt(1, 1)
    p0 = {"id": "E0"}
    p1 = {"id": "E1"}
    p2 = {"id": "E2"}
    h0, h1, h2 = hash_canonical_payload(p0), hash_canonical_payload(p1), hash_canonical_payload(p2)

    bh0 = compute_provenance_block_hash(
        block_index=0, case_id="C1", evidence_id="E0", record_hash=h0, prev_block_hash="0" * 64, anchored_at=t0
    )
    bh1 = compute_provenance_block_hash(
        block_index=1, case_id="C1", evidence_id="E1", record_hash=h1, prev_block_hash=bh0, anchored_at=t0
    )
    bh2 = compute_provenance_block_hash(
        block_index=2, case_id="C1", evidence_id="E2", record_hash=h2, prev_block_hash=bh1, anchored_at=t0
    )

    valid_blocks = [
        ChainBlockInput(0, "C1", "E0", "E0", h0, "0" * 64, bh0, t0, h0, p0),
        ChainBlockInput(1, "C1", "E1", "E1", h1, bh0, bh1, t0, h1, p1),
        ChainBlockInput(2, "C1", "E2", "E2", h2, bh1, bh2, t0, h2, p2),
    ]
    assert verify_provenance_chain(valid_blocks).verified is True

    # Missing block #1 (gap 0 -> 2)
    missing_res = verify_provenance_chain([valid_blocks[0], valid_blocks[2]])
    assert missing_res.verified is False
    issue_types = {i.issue_type for i in missing_res.issues}
    assert "MISSING_OR_REORDERED_BLOCK" in issue_types
    assert "PREV_HASH_MISMATCH" in issue_types

    # Altered payload in block #1
    altered = list(valid_blocks)
    altered[1] = ChainBlockInput(1, "C1", "E1", "E1", h1, bh0, bh1, t0, h1, {"id": "E1-TAMPERED"})
    altered_res = verify_provenance_chain(altered)
    assert altered_res.verified is False
    assert any(i.issue_type == "PAYLOAD_HASH_MISMATCH" for i in altered_res.issues)
