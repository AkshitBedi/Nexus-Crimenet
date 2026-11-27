"""Pydantic v2 schemas for graph intelligence, hidden-link discovery, and temporal continuity."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.domain.enums import EntityType, EvidenceSourceType, RelationshipType


class GraphNodeMetricsSchema(BaseModel):
    entity_id: UUID
    canonical_key: str
    display_label: str
    entity_type: EntityType
    attributes: dict[str, Any]
    pagerank: float
    betweenness_centrality: float
    in_degree: int
    out_degree: int
    total_degree: int
    weighted_degree: float
    community_id: int | None
    is_articulation_point: bool
    is_bridge: bool


class GraphObservationSchema(BaseModel):
    observation_id: UUID
    source_entity_id: UUID
    target_entity_id: UUID
    relation_type: RelationshipType
    label: str
    weight: float
    occurred_at: datetime
    evidence_id: UUID
    evidence_code: str
    source_type: EvidenceSourceType
    source_agency: str
    source_record_id: UUID | None
    provenance_block_index: int | None
    provenance_block_hash: str | None


class AggregatedEdgeSchema(BaseModel):
    source_entity_id: UUID
    target_entity_id: UUID
    observation_count: int
    distinct_evidence_count: int
    distinct_source_count: int
    aggregated_weight: float
    distance_weight: float
    relation_types: list[RelationshipType]
    evidence_codes: list[str]
    earliest_at: datetime
    latest_at: datetime


class TemporalGraphResponse(BaseModel):
    case_code: str
    start_at: datetime | None
    end_at: datetime | None
    node_count: int
    observation_count: int
    projected_edge_count: int
    community_count: int
    network_density: float
    connected_component_count: int
    average_degree: float
    bridge_entity_ids: list[UUID]
    nodes: list[GraphNodeMetricsSchema]
    observations: list[GraphObservationSchema]
    aggregated_edges: list[AggregatedEdgeSchema]
    aggregation_methodology: str
    computation_ms: float


class EntityNetworkMetricsResponse(BaseModel):
    case_code: str
    metrics: GraphNodeMetricsSchema
    incident_observations: list[GraphObservationSchema]
    network_density: float
    community_count: int
    computation_ms: float


class SignalItemSchema(BaseModel):
    code: str
    summary: str
    detail: str
    evidence_codes: list[str]


class ScoreBreakdownSchema(BaseModel):
    relationship_strength: float
    evidence_diversity: float
    temporal_relevance: float
    hop_score: float
    contradiction_penalty: float
    final_score: float


class PathExplanationSchema(BaseModel):
    rank: int
    ranking_score: float
    hop_count: int
    is_direct: bool
    path_entity_ids: list[UUID]
    path_labels: list[str]
    observations: list[GraphObservationSchema]
    supporting_signals: list[SignalItemSchema]
    contradictory_signals: list[SignalItemSchema]
    independent_source_count: int
    repeated_source_deduplicated_count: int
    score_breakdown: ScoreBreakdownSchema
    analytical_limitations: list[str]


class HiddenLinkDiscoveryResponse(BaseModel):
    case_code: str
    source_entity_id: UUID
    target_entity_id: UUID
    max_hops: int
    paths_found: int
    direct_observation_count: int
    paths: list[PathExplanationSchema]
    methodology_note: str
    computation_ms: float


class FrequencyDeltaSchema(BaseModel):
    entity_a_id: UUID
    entity_b_id: UUID
    entity_a_label: str
    entity_b_label: str
    baseline_count: int
    comparison_count: int
    delta: int


class CentralityDeltaSchema(BaseModel):
    entity_id: UUID
    display_label: str
    baseline_pagerank: float
    comparison_pagerank: float
    delta_pagerank: float
    baseline_betweenness: float
    comparison_betweenness: float
    delta_betweenness: float


class CommunityChangeSchema(BaseModel):
    entity_id: UUID
    display_label: str
    baseline_community_id: int | None
    comparison_community_id: int | None
    transition_type: str


class ContinuityCandidateSchema(BaseModel):
    retired_entity_id: UUID
    retired_entity_label: str
    candidate_entity_id: UUID
    candidate_entity_label: str
    entity_type: EntityType
    jaccard_similarity: float = Field(ge=0.0, le=1.0)
    shared_neighbor_ids: list[UUID]
    shared_neighbor_labels: list[str]
    low_support_caution: bool = False
    assessment: str


class TemporalContinuityAnalysisResponse(BaseModel):
    case_code: str
    baseline_start: datetime
    baseline_end: datetime
    comparison_start: datetime
    comparison_end: datetime
    baseline_node_count: int
    baseline_observation_count: int
    comparison_node_count: int
    comparison_observation_count: int
    new_entity_ids: list[UUID]
    disappeared_entity_ids: list[UUID]
    new_observation_ids: list[UUID]
    disappeared_relation_signatures: list[str]
    frequency_changes: list[FrequencyDeltaSchema]
    centrality_changes: list[CentralityDeltaSchema]
    community_changes: list[CommunityChangeSchema]
    continuity_candidates: list[ContinuityCandidateSchema]
    alerts: list[str]
    computation_ms: float
