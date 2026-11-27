"""Pure domain unit tests for NetworkX MultiDiGraph, projection, path discovery, and temporal analysis."""

from datetime import UTC, datetime

from app.domain.enums import EntityType, EvidenceSourceType, RelationshipType
from app.domain.graph_builder import build_temporal_graph
from app.domain.graph_models import GraphEntityNode, GraphObservationEdge
from app.domain.graph_projection import build_analytical_projection
from app.domain.path_discovery import discover_hidden_paths
from app.domain.temporal_analysis import compare_temporal_windows


def _dt(day: int, month: int = 1) -> datetime:
    return datetime(2026, month, day, 12, 0, tzinfo=UTC)


def _node(eid: str, label: str, etype: EntityType = EntityType.PERSON, city: str | None = None) -> GraphEntityNode:
    attrs = {"city": city} if city else {}
    return GraphEntityNode(
        entity_id=eid,
        entity_type=etype,
        canonical_key=f"{etype.value.lower()}:{eid}",
        display_label=label,
        attributes=attrs,
    )


def _obs(
    oid: str,
    src: str,
    tgt: str,
    *,
    day: int = 10,
    month: int = 1,
    weight: float = 0.85,
    ev_id: str | None = None,
    ev_code: str | None = None,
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
        evidence_id=ev_id or f"ev-{oid}",
        evidence_code=ev_code or f"EVID-{oid}",
        source_type=src_type,
        source_agency="Synthetic Test Agency",
        source_record_id=src_rec_id,
    )


def test_multiple_historical_edges_preserved_and_temporal_filtered() -> None:
    nodes = [_node("A", "Alpha"), _node("B", "Beta")]
    obs = [
        _obs("o1", "A", "B", day=5, month=1, weight=0.70, ev_code="CDR-1"),
        _obs("o2", "A", "B", day=10, month=2, weight=0.90, ev_code="UPI-2", src_type=EvidenceSourceType.UPI, rel_type=RelationshipType.UPI_TRANSFER),
        _obs("o3", "B", "A", day=15, month=3, weight=0.80, ev_code="CDR-3"),
    ]

    full = build_temporal_graph(nodes, obs)
    assert full.node_count == 2
    assert full.observation_count == 3
    assert len(full.multi_graph["A"]["B"]) == 2
    assert len(full.multi_graph["B"]["A"]) == 1

    jan_only = build_temporal_graph(nodes, obs, start_at=_dt(1, 1), end_at=_dt(31, 1))
    assert jan_only.observation_count == 1
    assert jan_only.multi_graph.has_edge("A", "B", key="o1")
    assert not jan_only.multi_graph.has_edge("A", "B", key="o2")


def test_empty_and_disconnected_graphs_handled_safely() -> None:
    empty_snap = build_temporal_graph([], [])
    empty_proj = build_analytical_projection(empty_snap.multi_graph)
    assert empty_snap.node_count == 0
    assert empty_snap.observation_count == 0
    assert empty_proj.community_count == 0
    assert empty_proj.network_density == 0.0
    assert empty_proj.metrics_by_entity == {}

    nodes = [_node("A", "A"), _node("B", "B"), _node("C", "C"), _node("D", "D")]
    obs = [
        _obs("o1", "A", "B", day=1),
        _obs("o2", "C", "D", day=2),
    ]
    disc_snap = build_temporal_graph(nodes, obs)
    disc_proj = build_analytical_projection(disc_snap.multi_graph)
    assert disc_proj.connected_component_count == 2
    assert disc_proj.community_count == 2
    assert discover_hidden_paths(disc_snap, disc_proj, source_entity_id="A", target_entity_id="D") == []


