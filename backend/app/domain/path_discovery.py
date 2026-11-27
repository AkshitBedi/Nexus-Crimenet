"""Explainable weighted hidden-relationship discovery with hub dampening & cross-modal global ranking."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import islice
from math import log1p

import networkx as nx

from app.domain.enums import EntityType, EvidenceSourceType
from app.domain.graph_models import (
    AnalyticalProjectionResult,
    GraphObservationEdge,
    PathExplanation,
    ScoreBreakdown,
    SignalItem,
    TemporalGraphSnapshot,
)


@dataclass(frozen=True)
class GlobalRelationshipCandidate:
    """Ranked multi-source relationship lead surfaced across an unlabelled case graph."""

    rank: int
    entity_a_id: str
    entity_b_id: str
    lead_score: float
    best_path: PathExplanation
    distinct_modalities: tuple[EvidenceSourceType, ...]
    disjoint_channel_count: int
    independent_source_count: int
    adamic_adar_score: float
    supporting_observation_ids: tuple[str, ...]
    analytical_note: str


def _deduplicate_observations_by_source(
    observations: list[GraphObservationEdge],
) -> tuple[list[GraphObservationEdge], int]:
    """Keep strongest representative observation per independent source record."""
    best_by_source: dict[str, GraphObservationEdge] = {}
    for obs in observations:
        key = obs.source_record_id or obs.evidence_id
        current = best_by_source.get(key)
        if current is None or obs.weight > current.weight:
            best_by_source[key] = obs

    deduped = sorted(best_by_source.values(), key=lambda o: o.occurred_at)
    repeated_count = len(observations) - len(deduped)
    return deduped, repeated_count


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _compute_temporal_relevance(
    hop_observations: list[list[GraphObservationEdge]],
    reference_time: datetime,
) -> tuple[float, float]:
    """Return (temporal_relevance in [0, 1], aligned_hop_span_days) across path observations."""
    all_obs = [obs for hop in hop_observations for obs in hop]
    if not all_obs:
        return 0.0, 0.0

    latest = max(_ensure_utc(o.occurred_at) for o in all_obs)
    ref_utc = _ensure_utc(reference_time)

    aligned_span_days = 0.0
    for idx in range(len(hop_observations) - 1):
        times_a = [_ensure_utc(o.occurred_at) for o in hop_observations[idx]]
        times_b = [_ensure_utc(o.occurred_at) for o in hop_observations[idx + 1]]
        if times_a and times_b:
            min_gap_sec = min(abs((tb - ta).total_seconds()) for ta in times_a for tb in times_b)
            aligned_span_days += min_gap_sec / 86400.0

    coherence = max(0.2, 1.0 - (aligned_span_days / 180.0))
    age_days = max(0.0, (ref_utc - latest).total_seconds() / 86400.0)
    recency = max(0.3, 1.0 - (age_days / 365.0))

    return round((0.65 * coherence) + (0.35 * recency), 6), round(aligned_span_days, 2)


def _score_and_explain_path(
    *,
    path_nodes: list[str],
    snapshot: TemporalGraphSnapshot,
    projection_result: AnalyticalProjectionResult,
    reference_time: datetime,
    enable_hub_dampening: bool = True,
) -> PathExplanation:
    multi_graph = snapshot.multi_graph
    projection = projection_result.projection
    hop_count = len(path_nodes) - 1
    is_direct = hop_count == 1

    hop_all_observations: list[list[GraphObservationEdge]] = []
    step_weights: list[float] = []

    for idx in range(hop_count):
        u = path_nodes[idx]
        v = path_nodes[idx + 1]
        step_weights.append(float(projection[u][v]["weight"]))

        step_obs: list[GraphObservationEdge] = []
        if multi_graph.has_edge(u, v):
            for _k, data in multi_graph[u][v].items():
                step_obs.append(data["observation"])
        if multi_graph.has_edge(v, u):
            for _k, data in multi_graph[v][u].items():
                step_obs.append(data["observation"])

        step_obs.sort(key=lambda o: o.occurred_at)
        hop_all_observations.append(step_obs)

    flat_observations = [obs for hop in hop_all_observations for obs in hop]
    deduped_obs, repeated_source_count = _deduplicate_observations_by_source(flat_observations)

    independent_sources = {obs.source_record_id or obs.evidence_id for obs in deduped_obs}
    distinct_modalities = {obs.source_type for obs in deduped_obs}

    relationship_strength = round(sum(step_weights) / hop_count, 6) if hop_count > 0 else 0.0

    modality_score = min(1.0, len(distinct_modalities) / 3.0)
    source_score = min(1.0, len(independent_sources) / 3.0)
    evidence_diversity = round((0.6 * modality_score) + (0.4 * source_score), 6)

    temporal_relevance, span_days = _compute_temporal_relevance(hop_all_observations, reference_time)
    hop_score = round(1.0 / max(1, hop_count), 6)

    supporting_signals: list[SignalItem] = []
    contradictory_signals: list[SignalItem] = []

    ev_codes_all = tuple(sorted({o.evidence_code for o in deduped_obs}))
    supporting_signals.append(
        SignalItem(
            code="MULTI_HOP_CORROBORATION" if not is_direct else "DIRECT_OBSERVATION",
            summary=(
                f"{len(independent_sources)} independent source record(s) across "
                f"{len(distinct_modalities)} modality type(s)"
            ),
            detail=(
                f"Modalities observed: {', '.join(sorted(m.value for m in distinct_modalities))}. "
                f"Repeated observations from identical sources deduplicated: {repeated_source_count}."
            ),
            evidence_codes=ev_codes_all,
        )
    )

    if len(distinct_modalities) >= 2:
        supporting_signals.append(
            SignalItem(
                code="CROSS_MODAL_LINKAGE",
                summary="Cross-source corroboration across distinct evidence types",
                detail="Path connects entities via heterogeneous data modalities rather than a single channel.",
                evidence_codes=ev_codes_all,
            )
        )

    for bridge_id in path_nodes[1:-1]:
        bridge_metrics = projection_result.metrics_by_entity.get(bridge_id)
        if bridge_metrics and bridge_metrics.is_bridge:
            supporting_signals.append(
                SignalItem(
                    code="STRUCTURAL_BRIDGE",
                    summary=f"Intermediary '{bridge_metrics.display_label}' acts as a network bridge",
                    detail=(
                        f"Betweenness centrality={bridge_metrics.betweenness_centrality:.4f}, "
                        f"connecting operational clusters."
                    ),
                )
            )

    contradiction_penalty = 0.0

    if not is_direct:
        contradiction_penalty += 0.12
        src_label = multi_graph.nodes[path_nodes[0]]["display_label"]
        tgt_label = multi_graph.nodes[path_nodes[-1]]["display_label"]
        contradictory_signals.append(
            SignalItem(
                code="NO_DIRECT_OBSERVATION",
                summary=f"No direct interaction observed between {src_label} and {tgt_label}",
                detail=f"Association is inferred exclusively across {hop_count} hops; requires field verification.",
            )
        )

    if len(independent_sources) <= 1:
        contradiction_penalty += 0.22
        contradictory_signals.append(
            SignalItem(
                code="SINGLE_SOURCE_RELIANCE",
                summary="Entire path relies on a single independent source record",
                detail=(
                    f"Only 1 independent source record backs this path "
                    f"({repeated_source_count} duplicate-source observation(s) discounted)."
                ),
                evidence_codes=ev_codes_all,
            )
        )
    else:
        if len(distinct_modalities) == 1:
            contradiction_penalty += 0.16 if (enable_hub_dampening and not is_direct) else 0.08
            only_modality = next(iter(distinct_modalities)).value
            contradictory_signals.append(
                SignalItem(
                    code="SINGLE_MODALITY_RELIANCE",
                    summary=f"All path observations originate from one modality ({only_modality})",
                    detail="Separate records share a single data modality and may not represent independent corroboration.",
                    evidence_codes=ev_codes_all,
                )
            )
        if repeated_source_count > 0:
            contradictory_signals.append(
                SignalItem(
                    code="DUPLICATE_SOURCE_OBSERVATIONS_DISCOUNTED",
                    summary=f"{repeated_source_count} repeated observation(s) from the same source deduplicated",
                    detail="Repeated entries from the same source record are not counted as independent corroboration.",
                    evidence_codes=ev_codes_all,
                )
            )

    if span_days > 60.0:
        contradiction_penalty += 0.10
        contradictory_signals.append(
            SignalItem(
                code="WIDE_TEMPORAL_SPAN",
                summary=f"Supporting observations span {span_days:.1f} days",
                detail="Wide temporal gap across hops weakens certainty of coordinated activity.",
            )
        )

    if step_weights and min(step_weights) < 0.60:
        contradiction_penalty += 0.10
        contradictory_signals.append(
            SignalItem(
                code="WEAK_HOP_WEIGHT",
                summary=f"Path contains low-strength hop (min weight={min(step_weights):.2f})",
                detail="Weak intermediary link lowers overall structural ranking.",
            )
        )

    # Phase 12B2B: Degree-aware hub dampening on internal intermediary nodes
    if enable_hub_dampening and len(path_nodes) >= 3:
        internal_nodes = path_nodes[1:-1]
        internal_degs = [int(projection.degree(nid)) for nid in internal_nodes]
        max_hub_deg = max(internal_degs) if internal_degs else 0
        has_high_location_hub = any(
            projection.nodes[nid].get("entity_type") == EntityType.LOCATION and projection.degree(nid) >= 6
            for nid in internal_nodes
        )
        if has_high_location_hub or max_hub_deg >= 6:
            hub_penalty = min(0.28, 0.08 * log1p(max(0, max_hub_deg - 4)))
            if has_high_location_hub:
                hub_penalty = min(0.32, hub_penalty + 0.10)
            contradiction_penalty += hub_penalty
            hub_labels = [
                f"{multi_graph.nodes[nid]['display_label']} (deg={projection.degree(nid)})"
                for nid in internal_nodes
                if projection.degree(nid) >= 6
            ]
            contradictory_signals.append(
                SignalItem(
                    code="HIGH_DEGREE_HUB_INTERMEDIARY",
                    summary=f"Path traverses high-degree shared hub(s): {', '.join(hub_labels[:2])}",
                    detail=(
                        "Adamic-Adar hub dampening applied because high-degree locations/merchants/fleets "
                        "create coincidental connections between unrelated entities."
                    ),
                )
            )

    src_city = multi_graph.nodes[path_nodes[0]].get("attributes", {}).get("city")
    tgt_city = multi_graph.nodes[path_nodes[-1]].get("attributes", {}).get("city")
    if src_city and tgt_city and src_city != tgt_city:
        has_shared_loc = any(
            multi_graph.nodes[nid].get("entity_type") and multi_graph.nodes[nid]["entity_type"].value == "LOCATION"
            for nid in path_nodes
        )
        if not has_shared_loc:
            contradiction_penalty += 0.05
            contradictory_signals.append(
                SignalItem(
                    code="GEOGRAPHIC_DISPERSION",
                    summary=f"Distinct primary cities ({src_city} vs {tgt_city}) with no shared location on path",
                    detail="Entities operate in separate primary jurisdictions; association may reflect indirect routing.",
                )
            )

    contradiction_penalty = round(min(0.65 if enable_hub_dampening else 0.60, contradiction_penalty), 6)

    raw_score = (
        (0.30 * relationship_strength)
        + (0.25 * evidence_diversity)
        + (0.20 * temporal_relevance)
        + (0.25 * hop_score)
        - contradiction_penalty
    )
    final_score = round(max(0.0, min(0.95, raw_score)), 4)

    path_labels = [str(multi_graph.nodes[nid]["display_label"]) for nid in path_nodes]

    limitations = [
        "Documented deterministic graph ranking score (not a calibrated ML probability or proof of culpability).",
        "Multi-hop paths indicate structural co-occurrence within synthetic case records and require investigator verification.",
    ]

    return PathExplanation(
        rank=0,
        ranking_score=final_score,
        hop_count=hop_count,
        is_direct=is_direct,
        path_entity_ids=path_nodes,
        path_labels=path_labels,
        observations=flat_observations,
        supporting_signals=supporting_signals,
        contradictory_signals=contradictory_signals,
        independent_source_count=len(independent_sources),
        repeated_source_deduplicated_count=repeated_source_count,
        score_breakdown=ScoreBreakdown(
            relationship_strength=relationship_strength,
            evidence_diversity=evidence_diversity,
            temporal_relevance=temporal_relevance,
            hop_score=hop_score,
            contradiction_penalty=contradiction_penalty,
            final_score=final_score,
        ),
        analytical_limitations=limitations,
    )


def _discover_paths_impl(
    snapshot: TemporalGraphSnapshot,
    projection_result: AnalyticalProjectionResult,
    *,
    source_entity_id: str,
    target_entity_id: str,
    max_hops: int = 4,
    max_paths: int = 5,
    reference_time: datetime | None = None,
    enable_hub_dampening: bool = True,
) -> list[PathExplanation]:
    if source_entity_id == target_entity_id:
        raise ValueError("source_entity_id and target_entity_id must differ")
    if max_hops < 1 or max_hops > 6:
        raise ValueError("max_hops must be between 1 and 6")

    projection = projection_result.projection
    if source_entity_id not in projection or target_entity_id not in projection:
        return []

    if not nx.has_path(projection, source_entity_id, target_entity_id):
        return []

    seen_paths: set[tuple[str, ...]] = set()
    candidate_paths: list[list[str]] = []

    for path in islice(
        nx.all_simple_paths(projection, source_entity_id, target_entity_id, cutoff=max_hops),
        64,
    ):
        key = tuple(path)
        if key not in seen_paths:
            seen_paths.add(key)
            candidate_paths.append(list(path))

    first_edge = next(iter(projection.edges(data=True)), None)
    has_hub_dist = first_edge is not None and "hub_distance" in first_edge[2]
    weight_attr = "hub_distance" if (enable_hub_dampening and has_hub_dist) else "distance"
    for path in islice(
        nx.shortest_simple_paths(projection, source_entity_id, target_entity_id, weight=weight_attr),
        max(max_paths * 4, 32),
    ):
        if len(path) - 1 <= max_hops:
            key = tuple(path)
            if key not in seen_paths:
                seen_paths.add(key)
                candidate_paths.append(list(path))

    if not candidate_paths:
        return []

    if reference_time is None:
        all_times = [
            data["occurred_at"]
            for _u, _v, data in snapshot.multi_graph.edges(data=True)
        ]
        ref_dt = max(all_times) if all_times else datetime.now(UTC)
    else:
        ref_dt = reference_time

    scored = [
        _score_and_explain_path(
            path_nodes=path,
            snapshot=snapshot,
            projection_result=projection_result,
            reference_time=ref_dt,
            enable_hub_dampening=enable_hub_dampening,
        )
        for path in candidate_paths
    ]

    scored.sort(key=lambda item: (-item.ranking_score, item.hop_count, item.path_entity_ids))

    ranked: list[PathExplanation] = []
    for idx, item in enumerate(scored[:max_paths], start=1):
        ranked.append(
            PathExplanation(
                rank=idx,
                ranking_score=item.ranking_score,
                hop_count=item.hop_count,
                is_direct=item.is_direct,
                path_entity_ids=item.path_entity_ids,
                path_labels=item.path_labels,
                observations=item.observations,
                supporting_signals=item.supporting_signals,
                contradictory_signals=item.contradictory_signals,
                independent_source_count=item.independent_source_count,
                repeated_source_deduplicated_count=item.repeated_source_deduplicated_count,
                score_breakdown=item.score_breakdown,
                analytical_limitations=item.analytical_limitations,
            )
        )
    return ranked


def discover_hidden_paths_baseline(
    snapshot: TemporalGraphSnapshot,
    projection_result: AnalyticalProjectionResult,
    *,
    source_entity_id: str,
    target_entity_id: str,
    max_hops: int = 4,
    max_paths: int = 5,
    reference_time: datetime | None = None,
) -> list[PathExplanation]:
    """Preserved Phase 12B1 baseline path ranker (without hub-dampening penalty)."""
    return _discover_paths_impl(
        snapshot,
        projection_result,
        source_entity_id=source_entity_id,
        target_entity_id=target_entity_id,
        max_hops=max_hops,
        max_paths=max_paths,
        reference_time=reference_time,
        enable_hub_dampening=False,
    )


def discover_hidden_paths(
    snapshot: TemporalGraphSnapshot,
    projection_result: AnalyticalProjectionResult,
    *,
    source_entity_id: str,
    target_entity_id: str,
    max_hops: int = 4,
    max_paths: int = 5,
    reference_time: datetime | None = None,
) -> list[PathExplanation]:
    """Discover, rank, and explain candidate paths between two entities with hub dampening."""
    return _discover_paths_impl(
        snapshot,
        projection_result,
        source_entity_id=source_entity_id,
        target_entity_id=target_entity_id,
        max_hops=max_hops,
        max_paths=max_paths,
        reference_time=reference_time,
        enable_hub_dampening=True,
    )


# ---------------------------------------------------------------------------
# Phase 12B2B: Whole-Graph Hub-Dampened Cross-Modal Candidate Discovery
# ---------------------------------------------------------------------------
def discover_global_candidate_relationships(
    snapshot: TemporalGraphSnapshot,
    projection_result: AnalyticalProjectionResult,
    *,
    target_entity_type: EntityType = EntityType.PERSON,
    max_hops: int = 4,
    max_candidates: int = 100,
    max_hub_degree_for_expansion: int = 24,
) -> list[GlobalRelationshipCandidate]:
    """Enumerate and rank global multi-hop relationship leads using Adamic-Adar hub dampening
    and cross-modal evidence aggregation across an unlabelled case graph.

    Never reads ground-truth labels and never asserts criminal culpability.
    """
    projection = projection_result.projection
    multi_graph = snapshot.multi_graph

    target_nodes = sorted(
        nid
        for nid, data in projection.nodes(data=True)
        if data.get("entity_type") == target_entity_type
    )
    target_set = set(target_nodes)
    if len(target_nodes) < 2:
        return []

    # Pre-index edge metadata between projection neighbors for O(1) lookup during bounded expansion
    pair_modalities: dict[tuple[str, str], set[EvidenceSourceType]] = {}
    pair_sources: dict[tuple[str, str], set[str]] = {}
    pair_obs_ids: dict[tuple[str, str], list[str]] = {}
    for u, v, _k, data in multi_graph.edges(keys=True, data=True):
        obs: GraphObservationEdge = data["observation"]
        pkey = (u, v) if u <= v else (v, u)
        pair_modalities.setdefault(pkey, set()).add(obs.source_type)
        pair_sources.setdefault(pkey, set()).add(obs.source_record_id or obs.evidence_id)
        pair_obs_ids.setdefault(pkey, []).append(obs.evidence_id)

    # Accumulate multi-path Adamic-Adar + cross-modal evidence per unordered target pair (u < v)
    agg_aa: dict[tuple[str, str], float] = defaultdict(float)
    agg_modalities: dict[tuple[str, str], set[EvidenceSourceType]] = defaultdict(set)
    agg_sources: dict[tuple[str, str], set[str]] = defaultdict(set)
    agg_channels: dict[tuple[str, str], set[tuple[str, str]]] = defaultdict(set)
    agg_obs: dict[tuple[str, str], set[str]] = defaultdict(set)
    agg_min_hops: dict[tuple[str, str], int] = {}
    agg_top_paths: dict[tuple[str, str], list[tuple[float, tuple[str, ...]]]] = defaultdict(list)

    def _can_expand_intermediate(nid: str) -> bool:
        etype = projection.nodes[nid].get("entity_type")
        deg = int(projection.degree(nid))
        if etype == EntityType.LOCATION:
            # Suppress high-degree public city/toll hub expansion that causes O(d^2) noise
            return deg <= 5
        return deg <= max_hub_degree_for_expansion

    # Bounded DFS from each target node up to max_hops (never exceeding 4 hops for enumeration)
    enum_hops = min(max_hops, 4)
    for src in target_nodes:
        # Stack: (current_node, path_tuple, aa_product)
        stack: list[tuple[str, tuple[str, ...], float]] = [(src, (src,), 1.0)]
        while stack:
            curr, path, aa_prod = stack.pop()
            depth = len(path) - 1
            if depth >= enum_hops:
                continue
            for nbr in projection.neighbors(curr):
                if nbr in path:
                    continue
                if nbr in target_set:
                    if nbr > src and depth >= 1:
                        pair = (src, nbr)
                        full_path = (*path, nbr)
                        # Record multi-path evidence across all hops
                        agg_aa[pair] += aa_prod
                        agg_channels[pair].add((full_path[1], full_path[-2]))
                        agg_min_hops[pair] = min(agg_min_hops.get(pair, 99), len(full_path) - 1)
                        top_list = agg_top_paths[pair]
                        top_list.append((aa_prod, full_path))
                        if len(top_list) > 5:
                            top_list.sort(key=lambda item: -item[0])
                            del top_list[5:]
                        for idx in range(len(full_path) - 1):
                            a, b = full_path[idx], full_path[idx + 1]
                            ep = (a, b) if a <= b else (b, a)
                            agg_modalities[pair].update(pair_modalities.get(ep, ()))
                            agg_sources[pair].update(pair_sources.get(ep, ()))
                            agg_obs[pair].update(pair_obs_ids.get(ep, ()))
                    # Also allow passing through a target node only if low-degree
                    if depth + 1 < enum_hops and _can_expand_intermediate(nbr):
                        nbr_deg = max(2, int(projection.degree(nbr)))
                        stack.append((nbr, (*path, nbr), aa_prod * (1.0 / log1p(nbr_deg))))
                elif depth + 1 < enum_hops and _can_expand_intermediate(nbr):
                    nbr_deg = max(2, int(projection.degree(nbr)))
                    stack.append((nbr, (*path, nbr), aa_prod * (1.0 / log1p(nbr_deg))))

    # Rank candidate pairs via transparent cross-modal + Adamic-Adar + channel diversity score
    prelim_scored: list[tuple[float, tuple[str, str]]] = []
    for pair, aa_sum in agg_aa.items():
        mods = agg_modalities[pair]
        chans = agg_channels[pair]
        srcs = agg_sources[pair]
        mod_score = min(1.0, len(mods) / 3.0)
        chan_score = min(1.0, len(chans) / 2.0)
        src_score = min(1.0, len(srcs) / 4.0)
        aa_norm = min(1.0, aa_sum / 1.4)
        single_mod_penalty = 0.24 if len(mods) <= 1 else 0.0
        prelim = (
            (0.36 * mod_score)
            + (0.28 * chan_score)
            + (0.20 * aa_norm)
            + (0.16 * src_score)
            - single_mod_penalty
        )
        prelim_scored.append((prelim, pair))

    prelim_scored.sort(key=lambda x: (-x[0], x[1][0], x[1][1]))
    top_candidates = prelim_scored[: max(max_candidates * 2, max_candidates)]

    all_times = [data["occurred_at"] for _u, _v, data in multi_graph.edges(data=True)]
    ref_time = max(all_times) if all_times else datetime.now(UTC)

    candidates: list[GlobalRelationshipCandidate] = []
    for prelim, (u, v) in top_candidates:
        raw_paths = [list(p) for _aa, p in agg_top_paths.get((u, v), ())]
        if not raw_paths:
            continue
        scored_paths = [
            _score_and_explain_path(
                path_nodes=p,
                snapshot=snapshot,
                projection_result=projection_result,
                reference_time=ref_time,
                enable_hub_dampening=True,
            )
            for p in raw_paths
        ]
        scored_paths.sort(key=lambda item: (-item.ranking_score, item.hop_count))
        best = scored_paths[0]
        mods = tuple(sorted(agg_modalities[(u, v)], key=lambda m: m.value))
        chans = len(agg_channels[(u, v)])
        srcs = len(agg_sources[(u, v)])
        aa_val = round(agg_aa[(u, v)], 6)

        # Combine aggregated cross-modal channel signal with best hub-dampened path score
        combined_score = round(
            max(0.0, min(0.95, (0.55 * prelim) + (0.45 * best.ranking_score))),
            4,
        )
        note = (
            f"Multi-path analytical lead across {len(mods)} modality(ies), {chans} disjoint channel(s), "
            f"Adamic-Adar={aa_val:.3f} (investigative lead only; requires verification)."
        )
        candidates.append(
            GlobalRelationshipCandidate(
                rank=0,
                entity_a_id=u,
                entity_b_id=v,
                lead_score=combined_score,
                best_path=best,
                distinct_modalities=mods,
                disjoint_channel_count=chans,
                independent_source_count=srcs,
                adamic_adar_score=aa_val,
                supporting_observation_ids=tuple(sorted(agg_obs[(u, v)])),
                analytical_note=note,
            )
        )

    candidates.sort(key=lambda c: (-c.lead_score, -len(c.distinct_modalities), c.entity_a_id, c.entity_b_id))
    ranked: list[GlobalRelationshipCandidate] = []
    for idx, item in enumerate(candidates[:max_candidates], start=1):
        ranked.append(
            GlobalRelationshipCandidate(
                rank=idx,
                entity_a_id=item.entity_a_id,
                entity_b_id=item.entity_b_id,
                lead_score=item.lead_score,
                best_path=item.best_path,
                distinct_modalities=item.distinct_modalities,
                disjoint_channel_count=item.disjoint_channel_count,
                independent_source_count=item.independent_source_count,
                adamic_adar_score=item.adamic_adar_score,
                supporting_observation_ids=item.supporting_observation_ids,
                analytical_note=item.analytical_note,
            )
        )
    return ranked
