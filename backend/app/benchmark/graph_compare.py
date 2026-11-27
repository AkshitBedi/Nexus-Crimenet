"""Phase 12B2B A/B Graph Relationship Discovery comparison (12B1 Baseline vs 12B2B Hub-Dampened)."""

import json
import statistics
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import networkx as nx
from pydantic import BaseModel, Field

from app.benchmark.adapters import (
    GraphAdapterOutput,
    _to_domain_graph_inputs,
    run_graph_relationship_adapter,
    run_graph_relationship_v2_adapter,
)
from app.benchmark.generator import generate_synthetic_dataset
from app.benchmark.metrics import (
    SYNTHETIC_BENCHMARK_DISCLAIMER,
    RelationshipDiscoveryMetrics,
    evaluate_relationship_discovery,
)
from app.benchmark.runner import (
    DEFAULT_BENCHMARK_SEEDS,
    MetricAggregateStat,
    _canon_pair,
    _scope_algorithm_inputs_to_scenario,
    _scope_ground_truth_to_scenario,
)
from app.benchmark.schemas import AlgorithmInputBundle, BenchmarkGeneratorConfig, GroundTruthBundle
from app.domain.graph_builder import build_temporal_graph
from app.domain.graph_projection import build_analytical_projection


class GraphDensityAndHubMetrics(BaseModel):
    total_nodes: int
    total_observations: int
    projected_edges: int
    network_density: float
    max_node_degree: int
    high_degree_hubs_ge_10: int
    bridge_entities: int


class GraphVariantResult(BaseModel):
    global_metrics: RelationshipDiscoveryMetrics
    scenario_a_metrics: RelationshipDiscoveryMetrics
    global_candidate_generation_recall: float
    scenario_a_candidate_generation_recall: float
    global_runtime_sec: float
    scenario_a_runtime_sec: float
    global_peak_memory_mb: float
    global_candidates_evaluated: int
    scenario_a_candidates_evaluated: int


class GraphDiscoveryExample(BaseModel):
    seed: int
    outcome: str
    entity_a: str
    entity_b: str
    rank: int | None = None
    score: float | None = None
    category: str
    detail: str


class GraphComparisonSeedResult(BaseModel):
    seed: int
    dataset_id: str
    density_and_hubs: GraphDensityAndHubMetrics
    b1_baseline: GraphVariantResult
    b2b_hub_dampened: GraphVariantResult


class GraphComparisonReport(BaseModel):
    phase: str = "Phase 12B2B: Graph Relationship Discovery & Hub-Dampening Benchmark"
    generated_at: datetime
    seeds: list[int]
    per_seed: list[GraphComparisonSeedResult]
    aggregate: dict[str, dict[str, MetricAggregateStat]]
    successful_discovery_examples: list[GraphDiscoveryExample] = Field(default_factory=list)
    failed_discovery_examples: list[GraphDiscoveryExample] = Field(default_factory=list)
    disclaimer: str = SYNTHETIC_BENCHMARK_DISCLAIMER


def _compute_density_and_hubs(inputs: AlgorithmInputBundle) -> GraphDensityAndHubMetrics:
    nodes, observations = _to_domain_graph_inputs(inputs)
    snapshot = build_temporal_graph(nodes, observations, include_isolated=True)
    proj = build_analytical_projection(snapshot.multi_graph)
    degrees = [deg for _n, deg in proj.projection.degree()]
    return GraphDensityAndHubMetrics(
        total_nodes=snapshot.node_count,
        total_observations=snapshot.observation_count,
        projected_edges=proj.projection.number_of_edges(),
        network_density=round(float(nx.density(proj.projection)), 6),
        max_node_degree=max(degrees) if degrees else 0,
        high_degree_hubs_ge_10=sum(1 for d in degrees if d >= 10),
        bridge_entities=len(proj.bridge_entity_ids),
    )


def _candidate_gen_recall(out: GraphAdapterOutput, gt: GroundTruthBundle) -> float:
    surface_to_canon = {m.surface_key: m.canonical_id for m in gt.surface_mentions}
    pred_pairs = {
        _canon_pair(
            surface_to_canon.get(p.entity_a, p.entity_a),
            surface_to_canon.get(p.entity_b, p.entity_b),
        )
        for p in out.predicted_relationships
    }
    planted = {_canon_pair(r.canonical_id_a, r.canonical_id_b) for r in gt.planted_relationships}
    if not planted:
        return 0.0
    return round(len(pred_pairs & planted) / len(planted), 6)


