"""Unit tests for Phase 12B1 baseline intelligence benchmark adapters, runner, and isolation."""

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.benchmark.adapters import (
    run_entity_resolution_adapter,
    run_graph_relationship_adapter,
    run_temporal_intelligence_adapter,
)
from app.benchmark.generator import generate_synthetic_dataset
from app.benchmark.metrics import (
    PredictedEntityPair,
    PredictedRelationshipCandidate,
    PredictedTemporalPattern,
    evaluate_entity_resolution,
    evaluate_relationship_discovery,
    evaluate_temporal_discovery,
)
from app.benchmark.runner import (
    export_benchmark_report,
    render_benchmark_markdown,
    run_multi_seed_benchmark,
)
from app.benchmark.schemas import (
    BENCHMARK_SCHEMA_VERSION,
    BenchmarkGeneratorConfig,
    DatasetManifest,
    DatasetRecordCounts,
    GroundTruthBundle,
    GroundTruthCanonicalEntity,
    GroundTruthEntityPair,
    GroundTruthMention,
    GroundTruthRelationship,
    GroundTruthTemporalPattern,
)
from app.domain.entity_resolution import compute_candidate_match_baseline
from app.domain.enums import EntityType, EvidenceSourceType, RelationshipType


def _handcrafted_ground_truth() -> GroundTruthBundle:
    t0 = datetime(2026, 3, 1, 10, 0, 0, tzinfo=UTC)
    return GroundTruthBundle(
        schema_version=BENCHMARK_SCHEMA_VERSION,
        dataset_id="handcrafted-test",
        seed=1,
        canonical_entities=[
            GroundTruthCanonicalEntity(
                canonical_id="c1",
                entity_type=EntityType.PERSON,
                canonical_name="Alice Rao",
                surface_keys=["person:alice_rao", "person:alice_raoo"],
            ),
            GroundTruthCanonicalEntity(
                canonical_id="c2",
                entity_type=EntityType.PERSON,
                canonical_name="Bob Sen",
                surface_keys=["person:bob_sen"],
            ),
            GroundTruthCanonicalEntity(
                canonical_id="c3",
                entity_type=EntityType.PERSON,
                canonical_name="Alice Ray",
                surface_keys=["person:alice_ray"],
            ),
        ],
        surface_mentions=[
            GroundTruthMention(
                surface_key="person:alice_rao",
                canonical_id="c1",
                entity_type=EntityType.PERSON,
                observed_label="Alice Rao",
            ),
            GroundTruthMention(
                surface_key="person:alice_raoo",
                canonical_id="c1",
                entity_type=EntityType.PERSON,
                observed_label="Alice Raoo",
                is_noisy_variant=True,
            ),
            GroundTruthMention(
                surface_key="person:bob_sen",
                canonical_id="c2",
                entity_type=EntityType.PERSON,
                observed_label="Bob Sen",
            ),
            GroundTruthMention(
                surface_key="person:alice_ray",
                canonical_id="c3",
                entity_type=EntityType.PERSON,
                observed_label="Alice Ray",
            ),
        ],
        entity_equivalence_pairs=[
            GroundTruthEntityPair(
                pair_id="p_pos",
                surface_key_a="person:alice_rao",
                surface_key_b="person:alice_raoo",
                canonical_id_a="c1",
                canonical_id_b="c1",
                entity_type=EntityType.PERSON,
                is_equivalent=True,
                difficulty="TYPO_OR_ABBREVIATION",
                scenario_id="SCENARIO_C",
                notes="handcrafted positive",
            )
        ],
        entity_non_equivalence_pairs=[
            GroundTruthEntityPair(
                pair_id="p_neg",
                surface_key_a="person:alice_rao",
                surface_key_b="person:alice_ray",
                canonical_id_a="c1",
                canonical_id_b="c3",
                entity_type=EntityType.PERSON,
                is_equivalent=False,
                difficulty="LOOKALIKE_NON_MATCH",
                scenario_id="SCENARIO_C",
                notes="handcrafted negative",
            )
        ],
        planted_relationships=[
            GroundTruthRelationship(
                relationship_id="r1",
                canonical_id_a="c1",
                canonical_id_b="c2",
                surface_key_a="person:alice_rao",
                surface_key_b="person:bob_sen",
                relation_category="PLANTED_OPERATIONAL",
                relation_type=RelationshipType.UPI_TRANSFER,
                scenario_id="SCENARIO_A",
                supporting_observation_ids=["o1"],
                distinct_modalities=[EvidenceSourceType.UPI],
                expected_corroborated=True,
                explanation="planted link 1",
            )
        ],
        decoy_relationships=[
            GroundTruthRelationship(
                relationship_id="r2",
                canonical_id_a="c1",
                canonical_id_b="c3",
                surface_key_a="person:alice_rao",
                surface_key_b="person:alice_ray",
                relation_category="DECOY_SHARED_INFRA",
                relation_type=RelationshipType.OWNS_VEHICLE,
                scenario_id="SCENARIO_A",
                supporting_observation_ids=["o2"],
                distinct_modalities=[EvidenceSourceType.VEHICLE_ANPR],
                expected_corroborated=False,
                explanation="decoy vehicle",
            )
        ],
        non_relationships=[],
        temporal_patterns=[
            GroundTruthTemporalPattern(
                pattern_id="t1",
                scenario_id="SCENARIO_B",
                pattern_kind="COORDINATED_MULTI_MODAL_SEQUENCE",
                is_meaningful_pattern=True,
                participant_canonical_ids=["c1", "c2"],
                observation_ids=["o1", "o2"],
                window_start=t0,
                window_end=t0 + timedelta(minutes=60),
                description="meaningful window",
            ),
            GroundTruthTemporalPattern(
                pattern_id="t2",
                scenario_id="SCENARIO_B",
                pattern_kind="COINCIDENTAL_BACKGROUND_BURST",
                is_meaningful_pattern=False,
                participant_canonical_ids=["c2", "c3"],
                observation_ids=["o3", "o4"],
                window_start=t0 + timedelta(hours=3),
                window_end=t0 + timedelta(hours=3, minutes=30),
                description="coincidental window",
            ),
        ],
        scenarios=[],
    )


