"""CLI for generating, validating, and inspecting Phase 12A synthetic investigation datasets."""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from app.benchmark.er_compare import export_er_comparison_report, run_er_comparison_benchmark
from app.benchmark.generator import generate_synthetic_dataset
from app.benchmark.graph_compare import (
    export_graph_comparison_report,
    run_graph_comparison_benchmark,
)
from app.benchmark.runner import (
    DEFAULT_BENCHMARK_SEEDS,
    export_benchmark_report,
    run_multi_seed_benchmark,
)
from app.benchmark.schemas import BenchmarkGeneratorConfig
from app.benchmark.validator import (
    export_dataset_bundle,
    load_dataset_bundle,
    validate_dataset_bundle,
    validate_dataset_directory,
)


def _parse_iso_dt(raw: str | None) -> datetime | None:
    if raw is None:
        return None
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.benchmark.cli",
        description="Nexus-CrimeNet Phase 12A synthetic investigation dataset & benchmark CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="Generate deterministic dataset, algorithm inputs, ground truth, and manifest.")
    gen.add_argument("--seed", type=int, default=42)
    gen.add_argument("--entities", type=int, default=1080)
    gen.add_argument("--observations", type=int, default=5400)
    gen.add_argument("--duplicate-rate", type=float, default=0.06)
    gen.add_argument("--missing-rate", type=float, default=0.22)
    gen.add_argument("--noise-rate", type=float, default=0.18)
    gen.add_argument("--dataset-id", type=str, default=None)
    gen.add_argument("--generated-at", type=str, default=None, help="Optional fixed ISO timestamp for manifest.")
    gen.add_argument("--out-dir", type=Path, required=True)

    val = sub.add_parser("validate", help="Validate exported dataset schemas, checksums, integrity, and isolation.")
    val.add_argument("--dir", type=Path, required=True)

    insp = sub.add_parser("inspect", help="Inspect manifest counts, scenarios, and checksums.")
    insp.add_argument("--dir", type=Path, required=True)

    bench = sub.add_parser("benchmark", help="Run Phase 12B1 baseline intelligence benchmark across seeds.")
    bench.add_argument("--seeds", type=int, nargs="+", default=list(DEFAULT_BENCHMARK_SEEDS))
    bench.add_argument("--entities", type=int, default=1080)
    bench.add_argument("--observations", type=int, default=5400)
    bench.add_argument("--graph-cap", type=int, default=50)
    bench.add_argument("--out-dir", type=Path, required=True)

    er_cmp = sub.add_parser("benchmark-er-compare", help="Compare 12B1 Baseline ER vs 12B2A Improved ER across seeds.")
    er_cmp.add_argument("--seeds", type=int, nargs="+", default=list(DEFAULT_BENCHMARK_SEEDS))
    er_cmp.add_argument("--entities", type=int, default=1080)
    er_cmp.add_argument("--observations", type=int, default=5400)
    er_cmp.add_argument("--out-dir", type=Path, required=True)

    graph_cmp = sub.add_parser(
        "benchmark-graph-compare",
        help="Compare 12B1 Baseline Graph Discovery vs 12B2B Hub-Dampened Discovery across seeds.",
    )
    graph_cmp.add_argument("--seeds", type=int, nargs="+", default=list(DEFAULT_BENCHMARK_SEEDS))
    graph_cmp.add_argument("--entities", type=int, default=1080)
    graph_cmp.add_argument("--observations", type=int, default=5400)
    graph_cmp.add_argument("--out-dir", type=Path, required=True)

    args = parser.parse_args(argv)

    if args.command == "generate":
        cfg = BenchmarkGeneratorConfig(
            seed=args.seed,
            dataset_id=args.dataset_id,
            target_entities=args.entities,
            target_observations=args.observations,
            duplicate_rate=args.duplicate_rate,
            missing_attribute_rate=args.missing_rate,
            noise_rate=args.noise_rate,
        )
        bundle = generate_synthetic_dataset(cfg, generated_at=_parse_iso_dt(args.generated_at))
        report = validate_dataset_bundle(bundle)
        if not report.valid:
            print(json.dumps(report.model_dump(mode="json"), indent=2), file=sys.stderr)
            return 1
        out_path = export_dataset_bundle(bundle, args.out_dir)
        print(
            json.dumps(
                {
                    "status": "GENERATED_AND_VALIDATED",
                    "out_dir": str(out_path.resolve()),
                    "dataset_id": bundle.manifest.dataset_id,
                    "seed": bundle.manifest.seed,
                    "logical_checksum_sha256": bundle.manifest.logical_checksum_sha256,
                    "counts": bundle.manifest.counts.model_dump(mode="json"),
                },
                indent=2,
            )
        )
        return 0

    if args.command == "validate":
        report = validate_dataset_directory(args.dir)
        print(json.dumps(report.model_dump(mode="json"), indent=2))
        return 0 if report.valid else 1

    if args.command == "inspect":
        bundle = load_dataset_bundle(args.dir)
        report = validate_dataset_bundle(bundle)
        payload = {
            "manifest": bundle.manifest.model_dump(mode="json"),
            "validation_valid": report.valid,
            "scenarios": [
                {
                    "scenario_id": s.scenario_id,
                    "scenario_code": s.scenario_code,
                    "entities": len(s.canonical_entity_ids),
                    "observations": len(s.observation_ids),
                    "expected_findings": len(s.expected_findings),
                }
                for s in bundle.ground_truth.scenarios
            ],
        }
        print(json.dumps(payload, indent=2))
        return 0 if report.valid else 1

    if args.command == "benchmark":
        bench_report = run_multi_seed_benchmark(
            seeds=args.seeds,
            target_entities=args.entities,
            target_observations=args.observations,
            global_graph_candidate_cap=args.graph_cap,
            progress_callback=lambda res: print(
                f"[seed={res.seed}] total={res.timings.total_seed_runtime_sec:.2f}s er_f1={res.er_metrics.f1_score:.4f} scenA_p20={res.graph_scenario_a_metrics.precision_at_k[20]:.4f}",
                file=sys.stderr,
                flush=True,
            ),
        )
        json_path, md_path = export_benchmark_report(bench_report, args.out_dir)
        print(
            json.dumps(
                {
                    "status": "BENCHMARK_COMPLETE",
                    "seeds": bench_report.seeds,
                    "json_report": str(json_path.resolve()),
                    "markdown_report": str(md_path.resolve()),
                    "er_mean_precision": bench_report.aggregate_summary.er["precision"].mean,
                    "er_mean_recall": bench_report.aggregate_summary.er["recall"].mean,
                    "graph_global_mean_p20": bench_report.aggregate_summary.graph_global["precision_at_20"].mean,
                    "graph_scenario_a_mean_p20": bench_report.aggregate_summary.graph_scenario_a["precision_at_20"].mean,
                    "temporal_scenario_b_mean_f1": bench_report.aggregate_summary.temporal_scenario_b["f1_score"].mean,
                },
                indent=2,
            )
        )
        return 0

    if args.command == "benchmark-er-compare":
        er_report = run_er_comparison_benchmark(
            seeds=args.seeds,
            target_entities=args.entities,
            target_observations=args.observations,
        )
        out_path = export_er_comparison_report(er_report, args.out_dir)
        print(
            json.dumps(
                {
                    "status": "ER_THREE_WAY_COMPARISON_COMPLETE",
                    "report_path": str(out_path.resolve()),
                    "aggregate": {
                        variant: {k: v.model_dump() for k, v in stats.items()}
                        for variant, stats in er_report.aggregate.items()
                    },
                },
                indent=2,
            )
        )
        return 0

    if args.command == "benchmark-graph-compare":
        graph_report = run_graph_comparison_benchmark(
            seeds=args.seeds,
            target_entities=args.entities,
            target_observations=args.observations,
        )
        out_path = export_graph_comparison_report(graph_report, args.out_dir)
        print(
            json.dumps(
                {
                    "status": "GRAPH_COMPARISON_COMPLETE",
                    "report_path": str(out_path.resolve()),
                    "aggregate": {
                        variant: {k: v.model_dump() for k, v in stats.items()}
                        for variant, stats in graph_report.aggregate.items()
                    },
                },
                indent=2,
            )
        )
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
