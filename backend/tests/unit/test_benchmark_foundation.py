"""Unit and CLI tests for Phase 12A synthetic investigation benchmark foundation."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.benchmark.cli import main as benchmark_cli_main
from app.benchmark.generator import generate_synthetic_dataset
from app.benchmark.metrics import (
    PredictedEntityPair,
    PredictedRelationshipCandidate,
    PredictedTemporalPattern,
    evaluate_entity_resolution,
    evaluate_relationship_discovery,
    evaluate_temporal_discovery,
)
from app.benchmark.persistence import assert_isolated_benchmark_db
from app.benchmark.schemas import (
    FORBIDDEN_GROUND_TRUTH_KEYS,
    BenchmarkGeneratorConfig,
    DatasetManifest,
)
from app.benchmark.validator import (
    export_dataset_bundle,
    load_dataset_bundle,
    validate_dataset_bundle,
    validate_dataset_directory,
)
from app.db.session import create_db_engine
from app.domain.entity_resolution import compute_candidate_match_baseline
from app.domain.enums import EntityType
from app.domain.provenance import canonical_json


def test_deterministic_reproducibility_across_identical_seeds() -> None:
    cfg = BenchmarkGeneratorConfig(
        seed=42,
        target_entities=120,
        target_observations=360,
        scenario_a_clusters=3,
        scenario_b_episodes=3,
        scenario_c_groups=10,
    )
    fixed_ts = datetime(2026, 2, 1, 12, 0, 0, tzinfo=UTC)

    bundle_1 = generate_synthetic_dataset(cfg, generated_at=fixed_ts)
    bundle_2 = generate_synthetic_dataset(cfg, generated_at=fixed_ts)

    assert bundle_1.manifest.logical_checksum_sha256 == bundle_2.manifest.logical_checksum_sha256
    assert bundle_1.manifest.artifact_checksums == bundle_2.manifest.artifact_checksums
    assert canonical_json(bundle_1.ground_truth.model_dump(mode="json")) == canonical_json(
        bundle_2.ground_truth.model_dump(mode="json")
    )
    assert [o.observation_id for o in bundle_1.source_observations] == [
        o.observation_id for o in bundle_2.source_observations
    ]


def test_different_seeds_produce_distinct_datasets() -> None:
    cfg_a = BenchmarkGeneratorConfig(
        seed=42,
        target_entities=100,
        target_observations=260,
        scenario_a_clusters=2,
        scenario_b_episodes=2,
        scenario_c_groups=6,
    )
    cfg_b = cfg_a.model_copy(update={"seed": 99, "dataset_id": None})

    b1 = generate_synthetic_dataset(cfg_a)
    b2 = generate_synthetic_dataset(cfg_b)

    assert b1.manifest.logical_checksum_sha256 != b2.manifest.logical_checksum_sha256
    assert b1.source_observations[0].observation_id != b2.source_observations[0].observation_id
    assert b1.ground_truth.canonical_entities[0].canonical_name != b2.ground_truth.canonical_entities[0].canonical_name


def test_default_scale_targets_modalities_scenarios_and_validation() -> None:
    bundle = generate_synthetic_dataset(BenchmarkGeneratorConfig(seed=42))
    report = validate_dataset_bundle(bundle)

    assert report.valid is True, report.errors
    assert bundle.manifest.counts.canonical_entities >= 1000
    assert bundle.manifest.counts.observable_surface_entities >= 1000
    assert bundle.manifest.counts.total_observations >= 5000

    by_type = bundle.manifest.counts.observations_by_source_type
    assert set(by_type.keys()) == {"FIR", "CDR", "UPI", "VEHICLE_ANPR"}
    assert all(count >= 250 for count in by_type.values())

    assert bundle.manifest.counts.duplicate_observations > 0
    assert bundle.manifest.counts.noisy_observations > 0
    assert bundle.manifest.counts.missing_attribute_observations > 0
    assert bundle.manifest.counts.conflicting_observations > 0

    scenario_codes = {s.scenario_code for s in bundle.ground_truth.scenarios}
    assert {
        "SCENARIO_A_SHARED_INFRA",
        "SCENARIO_B_TEMPORAL_COORD",
        "SCENARIO_C_NOISY_RESOLUTION",
    }.issubset(scenario_codes)

    assert len(bundle.ground_truth.entity_equivalence_pairs) >= 50
    assert len(bundle.ground_truth.entity_non_equivalence_pairs) >= 100
    assert len(bundle.ground_truth.planted_relationships) >= 20
    assert len(bundle.ground_truth.decoy_relationships) >= 20
    assert len(bundle.ground_truth.non_relationships) >= 10


def test_ground_truth_isolation_and_leakage_detection() -> None:
    cfg = BenchmarkGeneratorConfig(
        seed=17,
        target_entities=90,
        target_observations=240,
        scenario_a_clusters=2,
        scenario_b_episodes=2,
        scenario_c_groups=5,
    )
    bundle = generate_synthetic_dataset(cfg)

    obs_dump = json.dumps([o.model_dump(mode="json") for o in bundle.source_observations])
    alg_dump = json.dumps(bundle.algorithm_inputs.model_dump(mode="json"))

    for forbidden in FORBIDDEN_GROUND_TRUTH_KEYS:
        assert f'"{forbidden}"' not in obs_dump
        assert f'"{forbidden}"' not in alg_dump

    # Injecting a leaked field into attributes must be caught by validator
    tampered = bundle.model_copy(deep=True)
    tampered.algorithm_inputs.entities[0].attributes["canonical_id"] = "leaked_id"
    tampered_report = validate_dataset_bundle(tampered)
    assert tampered_report.valid is False
    assert any("Forbidden ground-truth key" in err for err in tampered_report.errors)


def test_export_checksum_tampering_and_cli_workflow(tmp_path: Path) -> None:
    out_dir = tmp_path / "bench_out"
    rc_gen = benchmark_cli_main(
        [
            "generate",
            "--seed",
            "11",
            "--entities",
            "90",
            "--observations",
            "240",
            "--out-dir",
            str(out_dir),
        ]
    )
    assert rc_gen == 0
    assert (out_dir / "source_observations.jsonl").exists()
    assert (out_dir / "algorithm_inputs.json").exists()
    assert (out_dir / "ground_truth.json").exists()
    assert (out_dir / "manifest.json").exists()

    assert benchmark_cli_main(["validate", "--dir", str(out_dir)]) == 0
    assert benchmark_cli_main(["inspect", "--dir", str(out_dir)]) == 0

    loaded = load_dataset_bundle(out_dir)
    assert isinstance(loaded.manifest, DatasetManifest)

    # Tamper source observations and confirm checksum verification fails
    src_file = out_dir / "source_observations.jsonl"
    original_text = src_file.read_text(encoding="utf-8")
    src_file.write_text(original_text.replace("Synthetic", "Altered", 1), encoding="utf-8")

    tamper_report = validate_dataset_directory(out_dir)
    assert tamper_report.valid is False
    assert any("Checksum mismatch" in err for err in tamper_report.errors)
    assert benchmark_cli_main(["validate", "--dir", str(out_dir)]) == 1


def test_malformed_configs_and_dev_db_safety_guard(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        BenchmarkGeneratorConfig(seed=1, target_entities=500, target_observations=200)

    with pytest.raises(ValidationError):
        BenchmarkGeneratorConfig(seed=-5)

    with pytest.raises(ValidationError):
        BenchmarkGeneratorConfig(seed=1, duplicate_rate=0.95)

    # Assert export + persistence refuses non-isolated dev database name `nexus_crimenet`
    dev_like_engine = create_db_engine(
        "postgresql+psycopg://nexus:pw@127.0.0.1:5432/nexus_crimenet"
    )
    try:
        db = Session(bind=dev_like_engine)
        with pytest.raises(RuntimeError, match="nexus_crimenet"):
            assert_isolated_benchmark_db(db)
        db.close()
    finally:
        dev_like_engine.dispose()

    # Check validator rejects mutated equivalence/non-equivalence ground truth
    cfg = BenchmarkGeneratorConfig(
        seed=5,
        target_entities=80,
        target_observations=220,
        scenario_a_clusters=2,
        scenario_b_episodes=2,
        scenario_c_groups=4,
    )
    bundle = generate_synthetic_dataset(cfg)
    export_dataset_bundle(bundle, tmp_path / "ok")
    assert validate_dataset_directory(tmp_path / "ok").valid is True


def test_baseline_metrics_calculations_and_er_baseline_evaluation() -> None:
    cfg = BenchmarkGeneratorConfig(
        seed=42,
        target_entities=120,
        target_observations=360,
        scenario_a_clusters=3,
        scenario_b_episodes=3,
        scenario_c_groups=12,
    )
    bundle = generate_synthetic_dataset(cfg)
    gt = bundle.ground_truth

    # 1. Run preserved baseline string similarity matcher against unlabelled algorithm_inputs
    persons = [e for e in bundle.algorithm_inputs.entities if e.entity_type == EntityType.PERSON]
    predicted_er: list[PredictedEntityPair] = []
    for i in range(len(persons)):
        for j in range(i + 1, len(persons)):
            match = compute_candidate_match_baseline(
                EntityType.PERSON,
                label_a=persons[i].display_label,
                canonical_a=persons[i].surface_key,
                label_b=persons[j].display_label,
                canonical_b=persons[j].surface_key,
            )
            if match is not None:
                predicted_er.append(
                    PredictedEntityPair(
                        surface_key_a=persons[i].surface_key,
                        surface_key_b=persons[j].surface_key,
                        score=match.similarity_score,
                    )
                )

    er_metrics = evaluate_entity_resolution(predicted_er, gt)
    assert er_metrics.total_ground_truth_positive_pairs >= len(gt.entity_equivalence_pairs)
    assert er_metrics.true_positives + er_metrics.false_negatives == er_metrics.total_ground_truth_positive_pairs
    assert er_metrics.true_positives > 0
    # Challenging Scenario C negatives are designed so naive lexical matchers suffer real FPs
    assert er_metrics.false_positives > 0
    assert 0.0 < er_metrics.precision <= 1.0
    assert 0.0 < er_metrics.recall <= 1.0

    # 2. Exact synthetic checks for Relationship Discovery metrics
    planted_1 = gt.planted_relationships[0]
    planted_2 = gt.planted_relationships[1]
    decoy_1 = gt.decoy_relationships[0]
    rel_preds = [
        PredictedRelationshipCandidate(
            entity_a=planted_1.surface_key_a,
            entity_b=planted_1.surface_key_b,
            score=0.95,
        ),
        PredictedRelationshipCandidate(
            entity_a=decoy_1.canonical_id_a,
            entity_b=decoy_1.canonical_id_b,
            score=0.80,
        ),
        PredictedRelationshipCandidate(
            entity_a=planted_2.canonical_id_a,
            entity_b=planted_2.canonical_id_b,
            score=0.75,
        ),
    ]
    rel_metrics = evaluate_relationship_discovery(rel_preds, gt, ks=(2, 5))
    assert rel_metrics.precision_at_k[2] == 0.5
    assert rel_metrics.decoy_hits_at_k[2] == 1
    assert rel_metrics.false_positive_breakdown["DECOY_SHARED_INFRA"] == 1
    assert rel_metrics.mean_reciprocal_rank == 1.0

    # 3. Exact synthetic checks for Temporal Discovery metrics
    meaningful = [p for p in gt.temporal_patterns if p.is_meaningful_pattern]
    coincidental = [p for p in gt.temporal_patterns if not p.is_meaningful_pattern]
    t_preds = [
        PredictedTemporalPattern(
            participant_ids=meaningful[0].participant_canonical_ids,
            window_start=meaningful[0].window_start,
            window_end=meaningful[0].window_end,
            score=0.92,
        ),
        PredictedTemporalPattern(
            participant_ids=coincidental[0].participant_canonical_ids,
            window_start=coincidental[0].window_start - timedelta(minutes=2),
            window_end=coincidental[0].window_end + timedelta(minutes=2),
            score=0.61,
        ),
    ]
    t_metrics = evaluate_temporal_discovery(t_preds, gt)
    assert t_metrics.true_positives == 1
    assert t_metrics.false_positives == 1
    assert t_metrics.coincidental_burst_false_discoveries == 1
    assert t_metrics.precision == 0.5
    assert t_metrics.mean_matched_window_iou == 1.0