def test_hand_calculated_metrics_and_empty_prediction_handling() -> None:
    gt = _handcrafted_ground_truth()
    t0 = datetime(2026, 3, 1, 10, 0, 0, tzinfo=UTC)

    # 1. Empty predictions -> zero precision/recall, 100% FNR, no ZeroDivisionError
    er_empty = evaluate_entity_resolution([], gt)
    assert er_empty.precision == 0.0
    assert er_empty.recall == 0.0
    assert er_empty.f1_score == 0.0
    assert er_empty.false_negative_rate == 1.0
    assert er_empty.false_positive_rate == 0.0

    rel_empty = evaluate_relationship_discovery([], gt, ks=(1, 5))
    assert rel_empty.precision_at_k == {1: 0.0, 5: 0.0}
    assert rel_empty.mean_average_precision == 0.0
    assert rel_empty.mean_reciprocal_rank == 0.0

    temp_empty = evaluate_temporal_discovery([], gt)
    assert temp_empty.precision == 0.0
    assert temp_empty.recall == 0.0
    assert temp_empty.false_negatives == 1

    # 2. Exact hand-calculated ER metrics: 1 TP + 1 hard-negative FP -> P=0.5, R=1.0, F1=0.666667, FPR=1.0
    er_res = evaluate_entity_resolution(
        [
            PredictedEntityPair(surface_key_a="person:alice_rao", surface_key_b="person:alice_raoo", score=0.9),
            PredictedEntityPair(surface_key_a="person:alice_rao", surface_key_b="person:alice_ray", score=0.7),
        ],
        gt,
    )
    assert er_res.true_positives == 1
    assert er_res.false_positives == 1
    assert er_res.false_negatives == 0
    assert er_res.true_negatives == 0
    assert er_res.precision == 0.5
    assert er_res.recall == 1.0
    assert abs(er_res.f1_score - 0.666667) < 1e-5
    assert er_res.false_positive_rate == 1.0
    assert er_res.false_negative_rate == 0.0

    # 3. Hand-calculated Ranking metrics: Decoy ranked #1 (0.95), Planted ranked #2 (0.80) -> MRR=0.5, P@1=0, P@2=0.5, Decoy@1=1
    rel_res = evaluate_relationship_discovery(
        [
            PredictedRelationshipCandidate(entity_a="c1", entity_b="c3", score=0.95),
            PredictedRelationshipCandidate(entity_a="c1", entity_b="c2", score=0.80),
        ],
        gt,
        ks=(1, 2),
    )
    assert rel_res.precision_at_k[1] == 0.0
    assert rel_res.precision_at_k[2] == 0.5
    assert rel_res.recall_at_k[2] == 1.0
    assert rel_res.mean_reciprocal_rank == 0.5
    assert rel_res.mean_average_precision == 0.5
    assert rel_res.decoy_hits_at_k[1] == 1
    assert rel_res.false_positive_breakdown["DECOY_SHARED_INFRA"] == 1

    # 4. Exact Temporal window IoU matching (half-overlapping 60m shifted by 30m -> intersection=30m, union=90m -> IoU=1/3)
    temp_res = evaluate_temporal_discovery(
        [
            PredictedTemporalPattern(
                participant_ids=["c1", "c2"],
                window_start=t0 + timedelta(minutes=30),
                window_end=t0 + timedelta(minutes=90),
                score=0.9,
            ),
            PredictedTemporalPattern(
                participant_ids=["c2", "c3"],
                window_start=t0 + timedelta(hours=3),
                window_end=t0 + timedelta(hours=3, minutes=30),
                score=0.7,
            ),
        ],
        gt,
    )
    assert temp_res.true_positives == 1
    assert temp_res.false_positives == 1
    assert temp_res.coincidental_burst_false_discoveries == 1
    assert temp_res.precision == 0.5
    assert temp_res.recall == 1.0
    assert abs(temp_res.mean_matched_window_iou - (1.0 / 3.0)) < 1e-5
    assert temp_res.mean_matched_participant_jaccard == 1.0


