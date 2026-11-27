export type UserRole = "ANALYST" | "SUPERVISOR" | "ADMIN";
export type CaseStatus = "ACTIVE" | "ARCHIVED" | "RESTRICTED";
export type AccessLevel = "READ" | "ANALYZE" | "ADMIN";
export type CaseLifecycleStatus = "DRAFT" | "ACTIVE" | "UNDER_REVIEW" | "CLOSED";
export type AssignmentHistoryAction = "ASSIGNED" | "UPDATED" | "REVOKED";
export type TaskPriority = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
export type TaskStatus =
  | "OPEN"
  | "IN_PROGRESS"
  | "BLOCKED"
  | "COMPLETED"
  | "CANCELLED";
export type EvidenceReviewStatus =
  | "PENDING_REVIEW"
  | "UNDER_REVIEW"
  | "REVIEWED"
  | "REQUIRES_FURTHER_INVESTIGATION";
export type SupervisorReviewDecision =
  | "APPROVED_FOR_CLOSURE"
  | "RETURNED_FOR_FURTHER_WORK";
export type EntityType =
  | "PERSON"
  | "PHONE"
  | "VEHICLE"
  | "FINANCIAL_ACCOUNT"
  | "LOCATION"
  | "ORGANIZATION";
export type EvidenceSourceType =
  | "FIR"
  | "CDR"
  | "UPI"
  | "VEHICLE_ANPR"
  | "LOCATION_GEO"
  | "CCTNS_RECORD";
export type RelationshipType =
  | "CDR_CALL"
  | "UPI_TRANSFER"
  | "OWNS_PHONE"
  | "OWNS_ACCOUNT"
  | "OWNS_VEHICLE"
  | "ASSOCIATED_LOCATION"
  | "LOGISTICS_SIGHTING"
  | "PROPERTY_CUSTODY"
  | "POTENTIAL_CONTINUITY";
export type AuditDecision = "AUTHORIZED" | "DENIED";
export type ResolutionCandidateStatus =
  | "PENDING_REVIEW"
  | "CONFIRMED_SEPARATE"
  | "NEEDS_INVESTIGATION";

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    details?: unknown;
    request_id?: string | null;
  };
}

export interface DatabaseHealth {
  connected: boolean;
  detail: string | null;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  app_name: string;
  version: string;
  environment: string;
  database: DatabaseHealth;
}

export interface UserRead {
  id: string;
  username: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_at: string;
  user: UserRead;
}

