"""Evaluation-only adapters invoking existing Nexus-CrimeNet intelligence engines.

STRICT GROUND-TRUTH ISOLATION INVARIANT:
- This module NEVER imports `GroundTruthBundle` or accesses any ground-truth fields.
- All functions accept strictly unlabelled `AlgorithmInputBundle` / `GeneratedSourceObservation` inputs.
"""

import time
import tracemalloc
from collections import defaultdict
from collections.abc import Sequence
from datetime import timedelta
from typing import Any

import networkx as nx
from pydantic import BaseModel, Field

from app.benchmark.metrics import (
    PredictedEntityPair,
    PredictedRelationshipCandidate,
    PredictedTemporalPattern,
)
from app.benchmark.schemas import (
    AlgorithmInputBundle,
    GeneratedSourceObservation,
)
from app.domain.entity_resolution import (
    EntityRecordForResolution,
    EntityResolutionContext,
    compute_candidate_match_12b2a,
    compute_candidate_match_baseline,
    normalize_indian_phone,
    normalize_person_name,
    resolve_entity_candidates_with_blocking,
)
from app.domain.enums import EntityType
from app.domain.graph_builder import build_temporal_graph
from app.domain.graph_models import GraphEntityNode, GraphObservationEdge
from app.domain.graph_projection import build_analytical_projection
from app.domain.path_discovery import (
    discover_global_candidate_relationships,
    discover_hidden_paths_baseline,
)
from app.domain.temporal_analysis import compare_temporal_windows
from app.schemas.milestone4 import (
    ANPRIngestionRecord,
    CDRIngestionRecord,
    FIRIngestionRecord,
    UPIIngestionRecord,
)


class NormalizationProbeSummary(BaseModel):
    raw_phone_forms_tested: int
    raw_phone_normalized_ok: int
    raw_phone_failed: int
    raw_honorific_forms_tested: int
    raw_honorific_resolved_to_canonical_slug: int
    missing_attribute_records: int
    missing_person_fields_total: int
    shared_identifier_nodes: int
    shared_identifier_person_links: int


class ERAdapterOutput(BaseModel):
    predicted_pairs: list[PredictedEntityPair]
    candidate_explanations: dict[str, str] = Field(default_factory=dict)
    normalization_probe: NormalizationProbeSummary
    unscorable_limitations: list[str]
    comparisons_executed: int = 0
    unblocked_pair_space: int = 0
    blocking_reduction_ratio: float = 0.0
    evaluated_candidate_pairs: list[tuple[str, str]] = Field(default_factory=list)
    collision_alerts: list[dict[str, Any]] = Field(default_factory=list)
    runtime_sec: float
    peak_memory_mb: float


class GraphAdapterOutput(BaseModel):
    predicted_relationships: list[PredictedRelationshipCandidate]
    total_nodes: int
    total_observations: int
    projected_edges: int
    bridge_entities: int
    candidate_pairs_evaluated: int
    paths_scored: int
    build_graph_sec: float
    projection_sec: float
    path_discovery_sec: float
    peak_memory_mb: float


class TemporalAdapterOutput(BaseModel):
    predicted_patterns: list[PredictedTemporalPattern]
    macro_continuity_candidates_count: int
    macro_frequency_changes_count: int
    macro_centrality_changes_count: int
    active_daily_windows_analyzed: int
    mapping_methodology: str
    runtime_sec: float
    peak_memory_mb: float


def _to_domain_graph_inputs(
    algorithm_inputs: AlgorithmInputBundle,
) -> tuple[list[GraphEntityNode], list[GraphObservationEdge]]:
    nodes = [
        GraphEntityNode(
            entity_id=e.surface_key,
            entity_type=e.entity_type,
            canonical_key=e.canonical_key_normalized,
            display_label=e.display_label,
            attributes=dict(e.attributes),
        )
        for e in algorithm_inputs.entities
    ]
    observations = [
        GraphObservationEdge(
            observation_id=f"{link.observation_id}_{idx}",
            source_entity_id=link.source_surface_key,
            target_entity_id=link.target_surface_key,
            relation_type=link.relation_type,
            label=link.relation_type.value,
            weight=link.weight,
            occurred_at=link.occurred_at,
            evidence_id=link.observation_id,
            evidence_code=link.external_record_id,
            source_type=link.source_type,
            source_agency=link.source_agency,
            source_record_id=link.observation_id,
            attributes=dict(link.attributes),
        )
        for idx, link in enumerate(algorithm_inputs.links)
    ]
    return nodes, observations


