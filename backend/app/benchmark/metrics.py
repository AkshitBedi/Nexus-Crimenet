"""Benchmark evaluation metrics for entity resolution, relationship discovery, and temporal patterns.

Evaluation functions operate strictly on ground-truth evaluation labels paired against
algorithm outputs—never during live application inference. Synthetic benchmark scores reflect
performance on fictional benchmark fixtures rather than real-world investigative accuracy.
"""

from collections import defaultdict
from datetime import datetime
from math import log2
from typing import Literal

from pydantic import BaseModel, Field

from app.benchmark.schemas import GroundTruthBundle

SYNTHETIC_BENCHMARK_DISCLAIMER = (
    "Synthetic benchmark metrics evaluate algorithmic behavior on fictional generated datasets only "
    "and do not measure real-world investigative accuracy or establish criminal culpability."
)


# ---------------------------------------------------------------------------
# Prediction Input Contracts
# ---------------------------------------------------------------------------
class PredictedEntityPair(BaseModel):
    surface_key_a: str
    surface_key_b: str
    score: float = Field(default=1.0, ge=0.0, le=1.0)


class PredictedRelationshipCandidate(BaseModel):
    """Predicted relationship pair (accepts canonical_id or surface_key values)."""

    entity_a: str
    entity_b: str
    score: float = Field(ge=0.0)
    supporting_observation_ids: list[str] = Field(default_factory=list)


class PredictedTemporalPattern(BaseModel):
    """Predicted temporal cluster/sequence window."""

    participant_ids: list[str] = Field(min_length=1)
    window_start: datetime
    window_end: datetime
    score: float = Field(default=1.0, ge=0.0)
    pattern_label: str | None = None


# ---------------------------------------------------------------------------
# Evaluation Output Schemas
# ---------------------------------------------------------------------------
class PairwiseResolutionMetrics(BaseModel):
    total_predicted_pairs: int
    total_ground_truth_positive_pairs: int
    total_ground_truth_negative_pairs: int
    true_positives: int
    false_positives: int
    false_negatives: int
    true_negatives: int
    precision: float
    recall: float
    f1_score: float
    false_positive_rate: float
    false_negative_rate: float
    fp_in_hard_negatives: int
    fp_outside_curated_negatives: int
    recall_by_difficulty: dict[str, float]
    disclaimer: str = SYNTHETIC_BENCHMARK_DISCLAIMER


class RelationshipFalsePositiveDetail(BaseModel):
    canonical_pair: tuple[str, str]
    rank: int
    score: float
    category: Literal["DECOY_SHARED_INFRA", "NOISE_NON_RELATIONSHIP", "UNGROUNDED_PAIR"]
    reason: str


class RelationshipDiscoveryMetrics(BaseModel):
    total_predictions: int
    total_planted_relationships: int
    total_decoy_relationships: int
    precision_at_k: dict[int, float]
    recall_at_k: dict[int, float]
    mean_average_precision: float
    mean_reciprocal_rank: float
    ndcg_at_k: dict[int, float]
    decoy_hits_at_k: dict[int, int]
    false_positive_breakdown: dict[str, int]
    false_positive_examples: list[RelationshipFalsePositiveDetail]
    disclaimer: str = SYNTHETIC_BENCHMARK_DISCLAIMER


class TemporalDiscoveryMetrics(BaseModel):
    total_predicted_patterns: int
    total_meaningful_patterns: int
    total_coincidental_bursts: int
    true_positives: int
    false_positives: int
    false_negatives: int
    precision: float
    recall: float
    f1_score: float
    false_discovery_rate: float
    mean_matched_window_iou: float
    mean_matched_participant_jaccard: float = 0.0
    coincidental_burst_false_discoveries: int
    disclaimer: str = SYNTHETIC_BENCHMARK_DISCLAIMER