def test_pagerank_betweenness_bridge_and_louvain_determinism() -> None:
    # Dumbbell graph: cluster {A1, A2, A3} -- Bridge B -- cluster {C1, C2, C3}
    nodes = [
        _node("A1", "A1"), _node("A2", "A2"), _node("A3", "A3"),
        _node("B", "Bridge"),
        _node("C1", "C1"), _node("C2", "C2"), _node("C3", "C3"),
    ]
    obs = [
        _obs("e1", "A1", "A2"), _obs("e2", "A2", "A3"), _obs("e3", "A1", "A3"),
        _obs("e4", "A3", "B", weight=0.9),
        _obs("e5", "B", "C1", weight=0.9, src_type=EvidenceSourceType.UPI, rel_type=RelationshipType.UPI_TRANSFER),
        _obs("e6", "C1", "C2"), _obs("e7", "C2", "C3"), _obs("e8", "C1", "C3"),
    ]
    snap = build_temporal_graph(nodes, obs)
    proj1 = build_analytical_projection(snap.multi_graph, louvain_seed=42)
    proj2 = build_analytical_projection(snap.multi_graph, louvain_seed=42)

    assert proj1.communities == proj2.communities
    assert "B" in proj1.bridge_entity_ids

    top_bc = max(proj1.metrics_by_entity.values(), key=lambda m: m.betweenness_centrality)
    assert top_bc.entity_id == "B"
    assert proj1.metrics_by_entity["B"].pagerank > proj1.metrics_by_entity["A1"].pagerank


def test_duplicate_source_corroboration_not_inflated() -> None:
    nodes = [_node("A", "Alpha"), _node("B", "Beta")]

    # 5 observations all sharing the exact same source_record_id
    single_src_obs = [
        _obs(f"dup-{i}", "A", "B", day=10 + i, weight=0.80, ev_id="ev-1", src_rec_id="src-same")
        for i in range(5)
    ]
    snap_dup = build_temporal_graph(nodes, single_src_obs)
    proj_dup = build_analytical_projection(snap_dup.multi_graph)

    # 1 observation from the same source
    snap_one = build_temporal_graph(nodes, single_src_obs[:1])
    proj_one = build_analytical_projection(snap_one.multi_graph)

    # Aggregated weight MUST be identical because repeated observations share one source_record_id
    assert proj_dup.aggregated_edges[0].aggregated_weight == proj_one.aggregated_edges[0].aggregated_weight
    assert proj_dup.aggregated_edges[0].distinct_source_count == 1
    assert proj_dup.aggregated_edges[0].observation_count == 5

    # Contrast: 2 genuinely independent source_record_ids increase aggregated weight
    two_src_obs = [
        _obs("ind-1", "A", "B", day=10, weight=0.80, ev_id="ev-1", src_rec_id="src-1"),
        _obs("ind-2", "A", "B", day=11, weight=0.80, ev_id="ev-2", src_rec_id="src-2", src_type=EvidenceSourceType.UPI),
    ]
    proj_two = build_analytical_projection(build_temporal_graph(nodes, two_src_obs).multi_graph)
    assert proj_two.aggregated_edges[0].distinct_source_count == 2
    assert proj_two.aggregated_edges[0].aggregated_weight > proj_dup.aggregated_edges[0].aggregated_weight

    # Verify path discovery reports deduplication and single-source contradiction
    paths_dup = discover_hidden_paths(snap_dup, proj_dup, source_entity_id="A", target_entity_id="B")
    assert len(paths_dup) == 1
    assert paths_dup[0].independent_source_count == 1
    assert paths_dup[0].repeated_source_deduplicated_count == 4
    assert any(c.code == "SINGLE_SOURCE_RELIANCE" for c in paths_dup[0].contradictory_signals)


