"""Phase 12A/12B1 synthetic investigation dataset generator, validator, adapters, and benchmark suite."""

from app.benchmark.adapters import (
    ERAdapterOutput,
    GraphAdapterOutput,
    TemporalAdapterOutput,
    run_entity_resolution_adapter,
    run_graph_relationship_adapter,
    run_temporal_intelligence_adapter,
)
from app.benchmark.generator import generate_synthetic_dataset
from app.benchmark.metrics import (
    PairwiseResolutionMetrics,
    PredictedEntityPair,
    PredictedRelationshipCandidate,
    PredictedTemporalPattern,
    RelationshipDiscoveryMetrics,
    TemporalDiscoveryMetrics,
    evaluate_entity_resolution,
    evaluate_relationship_discovery,
    evaluate_temporal_discovery,
)
from app.benchmark.runner import (
    DEFAULT_BENCHMARK_SEEDS,
    MultiSeedBenchmarkReport,
    export_benchmark_report,
    render_benchmark_markdown,
    run_multi_seed_benchmark,
)
from app.benchmark.schemas import (
    BENCHMARK_SCHEMA_VERSION,
    AlgorithmInputBundle,
    BenchmarkGeneratorConfig,
    DatasetManifest,
    DatasetValidationReport,
    GeneratedDatasetBundle,
    GeneratedSourceObservation,
    GroundTruthBundle,
)
from app.benchmark.validator import (
    export_dataset_bundle,
    load_dataset_bundle,
    validate_dataset_bundle,
    validate_dataset_directory,
)

__all__ = [
    "BENCHMARK_SCHEMA_VERSION",
    "DEFAULT_BENCHMARK_SEEDS",
    "AlgorithmInputBundle",
    "BenchmarkGeneratorConfig",
    "DatasetManifest",
    "DatasetValidationReport",
    "ERAdapterOutput",
    "GeneratedDatasetBundle",
    "GeneratedSourceObservation",
    "GraphAdapterOutput",
    "GroundTruthBundle",
    "MultiSeedBenchmarkReport",
    "PairwiseResolutionMetrics",
    "PredictedEntityPair",
    "PredictedRelationshipCandidate",
    "PredictedTemporalPattern",
    "RelationshipDiscoveryMetrics",
    "TemporalAdapterOutput",
    "TemporalDiscoveryMetrics",
    "evaluate_entity_resolution",
    "evaluate_relationship_discovery",
    "evaluate_temporal_discovery",
    "export_benchmark_report",
    "export_dataset_bundle",
    "generate_synthetic_dataset",
    "load_dataset_bundle",
    "render_benchmark_markdown",
    "run_entity_resolution_adapter",
    "run_graph_relationship_adapter",
    "run_multi_seed_benchmark",
    "run_temporal_intelligence_adapter",
    "validate_dataset_bundle",
    "validate_dataset_directory",
]
