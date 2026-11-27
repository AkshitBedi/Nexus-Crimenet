"""Dataset schema, checksum, referential integrity, and leakage validator."""

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from app.benchmark.generator import (
    serialize_json_deterministic,
    serialize_source_observations_jsonl,
)
from app.benchmark.schemas import (
    BENCHMARK_SCHEMA_VERSION,
    FORBIDDEN_GROUND_TRUTH_KEYS,
    AlgorithmInputBundle,
    DatasetManifest,
    DatasetValidationReport,
    GeneratedDatasetBundle,
    GeneratedSourceObservation,
    GroundTruthBundle,
)
from app.domain.provenance import canonical_json, sha256_digest


def _scan_forbidden_keys(obj: Any, path_prefix: str, findings: list[str]) -> None:
    """Recursively ensure Layer 1 / Layer 2 payloads contain no ground-truth fields."""
    if len(findings) >= 20:
        return
    if isinstance(obj, dict):
        for key, val in obj.items():
            if str(key) in FORBIDDEN_GROUND_TRUTH_KEYS:
                findings.append(f"Forbidden ground-truth key '{key}' found at {path_prefix}.{key}")
            elif isinstance(val, (dict, list)):
                _scan_forbidden_keys(val, f"{path_prefix}.{key}", findings)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            if isinstance(item, (dict, list)):
                _scan_forbidden_keys(item, f"{path_prefix}[{idx}]", findings)