# ---------------------------------------------------------------------------
# 1. Entity Resolution Evaluation Adapter
# ---------------------------------------------------------------------------
def run_entity_resolution_adapter(
    algorithm_inputs: AlgorithmInputBundle,
    source_observations: Sequence[GeneratedSourceObservation],
) -> ERAdapterOutput:
    """Invoke existing deterministic entity resolution (`compute_candidate_match` + `normalize_*`)."""
    tracemalloc.start()
    t0 = time.perf_counter()

    by_type: dict[EntityType, list] = defaultdict(list)
    for ent in algorithm_inputs.entities:
        by_type[ent.entity_type].append(ent)

    predicted_pairs: list[PredictedEntityPair] = []
    candidate_explanations: dict[str, str] = {}
    comparisons_executed = 0

    for etype, items in by_type.items():
        for i in range(len(items)):
            a = items[i]
            for j in range(i + 1, len(items)):
                b = items[j]
                comparisons_executed += 1
                match = compute_candidate_match_baseline(
                    etype,
                    label_a=a.display_label,
                    canonical_a=a.surface_key,
                    label_b=b.display_label,
                    canonical_b=b.surface_key,
                )
                if match is not None:
                    predicted_pairs.append(
                        PredictedEntityPair(
                            surface_key_a=a.surface_key,
                            surface_key_b=b.surface_key,
                            score=match.similarity_score,
                        )
                    )
                    if len(candidate_explanations) < 50:
                        pair_label = " || ".join(sorted((a.surface_key, b.surface_key)))
                        candidate_explanations[pair_label] = match.explanation

    # Probe normalization behavior on raw unlabelled Layer 1 strings (without peeking ground truth)
    raw_phone_forms = 0
    raw_phone_ok = 0
    raw_phone_fail = 0
    raw_hon_forms = 0
    raw_hon_resolved = 0
    missing_records = 0
    missing_fields = 0

    hon_prefixes = ("mr.", "mrs.", "ms.", "shri", "smt.", "dr.")
    for obs in source_observations:
        rec = obs.record
        if isinstance(rec, FIRIngestionRecord):
            if rec.suspect_name.strip().lower().startswith(hon_prefixes):
                raw_hon_forms += 1
                bare = rec.suspect_name.split(" ", 1)[1] if " " in rec.suspect_name else rec.suspect_name
                if normalize_person_name(rec.suspect_name).canonical_key == normalize_person_name(bare).canonical_key:
                    raw_hon_resolved += 1
            for val in (rec.phone_number, rec.vehicle_reg, rec.location_name):
                if val is None:
                    missing_fields += 1
            if rec.phone_number is None or rec.vehicle_reg is None:
                missing_records += 1
            if rec.phone_number:
                raw_phone_forms += 1
                try:
                    normalize_indian_phone(rec.phone_number)
                    raw_phone_ok += 1
                except ValueError:
                    raw_phone_fail += 1
        elif isinstance(rec, CDRIngestionRecord):
            for pval in (rec.caller_phone, rec.receiver_phone):
                raw_phone_forms += 1
                try:
                    normalize_indian_phone(pval)
                    raw_phone_ok += 1
                except ValueError:
                    raw_phone_fail += 1
            if rec.caller_name is None:
                missing_fields += 1
            if rec.receiver_name is None:
                missing_fields += 1
            if rec.cell_tower is None:
                missing_fields += 1
            if rec.caller_name is None or rec.receiver_name is None:
                missing_records += 1
        elif isinstance(rec, UPIIngestionRecord):
            if rec.sender_name is None:
                missing_fields += 1
            if rec.receiver_name is None:
                missing_fields += 1
            if rec.remarks is None:
                missing_fields += 1
            if rec.sender_name is None or rec.receiver_name is None:
                missing_records += 1
        elif isinstance(rec, ANPRIngestionRecord):
            if rec.driver_name is None:
                missing_fields += 1
                missing_records += 1
            if rec.speed_kmh is None:
                missing_fields += 1

    # Detect shared infrastructure identifiers touching >= 2 distinct PERSON nodes
    entity_type_by_key = {e.surface_key: e.entity_type for e in algorithm_inputs.entities}
    persons_by_asset: dict[str, set[str]] = defaultdict(set)
    for link in algorithm_inputs.links:
        st = entity_type_by_key.get(link.source_surface_key)
        tt = entity_type_by_key.get(link.target_surface_key)
        if st == EntityType.PERSON and tt in {EntityType.PHONE, EntityType.FINANCIAL_ACCOUNT, EntityType.VEHICLE}:
            persons_by_asset[link.target_surface_key].add(link.source_surface_key)
        elif tt == EntityType.PERSON and st in {EntityType.PHONE, EntityType.FINANCIAL_ACCOUNT, EntityType.VEHICLE}:
            persons_by_asset[link.source_surface_key].add(link.target_surface_key)

    shared_assets = {k: v for k, v in persons_by_asset.items() if len(v) >= 2}
    shared_links = sum(len(v) for v in shared_assets.values())

    runtime = time.perf_counter() - t0
    _curr, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    limitations = [
        "compute_candidate_match compares only surface strings within identical EntityType and ignores graph context.",
        "Observations missing person names (e.g. caller_name=None, sender_name=None, driver_name=None) yield no PERSON node and cannot be disambiguated.",
        "Identical phone/VPA/vehicle strings collapse via upsert_exact_entity onto a single canonical node; co-ownership vs coincidental sharing cannot be resolved.",
    ]

    return ERAdapterOutput(
        predicted_pairs=predicted_pairs,
        candidate_explanations=candidate_explanations,
        normalization_probe=NormalizationProbeSummary(
            raw_phone_forms_tested=raw_phone_forms,
            raw_phone_normalized_ok=raw_phone_ok,
            raw_phone_failed=raw_phone_fail,
            raw_honorific_forms_tested=raw_hon_forms,
            raw_honorific_resolved_to_canonical_slug=raw_hon_resolved,
            missing_attribute_records=missing_records,
            missing_person_fields_total=missing_fields,
            shared_identifier_nodes=len(shared_assets),
            shared_identifier_person_links=shared_links,
        ),
        unscorable_limitations=limitations,
        comparisons_executed=comparisons_executed,
        unblocked_pair_space=comparisons_executed,
        blocking_reduction_ratio=0.0,
        runtime_sec=round(runtime, 4),
        peak_memory_mb=round(peak / (1024 * 1024), 3),
    )


