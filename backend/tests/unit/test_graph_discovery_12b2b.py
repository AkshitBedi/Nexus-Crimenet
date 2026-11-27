"""Unit tests for Phase 12B2B Graph Relationship Discovery & Hub-Dampening Intelligence."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.benchmark.graph_compare import run_graph_comparison_benchmark
from app.domain.enums import EntityType, EvidenceSourceType, RelationshipType
from app.domain.graph_builder import build_temporal_graph
from app.domain.graph_models import GraphEntityNode, GraphObservationEdge
from app.domain.graph_projection import build_analytical_projection
from app.domain.path_discovery import (
    discover_global_candidate_relationships,
    discover_hidden_paths,
    discover_hidden_paths_baseline,
)


def _make_node(eid: str, etype: EntityType, label: str | None = None) -> GraphEntityNode:
    return GraphEntityNode(
        entity_id=eid,
        entity_type=etype,
        canonical_key=eid.lower(),
        display_label=label or eid,
    )


def _make_obs(
    oid: str,
    src: str,
    tgt: str,
    source_type: EvidenceSourceType,
    *,
    hours_offset: int = 0,
    confidence: float = 0.85,
) -> GraphObservationEdge:
    base = datetime(2026, 2, 1, 10, 0, tzinfo=UTC) + timedelta(hours=hours_offset)
    return GraphObservationEdge(
        observation_id=oid,
        source_entity_id=src,
        target_entity_id=tgt,
        relation_type=RelationshipType.ASSOCIATED_LOCATION,
        label="associated",
        weight=confidence,
        occurred_at=base,
        evidence_id=f"ev_{oid}",
        evidence_code=f"EV-{oid}",
        source_type=source_type,
        source_agency="TEST_AGENCY",
    )


def test_hub_dampening_penalizes_location_hub_vs_cross_modal_bridge() -> None:
    """High-degree LOCATION hub path is dampened below a corroborated cross-modal bridge."""
    nodes = [
        _make_node("P1", EntityType.PERSON, "Person 1"),
        _make_node("P2", EntityType.PERSON, "Person 2"),
        _make_node("P3", EntityType.PERSON, "Person 3"),
        _make_node("HUB_LOC", EntityType.LOCATION, "Busy Metro Station"),
        _make_node("PHONE_BRIDGE", EntityType.PHONE, "+919800000001"),
        _make_node("UPI_BRIDGE", EntityType.FINANCIAL_ACCOUNT, "bridge@okaxis"),
    ]
    # Add 10 background commuters to HUB_LOC so its degree is 12 (>= 6)
    for i in range(10):
        nodes.append(_make_node(f"COMMUTER_{i}", EntityType.PERSON, f"Commuter {i}"))

    obs: list[GraphObservationEdge] = []
    # P1 and P2 co-located at busy HUB_LOC (high-degree decoy hub)
    obs.append(_make_obs("obs_loc_1", "P1", "HUB_LOC", EvidenceSourceType.VEHICLE_ANPR, hours_offset=1))
    obs.append(_make_obs("obs_loc_2", "P2", "HUB_LOC", EvidenceSourceType.VEHICLE_ANPR, hours_offset=2))
    for i in range(10):
        obs.append(
            _make_obs(
                f"obs_comm_{i}",
                f"COMMUTER_{i}",
                "HUB_LOC",
                EvidenceSourceType.VEHICLE_ANPR,
                hours_offset=i + 3,
            )
        )

    # P1 and P3 linked via low-degree cross-modal phone + UPI bridges
    obs.append(_make_obs("obs_ph_1", "P1", "PHONE_BRIDGE", EvidenceSourceType.CDR, hours_offset=1))
    obs.append(_make_obs("obs_ph_2", "P3", "PHONE_BRIDGE", EvidenceSourceType.CDR, hours_offset=2))
    obs.append(_make_obs("obs_upi_1", "P1", "UPI_BRIDGE", EvidenceSourceType.UPI, hours_offset=3))
    obs.append(_make_obs("obs_upi_2", "P3", "UPI_BRIDGE", EvidenceSourceType.UPI, hours_offset=4))

    snapshot = build_temporal_graph(nodes, obs)
    projection = build_analytical_projection(snapshot.multi_graph)

    # Pairwise path check: HUB_LOC path carries HIGH_DEGREE_HUB_INTERMEDIARY signal
    hub_paths = discover_hidden_paths(
        snapshot,
        projection,
        source_entity_id="P1",
        target_entity_id="P2",
        max_hops=3,
    )
    assert hub_paths
    assert any(s.code == "HIGH_DEGREE_HUB_INTERMEDIARY" for s in hub_paths[0].contradictory_signals)

    # Baseline does not emit HIGH_DEGREE_HUB_INTERMEDIARY
    baseline_paths = discover_hidden_paths_baseline(
        snapshot,
        projection,
        source_entity_id="P1",
        target_entity_id="P2",
        max_hops=3,
    )
    assert baseline_paths
    assert all(s.code != "HIGH_DEGREE_HUB_INTERMEDIARY" for s in baseline_paths[0].contradictory_signals)

    # Global discovery ranks cross-modal (P1, P3) strictly above location-hub decoy (P1, P2)
    candidates = discover_global_candidate_relationships(snapshot, projection, max_hops=4, max_candidates=20)
    pair_order = [(c.entity_a_id, c.entity_b_id) for c in candidates]
    assert ("P1", "P3") in pair_order
    if ("P1", "P2") in pair_order:
        assert pair_order.index(("P1", "P3")) < pair_order.index(("P1", "P2"))

    # Non-culpability / investigative lead framing check
    top = candidates[0]
    assert "lead" in top.analytical_note.lower()
    assert "guilty" not in top.analytical_note.lower()
    assert top.best_path.observations


def test_global_discovery_preserves_multihop_and_adamic_adar_attributes() -> None:
    """Multi-hop PERSON pairs across distinct channels are surfaced with full explanations."""
    nodes = [
        _make_node("A", EntityType.PERSON, "Alice"),
        _make_node("B", EntityType.PERSON, "Bob"),
        _make_node("M1", EntityType.PHONE, "+919811111111"),
        _make_node("M2", EntityType.FINANCIAL_ACCOUNT, "m2@upi"),
    ]
    obs = [
        _make_obs("e1", "A", "M1", EvidenceSourceType.CDR, hours_offset=1),
        _make_obs("e2", "M1", "M2", EvidenceSourceType.FIR, hours_offset=2),
        _make_obs("e3", "M2", "B", EvidenceSourceType.UPI, hours_offset=3),
    ]
    snap = build_temporal_graph(nodes, obs)
    proj = build_analytical_projection(snap.multi_graph)

    assert "adamic_adar_weight" in proj.projection.nodes["M1"]
    assert "hub_dampened_weight" in proj.projection["A"]["M1"]

    cands = discover_global_candidate_relationships(snap, proj, max_hops=4, max_candidates=10)
    assert len(cands) == 1
    c = cands[0]
    assert (c.entity_a_id, c.entity_b_id) == ("A", "B")
    assert c.best_path.hop_count == 3
    assert len(c.distinct_modalities) == 3
    assert len(c.supporting_observation_ids) == 3


def test_zero_ground_truth_references_in_12b2b_production_modules() -> None:
    """Production graph modules must never import or mention GroundTruthBundle or ground_truth.json."""
    domain_dir = Path(__file__).resolve().parents[2] / "app" / "domain"
    for fname in ("graph_projection.py", "path_discovery.py"):
        text = (domain_dir / fname).read_text(encoding="utf-8")
        assert "GroundTruthBundle" not in text
        assert "ground_truth.json" not in text


def test_small_seed_graph_comparison_runner_executes() -> None:
    """Verify A/B comparison runner executes end-to-end on a small synthetic dataset."""
    report = run_graph_comparison_benchmark(
        seeds=[42],
        target_entities=180,
        target_observations=700,
        b1_global_cap=30,
        b2b_global_cap=50,
        scenario_a_cap=50,
    )
    assert len(report.per_seed) == 1
    assert "12B1_baseline" in report.aggregate
    assert "12B2B_hub_dampened" in report.aggregate