export interface CaseRead {
  id: string;
  case_code: string;
  title: string;
  description: string | null;
  status: CaseStatus;
  lifecycle_status?: CaseLifecycleStatus;
  workflow_version?: number;
  lifecycle_reason?: string | null;
  submitted_for_review_by?: string | null;
  submitted_for_review_at?: string | null;
  closure_decision?: SupervisorReviewDecision | null;
  closed_by?: string | null;
  closed_at?: string | null;
  is_synthetic_demo: boolean;
  review_notes: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface EntityRead {
  id: string;
  case_id: string;
  entity_type: EntityType;
  canonical_key: string;
  display_label: string;
  attributes: Record<string, unknown>;
  first_seen_at: string | null;
  last_seen_at: string | null;
  created_at: string;
}

export interface RelationshipRead {
  id: string;
  case_id: string;
  source_entity_id: string;
  target_entity_id: string;
  evidence_id: string;
  relation_type: RelationshipType;
  label: string;
  weight: number;
  occurred_at: string;
  attributes: Record<string, unknown>;
}

export interface GraphNodeMetricsSchema {
  entity_id: string;
  canonical_key: string;
  display_label: string;
  entity_type: EntityType;
  attributes: Record<string, unknown>;
  pagerank: number;
  betweenness_centrality: number;
  in_degree: number;
  out_degree: number;
  total_degree: number;
  weighted_degree: number;
  community_id: number | null;
  is_articulation_point: boolean;
  is_bridge: boolean;
}

export interface GraphObservationSchema {
  observation_id: string;
  source_entity_id: string;
  target_entity_id: string;
  relation_type: RelationshipType;
  label: string;
  weight: number;
  occurred_at: string;
  evidence_id: string;
  evidence_code: string;
  source_type: EvidenceSourceType;
  source_agency: string;
  source_record_id: string | null;
  provenance_block_index: number | null;
  provenance_block_hash: string | null;
}

export interface AggregatedEdgeSchema {
  source_entity_id: string;
  target_entity_id: string;
  observation_count: number;
  distinct_evidence_count: number;
  distinct_source_count: number;
  aggregated_weight: number;
  distance_weight: number;
  relation_types: RelationshipType[];
  evidence_codes: string[];
  earliest_at: string;
  latest_at: string;
}

export interface TemporalGraphResponse {
  case_code: string;
  start_at: string | null;
  end_at: string | null;
  node_count: number;
  observation_count: number;
  projected_edge_count: number;
  community_count: number;
  network_density: number;
  connected_component_count: number;
  average_degree: number;
  bridge_entity_ids: string[];
  nodes: GraphNodeMetricsSchema[];
  observations: GraphObservationSchema[];
  aggregated_edges: AggregatedEdgeSchema[];
  aggregation_methodology: string;
  computation_ms: number;
}

export interface EntityNetworkMetricsResponse {
  case_code: string;
  metrics: GraphNodeMetricsSchema;
  incident_observations: GraphObservationSchema[];
  network_density: number;
  community_count: number;
  computation_ms: number;
}

export interface SignalItemSchema {
  code: string;
  summary: string;
  detail: string;
  evidence_codes: string[];
}

export interface ScoreBreakdownSchema {
  relationship_strength: number;
  evidence_diversity: number;
  temporal_relevance: number;
  hop_score: number;
  contradiction_penalty: number;
  final_score: number;
}

export interface PathExplanationSchema {
  rank: number;
  ranking_score: number;
  hop_count: number;
  is_direct: boolean;
  path_entity_ids: string[];
  path_labels: string[];
  observations: GraphObservationSchema[];
  supporting_signals: SignalItemSchema[];
  contradictory_signals: SignalItemSchema[];
  independent_source_count: number;
  repeated_source_deduplicated_count: number;
  score_breakdown: ScoreBreakdownSchema;
  analytical_limitations: string[];
}

export interface HiddenLinkDiscoveryResponse {
  case_code: string;
  source_entity_id: string;
  target_entity_id: string;
  max_hops: number;
  paths_found: number;
  direct_observation_count: number;
  paths: PathExplanationSchema[];
  methodology_note: string;
  computation_ms: number;
}

export interface FeatureContributionSchema {
  feature: string;
  raw_value: number;
  weight: number;
  contribution: number;
  description: string;
}

export interface EvidenceEvaluationResponse {
  case_code: string;
  source_entity_id: string;
  target_entity_id: string;
  source_label: string;
  target_label: string;
  connected: boolean;
  ranking_score: number;
  restraint_applied: boolean;
  restraint_status: string;
  assessment_summary: string;
  best_path: PathExplanationSchema | null;
  candidate_paths: PathExplanationSchema[];
  supporting_signals: SignalItemSchema[];
  contradictory_signals: SignalItemSchema[];
  evidence_references: string[];
  feature_contributions: FeatureContributionSchema[];
  independent_source_count: number;
  repeated_source_deduplicated_count: number;
  analytical_limitations: string[];
}

export interface FrequencyDeltaSchema {
  entity_a_id: string;
  entity_b_id: string;
  entity_a_label: string;
  entity_b_label: string;
  baseline_count: number;
  comparison_count: number;
  delta: number;
}

export interface CentralityDeltaSchema {
  entity_id: string;
  display_label: string;
  baseline_pagerank: number;
  comparison_pagerank: number;
  delta_pagerank: number;
  baseline_betweenness: number;
  comparison_betweenness: number;
  delta_betweenness: number;
}

export interface CommunityChangeSchema {
  entity_id: string;
  display_label: string;
  baseline_community_id: number | null;
  comparison_community_id: number | null;
  transition_type: string;
}

export interface ContinuityCandidateSchema {
  retired_entity_id: string;
  retired_entity_label: string;
  candidate_entity_id: string;
  candidate_entity_label: string;
  entity_type: EntityType;
  jaccard_similarity: number;
  shared_neighbor_ids: string[];
  shared_neighbor_labels: string[];
  low_support_caution: boolean;
  assessment: string;
}

export interface TemporalContinuityAnalysisResponse {
  case_code: string;
  baseline_start: string;
  baseline_end: string;
  comparison_start: string;
  comparison_end: string;
  baseline_node_count: number;
  baseline_observation_count: number;
  comparison_node_count: number;
  comparison_observation_count: number;
  new_entity_ids: string[];
  disappeared_entity_ids: string[];
  new_observation_ids: string[];
  disappeared_relation_signatures: string[];
  frequency_changes: FrequencyDeltaSchema[];
  centrality_changes: CentralityDeltaSchema[];
  community_changes: CommunityChangeSchema[];
  continuity_candidates: ContinuityCandidateSchema[];
  alerts: string[];
  computation_ms: number;
}

export interface EntityResolutionCandidateRead {
  id: string;
  case_id: string;
  source_entity_id: string;
  candidate_entity_id: string;
  entity_type: EntityType;
  similarity_score: number;
  feature_breakdown: Record<string, unknown>;
  explanation: string;
  status: ResolutionCandidateStatus;
  reviewed_by: string | null;
  created_at: string;
}

export interface EvidenceRecordRead {
  id: string;
  case_id: string;
  source_record_id: string | null;
  evidence_code: string;
  source_type: EvidenceSourceType;
  source_agency: string;
  occurred_at: string;
  raw_payload: Record<string, unknown>;
  canonical_sha256: string;
  ingested_at: string;
}

export interface ChainIssueSchema {
  block_index: number | null;
  evidence_code: string | null;
  issue_type: string;
  detail: string;
}

export interface EvidenceVerificationResponse {
  case_code: string;
  evidence_code: string;
  verified: boolean;
  status: string;
  simulate_tamper: boolean;
  block_index: number;
  anchored_record_hash: string;
  recomputed_payload_hash: string;
  block_hash: string;
  prev_block_hash: string;
  chain_verified: boolean;
  total_blocks_checked: number;
  issues: ChainIssueSchema[];
  honesty_note: string;
}

export interface AuditLogRead {
  id: string;
  audit_code: string;
  user_id: string | null;
  case_id: string | null;
  case_code_requested: string;
  action: string;
  resource: string;
  query_summary: string;
  decision: AuditDecision;
  decision_reason: string;
  entry_hash: string;
  created_at: string;
}

export type IngestionSourceType = "FIR" | "CDR" | "UPI" | "VEHICLE_ANPR";

interface BaseIngestionRecordInput {
  external_record_id: string;
  source_agency: string;
  occurred_at: string;
}

export interface FIRIngestionRecordInput extends BaseIngestionRecordInput {
  source_type: "FIR";
  title: string;
  narrative: string;
  suspect_name: string;
  phone_number?: string | null;
  vehicle_reg?: string | null;
  location_name?: string | null;
}

export interface CDRIngestionRecordInput extends BaseIngestionRecordInput {
  source_type: "CDR";
  caller_phone: string;
  receiver_phone: string;
  caller_name?: string | null;
  receiver_name?: string | null;
  duration_sec: number;
  cell_tower?: string | null;
  location_name?: string | null;
}

export interface UPIIngestionRecordInput extends BaseIngestionRecordInput {
  source_type: "UPI";
  sender_vpa: string;
  receiver_vpa: string;
  sender_name?: string | null;
  receiver_name?: string | null;
  amount_inr: number;
  reference_no: string;
  remarks?: string | null;
}

export interface ANPRIngestionRecordInput extends BaseIngestionRecordInput {
  source_type: "VEHICLE_ANPR";
  vehicle_reg: string;
  toll_location: string;
  driver_name?: string | null;
  speed_kmh?: number | null;
}

export type SyntheticIngestionRecordInput =
  | FIRIngestionRecordInput
  | CDRIngestionRecordInput
  | UPIIngestionRecordInput
  | ANPRIngestionRecordInput;

export interface IngestionBatchRequest {
  batch_label: string;
  source_name: string;
  records: SyntheticIngestionRecordInput[];
}

export interface IngestionRecordResultSchema {
  external_record_id: string;
  source_type: string;
  status: "INGESTED" | "IDEMPOTENT_REPLAY";
  evidence_code: string;
  canonical_sha256: string;
  provenance_block_index: number;
  entities_created: number;
  relationships_created: number;
  resolution_candidates_flagged: number;
}

export interface IngestionBatchResponse {
  batch_id: string;
  case_code: string;
  batch_label: string;
  ingested_count: number;
  idempotent_replay_count: number;
  entities_created: number;
  relationships_created: number;
  resolution_candidates_flagged: number;
  results: IngestionRecordResultSchema[];
}

export type ReportProvenanceStatus = "VERIFIED" | "FAILED" | "UNAVAILABLE";

export interface InvestigationReportGenerateRequest {
  analyst_notes?: string | null;
  include_hidden_paths?: boolean;
  focus_source_entity_id?: string | null;
  focus_target_entity_id?: string | null;
  max_hops?: number;
  baseline_start?: string | null;
  baseline_end?: string | null;
  comparison_start?: string | null;
  comparison_end?: string | null;
}

export interface ReportMetadataSchema {
  report_id: string;
  report_code: string;
  report_schema_version: "1.0";
  report_version: number;
  case_code: string;
  case_title: string;
  case_status: CaseStatus;
  case_description: string | null;
  generated_at: string;
  generated_by: {
    user_id: string | null;
    username: string;
    role: string;
  };
  is_synthetic_demo: boolean;
  synthetic_disclaimer: string;
  snapshot_sha256: string;
}

export interface ReportExecutiveSummarySchema {
  case_overview: string;
  entity_count: number;
  relationship_count: number;
  evidence_count: number;
  pending_resolution_count: number;
  provenance_block_count: number;
  graph_node_count: number;
  graph_projected_edge_count: number;
  graph_community_count: number;
  network_density: number;
  bridge_entity_labels: string[];
  provenance_status: ReportProvenanceStatus;
  key_findings: string[];
  important_limitations: string[];
  unresolved_questions: string[];
}

export interface ReportEntityItemSchema {
  entity_id: string;
  entity_type: EntityType;
  canonical_key: string;
  display_label: string;
  attributes: Record<string, unknown>;
  first_seen_at: string | null;
  last_seen_at: string | null;
  evidence_codes: string[];
  resolution_status: string;
  resolution_candidate_count: number;
}

export interface ReportResolutionCandidateSchema {
  candidate_id: string;
  source_entity_id: string;
  source_entity_label: string;
  candidate_entity_id: string;
  candidate_entity_label: string;
  entity_type: EntityType;
  similarity_score: number;
  status: ResolutionCandidateStatus;
  explanation: string;
}

export interface ReportObservedRelationshipSchema {
  observation_id: string;
  classification: "DIRECT_OBSERVATION";
  source_entity_id: string;
  source_label: string;
  target_entity_id: string;
  target_label: string;
  relation_type: RelationshipType;
  direction: "DIRECTED";
  label: string;
  weight: number;
  occurred_at: string;
  evidence_code: string;
  source_type: EvidenceSourceType;
  source_agency: string;
}

export interface ReportAggregatedRelationshipSchema {
  classification: "ANALYTICAL_AGGREGATION";
  source_entity_id: string;
  source_label: string;
  target_entity_id: string;
  target_label: string;
  observation_count: number;
  distinct_evidence_count: number;
  distinct_source_count: number;
  aggregated_weight: number;
  relation_types: RelationshipType[];
  evidence_codes: string[];
  earliest_at: string;
  latest_at: string;
}

export interface ReportPathFindingSchema {
  rank: number;
  ranking_score: number;
  hop_count: number;
  is_direct: boolean;
  path_labels: string[];
  evidence_codes: string[];
  independent_source_count: number;
  repeated_source_deduplicated_count: number;
  score_breakdown: ScoreBreakdownSchema;
  supporting_signals: SignalItemSchema[];
  contradictory_signals: SignalItemSchema[];
  analytical_limitations: string[];
}

export interface ReportPairwiseEvaluationSchema {
  source_entity_id: string;
  target_entity_id: string;
  source_label: string;
  target_label: string;
  connected: boolean;
  ranking_score: number;
  restraint_applied: boolean;
  restraint_status: string;
  assessment_summary: string;
  supporting_signals: SignalItemSchema[];
  contradictory_signals: SignalItemSchema[];
  evidence_references: string[];
  feature_contributions: FeatureContributionSchema[];
  independent_source_count: number;
  repeated_source_deduplicated_count: number;
  analytical_limitations: string[];
}

export interface ReportEvidenceItemSchema {
  evidence_id: string;
  evidence_code: string;
  source_type: EvidenceSourceType;
  source_agency: string;
  occurred_at: string;
  ingested_at: string;
  canonical_sha256: string;
  related_entity_labels: string[];
  related_relationship_count: number;
  provenance_block_index: number | null;
  provenance_block_hash: string | null;
  provenance_status: ReportProvenanceStatus;
}

export interface ReportProvenanceSummarySchema {
  status: ReportProvenanceStatus;
  verified: boolean;
  case_block_count: number;
  total_chain_blocks_checked: number;
  issue_count: number;
  issues: ChainIssueSchema[];
  tamper_evident_notice: string;
  honesty_note: string;
}

export interface InvestigationReportDocument {
  report_schema_version: "1.0";
  metadata: ReportMetadataSchema;
  case_information: CaseRead;
  executive_summary: ReportExecutiveSummarySchema;
  entity_intelligence: {
    total_count: number;
    included_count: number;
    truncated: boolean;
    items: ReportEntityItemSchema[];
    resolution_candidates: ReportResolutionCandidateSchema[];
  };
  relationship_intelligence: {
    observed_total_count: number;
    observed_included_count: number;
    observed_truncated: boolean;
    observed_relationships: ReportObservedRelationshipSchema[];
    aggregated_total_count: number;
    aggregated_included_count: number;
    aggregated_truncated: boolean;
    analytical_aggregated_relationships: ReportAggregatedRelationshipSchema[];
    distinction_note: string;
  };
  network_analysis: {
    methodology_note: string;
    scoring_restraint_notice: string;
    global_metrics: Record<string, number>;
    top_entities: GraphNodeMetricsSchema[];
    bridge_nodes: string[];
    analyzed_pair_label: string | null;
    hidden_link_findings: ReportPathFindingSchema[];
    evidence_evaluation_highlights: ReportPairwiseEvaluationSchema | null;
  };
  evidence_assessment: {
    total_count: number;
    included_count: number;
    truncated: boolean;
    evaluation_methodology: string;
    evidence_items: ReportEvidenceItemSchema[];
    provenance_verification: ReportProvenanceSummarySchema;
  };
  temporal_analysis: {
    status: "COMPUTED" | "UNAVAILABLE";
    unavailable_reason: string | null;
    earliest_observation_at: string | null;
    latest_observation_at: string | null;
    baseline_start: string | null;
    baseline_end: string | null;
    comparison_start: string | null;
    comparison_end: string | null;
    baseline_node_count: number;
    baseline_observation_count: number;
    comparison_node_count: number;
    comparison_observation_count: number;
    observed_new_entities: string[];
    observed_disappeared_entities: string[];
    observed_frequency_changes: FrequencyDeltaSchema[];
    observed_centrality_changes: CentralityDeltaSchema[];
    observed_community_changes: CommunityChangeSchema[];
    continuity_hypotheses: ContinuityCandidateSchema[];
    continuity_hypothesis_disclaimer: string;
    alerts: string[];
  };
  limitations_and_notes: {
    analyst_notes: string | null;
    case_review_notes: string | null;
    reviewed_at: string | null;
    missing_evidence_notices: string[];
    unresolved_matches_notices: string[];
    conflicting_or_restraint_notices: string[];
    synthetic_data_disclaimer: string;
    analytical_method_limitations: string[];
  };
}

export interface InvestigationReportSummary {
  id: string;
  report_code: string;
  case_code: string;
  report_schema_version: string;
  report_version: number;
  generated_by_username: string;
  generated_by_role: string;
  provenance_status: ReportProvenanceStatus;
  snapshot_sha256: string;
  generated_at: string;
  entity_count: number;
  relationship_count: number;
  evidence_count: number;
}

export interface InvestigationReportRead {
  id: string;
  report_code: string;
  case_id: string;
  case_code: string;
  report_schema_version: string;
  report_version: number;
  generated_by_username: string;
  generated_by_role: string;
  provenance_status: ReportProvenanceStatus;
  snapshot_sha256: string;
  generated_at: string;
  document: InvestigationReportDocument;
}

export interface CaseLifecycleTransitionRequest {
  target_status: CaseLifecycleStatus;
  reason: string;
  expected_version?: number | null;
}

export interface CaseLifecycleTransitionResponse {
  case_code: string;
  previous_status: CaseLifecycleStatus;
  lifecycle_status: CaseLifecycleStatus;
  workflow_version: number;
  reason: string;
  updated_by_username: string;
  updated_at: string;
}

export interface CaseAssignmentRead {
  id: string;
  user_id: string;
  case_id: string;
  access_level: AccessLevel;
  granted_by: string | null;
  granted_at: string;
  expires_at: string | null;
  target_username?: string | null;
  target_full_name?: string | null;
  target_role?: UserRole | null;
  target_is_active?: boolean | null;
  granted_by_username?: string | null;
}

export interface CaseAssignmentCreateRequest {
  user_id: string;
  access_level: AccessLevel;
  expires_at?: string | null;
  reason?: string | null;
}

export interface CaseAssignmentHistoryRead {
  id: string;
  case_id: string;
  target_user_id: string | null;
  target_username: string;
  action: AssignmentHistoryAction;
  access_level: AccessLevel;
  actor_user_id: string | null;
  actor_username: string;
  reason: string | null;
  created_at: string;
}

export interface AssignableUserRead {
  id: string;
  username: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
}

export interface InvestigationTaskRead {
  id: string;
  task_code: string;
  case_id: string;
  case_code: string;
  title: string;
  description: string | null;
  assigned_to_user_id: string | null;
  assigned_to_username: string | null;
  created_by_user_id: string | null;
  created_by_username: string | null;
  priority: TaskPriority;
  status: TaskStatus;
  due_at: string | null;
  is_overdue: boolean;
  completion_notes: string | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface TaskCreateRequest {
  title: string;
  description?: string | null;
  assigned_to_user_id?: string | null;
  priority: TaskPriority;
  due_at?: string | null;
}

export interface TaskUpdateRequest {
  title?: string;
  description?: string | null;
  assigned_to_user_id?: string | null;
  clear_assignee?: boolean;
  priority?: TaskPriority;
  status?: TaskStatus;
  due_at?: string | null;
  clear_due_at?: boolean;
  completion_notes?: string | null;
}

export interface EvidenceReviewItemRead {
  id: string;
  case_id: string;
  evidence_id: string;
  reviewer_user_id: string | null;
  reviewer_username: string;
  reviewer_role: string;
  review_status: EvidenceReviewStatus;
  annotation: string;
  decision_summary: string | null;
  created_at: string;
}

export interface EvidenceReviewQueueEntry {
  evidence: EvidenceRecordRead;
  provenance_block_index: number | null;
  provenance_block_hash: string | null;
  current_review_status: EvidenceReviewStatus;
  review_count: number;
  reviews: EvidenceReviewItemRead[];
  epistemic_notice: string;
}

export interface EvidenceReviewCreateRequest {
  review_status: EvidenceReviewStatus;
  annotation: string;
  decision_summary?: string | null;
}

export interface ClosureBlockerSchema {
  code: string;
  severity: "MANDATORY_BLOCKER" | "OVERRIDABLE_BLOCKER";
  title: string;
  detail: string;
}

export interface ClosureReadinessSchema {
  case_code: string;
  lifecycle_status: CaseLifecycleStatus;
  workflow_version: number;
  submitted_for_review_by_username: string | null;
  submitted_for_review_at: string | null;
  open_tasks_count: number;
  blocked_tasks_count: number;
  overdue_tasks_count: number;
  completed_tasks_count: number;
  pending_evidence_reviews_count: number;
  requires_further_investigation_count: number;
  total_evidence_count: number;
  unresolved_entity_candidates_count: number;
  reports_count: number;
  latest_report_code: string | null;
  latest_report_provenance_status: string | null;
  live_provenance_status: "VERIFIED" | "FAILED" | "UNAVAILABLE";
  mandatory_blockers: ClosureBlockerSchema[];
  overridable_blockers: ClosureBlockerSchema[];
  is_ready_without_exception: boolean;
  can_close_with_exception: boolean;
  readiness_digest: string;
  warnings: string[];
  can_supervisor_review: boolean;
}

export interface CaseSupervisorReviewRead {
  id: string;
  case_id: string;
  reviewer_user_id: string | null;
  reviewer_username: string;
  submitted_by_user_id: string | null;
  decision: SupervisorReviewDecision;
  notes: string;
  exception_approved: boolean;
  exception_justification: string | null;
  overridden_blockers: string[];
  readiness_digest: string | null;
  readiness_snapshot: Record<string, unknown>;
  created_at: string;
}

export interface SupervisorReviewCreateRequest {
  decision: SupervisorReviewDecision;
  notes: string;
  expected_version?: number | null;
  expected_readiness_digest?: string | null;
  allow_readiness_exception?: boolean;
  exception_justification?: string | null;
}

export interface ActivityTimelineItemSchema {
  id: string;
  audit_code: string;
  user_id: string | null;
  actor_username: string | null;
  case_code_requested: string;
  action: string;
  resource: string;
  query_summary: string;
  decision: AuditDecision;
  decision_reason: string;
  created_at: string;
}

export interface CaseActivityTimelineResponse {
  case_code: string;
  total: number;
  limit: number;
  offset: number;
  items: ActivityTimelineItemSchema[];
}

export interface CaseHandoverSummary {
  handover_schema_version: "1.0";
  case_code: string;
  case_title: string;
  case_description: string | null;
  lifecycle_status: CaseLifecycleStatus;
  workflow_version: number;
  generated_at: string;
  author_username: string;
  author_role: string;
  is_synthetic_demo: boolean;
  team_members: Array<{
    username?: string | null;
    full_name?: string | null;
    role?: string | null;
    access_level: string;
  }>;
  task_summary: Record<string, number>;
  open_tasks: InvestigationTaskRead[];
  completed_tasks: InvestigationTaskRead[];
  evidence_review_summary: Record<string, number>;
  unresolved_entity_candidates_count: number;
  graph_findings_summary: Record<string, unknown>;
  latest_report_reference: {
    report_id: string;
    report_code: string;
    report_version: number;
    provenance_status: string;
    generated_at: string | null;
  } | null;
  provenance_status: string;
  recent_activity: ActivityTimelineItemSchema[];
  outstanding_questions: string[];
  missing_information_notices: string[];
  analyst_handover_notes: string | null;
  restraint_and_completeness_notice: string;
}