def validate_dataset_bundle(bundle: GeneratedDatasetBundle) -> DatasetValidationReport:
    """Validate schemas, checksums, referential integrity, scenario coverage, and ground-truth isolation."""
    errors: list[str] = []
    warnings: list[str] = []
    checks_passed: list[str] = []

    manifest = bundle.manifest
    source_obs = bundle.source_observations
    alg_inputs = bundle.algorithm_inputs
    gt = bundle.ground_truth

    # 1. Version & metadata consistency
    if manifest.schema_version != BENCHMARK_SCHEMA_VERSION:
        errors.append(
            f"Unsupported manifest schema_version '{manifest.schema_version}' (expected '{BENCHMARK_SCHEMA_VERSION}')."
        )
    else:
        checks_passed.append("manifest_schema_version")

    if not (manifest.dataset_id == alg_inputs.dataset_id == gt.dataset_id):
        errors.append("dataset_id mismatch between manifest, algorithm_inputs, and ground_truth.")
    elif not (manifest.seed == alg_inputs.seed == gt.seed):
        errors.append("seed mismatch between manifest, algorithm_inputs, and ground_truth.")
    else:
        checks_passed.append("dataset_identity_consistency")

    # 2. Deterministic artifact & logical checksums
    src_serialized = serialize_source_observations_jsonl(source_obs)
    alg_serialized = serialize_json_deterministic(alg_inputs)
    gt_serialized = serialize_json_deterministic(gt)
    computed_checksums = {
        "source_observations.jsonl": sha256_digest(src_serialized),
        "algorithm_inputs.json": sha256_digest(alg_serialized),
        "ground_truth.json": sha256_digest(gt_serialized),
    }
    for name, expected in manifest.artifact_checksums.items():
        actual = computed_checksums.get(name)
        if actual != expected:
            errors.append(f"Checksum mismatch for '{name}': expected {expected}, got {actual}.")
    expected_logical = sha256_digest(
        canonical_json(
            {
                "schema_version": manifest.schema_version,
                "config": manifest.config.model_dump(mode="json"),
                "artifact_checksums": computed_checksums,
            }
        )
    )
    if manifest.logical_checksum_sha256 != expected_logical:
        errors.append(
            f"Logical dataset checksum mismatch: expected {manifest.logical_checksum_sha256}, got {expected_logical}."
        )
    if not any("Checksum mismatch" in e or "Logical dataset checksum" in e for e in errors):
        checks_passed.append("checksums_verified")

    # 3. Leakage / separation audit on Layer 1 & Layer 2
    leakage_findings: list[str] = []
    for idx, obs in enumerate(source_obs):
        _scan_forbidden_keys(obs.model_dump(mode="json"), f"source_observations[{idx}]", leakage_findings)
    _scan_forbidden_keys(alg_inputs.model_dump(mode="json"), "algorithm_inputs", leakage_findings)
    if leakage_findings:
        errors.extend(leakage_findings)
    else:
        checks_passed.append("ground_truth_isolation_zero_leakage")

    # 4. Referential integrity across observations, entities, surfaces, pairs, relationships, patterns
    obs_ids = {o.observation_id for o in source_obs}
    if len(obs_ids) != len(source_obs):
        errors.append("Duplicate observation_id detected in source_observations.")

    alg_surface_keys = {e.surface_key for e in alg_inputs.entities}
    canon_ids = {c.canonical_id for c in gt.canonical_entities}
    gt_surface_map = {m.surface_key: m for m in gt.surface_mentions}

    for link in alg_inputs.links:
        if link.observation_id not in obs_ids:
            errors.append(f"Algorithm link cites missing observation_id '{link.observation_id}'.")
            break
        if link.source_surface_key == link.target_surface_key:
            errors.append(f"Self-loop detected on surface '{link.source_surface_key}'.")
            break
        if link.source_surface_key not in alg_surface_keys or link.target_surface_key not in alg_surface_keys:
            errors.append(f"Algorithm link references undeclared surface key in obs '{link.observation_id}'.")
            break

    for mention in gt.surface_mentions:
        if mention.canonical_id not in canon_ids:
            errors.append(f"Surface mention '{mention.surface_key}' references unknown canonical_id '{mention.canonical_id}'.")
            break
        for oid in mention.observation_ids:
            if oid not in obs_ids:
                errors.append(f"Surface mention '{mention.surface_key}' cites unknown observation '{oid}'.")
                break

    for pair in gt.entity_equivalence_pairs:
        if not pair.is_equivalent or pair.canonical_id_a != pair.canonical_id_b:
            errors.append(f"Equivalence pair '{pair.pair_id}' does not share a single canonical_id.")
        if pair.surface_key_a not in gt_surface_map or pair.surface_key_b not in gt_surface_map:
            errors.append(f"Equivalence pair '{pair.pair_id}' cites missing surface key.")

    for pair in gt.entity_non_equivalence_pairs:
        if pair.is_equivalent or pair.canonical_id_a == pair.canonical_id_b:
            errors.append(f"Non-equivalence pair '{pair.pair_id}' shares identical canonical_id.")
        if pair.surface_key_a not in gt_surface_map or pair.surface_key_b not in gt_surface_map:
            errors.append(f"Non-equivalence pair '{pair.pair_id}' cites missing surface key.")

    for rel in [*gt.planted_relationships, *gt.decoy_relationships, *gt.non_relationships]:
        if rel.canonical_id_a not in canon_ids or rel.canonical_id_b not in canon_ids:
            errors.append(f"Relationship '{rel.relationship_id}' references unknown canonical_id.")
            break
        if not all(oid in obs_ids for oid in rel.supporting_observation_ids):
            errors.append(f"Relationship '{rel.relationship_id}' references unknown supporting observation_id.")
            break

    for pat in gt.temporal_patterns:
        if pat.window_end < pat.window_start:
            errors.append(f"Temporal pattern '{pat.pattern_id}' has window_end < window_start.")
        if not all(cid in canon_ids for cid in pat.participant_canonical_ids):
            errors.append(f"Temporal pattern '{pat.pattern_id}' references unknown canonical_id.")
            break
        if not all(oid in obs_ids for oid in pat.observation_ids):
            errors.append(f"Temporal pattern '{pat.pattern_id}' references unknown observation_id.")
            break

    if not any("unknown" in e or "missing" in e or "Self-loop" in e or "window_end" in e for e in errors):
        checks_passed.append("referential_integrity")

    # 5. Manifest count verification & modality/scenario coverage
    obs_by_type: dict[str, int] = defaultdict(int)
    for obs in source_obs:
        obs_by_type[obs.record.source_type] += 1

    required_modalities = {"FIR", "CDR", "UPI", "VEHICLE_ANPR"}
    missing_modalities = required_modalities - set(obs_by_type.keys())
    if missing_modalities:
        errors.append(f"Missing required evidence modalities: {sorted(missing_modalities)}")
    else:
        checks_passed.append("all_4_modalities_present")

    scenario_codes = {s.scenario_code for s in gt.scenarios}
    required_scenarios = {
        "SCENARIO_A_SHARED_INFRA",
        "SCENARIO_B_TEMPORAL_COORD",
        "SCENARIO_C_NOISY_RESOLUTION",
    }
    if not required_scenarios.issubset(scenario_codes):
        errors.append(f"Missing required investigation scenarios: {sorted(required_scenarios - scenario_codes)}")
    else:
        checks_passed.append("all_3_scenarios_present")

    if manifest.counts.canonical_entities != len(gt.canonical_entities):
        errors.append("manifest.counts.canonical_entities does not match ground_truth.canonical_entities length.")
    if manifest.counts.total_observations != len(source_obs):
        errors.append("manifest.counts.total_observations does not match source_observations length.")
    if manifest.counts.algorithm_links != len(alg_inputs.links):
        errors.append("manifest.counts.algorithm_links does not match algorithm_inputs.links length.")
    if not any("manifest.counts" in e for e in errors):
        checks_passed.append("manifest_counts_exact")

    return DatasetValidationReport(
        valid=len(errors) == 0,
        dataset_id=manifest.dataset_id,
        checks_passed=checks_passed,
        errors=errors,
        warnings=warnings,
    )