def _canon_pair(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def _surface_to_canonical_lookup(gt: GroundTruthBundle) -> dict[str, str]:
    lookup = {m.surface_key: m.canonical_id for m in gt.surface_mentions}
    for ce in gt.canonical_entities:
        lookup.setdefault(ce.canonical_id, ce.canonical_id)
    return lookup


# ---------------------------------------------------------------------------
# 1. Entity Resolution Evaluator
# ---------------------------------------------------------------------------
def evaluate_entity_resolution(
    predicted_pairs: list[PredictedEntityPair],
    ground_truth: GroundTruthBundle,
) -> PairwiseResolutionMetrics:
    """Evaluate pairwise entity-resolution precision, recall, F1, FPR, and FNR against ground truth."""
    pos_lookup: dict[tuple[str, str], str] = {}
    for pair in ground_truth.entity_equivalence_pairs:
        key = _canon_pair(pair.surface_key_a, pair.surface_key_b)
        pos_lookup[key] = pair.difficulty

    # Include all additional same-canonical surface pairs (e.g. background noisy typo variants)
    # in the true positive universe so Recall <= 1.0 and TP + FN == total positives always holds.
    mentions_by_canon: dict[str, list[str]] = defaultdict(list)
    for mention in ground_truth.surface_mentions:
        mentions_by_canon[mention.canonical_id].append(mention.surface_key)
    for _cid, skeys in mentions_by_canon.items():
        if len(skeys) < 2:
            continue
        sorted_keys = sorted(set(skeys))
        for i in range(len(sorted_keys)):
            for j in range(i + 1, len(sorted_keys)):
                key = _canon_pair(sorted_keys[i], sorted_keys[j])
                pos_lookup.setdefault(key, "BACKGROUND_NOISE_ALIAS")

    pos_by_difficulty: dict[str, int] = defaultdict(int)
    for diff in pos_lookup.values():
        pos_by_difficulty[diff] += 1

    hard_neg_keys = {
        _canon_pair(p.surface_key_a, p.surface_key_b)
        for p in ground_truth.entity_non_equivalence_pairs
    }

    seen_pred: set[tuple[str, str]] = set()
    tp = 0
    fp_hard = 0
    fp_other = 0
    tp_by_difficulty: dict[str, int] = defaultdict(int)

    for pred in predicted_pairs:
        if pred.surface_key_a == pred.surface_key_b:
            continue
        pkey = _canon_pair(pred.surface_key_a, pred.surface_key_b)
        if pkey in seen_pred:
            continue
        seen_pred.add(pkey)

        if pkey in pos_lookup:
            tp += 1
            tp_by_difficulty[pos_lookup[pkey]] += 1
        elif pkey in hard_neg_keys:
            fp_hard += 1
        else:
            fp_other += 1

    total_pos = len(pos_lookup)
    total_neg = len(hard_neg_keys)
    fp = fp_hard + fp_other
    fn = max(0, total_pos - tp)
    tn = max(0, total_neg - fp_hard)

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / total_pos if total_pos > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0
    fnr = fn / (fn + tp) if (fn + tp) > 0 else 0.0

    recall_by_diff = {
        diff: round(tp_by_difficulty.get(diff, 0) / cnt, 6)
        for diff, cnt in sorted(pos_by_difficulty.items())
        if cnt > 0
    }

    return PairwiseResolutionMetrics(
        total_predicted_pairs=len(seen_pred),
        total_ground_truth_positive_pairs=total_pos,
        total_ground_truth_negative_pairs=total_neg,
        true_positives=tp,
        false_positives=fp,
        false_negatives=fn,
        true_negatives=tn,
        precision=round(precision, 6),
        recall=round(recall, 6),
        f1_score=round(f1, 6),
        false_positive_rate=round(fpr, 6),
        false_negative_rate=round(fnr, 6),
        fp_in_hard_negatives=fp_hard,
        fp_outside_curated_negatives=fp_other,
        recall_by_difficulty=recall_by_diff,
    )


# ---------------------------------------------------------------------------
# 2. Relationship Discovery Evaluator
# ---------------------------------------------------------------------------
def evaluate_relationship_discovery(
    predictions: list[PredictedRelationshipCandidate],
    ground_truth: GroundTruthBundle,
    *,
    ks: tuple[int, ...] = (5, 10, 20, 50),
) -> RelationshipDiscoveryMetrics:
    """Evaluate ranked relationship discovery: Precision@K, Recall@K, MAP, NDCG@K, and decoy rate."""
    surface_to_canon = _surface_to_canonical_lookup(ground_truth)

    planted_pairs = {
        _canon_pair(r.canonical_id_a, r.canonical_id_b): r
        for r in ground_truth.planted_relationships
    }
    decoy_pairs = {
        _canon_pair(r.canonical_id_a, r.canonical_id_b): r
        for r in ground_truth.decoy_relationships
    }
    non_rel_pairs = {
        _canon_pair(r.canonical_id_a, r.canonical_id_b): r
        for r in ground_truth.non_relationships
    }

    ranked = sorted(predictions, key=lambda x: (-x.score, x.entity_a, x.entity_b))
    deduped: list[tuple[tuple[str, str], float]] = []
    seen: set[tuple[str, str]] = set()
    for item in ranked:
        ca = surface_to_canon.get(item.entity_a, item.entity_a)
        cb = surface_to_canon.get(item.entity_b, item.entity_b)
        if ca == cb:
            continue
        pair = _canon_pair(ca, cb)
        if pair in seen:
            continue
        seen.add(pair)
        deduped.append((pair, item.score))

    relevances = [1 if pair in planted_pairs else 0 for pair, _score in deduped]
    total_planted = len(planted_pairs)

    precision_at_k: dict[int, float] = {}
    recall_at_k: dict[int, float] = {}
    ndcg_at_k: dict[int, float] = {}
    decoy_hits_at_k: dict[int, int] = {}

    for k in ks:
        if k <= 0:
            continue
        top_k = deduped[:k]
        hits = sum(1 for pair, _ in top_k if pair in planted_pairs)
        precision_at_k[k] = round(hits / k, 6)
        recall_at_k[k] = round(hits / total_planted, 6) if total_planted > 0 else 0.0
        decoy_hits_at_k[k] = sum(1 for pair, _ in top_k if pair in decoy_pairs)

        dcg = sum(
            (1.0 / log2(idx + 2))
            for idx, (pair, _) in enumerate(top_k)
            if pair in planted_pairs
        )
        ideal_hits = min(k, total_planted)
        idcg = sum(1.0 / log2(idx + 2) for idx in range(ideal_hits))
        ndcg_at_k[k] = round(dcg / idcg, 6) if idcg > 0 else 0.0

    # Average precision & MRR across full ranked list
    hits_running = 0
    prec_sum = 0.0
    mrr = 0.0
    for idx, rel in enumerate(relevances):
        if rel == 1:
            hits_running += 1
            prec_sum += hits_running / (idx + 1)
            if mrr == 0.0:
                mrr = 1.0 / (idx + 1)
    map_score = prec_sum / total_planted if total_planted > 0 else 0.0

    # False-positive analysis
    fp_breakdown = {"DECOY_SHARED_INFRA": 0, "NOISE_NON_RELATIONSHIP": 0, "UNGROUNDED_PAIR": 0}
    fp_examples: list[RelationshipFalsePositiveDetail] = []
    for idx, (pair, score) in enumerate(deduped):
        if pair in planted_pairs:
            continue
        if pair in decoy_pairs:
            cat: Literal["DECOY_SHARED_INFRA", "NOISE_NON_RELATIONSHIP", "UNGROUNDED_PAIR"] = "DECOY_SHARED_INFRA"
            reason = decoy_pairs[pair].explanation
        elif pair in non_rel_pairs:
            cat = "NOISE_NON_RELATIONSHIP"
            reason = non_rel_pairs[pair].explanation
        else:
            cat = "UNGROUNDED_PAIR"
            reason = "No planted or documented decoy relationship links this pair in ground truth."
        fp_breakdown[cat] += 1
        if len(fp_examples) < 15:
            fp_examples.append(
                RelationshipFalsePositiveDetail(
                    canonical_pair=pair,
                    rank=idx + 1,
                    score=round(score, 6),
                    category=cat,
                    reason=reason,
                )
            )

    return RelationshipDiscoveryMetrics(
        total_predictions=len(deduped),
        total_planted_relationships=total_planted,
        total_decoy_relationships=len(decoy_pairs),
        precision_at_k=precision_at_k,
        recall_at_k=recall_at_k,
        mean_average_precision=round(map_score, 6),
        mean_reciprocal_rank=round(mrr, 6),
        ndcg_at_k=ndcg_at_k,
        decoy_hits_at_k=decoy_hits_at_k,
        false_positive_breakdown=fp_breakdown,
        false_positive_examples=fp_examples,
    )


# ---------------------------------------------------------------------------
# 3. Temporal Discovery Evaluator
# ---------------------------------------------------------------------------
def _interval_iou(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> float:
    s1, e1 = a_start.timestamp(), max(a_start.timestamp(), a_end.timestamp())
    s2, e2 = b_start.timestamp(), max(b_start.timestamp(), b_end.timestamp())
    inter = max(0.0, min(e1, e2) - max(s1, s2))
    if inter <= 0.0:
        return 0.0
    union = max(e1, e2) - min(s1, s2)
    return inter / union if union > 0.0 else 0.0


def evaluate_temporal_discovery(
    predictions: list[PredictedTemporalPattern],
    ground_truth: GroundTruthBundle,
    *,
    time_window_iou_threshold: float = 0.20,
    participant_jaccard_threshold: float = 0.50,
) -> TemporalDiscoveryMetrics:
    """Evaluate temporal pattern precision, recall, window IoU matching, and coincidental false discovery."""
    surface_to_canon = _surface_to_canonical_lookup(ground_truth)
    meaningful = [p for p in ground_truth.temporal_patterns if p.is_meaningful_pattern]
    coincidental = [p for p in ground_truth.temporal_patterns if not p.is_meaningful_pattern]

    matched_gt_indices: set[int] = set()
    matched_ious: list[float] = []
    matched_jaccards: list[float] = []
    coincidental_hits = 0
    tp = 0
    fp = 0

    ranked_preds = sorted(predictions, key=lambda p: (-p.score, p.window_start))
    for pred in ranked_preds:
        pred_parts = {surface_to_canon.get(pid, pid) for pid in pred.participant_ids}
        best_idx = -1
        best_score = -1.0
        best_iou = 0.0
        best_jacc = 0.0

        for idx, gt_pat in enumerate(meaningful):
            if idx in matched_gt_indices:
                continue
            gt_parts = set(gt_pat.participant_canonical_ids)
            if not pred_parts or not gt_parts:
                continue
            jacc = len(pred_parts & gt_parts) / len(pred_parts | gt_parts)
            iou = _interval_iou(pred.window_start, pred.window_end, gt_pat.window_start, gt_pat.window_end)
            if jacc >= participant_jaccard_threshold and iou >= time_window_iou_threshold:
                combined = jacc + iou
                if combined > best_score:
                    best_score = combined
                    best_idx = idx
                    best_iou = iou
                    best_jacc = jacc

        if best_idx >= 0:
            matched_gt_indices.add(best_idx)
            matched_ious.append(best_iou)
            matched_jaccards.append(best_jacc)
            tp += 1
        else:
            fp += 1
            for bg_pat in coincidental:
                bg_parts = set(bg_pat.participant_canonical_ids)
                jacc = len(pred_parts & bg_parts) / len(pred_parts | bg_parts) if (pred_parts | bg_parts) else 0.0
                iou = _interval_iou(pred.window_start, pred.window_end, bg_pat.window_start, bg_pat.window_end)
                if jacc >= participant_jaccard_threshold or iou >= time_window_iou_threshold:
                    coincidental_hits += 1
                    break

    fn = max(0, len(meaningful) - tp)
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / len(meaningful) if len(meaningful) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    fdr = fp / (tp + fp) if (tp + fp) > 0 else 0.0
    mean_iou = (sum(matched_ious) / len(matched_ious)) if matched_ious else 0.0
    mean_jacc = (sum(matched_jaccards) / len(matched_jaccards)) if matched_jaccards else 0.0

    return TemporalDiscoveryMetrics(
        total_predicted_patterns=len(ranked_preds),
        total_meaningful_patterns=len(meaningful),
        total_coincidental_bursts=len(coincidental),
        true_positives=tp,
        false_positives=fp,
        false_negatives=fn,
        precision=round(precision, 6),
        recall=round(recall, 6),
        f1_score=round(f1, 6),
        false_discovery_rate=round(fdr, 6),
        mean_matched_window_iou=round(mean_iou, 6),
        mean_matched_participant_jaccard=round(mean_jacc, 6),
        coincidental_burst_false_discoveries=coincidental_hits,
    )
