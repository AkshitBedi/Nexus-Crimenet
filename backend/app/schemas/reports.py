"""Versioned Pydantic v2 schemas for investigation report generation, preview, and export."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.domain.enums import (
    CaseStatus,
    EntityType,
    EvidenceSourceType,
    RelationshipType,
    ResolutionCandidateStatus,
)
from app.schemas.case import CaseRead
from app.schemas.graph import (
    CentralityDeltaSchema,
    CommunityChangeSchema,
    ContinuityCandidateSchema,
    FrequencyDeltaSchema,
    GraphNodeMetricsSchema,
    ScoreBreakdownSchema,
    SignalItemSchema,
)
from app.schemas.milestone4 import ChainIssueSchema, FeatureContributionSchema

REPORT_SCHEMA_VERSION: Literal["1.0"] = "1.0"


class InvestigationReportGenerateRequest(BaseModel):
    """Input options when an authorized investigator generates a frozen case report."""

    analyst_notes: str | None = Field(default=None, max_length=4000)
    include_hidden_paths: bool = True
    focus_source_entity_id: UUID | None = None
    focus_target_entity_id: UUID | None = None
    max_hops: int = Field(default=4, ge=1, le=6)
    baseline_start: datetime | None = None
    baseline_end: datetime | None = None
    comparison_start: datetime | None = None
    comparison_end: datetime | None = None


class ReportActorSchema(BaseModel):
    user_id: UUID | None
    username: str
    role: str


class ReportMetadataSchema(BaseModel):
    report_id: UUID
    report_code: str
    report_schema_version: Literal["1.0"] = "1.0"
    report_version: int = Field(ge=1)
    case_code: str
    case_title: str
    case_status: CaseStatus
    case_description: str | None
    generated_at: datetime
    generated_by: ReportActorSchema
    is_synthetic_demo: bool
    synthetic_disclaimer: str
    snapshot_sha256: str = Field(min_length=64, max_length=64)


class ReportExecutiveSummarySchema(BaseModel):
    case_overview: str
    entity_count: int = Field(ge=0)
    relationship_count: int = Field(ge=0)
    evidence_count: int = Field(ge=0)
    pending_resolution_count: int = Field(ge=0)
    provenance_block_count: int = Field(ge=0)
    graph_node_count: int = Field(ge=0)
    graph_projected_edge_count: int = Field(ge=0)
    graph_community_count: int = Field(ge=0)
    network_density: float = Field(ge=0.0)
    bridge_entity_labels: list[str]
    provenance_status: Literal["VERIFIED", "FAILED", "UNAVAILABLE"]
    key_findings: list[str]
    important_limitations: list[str]
    unresolved_questions: list[str]


class ReportEntityItemSchema(BaseModel):
    entity_id: UUID
    entity_type: EntityType
    canonical_key: str
    display_label: str
    attributes: dict[str, Any]
    first_seen_at: datetime | None
    last_seen_at: datetime | None
    evidence_codes: list[str]
    resolution_status: str
    resolution_candidate_count: int = Field(ge=0)


class ReportResolutionCandidateSchema(BaseModel):
    candidate_id: UUID
    source_entity_id: UUID
    source_entity_label: str
    candidate_entity_id: UUID
    candidate_entity_label: str
    entity_type: EntityType
    similarity_score: float = Field(ge=0.0, le=1.0)
    status: ResolutionCandidateStatus
    explanation: str


class ReportEntityIntelligenceSchema(BaseModel):
    total_count: int = Field(ge=0)
    included_count: int = Field(ge=0)
    truncated: bool
    items: list[ReportEntityItemSchema]
    resolution_candidates: list[ReportResolutionCandidateSchema]


class ReportObservedRelationshipSchema(BaseModel):
    observation_id: UUID
    classification: Literal["DIRECT_OBSERVATION"] = "DIRECT_OBSERVATION"
    source_entity_id: UUID
    source_label: str
    target_entity_id: UUID
    target_label: str
    relation_type: RelationshipType
    direction: Literal["DIRECTED"] = "DIRECTED"
    label: str
    weight: float = Field(ge=0.0, le=1.0)
    occurred_at: datetime
    evidence_code: str
    source_type: EvidenceSourceType
    source_agency: str


class ReportAggregatedRelationshipSchema(BaseModel):
    classification: Literal["ANALYTICAL_AGGREGATION"] = "ANALYTICAL_AGGREGATION"
    source_entity_id: UUID
    source_label: str
    target_entity_id: UUID
    target_label: str
    observation_count: int = Field(ge=1)
    distinct_evidence_count: int = Field(ge=1)
    distinct_source_count: int = Field(ge=1)
    aggregated_weight: float = Field(ge=0.0, le=1.0)
    relation_types: list[RelationshipType]
    evidence_codes: list[str]
    earliest_at: datetime
    latest_at: datetime


class ReportRelationshipIntelligenceSchema(BaseModel):
    observed_total_count: int = Field(ge=0)
    observed_included_count: int = Field(ge=0)
    observed_truncated: bool
    observed_relationships: list[ReportObservedRelationshipSchema]
    aggregated_total_count: int = Field(ge=0)
    aggregated_included_count: int = Field(ge=0)
    aggregated_truncated: bool
    analytical_aggregated_relationships: list[ReportAggregatedRelationshipSchema]
    distinction_note: str


class ReportPathFindingSchema(BaseModel):
    rank: int = Field(ge=1)
    ranking_score: float
    hop_count: int = Field(ge=1)
    is_direct: bool
    path_labels: list[str]
    evidence_codes: list[str]
    independent_source_count: int = Field(ge=0)
    repeated_source_deduplicated_count: int = Field(ge=0)
    score_breakdown: ScoreBreakdownSchema
    supporting_signals: list[SignalItemSchema]
    contradictory_signals: list[SignalItemSchema]
    analytical_limitations: list[str]


class ReportPairwiseEvaluationSchema(BaseModel):
    source_entity_id: UUID
    target_entity_id: UUID
    source_label: str
    target_label: str
    connected: bool
    ranking_score: float
    restraint_applied: bool
    restraint_status: str
    assessment_summary: str
    supporting_signals: list[SignalItemSchema]
    contradictory_signals: list[SignalItemSchema]
    evidence_references: list[str]
    feature_contributions: list[FeatureContributionSchema]
    independent_source_count: int = Field(ge=0)
    repeated_source_deduplicated_count: int = Field(ge=0)
    analytical_limitations: list[str]


class ReportNetworkAnalysisSchema(BaseModel):
    methodology_note: str
    scoring_restraint_notice: str
    global_metrics: dict[str, int | float]
    top_entities: list[GraphNodeMetricsSchema]
    bridge_nodes: list[str]
    analyzed_pair_label: str | None
    hidden_link_findings: list[ReportPathFindingSchema]
    evidence_evaluation_highlights: ReportPairwiseEvaluationSchema | None


class ReportEvidenceItemSchema(BaseModel):
    evidence_id: UUID
    evidence_code: str
    source_type: EvidenceSourceType
    source_agency: str
    occurred_at: datetime
    ingested_at: datetime
    canonical_sha256: str = Field(min_length=64, max_length=64)
    related_entity_labels: list[str]
    related_relationship_count: int = Field(ge=0)
    provenance_block_index: int | None
    provenance_block_hash: str | None
    provenance_status: Literal["VERIFIED", "FAILED", "UNAVAILABLE"]


class ReportProvenanceSummarySchema(BaseModel):
    status: Literal["VERIFIED", "FAILED", "UNAVAILABLE"]
    verified: bool
    case_block_count: int = Field(ge=0)
    total_chain_blocks_checked: int = Field(ge=0)
    issue_count: int = Field(ge=0)
    issues: list[ChainIssueSchema]
    tamper_evident_notice: str
    honesty_note: str


class ReportEvidenceAssessmentSchema(BaseModel):
    total_count: int = Field(ge=0)
    included_count: int = Field(ge=0)
    truncated: bool
    evaluation_methodology: str
    evidence_items: list[ReportEvidenceItemSchema]
    provenance_verification: ReportProvenanceSummarySchema


class ReportTemporalAnalysisSchema(BaseModel):
    status: Literal["COMPUTED", "UNAVAILABLE"]
    unavailable_reason: str | None
    earliest_observation_at: datetime | None
    latest_observation_at: datetime | None
    baseline_start: datetime | None
    baseline_end: datetime | None
    comparison_start: datetime | None
    comparison_end: datetime | None
    baseline_node_count: int = Field(ge=0)
    baseline_observation_count: int = Field(ge=0)
    comparison_node_count: int = Field(ge=0)
    comparison_observation_count: int = Field(ge=0)
    observed_new_entities: list[str]
    observed_disappeared_entities: list[str]
    observed_frequency_changes: list[FrequencyDeltaSchema]
    observed_centrality_changes: list[CentralityDeltaSchema]
    observed_community_changes: list[CommunityChangeSchema]
    continuity_hypotheses: list[ContinuityCandidateSchema]
    continuity_hypothesis_disclaimer: str
    alerts: list[str]


class ReportLimitationsSchema(BaseModel):
    analyst_notes: str | None
    case_review_notes: str | None
    reviewed_at: datetime | None
    missing_evidence_notices: list[str]
    unresolved_matches_notices: list[str]
    conflicting_or_restraint_notices: list[str]
    synthetic_data_disclaimer: str
    analytical_method_limitations: list[str]


class InvestigationReportDocument(BaseModel):
    """Versioned JSON report snapshot & machine-readable export contract (schema v1.0)."""

    report_schema_version: Literal["1.0"] = "1.0"
    metadata: ReportMetadataSchema
    case_information: CaseRead
    executive_summary: ReportExecutiveSummarySchema
    entity_intelligence: ReportEntityIntelligenceSchema
    relationship_intelligence: ReportRelationshipIntelligenceSchema
    network_analysis: ReportNetworkAnalysisSchema
    evidence_assessment: ReportEvidenceAssessmentSchema
    temporal_analysis: ReportTemporalAnalysisSchema
    limitations_and_notes: ReportLimitationsSchema


class InvestigationReportSummary(BaseModel):
    id: UUID
    report_code: str
    case_code: str
    report_schema_version: str
    report_version: int
    generated_by_username: str
    generated_by_role: str
    provenance_status: str
    snapshot_sha256: str
    generated_at: datetime
    entity_count: int
    relationship_count: int
    evidence_count: int


class InvestigationReportRead(BaseModel):
    id: UUID
    report_code: str
    case_id: UUID
    case_code: str
    report_schema_version: str
    report_version: int
    generated_by_username: str
    generated_by_role: str
    provenance_status: str
    snapshot_sha256: str
    generated_at: datetime
    document: InvestigationReportDocument