def test_production_modules_and_adapters_never_import_ground_truth() -> None:
    backend_app = Path(__file__).resolve().parents[2] / "app"
    files_to_audit = [
        *list((backend_app / "domain").glob("*.py")),
        *list((backend_app / "services").glob("*.py")),
        *list((backend_app / "api" / "v1").glob("*.py")),
        backend_app / "benchmark" / "adapters.py",
    ]
    for fpath in files_to_audit:
        text = fpath.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(fpath))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.module and "ground_truth" in node.module.lower():
                    raise AssertionError(f"Forbidden ground_truth import in {fpath}: {node.module}")
                for alias in node.names:
                    assert "GroundTruth" not in alias.name, (
                        f"Forbidden GroundTruth import '{alias.name}' in {fpath}"
                    )
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert "ground_truth" not in alias.name.lower(), (
                        f"Forbidden import '{alias.name}' in {fpath}"
                    )
            elif isinstance(node, ast.Name):
                assert "GroundTruth" not in node.id, (
                    f"Forbidden symbol '{node.id}' in {fpath}"
                )
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                # Allow explanatory module/function docstrings; forbid loading 'ground_truth.json' path literals
                assert "ground_truth.json" not in node.value, (
                    f"Forbidden file reference in {fpath}"
                )


def test_production_er_algorithm_behavior_preserved() -> None:
    # Documented Phase 12B1 baseline threshold: single-char surname typo without matching last token scores < 0.62 -> None
    m_surname_typo = compute_candidate_match_baseline(
        EntityType.PERSON,
        label_a="Arjun Mehta",
        canonical_a="person:arjun_mehta",
        label_b="Arjun Mehtaa",
        canonical_b="person:arjun_mehtaa",
    )
    assert m_surname_typo is None

    # Middle-initial variation preserving surname match scores >= 0.62 cleanly
    m_mid = compute_candidate_match_baseline(
        EntityType.PERSON,
        label_a="Arjun Mehta",
        canonical_a="person:arjun_mehta",
        label_b="Arjun K Mehta",
        canonical_b="person:arjun_k_mehta",
    )
    assert m_mid is not None and m_mid.similarity_score >= 0.62

    # Preserved 12B1 phone near-miss candidate threshold (>= 0.72)
    m_ph = compute_candidate_match_baseline(
        EntityType.PHONE,
        label_a="+91 98201 44101",
        canonical_a="phone:+919820144101",
        label_b="+91 98201 44102",
        canonical_b="phone:+919820144102",
    )
    assert m_ph is not None and m_ph.similarity_score >= 0.72


def test_multi_seed_runner_reproducibility_and_markdown_export(tmp_path: Path) -> None:
    # Run compact multi-seed check twice to confirm deterministic scoring
    rep_1 = run_multi_seed_benchmark(
        seeds=(42,),
        target_entities=90,
        target_observations=240,
        scenario_a_clusters=2,
        scenario_b_episodes=2,
        scenario_c_groups=6,
        global_graph_candidate_cap=25,
    )
    rep_2 = run_multi_seed_benchmark(
        seeds=(42,),
        target_entities=90,
        target_observations=240,
        scenario_a_clusters=2,
        scenario_b_episodes=2,
        scenario_c_groups=6,
        global_graph_candidate_cap=25,
    )

    assert isinstance(rep_1.per_seed_results[0].counts, DatasetRecordCounts)
    assert isinstance(rep_1.per_seed_results[0].logical_checksum_sha256, str)
    assert rep_1.per_seed_results[0].er_metrics == rep_2.per_seed_results[0].er_metrics
    assert rep_1.per_seed_results[0].graph_scenario_a_metrics == rep_2.per_seed_results[0].graph_scenario_a_metrics
    assert rep_1.per_seed_results[0].temporal_scenario_b_metrics == rep_2.per_seed_results[0].temporal_scenario_b_metrics

    json_p, md_p = export_benchmark_report(rep_1, tmp_path / "bench_report")
    assert json_p.exists() and md_p.exists()
    md_text = render_benchmark_markdown(rep_1)
    assert "not evidence of real-world investigative accuracy" in md_text.lower() or "real-world investigative accuracy" in md_text.lower()

    # Check adapters accept unlabelled inputs cleanly even if dataset manifest was verified earlier
    bundle = generate_synthetic_dataset(
        BenchmarkGeneratorConfig(
            seed=42,
            target_entities=80,
            target_observations=200,
            scenario_a_clusters=2,
            scenario_b_episodes=2,
            scenario_c_groups=4,
        )
    )
    assert isinstance(bundle.manifest, DatasetManifest)
    er_out = run_entity_resolution_adapter(bundle.algorithm_inputs, bundle.source_observations)
    assert er_out.normalization_probe.missing_attribute_records > 0
    g_out = run_graph_relationship_adapter(bundle.algorithm_inputs, max_candidate_pairs=15)
    assert g_out.total_nodes > 20
    t_out = run_temporal_intelligence_adapter(bundle.algorithm_inputs)
    assert t_out.active_daily_windows_analyzed >= 1