def export_dataset_bundle(bundle: GeneratedDatasetBundle, out_dir: Path) -> Path:
    """Write strictly separated dataset files and manifest to disk deterministically."""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "source_observations.jsonl").write_text(
        serialize_source_observations_jsonl(bundle.source_observations) + "\n",
        encoding="utf-8",
    )
    (out_dir / "algorithm_inputs.json").write_text(
        serialize_json_deterministic(bundle.algorithm_inputs) + "\n",
        encoding="utf-8",
    )
    (out_dir / "ground_truth.json").write_text(
        serialize_json_deterministic(bundle.ground_truth) + "\n",
        encoding="utf-8",
    )
    (out_dir / "manifest.json").write_text(
        json.dumps(bundle.manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return out_dir


def load_dataset_bundle(dataset_dir: Path) -> GeneratedDatasetBundle:
    """Load and parse exported dataset files into a typed GeneratedDatasetBundle."""
    manifest = DatasetManifest.model_validate_json(
        (dataset_dir / "manifest.json").read_text(encoding="utf-8")
    )
    source_lines = [
        line.strip()
        for line in (dataset_dir / "source_observations.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    source_observations = [
        GeneratedSourceObservation.model_validate_json(line) for line in source_lines
    ]
    algorithm_inputs = AlgorithmInputBundle.model_validate_json(
        (dataset_dir / "algorithm_inputs.json").read_text(encoding="utf-8")
    )
    ground_truth = GroundTruthBundle.model_validate_json(
        (dataset_dir / "ground_truth.json").read_text(encoding="utf-8")
    )
    return GeneratedDatasetBundle(
        manifest=manifest,
        source_observations=source_observations,
        algorithm_inputs=algorithm_inputs,
        ground_truth=ground_truth,
    )


def validate_dataset_directory(dataset_dir: Path) -> DatasetValidationReport:
    """Load an exported dataset directory and run full validation."""
    bundle = load_dataset_bundle(dataset_dir)
    return validate_dataset_bundle(bundle)
