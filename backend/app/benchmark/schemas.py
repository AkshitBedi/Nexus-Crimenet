"""Pydantic v2 schemas separating synthetic source observations, algorithm inputs, and ground truth."""

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid5

from pydantic import BaseModel, Field, model_validator

from app.domain.enums import EntityType, EvidenceSourceType, RelationshipType
from app.schemas.milestone4 import SyntheticIngestionRecord

BENCHMARK_SCHEMA_VERSION = "1.0.0"

# Fixed deterministic namespace for seed-reproducible UUID5 identifiers (zero host/clock state).
BENCHMARK_UUID_NAMESPACE = UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")

# Keys strictly forbidden inside Layer 1 (source observations) and Layer 2 (algorithm inputs).
FORBIDDEN_GROUND_TRUTH_KEYS: frozenset[str] = frozenset(
    {
        "ground_truth",
        "canonical_id",
        "canonical_entity_id",
        "equivalence_group_id",
        "entity_equivalence_pairs",
        "entity_non_equivalence_pairs",
        "planted_relationships",
        "decoy_relationships",
        "non_relationships",
        "is_decoy",
        "is_true_positive",
        "is_meaningful_pattern",
        "scenario_id",
        "scenario_code",
        "expected_findings",
    }
)


def deterministic_id(seed: int, kind: str, *parts: object) -> str:
    """Return a deterministic hexadecimal identifier derived from seed and logical keys."""
    token = "|".join([str(seed), kind, *(str(p) for p in parts)])
    return f"{kind}_{uuid5(BENCHMARK_UUID_NAMESPACE, token).hex[:16]}"


class BenchmarkGeneratorConfig(BaseModel):
    """Configurable seed, scale, and noise profile for deterministic dataset generation."""

    seed: int = Field(default=42, ge=0, le=2_147_483_647)
    dataset_id: str | None = Field(default=None, min_length=3, max_length=128)
    target_entities: int = Field(default=1080, ge=60, le=50_000)
    target_observations: int = Field(default=5400, ge=150, le=200_000)
    duplicate_rate: float = Field(default=0.06, ge=0.0, le=0.35)
    missing_attribute_rate: float = Field(default=0.22, ge=0.0, le=0.70)
    noise_rate: float = Field(default=0.18, ge=0.0, le=0.60)
    scenario_a_clusters: int = Field(default=14, ge=1, le=200)
    scenario_b_episodes: int = Field(default=14, ge=1, le=200)
    scenario_c_groups: int = Field(default=64, ge=1, le=1000)
    reference_start_at: datetime = Field(
        default_factory=lambda: datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    )

    @model_validator(mode="after")
    def _validate_consistency(self) -> "BenchmarkGeneratorConfig":
        if self.reference_start_at.tzinfo is None:
            self.reference_start_at = self.reference_start_at.replace(tzinfo=UTC)
        else:
            self.reference_start_at = self.reference_start_at.astimezone(UTC)

        if self.target_observations < self.target_entities * 2:
            raise ValueError(
                "target_observations must be at least 2x target_entities to sustain multi-observation realism"
            )
        if not self.dataset_id:
            self.dataset_id = (
                f"nexus-bench-v1-s{self.seed}-e{self.target_entities}-o{self.target_observations}"
            )
        return self


# ---------------------------------------------------------------------------
# Layer 1: Unlabelled Generated Source Observations (Ingestion Contract)
# ---------------------------------------------------------------------------
class GeneratedSourceObservation(BaseModel):
    """Source observation envelope aligned cleanly with Milestone 4 ingestion records.

    Contains ZERO ground-truth labels, scenario metadata, or canonical IDs.
    """

    observation_id: str = Field(min_length=4, max_length=128)
    batch_label: str = Field(min_length=2, max_length=128)
    source_name: str = Field(min_length=2, max_length=128)
    record: SyntheticIngestionRecord