def _summarize_variant(
    global_out: GraphAdapterOutput,
    global_metrics: RelationshipDiscoveryMetrics,
    global_gt: GroundTruthBundle,
    scen_a_out: GraphAdapterOutput,
    scen_a_metrics: RelationshipDiscoveryMetrics,
    scen_a_gt: GroundTruthBundle,
) -> GraphVariantResult:
    return GraphVariantResult(
        global_metrics=global_metrics,
        scenario_a_metrics=scen_a_metrics,
        global_candidate_generation_recall=_candidate_gen_recall(global_out, global_gt),
        scenario_a_candidate_generation_recall=_candidate_gen_recall(scen_a_out, scen_a_gt),
        global_runtime_sec=round(
            global_out.build_graph_sec + global_out.projection_sec + global_out.path_discovery_sec,
            4,
        ),
        scenario_a_runtime_sec=round(
            scen_a_out.build_graph_sec + scen_a_out.projection_sec + scen_a_out.path_discovery_sec,
            4,
        ),
        global_peak_memory_mb=global_out.peak_memory_mb,
        global_candidates_evaluated=global_out.candidate_pairs_evaluated,
        scenario_a_candidates_evaluated=scen_a_out.candidate_pairs_evaluated,
    )


def _extract_examples(
    seed: int,
    v2_global_out: GraphAdapterOutput,
    v2_global_metrics: RelationshipDiscoveryMetrics,
    gt: GroundTruthBundle,
) -> tuple[list[GraphDiscoveryExample], list[GraphDiscoveryExample]]:
    surface_to_canon = {m.surface_key: m.canonical_id for m in gt.surface_mentions}
    planted = {
        _canon_pair(r.canonical_id_a, r.canonical_id_b): r for r in gt.planted_relationships
    }
    ranked = sorted(v2_global_out.predicted_relationships, key=lambda x: (-x.score, x.entity_a, x.entity_b))

    successes: list[GraphDiscoveryExample] = []
    seen_success: set[tuple[str, str]] = set()
    for idx, pred in enumerate(ranked, start=1):
        ca = surface_to_canon.get(pred.entity_a, pred.entity_a)
        cb = surface_to_canon.get(pred.entity_b, pred.entity_b)
        pair = _canon_pair(ca, cb)
        if pair in planted and pair not in seen_success and len(successes) < 5:
            seen_success.add(pair)
            rel = planted[pair]
            successes.append(
                GraphDiscoveryExample(
                    seed=seed,
                    outcome="TRUE_POSITIVE",
                    entity_a=pair[0],
                    entity_b=pair[1],
                    rank=idx,
                    score=round(pred.score, 4),
                    category=rel.scenario_id,
                    detail=rel.explanation,
                )
            )

    failures: list[GraphDiscoveryExample] = []
    for fp in v2_global_metrics.false_positive_examples[:3]:
        failures.append(
            GraphDiscoveryExample(
                seed=seed,
                outcome="FALSE_POSITIVE",
                entity_a=fp.canonical_pair[0],
                entity_b=fp.canonical_pair[1],
                rank=fp.rank,
                score=round(fp.score, 4),
                category=fp.category,
                detail=fp.reason,
            )
        )

    pred_pairs = {
        _canon_pair(
            surface_to_canon.get(p.entity_a, p.entity_a),
            surface_to_canon.get(p.entity_b, p.entity_b),
        )
        for p in ranked
    }
    for pair, rel in planted.items():
        if pair not in pred_pairs and len(failures) < 6:
            failures.append(
                GraphDiscoveryExample(
                    seed=seed,
                    outcome="FALSE_NEGATIVE",
                    entity_a=pair[0],
                    entity_b=pair[1],
                    rank=None,
                    score=None,
                    category=rel.scenario_id,
                    detail=f"Not surfaced in top candidates ({rel.explanation})",
                )
            )

    return successes, failures


def _stat(vals: list[float]) -> MetricAggregateStat:
    return MetricAggregateStat(
        mean=round(statistics.mean(vals), 6),
        std=round(statistics.pstdev(vals), 6) if len(vals) > 1 else 0.0,
        min=round(min(vals), 6),
        max=round(max(vals), 6),
    )


