"""Three-way ER benchmark comparison (12B1 Baseline vs 12B2A vs 12B2A.1 Corrected)."""

import json
import statistics
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from app.benchmark.adapters import (
    ERAdapterOutput,
    run_entity_resolution_adapter,
    run_entity_resolution_v2_adapter,
)
from app.benchmark.generator import generate_synthetic_dataset
from app.benchmark.metrics import (
    SYNTHETIC_BENCHMARK_DISCLAIMER,
    PairwiseResolutionMetrics,
    evaluate_entity_resolution,
)
from app.benchmark.runner import (
    DEFAULT_BENCHMARK_SEEDS,
    ERCategoryBreakdown,
    FailureExample,
    MetricAggregateStat,
    _compute_er_category_breakdown,
)
from app.benchmark.schemas import BenchmarkGeneratorConfig, GroundTruthBundle
from app.domain.entity_resolution import (
    EntityResolutionContext,
    compute_candidate_match,
)
from app.domain.enums import EntityType


class ERFalsePositiveReconciliation(BaseModel):
    total_false_positives: int
    hard_negative_lookalike_names: int
    hard_negative_near_identical_phones: int
    two_vs_three_token_lookalikes: int
    other_phone_prefix_fps: int
    other_upi_handle_fps: int
    other_person_or_misc_fps: int


class ERRecallSubtypes(BaseModel):
    typo_recall: float
    reordered_name_recall: float
    initial_abbrev_recall: float


class ERVariantResult(BaseModel):
    metrics: PairwiseResolutionMetrics
    breakdown: ERCategoryBreakdown
    fp_reconciliation: ERFalsePositiveReconciliation
    recall_subtypes: ERRecallSubtypes
    comparisons_executed: int
    blocking_reduction_ratio: float
    candidate_generation_recall: float
    runtime_sec: float
    collision_alerts_total: int


class ERThreeWaySeedResult(BaseModel):
    seed: int
    dataset_id: str
    b1_baseline: ERVariantResult
    b2a_initial: ERVariantResult
    b2a1_corrected: ERVariantResult


class ERThreeWayReport(BaseModel):
    phase: str = "Phase 12B2A.1: Three-Way Entity Resolution Precision Benchmark"
    generated_at: datetime
    seeds: list[int]
    per_seed: list[ERThreeWaySeedResult]
    aggregate: dict[str, dict[str, MetricAggregateStat]]
    corrected_false_positive_examples: list[FailureExample] = Field(default_factory=list)
    corrected_false_negative_examples: list[FailureExample] = Field(default_factory=list)
    disclaimer: str = SYNTHETIC_BENCHMARK_DISCLAIMER