def run_entity_resolution_v2_adapter(
    algorithm_inputs: AlgorithmInputBundle,
    source_observations: Sequence[GeneratedSourceObservation],
    *,
    use_12b2a_baseline: bool = False,
) -> ERAdapterOutput:
    """Invoke blocked contextual ER (Phase 12B2A.1 by default, or preserved 12B2A if requested)."""
    baseline_probe_out = run_entity_resolution_adapter(algorithm_inputs, [])
    # Recompute normalization probe cheaply only if observations supplied
    norm_probe = (
        _probe_observations_only(algorithm_inputs, source_observations)
        if source_observations
        else baseline_probe_out.normalization_probe
    )

    tracemalloc.start()
    t0 = time.perf_counter()

    entity_types = {e.surface_key: e.entity_type for e in algorithm_inputs.entities}
    nbrs: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    collision_links = []

    for link in algorithm_inputs.links:
        s_key = link.source_surface_key
        t_key = link.target_surface_key
        st = entity_types.get(s_key)
        tt = entity_types.get(t_key)
        if st is not None and tt is not None:
            nbrs[s_key][tt.value].add(t_key)
            nbrs[t_key][st.value].add(s_key)
        collision_links.append((s_key, t_key, link.occurred_at))

    records: list[EntityRecordForResolution] = []
    for ent in algorithm_inputs.entities:
        n = nbrs[ent.surface_key]
        ctx = EntityResolutionContext(
            phones=frozenset(n.get(EntityType.PHONE.value, ())),
            upis=frozenset(n.get(EntityType.FINANCIAL_ACCOUNT.value, ())),
            vehicles=frozenset(n.get(EntityType.VEHICLE.value, ())),
            locations=frozenset(n.get(EntityType.LOCATION.value, ())),
            persons=frozenset(n.get(EntityType.PERSON.value, ())),
        )
        records.append(
            EntityRecordForResolution(
                surface_key=ent.surface_key,
                entity_type=ent.entity_type,
                display_label=ent.display_label,
                context=ctx,
            )
        )

    blocked_out = resolve_entity_candidates_with_blocking(
        records,
        links_for_collision=collision_links,
        scorer_fn=compute_candidate_match_12b2a if use_12b2a_baseline else None,
    )

    predicted_pairs: list[PredictedEntityPair] = []
    candidate_explanations: dict[str, str] = {}
    for sk_a, sk_b, match in blocked_out.candidates:
        predicted_pairs.append(
            PredictedEntityPair(
                surface_key_a=sk_a,
                surface_key_b=sk_b,
                score=match.similarity_score,
            )
        )
        if len(candidate_explanations) < 50:
            candidate_explanations[f"{sk_a} || {sk_b}"] = match.explanation

    # Collect evaluated block pairs for candidate-generation recall calculation
    # Reconstruct candidate block pairs deterministically without ground truth
    from app.domain.entity_resolution import generate_blocking_keys

    by_type: dict[EntityType, list[EntityRecordForResolution]] = defaultdict(list)
    for rec in records:
        by_type[rec.entity_type].append(rec)
    seen_blocked: set[tuple[str, str]] = set()
    for _etype, items in by_type.items():
        buckets: dict[str, list[EntityRecordForResolution]] = defaultdict(list)
        for rec in sorted(items, key=lambda r: r.surface_key):
            for bk in generate_blocking_keys(rec):
                buckets[bk].append(rec)
        for b_items in buckets.values():
            if len(b_items) < 2 or len(b_items) > 120:
                continue
            for i in range(len(b_items)):
                for j in range(i + 1, len(b_items)):
                    a_k = b_items[i].surface_key
                    b_k = b_items[j].surface_key
                    seen_blocked.add((a_k, b_k) if a_k <= b_k else (b_k, a_k))

    runtime = time.perf_counter() - t0
    _curr, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    collision_dicts = [
        {
            "identifier_key": c.identifier_key,
            "entity_type": c.entity_type.value,
            "linked_person_count": len(c.linked_person_keys),
            "collision_kind": c.collision_kind,
            "observation_count": c.observation_count,
            "explanation": c.explanation,
        }
        for c in blocked_out.collisions
    ]

    return ERAdapterOutput(
        predicted_pairs=predicted_pairs,
        candidate_explanations=candidate_explanations,
        normalization_probe=norm_probe,
        unscorable_limitations=[
            "Observations missing person names remain unscorable for PERSON resolution without graph guesses.",
            "Shared or reused identifiers are surfaced in collision_alerts and NEVER auto-merged.",
        ],
        comparisons_executed=blocked_out.comparisons_executed,
        unblocked_pair_space=blocked_out.unblocked_pair_space,
        blocking_reduction_ratio=blocked_out.blocking_reduction_ratio,
        evaluated_candidate_pairs=sorted(seen_blocked),
        collision_alerts=collision_dicts,
        runtime_sec=round(runtime, 4),
        peak_memory_mb=round(peak / (1024 * 1024), 3),
    )


