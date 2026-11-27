"""Documented analytical projection from MultiDiGraph for centrality and communities."""

from collections import defaultdict
from math import log1p, prod

import networkx as nx

from app.domain.graph_models import (
    AggregatedEdge,
    AnalyticalProjectionResult,
    EntityCentralityMetrics,
    GraphObservationEdge,
)


def _source_deduplicated_noisy_or(observations: list[GraphObservationEdge]) -> tuple[float, int, int]:
    """Aggregate parallel observation weights while deduplicating repeated-source records.

    Methodology & Independence Assumption:
    1. Group observations by independent source key (`source_record_id` if present,
       otherwise `evidence_id`) and take the maximum weight within each source so
       duplicate observations from the same source record cannot inflate strength.
    2. Combine distinct source weights using bounded noisy-OR:
       `W = min(1.0, 1.0 - prod(1.0 - 0.85 * w_s for w_s in source_weights))`
       under a conditional independence assumption across distinct `source_record_id`s.
       (Single-modality correlation across separate records from the same agency/type
       is flagged explicitly during path discovery via SINGLE_MODALITY_RELIANCE.)

    Returns (aggregated_weight, distinct_evidence_count, distinct_source_count).
    """
    max_weight_by_source: dict[str, float] = {}
    distinct_evidence_ids: set[str] = set()

    for obs in observations:
        distinct_evidence_ids.add(obs.evidence_id)
        source_key = obs.source_record_id or obs.evidence_id
        bounded_w = max(0.0, min(1.0, float(obs.weight)))
        prev = max_weight_by_source.get(source_key, 0.0)
        if bounded_w > prev:
            max_weight_by_source[source_key] = bounded_w

    if not max_weight_by_source:
        return 0.0, 0, 0

    complement_product = prod(1.0 - (0.85 * w) for w in max_weight_by_source.values())
    combined = min(1.0, max(0.0, 1.0 - complement_product))
    return round(combined, 6), len(distinct_evidence_ids), len(max_weight_by_source)


