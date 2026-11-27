"""Pure domain data structures for temporal graph modeling and explainable analytics."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import networkx as nx

from app.domain.enums import EntityType, EvidenceSourceType, RelationshipType


@dataclass(frozen=True)
class GraphEntityNode:
    """Case-scoped normalized entity node input for graph construction."""

    entity_id: str
    entity_type: EntityType
    canonical_key: str
    display_label: str
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GraphObservationEdge:
    """Individual dated directed relationship observation backed by persisted evidence."""

    observation_id: str
    source_entity_id: str
    target_entity_id: str
    relation_type: RelationshipType
    label: str
    weight: float
    occurred_at: datetime
    evidence_id: str
    evidence_code: str
    source_type: EvidenceSourceType
    source_agency: str
    source_record_id: str | None = None
    provenance_block_index: int | None = None
    provenance_block_hash: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass
class TemporalGraphSnapshot:
    """In-memory NetworkX MultiDiGraph preserving all dated observations within a time window."""

    multi_graph: nx.MultiDiGraph
    start_at: datetime | None
    end_at: datetime | None
    node_count: int
    observation_count: int


@dataclass(frozen=True)
class AggregatedEdge:
    """Undirected analytical summary edge aggregated from parallel directed observations."""

    source_entity_id: str
    target_entity_id: str
    observation_count: int
    distinct_evidence_count: int
    distinct_source_count: int
    aggregated_weight: float
    distance_weight: float
    relation_types: tuple[RelationshipType, ...]
    evidence_codes: tuple[str, ...]
    earliest_at: datetime
    latest_at: datetime


@dataclass(frozen=True)
class EntityCentralityMetrics:
    """Computed centrality and community metrics for a single entity node."""

    entity_id: str
    display_label: str
    entity_type: EntityType
    pagerank: float
    betweenness_centrality: float
    in_degree: int
    out_degree: int
    total_degree: int
    weighted_degree: float
    community_id: int | None
    is_articulation_point: bool
    is_bridge: bool


@dataclass(frozen=True)
class AnalyticalProjectionResult:
    """Documented analytical graph projection and network-wide statistics."""

    projection: nx.Graph
    aggregated_edges: list[AggregatedEdge]
    metrics_by_entity: dict[str, EntityCentralityMetrics]
    communities: list[list[str]]
    community_count: int
    network_density: float
    connected_component_count: int
    average_degree: float
    bridge_entity_ids: list[str]


@dataclass(frozen=True)
class SignalItem:
    """Explainable supporting or contradictory signal attached to a discovered path."""

    code: str
    summary: str
    detail: str
    evidence_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class ScoreBreakdown:
    """Transparent feature decomposition of a candidate path ranking score."""

    relationship_strength: float
    evidence_diversity: float
    temporal_relevance: float
    hop_score: float
    contradiction_penalty: float
    final_score: float


@dataclass(frozen=True)
class PathExplanation:
    """Structured explanation for a single discovered path between source and target entities."""

    rank: int
    ranking_score: float
    hop_count: int
    is_direct: bool
    path_entity_ids: list[str]
    path_labels: list[str]
    observations: list[GraphObservationEdge]
    supporting_signals: list[SignalItem]
    contradictory_signals: list[SignalItem]
    independent_source_count: int
    repeated_source_deduplicated_count: int
    score_breakdown: ScoreBreakdown
    analytical_limitations: list[str]


@dataclass(frozen=True)
class FrequencyDelta:
    """Change in observation count between an entity pair across two time windows."""

    entity_a_id: str
    entity_b_id: str
    entity_a_label: str
    entity_b_label: str
    baseline_count: int
    comparison_count: int
    delta: int


@dataclass(frozen=True)
class CentralityDelta:
    """Change in PageRank and betweenness centrality for an entity across windows."""

    entity_id: str
    display_label: str
    baseline_pagerank: float
    comparison_pagerank: float
    delta_pagerank: float
    baseline_betweenness: float
    comparison_betweenness: float
    delta_betweenness: float


@dataclass(frozen=True)
class CommunityChange:
    """Entity cluster transition summary between baseline and comparison windows."""

    entity_id: str
    display_label: str
    baseline_community_id: int | None
    comparison_community_id: int | None
    transition_type: str


@dataclass(frozen=True)
class ContinuityCandidate:
    """Algorithmically detected potential identifier/network continuity across time windows."""

    retired_entity_id: str
    retired_entity_label: str
    candidate_entity_id: str
    candidate_entity_label: str
    entity_type: EntityType
    jaccard_similarity: float
    shared_neighbor_ids: list[str]
    shared_neighbor_labels: list[str]
    low_support_caution: bool
    assessment: str


@dataclass(frozen=True)
class TemporalComparisonResult:
    """Full structural and temporal diff between baseline and comparison graph windows."""

    new_entity_ids: list[str]
    disappeared_entity_ids: list[str]
    new_observation_ids: list[str]
    disappeared_relation_signatures: list[str]
    frequency_changes: list[FrequencyDelta]
    centrality_changes: list[CentralityDelta]
    community_changes: list[CommunityChange]
    continuity_candidates: list[ContinuityCandidate]
    alerts: list[str]