def _probe_observations_only(
    algorithm_inputs: AlgorithmInputBundle,
    source_observations: Sequence[GeneratedSourceObservation],
) -> NormalizationProbeSummary:
    return run_entity_resolution_adapter(
        AlgorithmInputBundle(
            schema_version=algorithm_inputs.schema_version,
            dataset_id=algorithm_inputs.dataset_id,
            seed=algorithm_inputs.seed,
            entities=[],
            links=algorithm_inputs.links,
        ),
        source_observations,
    ).normalization_probe


# ---------------------------------------------------------------------------
# 2. Graph Relationship Discovery Evaluation Adapter
# ---------------------------------------------------------------------------
def run_graph_relationship_adapter(
    algorithm_inputs: AlgorithmInputBundle,
    *,
    max_hops: int = 4,
    max_candidate_pairs: int = 50,
) -> GraphAdapterOutput:
    """Adapt pairwise `discover_hidden_paths` into whole-graph / subgraph ranked candidates.

    Selects candidate PERSON pairs purely by unlabelled projection weighted distance (`nx.Graph`),
    then scores each pair with unchanged production `discover_hidden_paths`.
    """
    nodes, observations = _to_domain_graph_inputs(algorithm_inputs)

    tracemalloc.start()
    tb0 = time.perf_counter()
    snapshot = build_temporal_graph(nodes, observations, include_isolated=True)
    tb1 = time.perf_counter()

    proj = build_analytical_projection(snapshot.multi_graph)
    tb2 = time.perf_counter()
    _curr, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    person_ids = sorted(
        e.surface_key for e in algorithm_inputs.entities if e.entity_type == EntityType.PERSON and e.surface_key in proj.projection
    )
    person_set = set(person_ids)

    # Enumerate candidate multi-hop PERSON pairs purely via production weighted projection distance (zero labels)
    candidate_distances: dict[tuple[str, str], float] = {}
    for src in person_ids:
        lengths = nx.single_source_dijkstra_path_length(
            proj.projection,
            src,
            cutoff=4.8,
            weight="distance",
        )
        for tgt, dist in lengths.items():
            if tgt <= src or tgt not in person_set:
                continue
            # Prefer pairs with multi-hop path or direct link within cutoff
            pair = (src, tgt)
            prev = candidate_distances.get(pair)
            if prev is None or dist < prev:
                candidate_distances[pair] = float(dist)

    ordered_pairs = sorted(
        candidate_distances.items(),
        key=lambda item: (item[1], item[0][0], item[0][1]),
    )[:max_candidate_pairs]

    predictions: list[PredictedRelationshipCandidate] = []
    paths_scored = 0
    all_times = [o.occurred_at for o in observations]
    ref_time = max(all_times) if all_times else None

    for (u, v), _dist in ordered_pairs:
        explanations = discover_hidden_paths_baseline(
            snapshot,
            proj,
            source_entity_id=u,
            target_entity_id=v,
            max_hops=max_hops,
            max_paths=1,
            reference_time=ref_time,
        )
        if not explanations:
            continue
        paths_scored += len(explanations)
        best = explanations[0]
        predictions.append(
            PredictedRelationshipCandidate(
                entity_a=u,
                entity_b=v,
                score=best.ranking_score,
                supporting_observation_ids=[o.evidence_id for o in best.observations],
            )
        )

    predictions.sort(key=lambda p: (-p.score, p.entity_a, p.entity_b))
    tb3 = time.perf_counter()

    return GraphAdapterOutput(
        predicted_relationships=predictions,
        total_nodes=snapshot.node_count,
        total_observations=snapshot.observation_count,
        projected_edges=proj.projection.number_of_edges(),
        bridge_entities=len(proj.bridge_entity_ids),
        candidate_pairs_evaluated=len(ordered_pairs),
        paths_scored=paths_scored,
        build_graph_sec=round(tb1 - tb0, 4),
        projection_sec=round(tb2 - tb1, 4),
        path_discovery_sec=round(tb3 - tb2, 4),
        peak_memory_mb=round(peak / (1024 * 1024), 3),
    )