def test_weighted_path_ranking_max_hops_and_contradictions() -> None:
    # Two paths from S -> T:
    # Path 1 (2 hops, strong cross-modal, tight window): S -> M1 -> T
    # Path 2 (3 hops, weak, single-source, wide temporal span): S -> M2 -> M3 -> T
    nodes = [
        _node("S", "Source", city="Delhi"),
        _node("M1", "MidStrong"),
        _node("M2", "MidWeak1"),
        _node("M3", "MidWeak2"),
        _node("T", "Target", city="Noida"),
    ]
    obs = [
        _obs("p1a", "S", "M1", day=10, month=2, weight=0.95, ev_id="e1", src_rec_id="s1", src_type=EvidenceSourceType.CDR),
        _obs("p1b", "M1", "T", day=12, month=2, weight=0.95, ev_id="e2", src_rec_id="s2", src_type=EvidenceSourceType.UPI),
        _obs("p2a", "S", "M2", day=1, month=1, weight=0.40, ev_id="e3", src_rec_id="s3"),
        _obs("p2b", "M2", "M3", day=15, month=2, weight=0.40, ev_id="e3", src_rec_id="s3"),
        _obs("p2c", "M3", "T", day=25, month=4, weight=0.40, ev_id="e3", src_rec_id="s3"),
    ]
    snap = build_temporal_graph(nodes, obs)
    proj = build_analytical_projection(snap.multi_graph)

    # max_hops=1 should find 0 paths because no direct S-T edge exists
    assert discover_hidden_paths(snap, proj, source_entity_id="S", target_entity_id="T", max_hops=1) == []

    paths = discover_hidden_paths(snap, proj, source_entity_id="S", target_entity_id="T", max_hops=4)
    assert len(paths) == 2
    assert paths[0].path_entity_ids == ["S", "M1", "T"]
    assert paths[0].ranking_score > paths[1].ranking_score

    p0_contras = {c.code for c in paths[0].contradictory_signals}
    assert "NO_DIRECT_OBSERVATION" in p0_contras
    assert "GEOGRAPHIC_DISPERSION" in p0_contras

    p1_contras = {c.code for c in paths[1].contradictory_signals}
    assert {"SINGLE_SOURCE_RELIANCE", "WIDE_TEMPORAL_SPAN", "WEAK_HOP_WEIGHT"}.issubset(p1_contras)


def test_temporal_window_comparison_and_continuity_detection() -> None:
    nodes = [
        _node("P1", "Person 1"),
        _node("P2", "Person 2"),
        _node("PH_OLD", "Old Phone", etype=EntityType.PHONE),
        _node("PH_NEW", "New Phone", etype=EntityType.PHONE),
    ]
    obs = [
        # Jan baseline: P1 <-> PH_OLD, P2 <-> PH_OLD
        _obs("j1", "P1", "PH_OLD", day=10, month=1),
        _obs("j2", "P2", "PH_OLD", day=12, month=1),
        # Apr comparison: PH_OLD absent; PH_NEW communicates with P1 & P2
        _obs("a1", "P1", "PH_NEW", day=5, month=4),
        _obs("a2", "P2", "PH_NEW", day=7, month=4),
    ]
    all_ent = {n.entity_id: n for n in nodes}
    base_snap = build_temporal_graph(nodes, obs, start_at=_dt(1, 1), end_at=_dt(31, 1))
    comp_snap = build_temporal_graph(nodes, obs, start_at=_dt(1, 4), end_at=_dt(30, 4))
    base_proj = build_analytical_projection(base_snap.multi_graph)
    comp_proj = build_analytical_projection(comp_snap.multi_graph)

    diff = compare_temporal_windows(
        all_entities=all_ent,
        baseline_snapshot=base_snap,
        baseline_projection=base_proj,
        comparison_snapshot=comp_snap,
        comparison_projection=comp_proj,
        min_continuity_jaccard=0.5,
    )

    assert diff.new_entity_ids == ["PH_NEW"]
    assert diff.disappeared_entity_ids == ["PH_OLD"]
    assert len(diff.continuity_candidates) == 1
    cand = diff.continuity_candidates[0]
    assert cand.retired_entity_id == "PH_OLD"
    assert cand.candidate_entity_id == "PH_NEW"
    assert cand.jaccard_similarity == 1.0
    assert set(cand.shared_neighbor_ids) == {"P1", "P2"}
    assert any("Potential network continuity" in a for a in diff.alerts)
