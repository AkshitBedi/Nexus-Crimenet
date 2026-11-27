"""Temporal graph window comparison and algorithmic network continuity detection."""

from collections import defaultdict

from app.domain.graph_models import (
    AnalyticalProjectionResult,
    CentralityDelta,
    CommunityChange,
    ContinuityCandidate,
    FrequencyDelta,
    GraphEntityNode,
    TemporalComparisonResult,
    TemporalGraphSnapshot,
)


def _pair_counts(snapshot: TemporalGraphSnapshot) -> dict[tuple[str, str], int]:
    counts: dict[tuple[str, str], int] = defaultdict(int)
    for u, v in snapshot.multi_graph.edges():
        pair = (u, v) if u <= v else (v, u)
        counts[pair] += 1
    return counts


def _relation_signatures(snapshot: TemporalGraphSnapshot) -> set[str]:
    sigs: set[str] = set()
    for u, v, data in snapshot.multi_graph.edges(data=True):
        sigs.add(f"{u}->{v}:{data['relation_type'].value}")
    return sigs


def compare_temporal_windows(
    *,
    all_entities: dict[str, GraphEntityNode],
    baseline_snapshot: TemporalGraphSnapshot,
    baseline_projection: AnalyticalProjectionResult,
    comparison_snapshot: TemporalGraphSnapshot,
    comparison_projection: AnalyticalProjectionResult,
    min_continuity_jaccard: float = 0.25,
) -> TemporalComparisonResult:
    """Compare baseline and comparison graph windows to compute structural & continuity deltas.

    All alerts and continuity candidates are derived strictly from computed graph differences.
    """
    base_nodes = set(baseline_snapshot.multi_graph.nodes())
    comp_nodes = set(comparison_snapshot.multi_graph.nodes())

    new_entity_ids = sorted(comp_nodes - base_nodes)
    disappeared_entity_ids = sorted(base_nodes - comp_nodes)

    base_obs_ids = {k for _u, _v, k in baseline_snapshot.multi_graph.edges(keys=True)}
    comp_obs_ids = {k for _u, _v, k in comparison_snapshot.multi_graph.edges(keys=True)}
    new_observation_ids = sorted(comp_obs_ids - base_obs_ids)

    base_sigs = _relation_signatures(baseline_snapshot)
    comp_sigs = _relation_signatures(comparison_snapshot)
    disappeared_relation_signatures = sorted(base_sigs - comp_sigs)

    # Frequency changes across entity pairs
    base_counts = _pair_counts(baseline_snapshot)
    comp_counts = _pair_counts(comparison_snapshot)
    all_pairs = sorted(set(base_counts.keys()) | set(comp_counts.keys()))
    frequency_changes: list[FrequencyDelta] = []
    for a, b in all_pairs:
        c_base = base_counts.get((a, b), 0)
        c_comp = comp_counts.get((a, b), 0)
        if c_base != c_comp:
            frequency_changes.append(
                FrequencyDelta(
                    entity_a_id=a,
                    entity_b_id=b,
                    entity_a_label=all_entities[a].display_label if a in all_entities else a,
                    entity_b_label=all_entities[b].display_label if b in all_entities else b,
                    baseline_count=c_base,
                    comparison_count=c_comp,
                    delta=c_comp - c_base,
                )
            )
    frequency_changes.sort(key=lambda x: (-abs(x.delta), x.entity_a_id, x.entity_b_id))

    # Centrality changes across entities active in either window
    centrality_changes: list[CentralityDelta] = []
    community_changes: list[CommunityChange] = []

    for nid in sorted(base_nodes | comp_nodes):
        m_base = baseline_projection.metrics_by_entity.get(nid)
        m_comp = comparison_projection.metrics_by_entity.get(nid)
        b_pr = m_base.pagerank if m_base else 0.0
        c_pr = m_comp.pagerank if m_comp else 0.0
        b_bc = m_base.betweenness_centrality if m_base else 0.0
        c_bc = m_comp.betweenness_centrality if m_comp else 0.0
        label = all_entities[nid].display_label if nid in all_entities else nid

        if abs(c_pr - b_pr) > 1e-6 or abs(c_bc - b_bc) > 1e-6:
            centrality_changes.append(
                CentralityDelta(
                    entity_id=nid,
                    display_label=label,
                    baseline_pagerank=b_pr,
                    comparison_pagerank=c_pr,
                    delta_pagerank=round(c_pr - b_pr, 6),
                    baseline_betweenness=b_bc,
                    comparison_betweenness=c_bc,
                    delta_betweenness=round(c_bc - b_bc, 6),
                )
            )

        b_comm = m_base.community_id if m_base else None
        c_comm = m_comp.community_id if m_comp else None
        if b_comm != c_comm:
            if b_comm is None:
                t_type = "ENTERED_NETWORK"
            elif c_comm is None:
                t_type = "LEFT_WINDOW"
            else:
                t_type = "CLUSTER_SHIFT"
            community_changes.append(
                CommunityChange(
                    entity_id=nid,
                    display_label=label,
                    baseline_community_id=b_comm,
                    comparison_community_id=c_comm,
                    transition_type=t_type,
                )
            )

    centrality_changes.sort(
        key=lambda x: (-abs(x.delta_betweenness), -abs(x.delta_pagerank), x.entity_id)
    )

    # Potential network continuity detection via neighborhood Jaccard similarity:
    # Compare disappeared entities in baseline against newly appearing same-type entities in comparison.
    continuity_candidates: list[ContinuityCandidate] = []
    base_proj = baseline_projection.projection
    comp_proj = comparison_projection.projection

    for retired_id in disappeared_entity_ids:
        if retired_id not in base_proj:
            continue
        retired_ent = all_entities.get(retired_id)
        if retired_ent is None:
            continue
        retired_neighbors = set(base_proj.neighbors(retired_id))
        if not retired_neighbors:
            continue

        for new_id in new_entity_ids:
            if new_id not in comp_proj:
                continue
            new_ent = all_entities.get(new_id)
            if new_ent is None or new_ent.entity_type != retired_ent.entity_type:
                continue
            new_neighbors = set(comp_proj.neighbors(new_id))
            if not new_neighbors:
                continue

            shared = sorted(retired_neighbors & new_neighbors)
            if not shared:
                continue
            union_size = len(retired_neighbors | new_neighbors)
            jaccard = round(len(shared) / union_size, 4) if union_size > 0 else 0.0
            if jaccard >= min_continuity_jaccard:
                shared_labels = [
                    all_entities[s].display_label if s in all_entities else s for s in shared
                ]
                low_support = len(shared) < 2
                caution_note = (
                    " Low-degree single-neighbor overlap (elevated coincidental-hub risk); candidate only —"
                    if low_support
                    else " Candidate identifier overlap (not identity proof) —"
                )
                continuity_candidates.append(
                    ContinuityCandidate(
                        retired_entity_id=retired_id,
                        retired_entity_label=retired_ent.display_label,
                        candidate_entity_id=new_id,
                        candidate_entity_label=new_ent.display_label,
                        entity_type=retired_ent.entity_type,
                        jaccard_similarity=jaccard,
                        shared_neighbor_ids=shared,
                        shared_neighbor_labels=shared_labels,
                        low_support_caution=low_support,
                        assessment=(
                            f"Potential network continuity candidate ({retired_ent.entity_type.value}): "
                            f"'{new_ent.display_label}' shares {len(shared)} persistent neighbor(s) "
                            f"with inactive '{retired_ent.display_label}' (Jaccard={jaccard:.2f})."
                            f"{caution_note} requires investigator verification."
                        ),
                    )
                )

    continuity_candidates.sort(key=lambda c: (-c.jaccard_similarity, c.retired_entity_id, c.candidate_entity_id))

    # Build alerts purely from computed graph metrics
    alerts: list[str] = []
    if new_entity_ids:
        alerts.append(
            f"Network expansion detected: {len(new_entity_ids)} newly active entity/entities in comparison window."
        )
    if new_observation_ids:
        alerts.append(
            f"{len(new_observation_ids)} new dated relationship observation(s) recorded in comparison window."
        )
    if disappeared_relation_signatures:
        alerts.append(
            f"{len(disappeared_relation_signatures)} relationship signature(s) from baseline did not recur in comparison window."
        )
    for cand in continuity_candidates:
        alerts.append(cand.assessment)
    if not alerts:
        alerts.append("No structural expansion or continuity shifts detected between the selected windows.")

    return TemporalComparisonResult(
        new_entity_ids=new_entity_ids,
        disappeared_entity_ids=disappeared_entity_ids,
        new_observation_ids=new_observation_ids,
        disappeared_relation_signatures=disappeared_relation_signatures,
        frequency_changes=frequency_changes,
        centrality_changes=centrality_changes,
        community_changes=community_changes,
        continuity_candidates=continuity_candidates,
        alerts=alerts,
    )