def run_graph_comparison_benchmark(
    *,
    seeds: Sequence[int] = DEFAULT_BENCHMARK_SEEDS,
    target_entities: int = 1080,
    target_observations: int = 5400,
    b1_global_cap: int = 50,
    b2b_global_cap: int = 100,
    scenario_a_cap: int = 150,
) -> GraphComparisonReport:
    """Run paired multi-seed comparison: Phase 12B1 baseline vs Phase 12B2B hub-dampened discovery."""
    per_seed: list[GraphComparisonSeedResult] = []
    success_examples: list[GraphDiscoveryExample] = []
    failure_examples: list[GraphDiscoveryExample] = []

    for seed in seeds:
        cfg = BenchmarkGeneratorConfig(
            seed=seed,
            target_entities=target_entities,
            target_observations=target_observations,
        )
        bundle = generate_synthetic_dataset(cfg)
        density_hubs = _compute_density_and_hubs(bundle.algorithm_inputs)

        scen_a_inputs = _scope_algorithm_inputs_to_scenario(bundle, "SCENARIO_A_SHARED_INFRA")
        scen_a_gt = _scope_ground_truth_to_scenario(bundle.ground_truth, "SCENARIO_A")

        # 12B1 Baseline
        b1_global_out = run_graph_relationship_adapter(
            bundle.algorithm_inputs,
            max_hops=4,
            max_candidate_pairs=b1_global_cap,
        )
        b1_global_metrics = evaluate_relationship_discovery(
            b1_global_out.predicted_relationships,
            bundle.ground_truth,
        )
        b1_scen_a_out = run_graph_relationship_adapter(
            scen_a_inputs,
            max_hops=4,
            max_candidate_pairs=scenario_a_cap,
        )
        b1_scen_a_metrics = evaluate_relationship_discovery(
            b1_scen_a_out.predicted_relationships,
            scen_a_gt,
        )

        # 12B2B Hub-Dampened Global Discovery
        b2b_global_out = run_graph_relationship_v2_adapter(
            bundle.algorithm_inputs,
            max_hops=4,
            max_candidates=b2b_global_cap,
        )
        b2b_global_metrics = evaluate_relationship_discovery(
            b2b_global_out.predicted_relationships,
            bundle.ground_truth,
        )
        b2b_scen_a_out = run_graph_relationship_v2_adapter(
            scen_a_inputs,
            max_hops=4,
            max_candidates=scenario_a_cap,
        )
        b2b_scen_a_metrics = evaluate_relationship_discovery(
            b2b_scen_a_out.predicted_relationships,
            scen_a_gt,
        )

        if not success_examples and not failure_examples:
            success_examples, failure_examples = _extract_examples(
                seed,
                b2b_global_out,
                b2b_global_metrics,
                bundle.ground_truth,
            )

        per_seed.append(
            GraphComparisonSeedResult(
                seed=seed,
                dataset_id=bundle.manifest.dataset_id,
                density_and_hubs=density_hubs,
                b1_baseline=_summarize_variant(
                    b1_global_out,
                    b1_global_metrics,
                    bundle.ground_truth,
                    b1_scen_a_out,
                    b1_scen_a_metrics,
                    scen_a_gt,
                ),
                b2b_hub_dampened=_summarize_variant(
                    b2b_global_out,
                    b2b_global_metrics,
                    bundle.ground_truth,
                    b2b_scen_a_out,
                    b2b_scen_a_metrics,
                    scen_a_gt,
                ),
            )
        )

    def _agg(attr: str) -> dict[str, MetricAggregateStat]:
        items: list[GraphVariantResult] = [getattr(r, attr) for r in per_seed]
        return {
            "global_precision_at_5": _stat([v.global_metrics.precision_at_k[5] for v in items]),
            "global_precision_at_10": _stat([v.global_metrics.precision_at_k[10] for v in items]),
            "global_precision_at_20": _stat([v.global_metrics.precision_at_k[20] for v in items]),
            "global_recall_at_20": _stat([v.global_metrics.recall_at_k[20] for v in items]),
            "global_map": _stat([v.global_metrics.mean_average_precision for v in items]),
            "global_mrr": _stat([v.global_metrics.mean_reciprocal_rank for v in items]),
            "global_ndcg_at_20": _stat([v.global_metrics.ndcg_at_k[20] for v in items]),
            "global_decoy_hits_at_20": _stat([float(v.global_metrics.decoy_hits_at_k[20]) for v in items]),
            "global_candidate_gen_recall": _stat([v.global_candidate_generation_recall for v in items]),
            "global_runtime_sec": _stat([v.global_runtime_sec for v in items]),
            "global_peak_memory_mb": _stat([v.global_peak_memory_mb for v in items]),
            "scenario_a_precision_at_5": _stat([v.scenario_a_metrics.precision_at_k[5] for v in items]),
            "scenario_a_precision_at_10": _stat([v.scenario_a_metrics.precision_at_k[10] for v in items]),
            "scenario_a_precision_at_20": _stat([v.scenario_a_metrics.precision_at_k[20] for v in items]),
            "scenario_a_recall_at_20": _stat([v.scenario_a_metrics.recall_at_k[20] for v in items]),
            "scenario_a_map": _stat([v.scenario_a_metrics.mean_average_precision for v in items]),
            "scenario_a_mrr": _stat([v.scenario_a_metrics.mean_reciprocal_rank for v in items]),
            "scenario_a_decoy_hits_at_20": _stat([float(v.scenario_a_metrics.decoy_hits_at_k[20]) for v in items]),
            "scenario_a_candidate_gen_recall": _stat([v.scenario_a_candidate_generation_recall for v in items]),
        }

    return GraphComparisonReport(
        generated_at=datetime.now(UTC),
        seeds=list(seeds),
        per_seed=per_seed,
        aggregate={
            "12B1_baseline": _agg("b1_baseline"),
            "12B2B_hub_dampened": _agg("b2b_hub_dampened"),
        },
        successful_discovery_examples=success_examples,
        failed_discovery_examples=failure_examples,
    )


def export_graph_comparison_report(report: GraphComparisonReport, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "graph_comparison_12b2b.json"
    path.write_text(json.dumps(report.model_dump(mode="json"), indent=2), encoding="utf-8")
    return path
