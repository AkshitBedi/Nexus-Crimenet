"""Transparent deterministic evidence intelligence and restraint engine."""

from dataclasses import dataclass
from datetime import datetime

from app.domain.graph_models import (
    AnalyticalProjectionResult,
    PathExplanation,
    SignalItem,
    TemporalGraphSnapshot,
)
from app.domain.path_discovery import discover_hidden_paths


@dataclass(frozen=True)
class FeatureContribution:
    """Explicit numerical contribution of one deterministic scoring feature."""

    feature: str
    raw_value: float
    weight: float
    contribution: float
    description: str


@dataclass(frozen=True)
class EvidenceEvaluationResult:
    """Structured explainable evidence assessment with explicit restraint status."""

    source_entity_id: str
    target_entity_id: str
    source_label: str
    target_label: str
    connected: bool
    ranking_score: float
    restraint_applied: bool
    restraint_status: str
    assessment_summary: str
    best_path: PathExplanation | None
    candidate_paths: list[PathExplanation]
    supporting_signals: list[SignalItem]
    contradictory_signals: list[SignalItem]
    evidence_references: list[str]
    feature_contributions: list[FeatureContribution]
    independent_source_count: int
    repeated_source_deduplicated_count: int
    analytical_limitations: list[str]


def evaluate_evidence_between_entities(
    snapshot: TemporalGraphSnapshot,
    projection_result: AnalyticalProjectionResult,
    *,
    source_entity_id: str,
    target_entity_id: str,
    source_label: str,
    target_label: str,
    max_hops: int = 4,
    max_paths: int = 5,
    reference_time: datetime | None = None,
    restraint_score_threshold: float = 0.50,
) -> EvidenceEvaluationResult:
    """Evaluate all supporting/contradictory evidence between two case entities.

    Uses the deterministic documented scoring baseline (NOT a trained ML classifier
    and NOT a probability of criminal involvement or guilt). Enforces restraint when
    evidence is absent, below threshold, contradictory, or single-source multi-hop.
    """
    paths = discover_hidden_paths(
        snapshot,
        projection_result,
        source_entity_id=source_entity_id,
        target_entity_id=target_entity_id,
        max_hops=max_hops,
        max_paths=max_paths,
        reference_time=reference_time,
    )

    base_limitations = [
        "Baseline score is a deterministic weighted heuristic (0.00–0.95), NOT a probability of criminal involvement or guilt.",
        "Structural paths and repeated communications do not establish intent or legal culpability.",
        "All automated findings require independent investigator verification.",
    ]

    if not paths:
        return EvidenceEvaluationResult(
            source_entity_id=source_entity_id,
            target_entity_id=target_entity_id,
            source_label=source_label,
            target_label=target_label,
            connected=False,
            ranking_score=0.0,
            restraint_applied=True,
            restraint_status="INSUFFICIENT_EVIDENCE_RESTRAINED",
            assessment_summary="Insufficient evidence — investigator verification required.",
            best_path=None,
            candidate_paths=[],
            supporting_signals=[],
            contradictory_signals=[
                SignalItem(
                    code="NO_CONNECTED_PATH",
                    summary=f"No path within {max_hops} hops connects {source_label} and {target_label}",
                    detail="No direct or indirect observations exist in the selected case time window.",
                )
            ],
            evidence_references=[],
            feature_contributions=[],
            independent_source_count=0,
            repeated_source_deduplicated_count=0,
            analytical_limitations=base_limitations,
        )

    best = paths[0]
    sb = best.score_breakdown
    contributions = [
        FeatureContribution(
            feature="relationship_strength",
            raw_value=sb.relationship_strength,
            weight=0.30,
            contribution=round(0.30 * sb.relationship_strength, 4),
            description="Mean source-deduplicated noisy-OR weight across path hops",
        ),
        FeatureContribution(
            feature="evidence_diversity",
            raw_value=sb.evidence_diversity,
            weight=0.25,
            contribution=round(0.25 * sb.evidence_diversity, 4),
            description="Coverage of distinct data modalities and independent source records",
        ),
        FeatureContribution(
            feature="temporal_relevance",
            raw_value=sb.temporal_relevance,
            weight=0.20,
            contribution=round(0.20 * sb.temporal_relevance, 4),
            description="Inter-hop temporal alignment coherence and recency",
        ),
        FeatureContribution(
            feature="hop_parsimony",
            raw_value=sb.hop_score,
            weight=0.25,
            contribution=round(0.25 * sb.hop_score, 4),
            description="Inverse hop count (1 / hop_count) favoring tighter paths",
        ),
        FeatureContribution(
            feature="contradiction_penalty",
            raw_value=sb.contradiction_penalty,
            weight=-1.0,
            contribution=round(-sb.contradiction_penalty, 4),
            description="Penalty for indirect links, single-source/modality reliance, wide lags, or weak hops",
        ),
    ]

    # Explicit restraint conditions
    restraint_reasons: list[str] = []
    if best.ranking_score < restraint_score_threshold:
        restraint_reasons.append(
            f"ranking_score {best.ranking_score:.2f} below {restraint_score_threshold:.2f} threshold"
        )
    if not best.is_direct and best.independent_source_count < 2:
        restraint_reasons.append("multi-hop association supported by fewer than 2 independent sources")
    if sb.contradiction_penalty >= 0.30:
        restraint_reasons.append(f"elevated contradiction_penalty ({sb.contradiction_penalty:.2f})")

    restraint_applied = len(restraint_reasons) > 0
    if restraint_applied:
        restraint_status = "INSUFFICIENT_EVIDENCE_RESTRAINED"
        summary = (
            "Insufficient evidence — investigator verification required "
            f"({'; '.join(restraint_reasons)})."
        )
    elif best.is_direct:
        restraint_status = "DIRECT_OBSERVATION_REQUIRES_VERIFICATION"
        summary = (
            f"Direct observed link across {best.independent_source_count} independent source(s); "
            "requires investigator verification."
        )
    else:
        restraint_status = "POTENTIAL_INDIRECT_ASSOCIATION_REQUIRES_VERIFICATION"
        summary = (
            f"Potential indirect association across {best.hop_count} hops "
            f"({best.independent_source_count} independent source(s)); requires investigator verification."
        )

    evidence_refs = sorted({obs.evidence_code for obs in best.observations})

    return EvidenceEvaluationResult(
        source_entity_id=source_entity_id,
        target_entity_id=target_entity_id,
        source_label=source_label,
        target_label=target_label,
        connected=True,
        ranking_score=best.ranking_score,
        restraint_applied=restraint_applied,
        restraint_status=restraint_status,
        assessment_summary=summary,
        best_path=best,
        candidate_paths=paths,
        supporting_signals=best.supporting_signals,
        contradictory_signals=best.contradictory_signals,
        evidence_references=evidence_refs,
        feature_contributions=contributions,
        independent_source_count=best.independent_source_count,
        repeated_source_deduplicated_count=best.repeated_source_deduplicated_count,
        analytical_limitations=base_limitations,
    )