# ---------------------------------------------------------------------------
# Layer 2: Unlabelled Algorithm Inputs (Observable Mentions & Graph Inputs)
# ---------------------------------------------------------------------------
class AlgorithmSurfaceEntityInput(BaseModel):
    """Unlabelled entity mention visible to entity resolution and graph algorithms."""

    surface_key: str = Field(min_length=3, max_length=255)
    entity_type: EntityType
    canonical_key_normalized: str = Field(min_length=3, max_length=255)
    display_label: str = Field(min_length=1, max_length=255)
    attributes: dict[str, Any] = Field(default_factory=dict)
    observation_ids: list[str] = Field(default_factory=list)


class AlgorithmObservationLinkInput(BaseModel):
    """Unlabelled co-occurrence / interaction edge derived purely from observable records."""

    observation_id: str
    external_record_id: str
    source_type: EvidenceSourceType
    source_agency: str
    occurred_at: datetime
    source_surface_key: str
    target_surface_key: str
    relation_type: RelationshipType
    weight: float = Field(ge=0.0, le=1.0)
    attributes: dict[str, Any] = Field(default_factory=dict)


class AlgorithmInputBundle(BaseModel):
    """Strictly unlabelled inputs supplied to graph, temporal, and resolution algorithms."""

    schema_version: str = BENCHMARK_SCHEMA_VERSION
    dataset_id: str
    seed: int
    entities: list[AlgorithmSurfaceEntityInput]
    links: list[AlgorithmObservationLinkInput]


# ---------------------------------------------------------------------------
# Layer 3: Isolated Ground-Truth Evaluation Bundle
# ---------------------------------------------------------------------------
ScenarioCode = Literal[
    "SCENARIO_A_SHARED_INFRA",
    "SCENARIO_B_TEMPORAL_COORD",
    "SCENARIO_C_NOISY_RESOLUTION",
    "BACKGROUND_NOISE",
]

PairDifficulty = Literal[
    "EXACT_FORMATTING",
    "HONORIFIC_VARIATION",
    "TYPO_OR_ABBREVIATION",
    "MISSING_ATTRIBUTE_CONTEXT",
    "LOOKALIKE_NON_MATCH",
    "SEQUENTIAL_IDENTIFIER_NEAR_MISS",
    "COINCIDENTAL_SHARED_INFRA",
]


class GroundTruthCanonicalEntity(BaseModel):
    canonical_id: str
    entity_type: EntityType
    canonical_name: str
    primary_identifiers: dict[str, Any] = Field(default_factory=dict)
    surface_keys: list[str] = Field(default_factory=list)
    scenario_ids: list[str] = Field(default_factory=list)
    is_background_noise: bool = False


class GroundTruthMention(BaseModel):
    surface_key: str
    canonical_id: str
    entity_type: EntityType
    observed_label: str
    is_noisy_variant: bool = False
    noise_kinds: list[str] = Field(default_factory=list)
    observation_ids: list[str] = Field(default_factory=list)


class GroundTruthEntityPair(BaseModel):
    pair_id: str
    surface_key_a: str
    surface_key_b: str
    canonical_id_a: str
    canonical_id_b: str
    entity_type: EntityType
    is_equivalent: bool
    difficulty: PairDifficulty
    scenario_id: str
    notes: str


class GroundTruthRelationship(BaseModel):
    relationship_id: str
    canonical_id_a: str
    canonical_id_b: str
    surface_key_a: str
    surface_key_b: str
    relation_category: Literal[
        "PLANTED_OPERATIONAL",
        "DECOY_SHARED_INFRA",
        "NOISE_NON_RELATIONSHIP",
    ]
    relation_type: RelationshipType
    scenario_id: str
    supporting_observation_ids: list[str] = Field(min_length=1)
    distinct_modalities: list[EvidenceSourceType] = Field(default_factory=list)
    expected_corroborated: bool
    explanation: str