def run_graph_relationship_v2_adapter(
    algorithm_inputs: AlgorithmInputBundle,
    *,
    max_hops: int = 4,
    max_candidates: int = 100,
) -> GraphAdapterOutput:
    """Phase 12B2B adapter: global hub-dampened cross-modal candidate generation & ranking."""
    nodes, observations = _to_domain_graph_inputs(algorithm_inputs)

    tracemalloc.start()
    tb0 = time.perf_counter()
    snapshot = build_temporal_graph(nodes, observations, include_isolated=True)
    tb1 = time.perf_counter()

    proj = build_analytical_projection(snapshot.multi_graph)
    tb2 = time.perf_counter()

    candidates = discover_global_candidate_relationships(
        snapshot,
        proj,
        target_entity_type=EntityType.PERSON,
        max_hops=max_hops,
        max_candidates=max_candidates,
    )
    tb3 = time.perf_counter()
    _curr, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    predictions = [
        PredictedRelationshipCandidate(
            entity_a=c.entity_a_id,
            entity_b=c.entity_b_id,
            score=c.lead_score,
            supporting_observation_ids=list(c.supporting_observation_ids),
        )
        for c in candidates
    ]

    return GraphAdapterOutput(
        predicted_relationships=predictions,
        total_nodes=snapshot.node_count,
        total_observations=snapshot.observation_count,
        projected_edges=proj.projection.number_of_edges(),
        bridge_entities=len(proj.bridge_entity_ids),
        candidate_pairs_evaluated=len(candidates),
        paths_scored=len(candidates),
        build_graph_sec=round(tb1 - tb0, 4),
        projection_sec=round(tb2 - tb1, 4),
        path_discovery_sec=round(tb3 - tb2, 4),
        peak_memory_mb=round(peak / (1024 * 1024), 3),
    )