def build_analytical_projection(
    multi_graph: nx.MultiDiGraph,
    *,
    louvain_seed: int = 42,
    bridge_betweenness_threshold: float = 0.20,
) -> AnalyticalProjectionResult:
    """Project MultiDiGraph into an undirected weighted analytical graph and compute metrics.

    Handles empty graphs, single-node graphs, and disconnected components safely.
    """
    projection = nx.Graph()

    for node_id, data in multi_graph.nodes(data=True):
        projection.add_node(node_id, **data)

    pair_observations: dict[tuple[str, str], list[GraphObservationEdge]] = defaultdict(list)
    for u, v, _key, edge_data in multi_graph.edges(keys=True, data=True):
        obs: GraphObservationEdge = edge_data["observation"]
        pair_key = (u, v) if u <= v else (v, u)
        pair_observations[pair_key].append(obs)

    aggregated_edges: list[AggregatedEdge] = []
    for (u, v), obs_list in sorted(pair_observations.items()):
        agg_weight, distinct_ev, distinct_src = _source_deduplicated_noisy_or(obs_list)
        distance = round(1.0 / max(agg_weight, 0.05), 6)

        rel_types = tuple(sorted({o.relation_type for o in obs_list}, key=lambda r: r.value))
        ev_codes = tuple(sorted({o.evidence_code for o in obs_list}))
        earliest = min(o.occurred_at for o in obs_list)
        latest = max(o.occurred_at for o in obs_list)

        projection.add_edge(
            u,
            v,
            weight=agg_weight,
            distance=distance,
            observation_count=len(obs_list),
            distinct_evidence_count=distinct_ev,
            distinct_source_count=distinct_src,
        )
        aggregated_edges.append(
            AggregatedEdge(
                source_entity_id=u,
                target_entity_id=v,
                observation_count=len(obs_list),
                distinct_evidence_count=distinct_ev,
                distinct_source_count=distinct_src,
                aggregated_weight=agg_weight,
                distance_weight=distance,
                relation_types=rel_types,
                evidence_codes=ev_codes,
                earliest_at=earliest,
                latest_at=latest,
            )
        )

    n_nodes = projection.number_of_nodes()
    n_edges = projection.number_of_edges()

    if n_nodes == 0:
        return AnalyticalProjectionResult(
            projection=projection,
            aggregated_edges=[],
            metrics_by_entity={},
            communities=[],
            community_count=0,
            network_density=0.0,
            connected_component_count=0,
            average_degree=0.0,
            bridge_entity_ids=[],
        )

    if n_edges == 0:
        pagerank = {n: 1.0 / n_nodes for n in projection.nodes()}
        betweenness = {n: 0.0 for n in projection.nodes()}
        raw_communities = [{n} for n in sorted(projection.nodes())]
    else:
        try:
            pagerank = nx.pagerank(projection, weight="weight")
        except ImportError:
            from networkx.algorithms.link_analysis.pagerank_alg import _pagerank_numpy

            pagerank = _pagerank_numpy(projection, weight="weight")
        betweenness = nx.betweenness_centrality(projection, weight="distance", normalized=True)
        raw_communities = list(
            nx.community.louvain_communities(projection, weight="weight", seed=louvain_seed)
        )

    # Sort communities deterministically by smallest node ID so cluster numbers stay stable
    sorted_communities = sorted(
        (sorted(list(comm)) for comm in raw_communities),
        key=lambda c: c[0],
    )
    community_by_node: dict[str, int] = {}
    for idx, comm_nodes in enumerate(sorted_communities, start=1):
        for nid in comm_nodes:
            community_by_node[nid] = idx

    articulation_pts = set(nx.articulation_points(projection)) if n_nodes >= 3 else set()

    # Graph-size-aware bridge threshold: for n >= 6, guard against small-chain false positives
    # by requiring betweenness to exceed both the baseline floor and mean + 0.5 * std.
    bc_values = [float(betweenness.get(n, 0.0)) for n in projection.nodes()]
    if n_nodes >= 6 and bc_values:
        mean_bc = sum(bc_values) / len(bc_values)
        var_bc = sum((v - mean_bc) ** 2 for v in bc_values) / len(bc_values)
        effective_bridge_threshold = max(bridge_betweenness_threshold, mean_bc + 0.5 * (var_bc ** 0.5))
    else:
        effective_bridge_threshold = bridge_betweenness_threshold

    metrics_by_entity: dict[str, EntityCentralityMetrics] = {}
    bridge_entity_ids: list[str] = []

    for node_id in sorted(projection.nodes()):
        node_data = projection.nodes[node_id]
        pr = round(float(pagerank.get(node_id, 0.0)), 6)
        bc = round(float(betweenness.get(node_id, 0.0)), 6)
        in_deg = int(multi_graph.in_degree(node_id))
        out_deg = int(multi_graph.out_degree(node_id))
        tot_deg = int(projection.degree(node_id))
        weighted_deg = round(
            sum(float(projection[node_id][nbr]["weight"]) for nbr in projection.neighbors(node_id)),
            6,
        )
        is_art = node_id in articulation_pts

        # Check if node connects neighbors belonging to >1 distinct communities or exceeds threshold
        neighbor_comms = {community_by_node[nbr] for nbr in projection.neighbors(node_id)}
        spans_communities = len(neighbor_comms | {community_by_node[node_id]}) > 1
        is_bridge = bc >= effective_bridge_threshold or (is_art and tot_deg >= 2 and spans_communities)

        if is_bridge:
            bridge_entity_ids.append(node_id)

        metrics_by_entity[node_id] = EntityCentralityMetrics(
            entity_id=node_id,
            display_label=str(node_data["display_label"]),
            entity_type=node_data["entity_type"],
            pagerank=pr,
            betweenness_centrality=bc,
            in_degree=in_deg,
            out_degree=out_deg,
            total_degree=tot_deg,
            weighted_degree=weighted_deg,
            community_id=community_by_node.get(node_id),
            is_articulation_point=is_art,
            is_bridge=is_bridge,
        )

    density = round(float(nx.density(projection)), 6) if n_nodes >= 2 else 0.0
    components = nx.number_connected_components(projection)
    avg_degree = round((2.0 * n_edges) / n_nodes, 6) if n_nodes > 0 else 0.0

    # Attach degree-aware Adamic-Adar hub-dampening attributes cleanly onto projection nodes/edges
    for nid in projection.nodes():
        deg = int(projection.degree(nid))
        projection.nodes[nid]["hub_degree"] = deg
        projection.nodes[nid]["adamic_adar_weight"] = round(1.0 / log1p(max(1, deg)), 6)

    for u, v, edge_data in projection.edges(data=True):
        max_deg = max(int(projection.degree(u)), int(projection.degree(v)))
        damp_factor = min(1.0, 1.0 / log1p(max(1, max_deg - 1))) if max_deg > 2 else 1.0
        damp_weight = round(float(edge_data["weight"]) * damp_factor, 6)
        edge_data["hub_dampened_weight"] = damp_weight
        edge_data["hub_distance"] = round(1.0 / max(damp_weight, 0.02), 6)

    return AnalyticalProjectionResult(
        projection=projection,
        aggregated_edges=aggregated_edges,
        metrics_by_entity=metrics_by_entity,
        communities=sorted_communities,
        community_count=len(sorted_communities),
        network_density=density,
        connected_component_count=components,
        average_degree=avg_degree,
        bridge_entity_ids=bridge_entity_ids,
    )