class GroundTruthTemporalPattern(BaseModel):
    pattern_id: str
    scenario_id: str
    pattern_kind: Literal[
        "COORDINATED_MULTI_MODAL_SEQUENCE",
        "REPEATED_CALL_TRANSFER_BURST",
        "CONVOY_ANPR_CO_TRAVEL",
        "COINCIDENTAL_BACKGROUND_BURST",
    ]
    is_meaningful_pattern: bool
    participant_canonical_ids: list[str] = Field(min_length=2)
    observation_ids: list[str] = Field(min_length=2)
    window_start: datetime
    window_end: datetime
    description: str


class ExpectedAnalyticalFinding(BaseModel):
    """Non-accusatory analytical benchmark expectation for investigative review."""

    finding_id: str
    scenario_id: str
    finding_type: Literal[
        "MULTI_SOURCE_BRIDGE",
        "TEMPORAL_SEQUENCE",
        "IDENTITY_ALIAS_CLUSTER",
        "DECOY_FILTER_OUT",
    ]
    summary: str
    involved_canonical_ids: list[str] = Field(default_factory=list)
    supporting_observation_ids: list[str] = Field(default_factory=list)


class GroundTruthScenarioSummary(BaseModel):
    scenario_id: str
    scenario_code: ScenarioCode
    title: str
    description: str
    canonical_entity_ids: list[str]
    observation_ids: list[str]
    expected_findings: list[ExpectedAnalyticalFinding]


class GroundTruthBundle(BaseModel):
    """Ground-truth evaluation labels kept strictly separated from inference inputs."""

    schema_version: str = BENCHMARK_SCHEMA_VERSION
    dataset_id: str
    seed: int
    canonical_entities: list[GroundTruthCanonicalEntity]
    surface_mentions: list[GroundTruthMention]
    entity_equivalence_pairs: list[GroundTruthEntityPair]
    entity_non_equivalence_pairs: list[GroundTruthEntityPair]
    planted_relationships: list[GroundTruthRelationship]
    decoy_relationships: list[GroundTruthRelationship]
    non_relationships: list[GroundTruthRelationship]
    temporal_patterns: list[GroundTruthTemporalPattern]
    scenarios: list[GroundTruthScenarioSummary]
    duplicate_observation_pairs: list[tuple[str, str]] = Field(default_factory=list)
    conflicting_observation_ids: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Dataset Manifest & Verification Contracts
# ---------------------------------------------------------------------------
class DatasetRecordCounts(BaseModel):
    canonical_entities: int
    observable_surface_entities: int
    total_observations: int
    observations_by_source_type: dict[str, int]
    algorithm_links: int
    duplicate_observations: int
    noisy_observations: int
    missing_attribute_observations: int
    conflicting_observations: int
    entity_equivalence_pairs: int
    entity_non_equivalence_pairs: int
    planted_relationships: int
    decoy_relationships: int
    non_relationships: int
    meaningful_temporal_patterns: int
    coincidental_temporal_patterns: int
    scenario_count: int


class DatasetManifest(BaseModel):
    schema_version: str = BENCHMARK_SCHEMA_VERSION
    dataset_id: str
    seed: int
    config: BenchmarkGeneratorConfig
    generated_at: datetime
    logical_checksum_sha256: str = Field(min_length=64, max_length=64)
    artifact_checksums: dict[str, str]
    counts: DatasetRecordCounts
    reproducibility_note: str = (
        "All generated entities, observations, surface noise, algorithm inputs, and ground-truth labels "
        "are bit-for-bit deterministic for identical seed and config. Only manifest.generated_at reflects "
        "wall-clock export time unless explicitly pinned, and is excluded from logical_checksum_sha256."
    )


class GeneratedDatasetBundle(BaseModel):
    """Complete generated dataset containing strictly separated Layer 1, Layer 2, Layer 3, and Manifest."""

    manifest: DatasetManifest
    source_observations: list[GeneratedSourceObservation]
    algorithm_inputs: AlgorithmInputBundle
    ground_truth: GroundTruthBundle


class DatasetValidationReport(BaseModel):
    valid: bool
    dataset_id: str
    checks_passed: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