# ---------------------------------------------------------------------------
# 3. Temporal Intelligence Evaluation Adapter
# ---------------------------------------------------------------------------
def run_temporal_intelligence_adapter(
    algorithm_inputs: AlgorithmInputBundle,
) -> TemporalAdapterOutput:
    """Evaluate existing `compare_temporal_windows` across macro halves and 24-hour slice deltas.

    Explicitly maps production `compare_temporal_windows` window-delta outputs into
    `PredictedTemporalPattern` entries without adding new motif-mining algorithms.
    """
    tracemalloc.start()
    t0 = time.perf_counter()

    nodes, observations = _to_domain_graph_inputs(algorithm_inputs)
    all_entities_map = {n.entity_id: n for n in nodes}

    if not observations:
        tracemalloc.stop()
        return TemporalAdapterOutput(
            predicted_patterns=[],
            macro_continuity_candidates_count=0,
            macro_frequency_changes_count=0,
            macro_centrality_changes_count=0,
            active_daily_windows_analyzed=0,
            mapping_methodology="Empty observation set.",
            runtime_sec=0.0,
            peak_memory_mb=0.0,
        )

    min_ts = min(o.occurred_at for o in observations)
    max_ts = max(o.occurred_at for o in observations)
    mid_ts = min_ts + ((max_ts - min_ts) / 2)

    # 1. Macro half-split continuity evaluation
    base_snap = build_temporal_graph(nodes, observations, start_at=min_ts, end_at=mid_ts, include_isolated=False)
    comp_snap = build_temporal_graph(nodes, observations, start_at=mid_ts, end_at=max_ts, include_isolated=False)
    base_proj = build_analytical_projection(base_snap.multi_graph)
    comp_proj = build_analytical_projection(comp_snap.multi_graph)

    macro_cmp = compare_temporal_windows(
        all_entities=all_entities_map,
        baseline_snapshot=base_snap,
        baseline_projection=base_proj,
        comparison_snapshot=comp_snap,
        comparison_projection=comp_proj,
    )

    # 2. Daily tumbling comparison deltas via production compare_temporal_windows
    person_keys = {e.surface_key for e in algorithm_inputs.entities if e.entity_type == EntityType.PERSON}
    predicted_patterns: list[PredictedTemporalPattern] = []
    active_days = sorted({o.occurred_at.date() for o in observations})

    empty_snap = build_temporal_graph(
        nodes,
        [],
        start_at=min_ts,
        end_at=min_ts,
        include_isolated=False,
    )
    empty_proj = build_analytical_projection(empty_snap.multi_graph)

    for day in active_days:
        w_start = min_ts.replace(year=day.year, month=day.month, day=day.day, hour=0, minute=0, second=0, microsecond=0)
        w_end = w_start + timedelta(hours=23, minutes=59, seconds=59)

        day_snap = build_temporal_graph(
            nodes,
            observations,
            start_at=w_start,
            end_at=w_end,
            include_isolated=False,
        )
        if day_snap.observation_count < 3:
            continue
        day_proj = build_analytical_projection(day_snap.multi_graph)
        day_cmp = compare_temporal_windows(
            all_entities=all_entities_map,
            baseline_snapshot=empty_snap,
            baseline_projection=empty_proj,
            comparison_snapshot=day_snap,
            comparison_projection=day_proj,
        )

        # Group active connected PERSON participants in that day's window component-wise
        for comp_nodes in day_proj.communities:
            comp_persons = sorted(n for n in comp_nodes if n in person_keys)
            if len(comp_persons) < 2:
                continue
            comp_set = set(comp_nodes)
            obs_count = sum(
                fc.comparison_count
                for fc in day_cmp.frequency_changes
                if fc.entity_a_id in comp_set and fc.entity_b_id in comp_set
            )
            if obs_count < 2:
                continue
            predicted_patterns.append(
                PredictedTemporalPattern(
                    participant_ids=comp_persons,
                    window_start=w_start,
                    window_end=w_end,
                    score=round(min(1.0, obs_count / 12.0), 4),
                    pattern_label=f"DAILY_COMPONENT_DELTA_{day.isoformat()}",
                )
            )

    runtime = time.perf_counter() - t0
    _curr, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    methodology = (
        "Evaluates production compare_temporal_windows on two levels: (1) macro half-split "
        "continuity/centrality deltas, and (2) 24-hour slice comparisons mapped per active "
        "Louvain component of >=2 PERSON nodes with >=2 new frequency-change observations."
    )

    return TemporalAdapterOutput(
        predicted_patterns=predicted_patterns,
        macro_continuity_candidates_count=len(macro_cmp.continuity_candidates),
        macro_frequency_changes_count=len(macro_cmp.frequency_changes),
        macro_centrality_changes_count=len(macro_cmp.centrality_changes),
        active_daily_windows_analyzed=len(active_days),
        mapping_methodology=methodology,
        runtime_sec=round(runtime, 4),
        peak_memory_mb=round(peak / (1024 * 1024), 3),
    )