def _canon_pair(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def _positive_set(gt: GroundTruthBundle) -> set[tuple[str, str]]:
    pos: set[tuple[str, str]] = {
        _canon_pair(p.surface_key_a, p.surface_key_b) for p in gt.entity_equivalence_pairs
    }
    by_canon: dict[str, list[str]] = defaultdict(list)
    for m in gt.surface_mentions:
        by_canon[m.canonical_id].append(m.surface_key)
    for skeys in by_canon.values():
        uniq = sorted(set(skeys))
        for i in range(len(uniq)):
            for j in range(i + 1, len(uniq)):
                pos.add(_canon_pair(uniq[i], uniq[j]))
    return pos


def _compute_candidate_generation_recall(
    evaluated_pairs: list[tuple[str, str]],
    gt: GroundTruthBundle,
) -> float:
    pos_keys = _positive_set(gt)
    if not pos_keys:
        return 1.0
    blocked_set = {_canon_pair(a, b) for a, b in evaluated_pairs}
    return round(sum(1 for pk in pos_keys if pk in blocked_set) / len(pos_keys), 6)


def _reconcile_fps(out: ERAdapterOutput, gt: GroundTruthBundle) -> ERFalsePositiveReconciliation:
    pos_set = _positive_set(gt)
    smap = {m.surface_key: m for m in gt.surface_mentions}
    hard_neg = {_canon_pair(p.surface_key_a, p.surface_key_b): p.difficulty for p in gt.entity_non_equivalence_pairs}

    total = hn_look = hn_phone = two_vs_three = other_ph = other_upi = other_misc = 0
    seen: set[tuple[str, str]] = set()
    for p in out.predicted_pairs:
        if p.surface_key_a == p.surface_key_b:
            continue
        k = _canon_pair(p.surface_key_a, p.surface_key_b)
        if k in seen or k in pos_set:
            continue
        seen.add(k)
        total += 1
        if k in hard_neg:
            if hard_neg[k] == "LOOKALIKE_NON_MATCH":
                hn_look += 1
            else:
                hn_phone += 1
            continue
        ma, mb = smap.get(k[0]), smap.get(k[1])
        etype = ma.entity_type if ma else EntityType.PERSON
        if etype == EntityType.PHONE:
            other_ph += 1
        elif etype == EntityType.FINANCIAL_ACCOUNT:
            other_upi += 1
        elif etype == EntityType.PERSON and ma and mb:
            la_n = len(ma.observed_label.split())
            lb_n = len(mb.observed_label.split())
            if {la_n, lb_n} == {2, 3}:
                two_vs_three += 1
            else:
                other_misc += 1
        else:
            other_misc += 1

    return ERFalsePositiveReconciliation(
        total_false_positives=total,
        hard_negative_lookalike_names=hn_look,
        hard_negative_near_identical_phones=hn_phone,
        two_vs_three_token_lookalikes=two_vs_three,
        other_phone_prefix_fps=other_ph,
        other_upi_handle_fps=other_upi,
        other_person_or_misc_fps=other_misc,
    )


def _recall_subtypes(out: ERAdapterOutput, gt: GroundTruthBundle) -> ERRecallSubtypes:
    pred_set = {_canon_pair(p.surface_key_a, p.surface_key_b) for p in out.predicted_pairs}
    smap = {m.surface_key: m for m in gt.surface_mentions}

    reord_tot = reord_hit = init_tot = init_hit = typo_tot = typo_hit = 0
    for pair in gt.entity_equivalence_pairs:
        ma = smap.get(pair.surface_key_a)
        mb = smap.get(pair.surface_key_b)
        la = ma.observed_label if ma else ""
        lb = mb.observed_label if mb else ""
        hit = _canon_pair(pair.surface_key_a, pair.surface_key_b) in pred_set

        ta = la.lower().split()
        tb = lb.lower().split()
        if ta and tb and sorted(ta) == sorted(tb) and ta != tb:
            reord_tot += 1
            reord_hit += int(hit)
        elif (ta and len(ta[0]) == 1) or (tb and len(tb[0]) == 1):
            init_tot += 1
            init_hit += int(hit)
        else:
            typo_tot += 1
            typo_hit += int(hit)

    return ERRecallSubtypes(
        typo_recall=round(typo_hit / typo_tot, 6) if typo_tot else 1.0,
        reordered_name_recall=round(reord_hit / reord_tot, 6) if reord_tot else 1.0,
        initial_abbrev_recall=round(init_hit / init_tot, 6) if init_tot else 1.0,
    )


def _eval_variant(out: ERAdapterOutput, gt: GroundTruthBundle, *, cand_recall: float) -> ERVariantResult:
    return ERVariantResult(
        metrics=evaluate_entity_resolution(out.predicted_pairs, gt),
        breakdown=_compute_er_category_breakdown(out, gt),
        fp_reconciliation=_reconcile_fps(out, gt),
        recall_subtypes=_recall_subtypes(out, gt),
        comparisons_executed=out.comparisons_executed,
        blocking_reduction_ratio=out.blocking_reduction_ratio,
        candidate_generation_recall=cand_recall,
        runtime_sec=out.runtime_sec,
        collision_alerts_total=len(out.collision_alerts),
    )


def _agg(values: list[float]) -> MetricAggregateStat:
    return MetricAggregateStat(
        mean=round(statistics.mean(values), 6),
        std=round(statistics.pstdev(values), 6),
        min=round(min(values), 6),
        max=round(max(values), 6),
    )


def run_er_comparison_benchmark(
    *,
    seeds: Sequence[int] = DEFAULT_BENCHMARK_SEEDS,
    target_entities: int = 1080,
    target_observations: int = 5400,
) -> ERThreeWayReport:
    """Evaluate 12B1 Baseline, 12B2A, and 12B2A.1 Corrected across all seeds."""
    per_seed: list[ERThreeWaySeedResult] = []
    fp_examples: list[FailureExample] = []
    fn_examples: list[FailureExample] = []

    for seed in seeds:
        bundle = generate_synthetic_dataset(
            BenchmarkGeneratorConfig(
                seed=seed,
                target_entities=target_entities,
                target_observations=target_observations,
            )
        )
        gt = bundle.ground_truth
        b1_out = run_entity_resolution_adapter(bundle.algorithm_inputs, bundle.source_observations)
        b2a_out = run_entity_resolution_v2_adapter(bundle.algorithm_inputs, [], use_12b2a_baseline=True)
        b2a1_out = run_entity_resolution_v2_adapter(bundle.algorithm_inputs, [], use_12b2a_baseline=False)

        b1_res = _eval_variant(b1_out, gt, cand_recall=1.0)
        b2a_res = _eval_variant(
            b2a_out,
            gt,
            cand_recall=_compute_candidate_generation_recall(b2a_out.evaluated_candidate_pairs, gt),
        )
        b2a1_res = _eval_variant(
            b2a1_out,
            gt,
            cand_recall=_compute_candidate_generation_recall(b2a1_out.evaluated_candidate_pairs, gt),
        )
        per_seed.append(
            ERThreeWaySeedResult(
                seed=seed,
                dataset_id=bundle.manifest.dataset_id,
                b1_baseline=b1_res,
                b2a_initial=b2a_res,
                b2a1_corrected=b2a1_res,
            )
        )

        if not fp_examples and not fn_examples:
            pos_set = _positive_set(gt)
            smap = {m.surface_key: m for m in gt.surface_mentions}
            pred_map = {_canon_pair(p.surface_key_a, p.surface_key_b): p.score for p in b2a1_out.predicted_pairs}
            for (a, b), sc in sorted(pred_map.items(), key=lambda x: -x[1]):
                if (a, b) in pos_set:
                    continue
                if len(fp_examples) >= 5:
                    break
                ma, mb = smap.get(a), smap.get(b)
                fp_examples.append(
                    FailureExample(
                        category="entity_resolution_12b2a1",
                        kind="REMAINING_FP",
                        seed=seed,
                        item_a=a,
                        item_b=b,
                        score=sc,
                        reason=f"'{ma.observed_label if ma else a}' vs '{mb.observed_label if mb else b}' cleared threshold",
                    )
                )
            for pair in gt.entity_equivalence_pairs:
                k = _canon_pair(pair.surface_key_a, pair.surface_key_b)
                if k not in pred_map and len(fn_examples) < 5:
                    ma, mb = smap.get(pair.surface_key_a), smap.get(pair.surface_key_b)
                    m = compute_candidate_match(
                        pair.entity_type,
                        label_a=ma.observed_label if ma else pair.surface_key_a,
                        canonical_a=pair.surface_key_a,
                        label_b=mb.observed_label if mb else pair.surface_key_b,
                        canonical_b=pair.surface_key_b,
                        context_a=EntityResolutionContext(),
                        context_b=EntityResolutionContext(),
                    )
                    fn_examples.append(
                        FailureExample(
                            category="entity_resolution_12b2a1",
                            kind=pair.difficulty,
                            seed=seed,
                            item_a=pair.surface_key_a,
                            item_b=pair.surface_key_b,
                            score=m.similarity_score if m else 0.0,
                            reason=f"Below threshold or unblocked ({pair.notes})",
                        )
                    )

    aggregate: dict[str, dict[str, MetricAggregateStat]] = {}
    for label, getter in [
        ("12B1_baseline", lambda r: r.b1_baseline),
        ("12B2A_initial", lambda r: r.b2a_initial),
        ("12B2A1_corrected", lambda r: r.b2a1_corrected),
    ]:
        items = [getter(r) for r in per_seed]
        aggregate[label] = {
            "precision": _agg([x.metrics.precision for x in items]),
            "recall": _agg([x.metrics.recall for x in items]),
            "f1_score": _agg([x.metrics.f1_score for x in items]),
            "false_positive_rate": _agg([x.metrics.false_positive_rate for x in items]),
            "total_false_positives": _agg([float(x.fp_reconciliation.total_false_positives) for x in items]),
            "two_vs_three_token_lookalikes": _agg([float(x.fp_reconciliation.two_vs_three_token_lookalikes) for x in items]),
            "hard_neg_lookalike_fp": _agg([float(x.fp_reconciliation.hard_negative_lookalike_names) for x in items]),
            "hard_neg_phone_fp": _agg([float(x.fp_reconciliation.hard_negative_near_identical_phones) for x in items]),
            "other_phone_prefix_fps": _agg([float(x.fp_reconciliation.other_phone_prefix_fps) for x in items]),
            "other_upi_handle_fps": _agg([float(x.fp_reconciliation.other_upi_handle_fps) for x in items]),
            "typo_recall": _agg([x.recall_subtypes.typo_recall for x in items]),
            "reordered_name_recall": _agg([x.recall_subtypes.reordered_name_recall for x in items]),
            "initial_abbrev_recall": _agg([x.recall_subtypes.initial_abbrev_recall for x in items]),
            "candidate_generation_recall": _agg([x.candidate_generation_recall for x in items]),
            "comparisons_executed": _agg([float(x.comparisons_executed) for x in items]),
            "runtime_sec": _agg([x.runtime_sec for x in items]),
        }

    return ERThreeWayReport(
        generated_at=datetime.now(UTC),
        seeds=list(seeds),
        per_seed=per_seed,
        aggregate=aggregate,
        corrected_false_positive_examples=fp_examples,
        corrected_false_negative_examples=fn_examples,
    )


def export_er_comparison_report(report: ERThreeWayReport, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "er_three_way_12b2a1.json"
    out_path.write_text(
        json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return out_path
