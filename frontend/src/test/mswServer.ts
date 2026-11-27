import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";

import type {
  AuditLogRead,
  CaseRead,
  EntityNetworkMetricsResponse,
  EntityRead,
  EntityResolutionCandidateRead,
  EvidenceEvaluationResponse,
  EvidenceRecordRead,
  EvidenceVerificationResponse,
  HiddenLinkDiscoveryResponse,
  IngestionBatchRequest,
  IngestionBatchResponse,
  IngestionRecordResultSchema,
  InvestigationReportGenerateRequest,
  InvestigationReportRead,
  InvestigationReportSummary,
  InvestigationTaskRead,
  RelationshipRead,
  SupervisorReviewCreateRequest,
  TaskCreateRequest,
  TaskUpdateRequest,
  TemporalContinuityAnalysisResponse,
  TemporalGraphResponse,
  UserRead,
} from "@/types/api";
import type {
  ActivityTimelineItemSchema,
  AssignableUserRead,
  CaseAssignmentCreateRequest,
  CaseAssignmentHistoryRead,
  CaseAssignmentRead,
  CaseLifecycleStatus,
  CaseSupervisorReviewRead,
  EvidenceReviewCreateRequest,
  EvidenceReviewItemRead,
  SupervisorReviewDecision,
} from "@/types/api";

export const DEMO_ANALYST: UserRead = {
  id: "user-analyst-1",
  username: "Analyst-007",
  full_name: "Analyst-007 (Intelligence Analyst)",
  role: "ANALYST",
  is_active: true,
  created_at: "2026-01-01T00:00:00Z",
};

export const DEMO_SUPERVISOR: UserRead = {
  id: "user-supervisor-1",
  username: "Supervisor-01",
  full_name: "Supervisor-01 (Case Review Supervisor)",
  role: "SUPERVISOR",
  is_active: true,
  created_at: "2026-01-01T00:00:00Z",
};

export const FIR402_CASE: CaseRead = {
  id: "case-402",
  case_code: "FIR-402",
  title: "Interstate Extortion Network (Synthetic)",
  description: "Multi-source synthetic investigation scenario",
  status: "ACTIVE",
  is_synthetic_demo: true,
  review_notes: null,
  reviewed_by: null,
  reviewed_at: null,
  created_at: "2026-01-05T10:00:00Z",
};

export const FIR402_ENTITIES: EntityRead[] = [
  {
    id: "ent-arjun",
    case_id: "case-402",
    entity_type: "PERSON",
    canonical_key: "person:p01_arjun_mehta",
    display_label: "Arjun Mehta",
    attributes: { role_hint: "Primary Subject", city: "New Delhi" },
    first_seen_at: "2026-01-10T10:00:00Z",
    last_seen_at: "2026-04-12T10:00:00Z",
    created_at: "2026-01-10T10:00:00Z",
  },
  {
    id: "ent-bilal",
    case_id: "case-402",
    entity_type: "PERSON",
    canonical_key: "person:p02_bilal_khan",
    display_label: "Bilal Khan",
    attributes: { role_hint: "Bridge Intermediary", city: "Gurugram" },
    first_seen_at: "2026-01-15T10:00:00Z",
    last_seen_at: "2026-04-10T10:00:00Z",
    created_at: "2026-01-15T10:00:00Z",
  },
  {
    id: "ent-chandan",
    case_id: "case-402",
    entity_type: "PERSON",
    canonical_key: "person:p03_chandan_verma",
    display_label: "Chandan Verma",
    attributes: { role_hint: "Coordinator", city: "Noida" },
    first_seen_at: "2026-02-05T10:00:00Z",
    last_seen_at: "2026-04-15T10:00:00Z",
    created_at: "2026-02-05T10:00:00Z",
  },
];

export const FIR402_RELATIONSHIPS: RelationshipRead[] = [
  {
    id: "obs-1",
    case_id: "case-402",
    source_entity_id: "ent-arjun",
    target_entity_id: "ent-bilal",
    evidence_id: "ev-1",
    relation_type: "CDR_CALL",
    label: "Direct encrypted handset call (142s)",
    weight: 0.9,
    occurred_at: "2026-01-18T14:20:00Z",
    attributes: {},
  },
  {
    id: "obs-2",
    case_id: "case-402",
    source_entity_id: "ent-bilal",
    target_entity_id: "ent-chandan",
    evidence_id: "ev-1",
    relation_type: "UPI_TRANSFER",
    label: "UPI disbursement INR 48,000",
    weight: 0.9,
    occurred_at: "2026-02-11T09:10:00Z",
    attributes: {},
  },
];

export const FIR402_GRAPH_FULL: TemporalGraphResponse = {
  case_code: "FIR-402",
  start_at: null,
  end_at: null,
  node_count: 3,
  observation_count: 2,
  projected_edge_count: 2,
  community_count: 1,
  network_density: 0.667,
  connected_component_count: 1,
  average_degree: 1.33,
  bridge_entity_ids: ["ent-bilal"],
  nodes: [
    {
      entity_id: "ent-arjun",
      canonical_key: "person:p01_arjun_mehta",
      display_label: "Arjun Mehta",
      entity_type: "PERSON",
      attributes: {},
      pagerank: 0.28,
      betweenness_centrality: 0.0,
      in_degree: 0,
      out_degree: 1,
      total_degree: 1,
      weighted_degree: 0.9,
      community_id: 0,
      is_articulation_point: false,
      is_bridge: false,
    },
    {
      entity_id: "ent-bilal",
      canonical_key: "person:p02_bilal_khan",
      display_label: "Bilal Khan",
      entity_type: "PERSON",
      attributes: {},
      pagerank: 0.44,
      betweenness_centrality: 1.0,
      in_degree: 1,
      out_degree: 1,
      total_degree: 2,
      weighted_degree: 1.8,
      community_id: 0,
      is_articulation_point: true,
      is_bridge: true,
    },
    {
      entity_id: "ent-chandan",
      canonical_key: "person:p03_chandan_verma",
      display_label: "Chandan Verma",
      entity_type: "PERSON",
      attributes: {},
      pagerank: 0.28,
      betweenness_centrality: 0.0,
      in_degree: 1,
      out_degree: 0,
      total_degree: 1,
      weighted_degree: 0.9,
      community_id: 0,
      is_articulation_point: false,
      is_bridge: false,
    },
  ],
  observations: [
    {
      observation_id: "obs-1",
      source_entity_id: "ent-arjun",
      target_entity_id: "ent-bilal",
      relation_type: "CDR_CALL",
      label: "Direct encrypted handset call (142s)",
      weight: 0.9,
      occurred_at: "2026-01-18T14:20:00Z",
      evidence_id: "ev-1",
      evidence_code: "EVID-01",
      source_type: "CDR",
      source_agency: "Synthetic Telecom Unit",
      source_record_id: "src-1",
      provenance_block_index: 0,
      provenance_block_hash: "abc123",
    },
    {
      observation_id: "obs-2",
      source_entity_id: "ent-bilal",
      target_entity_id: "ent-chandan",
      relation_type: "UPI_TRANSFER",
      label: "UPI disbursement INR 48,000",
      weight: 0.9,
      occurred_at: "2026-02-11T09:10:00Z",
      evidence_id: "ev-1",
      evidence_code: "EVID-01",
      source_type: "UPI",
      source_agency: "Synthetic NPCI Feed",
      source_record_id: "src-1",
      provenance_block_index: 0,
      provenance_block_hash: "abc123",
    },
  ],
  aggregated_edges: [
    {
      source_entity_id: "ent-arjun",
      target_entity_id: "ent-bilal",
      observation_count: 1,
      distinct_evidence_count: 1,
      distinct_source_count: 1,
      aggregated_weight: 0.9,
      distance_weight: 1.11,
      relation_types: ["CDR_CALL"],
      evidence_codes: ["EVID-01"],
      earliest_at: "2026-01-18T14:20:00Z",
      latest_at: "2026-01-18T14:20:00Z",
    },
    {
      source_entity_id: "ent-bilal",
      target_entity_id: "ent-chandan",
      observation_count: 1,
      distinct_evidence_count: 1,
      distinct_source_count: 1,
      aggregated_weight: 0.9,
      distance_weight: 1.11,
      relation_types: ["UPI_TRANSFER"],
      evidence_codes: ["EVID-01"],
      earliest_at: "2026-02-11T09:10:00Z",
      latest_at: "2026-02-11T09:10:00Z",
    },
  ],
  aggregation_methodology: "MultiDiGraph projected to analytical DiGraph",
  computation_ms: 4.2,
};

export const FIR402_GRAPH_JAN: TemporalGraphResponse = {
  ...FIR402_GRAPH_FULL,
  start_at: "2026-01-01T00:00:00Z",
  end_at: "2026-01-31T23:59:59Z",
  observation_count: 1,
  projected_edge_count: 1,
  bridge_entity_ids: [],
  observations: [FIR402_GRAPH_FULL.observations[0]!],
  aggregated_edges: [FIR402_GRAPH_FULL.aggregated_edges[0]!],
  computation_ms: 2.1,
};

export const FIR402_EVIDENCE: EvidenceRecordRead[] = [
  {
    id: "ev-1",
    case_id: "case-402",
    source_record_id: "src-1",
    evidence_code: "EVID-01",
    source_type: "CDR",
    source_agency: "Synthetic Telecom Unit",
    occurred_at: "2026-01-18T14:20:00Z",
    raw_payload: { call_duration_s: 142, caller: "Arjun", callee: "Bilal" },
    canonical_sha256: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    ingested_at: "2026-01-18T15:00:00Z",
  },
];

let candidateStatus: EntityResolutionCandidateRead["status"] = "PENDING_REVIEW";
const ingestedByExtId = new Map<string, string>();
let blockCounter = 1;
const generatedReports: InvestigationReportRead[] = [];
let forcePdfExportFailure = false;

let wfLifecycleStatus: CaseLifecycleStatus = "ACTIVE";
let wfVersion = 1;
let wfReason: string | null = null;
let wfClosureDecision: SupervisorReviewDecision | null = null;
let wfSubmittedBy: string | null = null;
const wfTasks: InvestigationTaskRead[] = [];
const wfEvidenceReviews: EvidenceReviewItemRead[] = [];
const wfSupervisorReviews: CaseSupervisorReviewRead[] = [];
const wfAssignments: CaseAssignmentRead[] = [
  {
    id: "assign-analyst",
    user_id: DEMO_ANALYST.id,
    case_id: "case-402",
    access_level: "ANALYZE",
    granted_by: DEMO_SUPERVISOR.id,
    granted_at: "2026-01-01T00:00:00Z",
    expires_at: null,
    target_username: DEMO_ANALYST.username,
    target_full_name: DEMO_ANALYST.full_name,
    target_role: DEMO_ANALYST.role,
    target_is_active: true,
    granted_by_username: DEMO_SUPERVISOR.username,
  },
];
const wfAssignmentHistory: CaseAssignmentHistoryRead[] = [];
const wfTimeline: ActivityTimelineItemSchema[] = [];

export function setMswPdfExportFailure(fail: boolean) {
  forcePdfExportFailure = fail;
}

export function resetMswState() {
  candidateStatus = "PENDING_REVIEW";
  ingestedByExtId.clear();
  blockCounter = 1;
  generatedReports.length = 0;
  forcePdfExportFailure = false;
  wfLifecycleStatus = "ACTIVE";
  wfVersion = 1;
  wfReason = null;
  wfClosureDecision = null;
  wfSubmittedBy = null;
  wfTasks.length = 0;
  wfEvidenceReviews.length = 0;
  wfSupervisorReviews.length = 0;
  wfAssignments.splice(0, wfAssignments.length, {
    id: "assign-analyst",
    user_id: DEMO_ANALYST.id,
    case_id: "case-402",
    access_level: "ANALYZE",
    granted_by: DEMO_SUPERVISOR.id,
    granted_at: "2026-01-01T00:00:00Z",
    expires_at: null,
    target_username: DEMO_ANALYST.username,
    target_full_name: DEMO_ANALYST.full_name,
    target_role: DEMO_ANALYST.role,
    target_is_active: true,
    granted_by_username: DEMO_SUPERVISOR.username,
  });
  wfAssignmentHistory.length = 0;
  wfTimeline.splice(0, wfTimeline.length, {
    id: "tl-init",
    audit_code: "AUD-WF-001",
    user_id: DEMO_ANALYST.id,
    actor_username: "Analyst-007",
    case_code_requested: "FIR-402",
    action: "CASE_READ",
    resource: "/api/v1/cases/FIR-402",
    query_summary: "Initial case read",
    decision: "AUTHORIZED",
    decision_reason: "Active assignment",
    created_at: "2026-02-11T10:00:00Z",
  });
}

function activeRoleFromAuth(request: Request): "ANALYST" | "SUPERVISOR" {
  const auth = request.headers.get("Authorization") ?? "";
  return auth.includes("supervisor") ? "SUPERVISOR" : "ANALYST";
}

export const handlers = [
  http.get("/api/v1/health", () =>
    HttpResponse.json({
      status: "ok",
      app_name: "Nexus-CrimeNet",
      version: "2.0.0",
      environment: "test",
      database: { connected: true, detail: null },
    }),
  ),

  http.get("/api/v1/ready", () =>
    HttpResponse.json({
      status: "ok",
      app_name: "Nexus-CrimeNet",
      version: "2.0.0",
      environment: "test",
      database: { connected: true, detail: null },
    }),
  ),

  http.post("/api/v1/auth/login", async ({ request }) => {
    const body = (await request.json()) as { username: string; password: string };
    if (body.username === "Supervisor-01" && body.password === "sup-pass") {
      return HttpResponse.json({
        access_token: "token-supervisor",
        token_type: "bearer",
        expires_at: "2026-12-31T23:59:59Z",
        user: DEMO_SUPERVISOR,
      });
    }
    if (body.username === "Analyst-007" && body.password === "valid-pass") {
      return HttpResponse.json({
        access_token: "token-analyst",
        token_type: "bearer",
        expires_at: "2026-12-31T23:59:59Z",
        user: DEMO_ANALYST,
      });
    }
    if (body.username === "locked-user") {
      return HttpResponse.json(
        { error: { code: "RATE_LIMITED", message: "Too many login attempts" } },
        { status: 429 },
      );
    }
    return HttpResponse.json(
      { error: { code: "INVALID_CREDENTIALS", message: "Invalid username or password" } },
      { status: 401 },
    );
  }),

  http.post("/api/v1/auth/logout", () => {
    return HttpResponse.json({ message: "Logged out cleanly" });
  }),

  http.get("/api/v1/cases", () => {
    return HttpResponse.json([
      {
        ...FIR402_CASE,
        lifecycle_status: wfLifecycleStatus,
        workflow_version: wfVersion,
        lifecycle_reason: wfReason,
        closure_decision: wfClosureDecision,
        submitted_for_review_by: wfSubmittedBy,
      },
    ]);
  }),

  http.get("/api/v1/cases/:caseCode", ({ params }) => {
    if (params.caseCode === "FIR-999") {
      return HttpResponse.json(
        {
          error: {
            code: "CASE_ACCESS_DENIED",
            message: "User lacks active case assignment for FIR-999",
          },
        },
        { status: 403 },
      );
    }
    return HttpResponse.json({
      ...FIR402_CASE,
      lifecycle_status: wfLifecycleStatus,
      workflow_version: wfVersion,
      lifecycle_reason: wfReason,
      closure_decision: wfClosureDecision,
      submitted_for_review_by: wfSubmittedBy,
    });
  }),

  http.get("/api/v1/cases/:caseCode/entities", ({ params }) => {
    if (params.caseCode === "FIR-999") {
      return HttpResponse.json(
        { error: { code: "CASE_ACCESS_DENIED", message: "Forbidden: FIR-999" } },
        { status: 403 },
      );
    }
    return HttpResponse.json(FIR402_ENTITIES);
  }),

  http.get("/api/v1/cases/:caseCode/relationships", ({ params }) => {
    if (params.caseCode === "FIR-999") {
      return HttpResponse.json(
        { error: { code: "CASE_ACCESS_DENIED", message: "Forbidden: FIR-999" } },
        { status: 403 },
      );
    }
    return HttpResponse.json(FIR402_RELATIONSHIPS);
  }),

  http.get("/api/v1/cases/:caseCode/graph", ({ params, request }) => {
    if (params.caseCode === "FIR-999") {
      return HttpResponse.json(
        { error: { code: "CASE_ACCESS_DENIED", message: "Forbidden: FIR-999" } },
        { status: 403 },
      );
    }
    const url = new URL(request.url);
    const endAt = url.searchParams.get("end_at");
    if (endAt === "2026-01-31T23:59:59Z") {
      return HttpResponse.json(FIR402_GRAPH_JAN);
    }
    return HttpResponse.json(FIR402_GRAPH_FULL);
  }),

  http.get("/api/v1/cases/:caseCode/entities/:entityId/network-metrics", ({ params }) => {
    const node =
      FIR402_GRAPH_FULL.nodes.find((n) => n.entity_id === params.entityId) ??
      FIR402_GRAPH_FULL.nodes[0]!;
    const response: EntityNetworkMetricsResponse = {
      case_code: "FIR-402",
      metrics: node,
      incident_observations: FIR402_GRAPH_FULL.observations,
      network_density: 0.667,
      community_count: 1,
      computation_ms: 1.4,
    };
    return HttpResponse.json(response);
  }),

  http.get("/api/v1/cases/:caseCode/analysis/hidden-links", () => {
    const response: HiddenLinkDiscoveryResponse = {
      case_code: "FIR-402",
      source_entity_id: "ent-arjun",
      target_entity_id: "ent-chandan",
      max_hops: 4,
      paths_found: 1,
      direct_observation_count: 0,
      paths: [
        {
          rank: 1,
          ranking_score: 0.742,
          hop_count: 2,
          is_direct: false,
          path_entity_ids: ["ent-arjun", "ent-bilal", "ent-chandan"],
          path_labels: ["Arjun Mehta", "Bilal Khan", "Chandan Verma"],
          observations: FIR402_GRAPH_FULL.observations,
          supporting_signals: [
            {
              code: "MULTI_SOURCE_CORROBORATION",
              summary: "Cross-source CDR and UPI bridge",
              detail: "Path spans distinct CDR and UPI sources",
              evidence_codes: ["EVID-01"],
            },
          ],
          contradictory_signals: [],
          independent_source_count: 2,
          repeated_source_deduplicated_count: 0,
          score_breakdown: {
            relationship_strength: 0.85,
            evidence_diversity: 0.8,
            temporal_relevance: 0.75,
            hop_score: 0.7,
            contradiction_penalty: 0.0,
            final_score: 0.742,
          },
          analytical_limitations: ["Observational graph heuristic only."],
        },
      ],
      methodology_note: "Deterministic weighted shortest simple paths.",
      computation_ms: 3.1,
    };
    return HttpResponse.json(response);
  }),

  http.get("/api/v1/cases/:caseCode/analysis/evidence-evaluation", () => {
    const response: EvidenceEvaluationResponse = {
      case_code: "FIR-402",
      source_entity_id: "ent-arjun",
      target_entity_id: "ent-chandan",
      source_label: "Arjun Mehta",
      target_label: "Chandan Verma",
      connected: true,
      ranking_score: 0.612,
      restraint_applied: true,
      restraint_status: "CAUTION_SINGLE_HOP_INTERMEDIARY",
      assessment_summary:
        "Indirect 2-hop connection via Bilal Khan; exercise investigative restraint pending secondary corroboration.",
      best_path: null,
      candidate_paths: [],
      supporting_signals: [
        {
          code: "CROSS_FEED",
          summary: "Aligned CDR and UPI timing",
          detail: "Transfer followed call sequence",
          evidence_codes: ["EVID-01"],
        },
      ],
      contradictory_signals: [
        {
          code: "NO_DIRECT_CONTACT",
          summary: "No direct communication recorded between endpoints",
          detail: "Connection depends entirely on intermediary node",
          evidence_codes: [],
        },
      ],
      evidence_references: ["EVID-01"],
      feature_contributions: [
        {
          feature: "independent_source_diversity",
          raw_value: 2,
          weight: 0.25,
          contribution: 0.22,
          description: "Distinct source types along path",
        },
      ],
      independent_source_count: 2,
      repeated_source_deduplicated_count: 0,
      analytical_limitations: ["Heuristic baseline only; not criminal proof."],
    };
    return HttpResponse.json(response);
  }),

  http.get("/api/v1/cases/:caseCode/analysis/continuity", () => {
    const response: TemporalContinuityAnalysisResponse = {
      case_code: "FIR-402",
      baseline_start: "2026-01-01T00:00:00Z",
      baseline_end: "2026-01-31T23:59:59Z",
      comparison_start: "2026-02-01T00:00:00Z",
      comparison_end: "2026-04-30T23:59:59Z",
      baseline_node_count: 2,
      baseline_observation_count: 1,
      comparison_node_count: 3,
      comparison_observation_count: 1,
      new_entity_ids: ["ent-chandan"],
      disappeared_entity_ids: [],
      new_observation_ids: ["obs-2"],
      disappeared_relation_signatures: [],
      frequency_changes: [
        {
          entity_a_id: "ent-bilal",
          entity_b_id: "ent-chandan",
          entity_a_label: "Bilal Khan",
          entity_b_label: "Chandan Verma",
          baseline_count: 0,
          comparison_count: 1,
          delta: 1,
        },
      ],
      centrality_changes: [
        {
          entity_id: "ent-bilal",
          display_label: "Bilal Khan",
          baseline_pagerank: 0.3,
          comparison_pagerank: 0.44,
          delta_pagerank: 0.14,
          baseline_betweenness: 0.0,
          comparison_betweenness: 1.0,
          delta_betweenness: 1.0,
        },
      ],
      community_changes: [
        {
          entity_id: "ent-chandan",
          display_label: "Chandan Verma",
          baseline_community_id: null,
          comparison_community_id: 0,
          transition_type: "NEW_MEMBER",
        },
      ],
      continuity_candidates: [
        {
          retired_entity_id: "phone-old",
          retired_entity_label: "+91-90000-00001 (Retired)",
          candidate_entity_id: "phone-new",
          candidate_entity_label: "+91-90000-00002 (New)",
          entity_type: "PHONE",
          jaccard_similarity: 0.5,
          shared_neighbor_ids: ["ent-bilal"],
          shared_neighbor_labels: ["Bilal Khan"],
          low_support_caution: true,
          assessment: "Candidate hypothesis only based on 1 shared contact.",
        },
      ],
      alerts: ["1 structural continuity candidate requires verification."],
      computation_ms: 2.8,
    };
    return HttpResponse.json(response);
  }),

  http.get("/api/v1/cases/:caseCode/entity-resolution/candidates", () => {
    const list: EntityResolutionCandidateRead[] = [
      {
        id: "cand-1",
        case_id: "case-402",
        source_entity_id: "ent-arjun",
        candidate_entity_id: "ent-bilal",
        entity_type: "PERSON",
        similarity_score: 0.64,
        feature_breakdown: { token_overlap: 0.5, city_match: 0.8 },
        explanation: "Moderate lexical similarity; distinct roles in case.",
        status: candidateStatus,
        reviewed_by: null,
        created_at: "2026-02-01T10:00:00Z",
      },
    ];
    return HttpResponse.json(list);
  }),

  http.patch(
    "/api/v1/cases/:caseCode/entity-resolution/candidates/:candidateId",
    async ({ request, params }) => {
      if (activeRoleFromAuth(request) !== "SUPERVISOR") {
        return HttpResponse.json(
          { error: { code: "FORBIDDEN", message: "Reviewer role required" } },
          { status: 403 },
        );
      }
      const body = (await request.json()) as {
        status: EntityResolutionCandidateRead["status"];
      };
      candidateStatus = body.status;
      return HttpResponse.json({
        id: String(params.candidateId),
        case_id: "case-402",
        source_entity_id: "ent-arjun",
        candidate_entity_id: "ent-bilal",
        entity_type: "PERSON",
        similarity_score: 0.64,
        feature_breakdown: { token_overlap: 0.5, city_match: 0.8 },
        explanation: "Moderate lexical similarity; distinct roles in case.",
        status: candidateStatus,
        reviewed_by: DEMO_SUPERVISOR.id,
        created_at: "2026-02-01T10:00:00Z",
      });
    },
  ),

  http.get("/api/v1/cases/:caseCode/evidence", () => {
    return HttpResponse.json(FIR402_EVIDENCE);
  }),

  http.get("/api/v1/cases/:caseCode/evidence/:evidenceCode", () => {
    return HttpResponse.json(FIR402_EVIDENCE[0]);
  }),

  http.post(
    "/api/v1/cases/:caseCode/evidence/:evidenceCode/verify",
    async ({ request }) => {
      const body = (await request.json()) as { simulate_tamper?: boolean };
      const tampered = Boolean(body.simulate_tamper);
      const res: EvidenceVerificationResponse = {
        case_code: "FIR-402",
        evidence_code: "EVID-01",
        verified: !tampered,
        status: tampered ? "INTEGRITY_MISMATCH" : "HASH_VERIFIED",
        simulate_tamper: tampered,
        block_index: 0,
        anchored_record_hash: FIR402_EVIDENCE[0]!.canonical_sha256,
        recomputed_payload_hash: tampered
          ? "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"
          : FIR402_EVIDENCE[0]!.canonical_sha256,
        block_hash: "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
        prev_block_hash: "0".repeat(64),
        chain_verified: !tampered,
        total_blocks_checked: 1,
        issues: tampered
          ? [
              {
                block_index: 0,
                evidence_code: "EVID-01",
                issue_type: "SIMULATED_PAYLOAD_HASH_MISMATCH",
                detail: "Simulated canonical SHA-256 mismatch detected",
              },
            ]
          : [],
        honesty_note:
          "PostgreSQL-backed SHA-256 hash chain verification; tamper-evident check, not blockchain.",
      };
      return HttpResponse.json(res);
    },
  ),

  http.get("/api/v1/cases/:caseCode/audit", ({ request }) => {
    if (activeRoleFromAuth(request) !== "SUPERVISOR") {
      return HttpResponse.json(
        {
          error: {
            code: "PERMISSION_DENIED",
            message: "CASE_AUDIT_READ requires SUPERVISOR or ADMIN role",
          },
        },
        { status: 403 },
      );
    }
    const logs: AuditLogRead[] = [
      {
        id: "aud-1",
        audit_code: "AUD-101",
        user_id: DEMO_ANALYST.id,
        case_id: "case-402",
        case_code_requested: "FIR-402",
        action: "GRAPH_ANALYZE",
        resource: "CASE:FIR-402",
        query_summary: "window=full",
        decision: "AUTHORIZED",
        decision_reason: "Analyst assignment active",
        entry_hash: "aabbccddeeff11223344",
        created_at: "2026-02-11T10:00:00Z",
      },
      {
        id: "aud-2",
        audit_code: "AUD-102",
        user_id: DEMO_ANALYST.id,
        case_id: null,
        case_code_requested: "FIR-999",
        action: "CASE_READ",
        resource: "CASE:FIR-999",
        query_summary: "case=FIR-999",
        decision: "DENIED",
        decision_reason: "Missing CaseAssignment for FIR-999",
        entry_hash: "99887766554433221100",
        created_at: "2026-02-11T10:05:00Z",
      },
    ];
    return HttpResponse.json(logs);
  }),

  http.post(
    "/api/v1/cases/:caseCode/ingestion/records",
    async ({ params, request }) => {
      const auth = request.headers.get("Authorization") ?? "";
      if (!auth) {
        return HttpResponse.json(
          { error: { code: "AUTHENTICATION_FAILED", message: "Missing bearer token" } },
          { status: 401 },
        );
      }
      if (params.caseCode === "FIR-999") {
        return HttpResponse.json(
          {
            error: {
              code: "CASE_ACCESS_DENIED",
              message: "User lacks assignment for FIR-999",
            },
          },
          { status: 403 },
        );
      }

      const payload = (await request.json()) as IngestionBatchRequest;

      // Validate phone/vpa/duration/amount just like backend Pydantic for 422 test coverage
      for (let i = 0; i < payload.records.length; i += 1) {
        const rec = payload.records[i]!;
        if (
          rec.source_type === "CDR" &&
          (rec.caller_phone === "123" || rec.duration_sec < 0)
        ) {
          return HttpResponse.json(
            {
              error: {
                code: "VALIDATION_ERROR",
                message: "Request validation failed",
                details: [
                  {
                    loc: ["body", "records", i, "caller_phone"],
                    msg: "Invalid Indian mobile phone number format",
                  },
                ],
              },
            },
            { status: 422 },
          );
        }
      }

      const results: IngestionRecordResultSchema[] = [];
      let ingestedCount = 0;
      let replayCount = 0;
      let entitiesCreated = 0;
      let relationshipsCreated = 0;

      for (const rec of payload.records) {
        const serialized = JSON.stringify(rec);
        const prior = ingestedByExtId.get(rec.external_record_id);
        if (prior !== undefined) {
          if (prior !== serialized) {
            return HttpResponse.json(
              {
                error: {
                  code: "CONFLICT",
                  message: `External record ID '${rec.external_record_id}' already exists in case '${String(params.caseCode)}' with a different payload digest`,
                },
              },
              { status: 409 },
            );
          }
          replayCount += 1;
          results.push({
            external_record_id: rec.external_record_id,
            source_type: rec.source_type,
            status: "IDEMPOTENT_REPLAY",
            evidence_code: rec.external_record_id,
            canonical_sha256: "b".repeat(64),
            provenance_block_index: 1,
            entities_created: 0,
            relationships_created: 0,
            resolution_candidates_flagged: 0,
          });
        } else {
          ingestedByExtId.set(rec.external_record_id, serialized);
          ingestedCount += 1;
          entitiesCreated += 2;
          relationshipsCreated += 1;
          results.push({
            external_record_id: rec.external_record_id,
            source_type: rec.source_type,
            status: "INGESTED",
            evidence_code: rec.external_record_id,
            canonical_sha256: "a".repeat(64),
            provenance_block_index: blockCounter,
            entities_created: 2,
            relationships_created: 1,
            resolution_candidates_flagged: rec.source_type === "FIR" ? 1 : 0,
          });
          blockCounter += 1;
        }
      }

      const response: IngestionBatchResponse = {
        batch_id: "batch-msw-001",
        case_code: String(params.caseCode),
        batch_label: payload.batch_label,
        ingested_count: ingestedCount,
        idempotent_replay_count: replayCount,
        entities_created: entitiesCreated,
        relationships_created: relationshipsCreated,
        resolution_candidates_flagged: results.reduce(
          (acc, r) => acc + r.resolution_candidates_flagged,
          0,
        ),
        results,
      };
      return HttpResponse.json(response, { status: 201 });
    },
  ),

  http.get("/api/v1/cases/:caseCode/reports", ({ params, request }) => {
    const auth = request.headers.get("Authorization") ?? "";
    if (!auth) {
      return HttpResponse.json(
        { error: { code: "AUTHENTICATION_FAILED", message: "Missing bearer token" } },
        { status: 401 },
      );
    }
    if (params.caseCode === "FIR-999") {
      return HttpResponse.json(
        { error: { code: "CASE_ACCESS_DENIED", message: "No active authorization for FIR-999" } },
        { status: 403 },
      );
    }
    const summaries: InvestigationReportSummary[] = generatedReports
      .filter((r) => r.case_code === params.caseCode)
      .map((r) => ({
        id: r.id,
        report_code: r.report_code,
        case_code: r.case_code,
        report_schema_version: r.report_schema_version,
        report_version: r.report_version,
        generated_by_username: r.generated_by_username,
        generated_by_role: r.generated_by_role,
        provenance_status: r.provenance_status,
        snapshot_sha256: r.snapshot_sha256,
        generated_at: r.generated_at,
        entity_count: r.document.executive_summary.entity_count,
        relationship_count: r.document.executive_summary.relationship_count,
        evidence_count: r.document.executive_summary.evidence_count,
      }));
    return HttpResponse.json(summaries);
  }),

  http.post("/api/v1/cases/:caseCode/reports", async ({ params, request }) => {
    const auth = request.headers.get("Authorization") ?? "";
    if (!auth) {
      return HttpResponse.json(
        { error: { code: "AUTHENTICATION_FAILED", message: "Missing bearer token" } },
        { status: 401 },
      );
    }
    if (params.caseCode === "FIR-999") {
      return HttpResponse.json(
        { error: { code: "CASE_ACCESS_DENIED", message: "No active authorization for FIR-999" } },
        { status: 403 },
      );
    }
    const body = (await request.json().catch(() => ({}))) as InvestigationReportGenerateRequest;
    if (body.analyst_notes === "__FORCE_422__") {
      return HttpResponse.json(
        { error: { code: "INVALID_GRAPH_QUERY", message: "Simulated invalid report parameter" } },
        { status: 422 },
      );
    }
    const version = generatedReports.filter((r) => r.case_code === params.caseCode).length + 1;
    const role = activeRoleFromAuth(request);
    const actor = role === "SUPERVISOR" ? DEMO_SUPERVISOR : DEMO_ANALYST;
    const id = `rpt-${version}-msw`;
    const code = `RPT-20261127-000${version}A`;
    const nowIso = "2026-11-27T01:40:00Z";
    const created: InvestigationReportRead = {
      id,
      report_code: code,
      case_id: FIR402_CASE.id,
      case_code: String(params.caseCode),
      report_schema_version: "1.0",
      report_version: version,
      generated_by_username: actor.username,
      generated_by_role: actor.role,
      provenance_status: "VERIFIED",
      snapshot_sha256: "f".repeat(64),
      generated_at: nowIso,
      document: {
        report_schema_version: "1.0",
        metadata: {
          report_id: id,
          report_code: code,
          report_schema_version: "1.0",
          report_version: version,
          case_code: FIR402_CASE.case_code,
          case_title: FIR402_CASE.title,
          case_status: FIR402_CASE.status,
          case_description: FIR402_CASE.description,
          generated_at: nowIso,
          generated_by: {
            user_id: actor.id,
            username: actor.username,
            role: actor.role,
          },
          is_synthetic_demo: true,
          synthetic_disclaimer:
            "SYNTHETIC DEMONSTRATION DATA ONLY: Outputs are analytical leads and NEVER establish criminality or guilt.",
          snapshot_sha256: "f".repeat(64),
        },
        case_information: FIR402_CASE,
        executive_summary: {
          case_overview: `Case ${FIR402_CASE.case_code} (${FIR402_CASE.title})`,
          entity_count: FIR402_ENTITIES.length,
          relationship_count: FIR402_RELATIONSHIPS.length,
          evidence_count: FIR402_EVIDENCE.length,
          pending_resolution_count: 1,
          provenance_block_count: 1,
          graph_node_count: FIR402_GRAPH_FULL.node_count,
          graph_projected_edge_count: FIR402_GRAPH_FULL.projected_edge_count,
          graph_community_count: FIR402_GRAPH_FULL.community_count,
          network_density: FIR402_GRAPH_FULL.network_density,
          bridge_entity_labels: ["Bilal Khan"],
          provenance_status: "VERIFIED",
          key_findings: [
            "Persisted case inventory includes 3 entities and 1 evidence artifact.",
          ],
          important_limitations: [
            "Structural centrality scores do not indicate criminality.",
          ],
          unresolved_questions: [
            "1 candidate entity match awaits investigator review.",
          ],
        },
        entity_intelligence: {
          total_count: FIR402_ENTITIES.length,
          included_count: FIR402_ENTITIES.length,
          truncated: false,
          items: FIR402_ENTITIES.map((e) => ({
            entity_id: e.id,
            entity_type: e.entity_type,
            canonical_key: e.canonical_key,
            display_label: e.display_label,
            attributes: e.attributes,
            first_seen_at: e.first_seen_at,
            last_seen_at: e.last_seen_at,
            evidence_codes: ["EVID-01"],
            resolution_status:
              e.display_label === "Arjun Mehta"
                ? "UNRESOLVED (1 pending candidate match)"
                : "NO_CANDIDATE_MATCHES",
            resolution_candidate_count: e.display_label === "Arjun Mehta" ? 1 : 0,
          })),
          resolution_candidates: [
            {
              candidate_id: "cand-1",
              source_entity_id: FIR402_ENTITIES[0]!.id,
              source_entity_label: "Arjun Mehta",
              candidate_entity_id: FIR402_ENTITIES[1]!.id,
              candidate_entity_label: "Bilal Khan",
              entity_type: "PERSON",
              similarity_score: 0.74,
              status: "PENDING_REVIEW",
              explanation: "Candidate alias match requires human review.",
            },
          ],
        },
        relationship_intelligence: {
          observed_total_count: 1,
          observed_included_count: 1,
          observed_truncated: false,
          observed_relationships: [
            {
              observation_id: FIR402_RELATIONSHIPS[0]!.id,
              classification: "DIRECT_OBSERVATION",
              source_entity_id: FIR402_ENTITIES[0]!.id,
              source_label: "Arjun Mehta",
              target_entity_id: FIR402_ENTITIES[1]!.id,
              target_label: "Bilal Khan",
              relation_type: "CDR_CALL",
              direction: "DIRECTED",
              label: "Call observation",
              weight: 0.85,
              occurred_at: "2026-01-18T14:20:00Z",
              evidence_code: "EVID-01",
              source_type: "CDR",
              source_agency: "Synthetic Telecom Unit",
            },
          ],
          aggregated_total_count: 1,
          aggregated_included_count: 1,
          aggregated_truncated: false,
          analytical_aggregated_relationships: [
            {
              classification: "ANALYTICAL_AGGREGATION",
              source_entity_id: FIR402_ENTITIES[0]!.id,
              source_label: "Arjun Mehta",
              target_entity_id: FIR402_ENTITIES[1]!.id,
              target_label: "Bilal Khan",
              observation_count: 1,
              distinct_evidence_count: 1,
              distinct_source_count: 1,
              aggregated_weight: 0.85,
              relation_types: ["CDR_CALL"],
              evidence_codes: ["EVID-01"],
              earliest_at: "2026-01-18T14:20:00Z",
              latest_at: "2026-01-18T14:20:00Z",
            },
          ],
          distinction_note:
            "Observed relationships differ from aggregated Noisy-OR network projections.",
        },
        network_analysis: {
          methodology_note: "Bounded Noisy-OR source-deduplicated ranking.",
          scoring_restraint_notice:
            "Structural centrality scores are analytical prioritization signals and NOT probabilities of criminality or guilt.",
          global_metrics: {
            node_count: 3,
            observation_count: 2,
            projected_edge_count: 2,
            community_count: 1,
            network_density: 0.66,
          },
          top_entities: FIR402_GRAPH_FULL.nodes,
          bridge_nodes: ["Bilal Khan"],
          analyzed_pair_label: "Arjun Mehta <-> Chandan Verma",
          hidden_link_findings: [],
          evidence_evaluation_highlights: null,
        },
        evidence_assessment: {
          total_count: 1,
          included_count: 1,
          truncated: false,
          evaluation_methodology: "Deterministic corroboration & restraint engine.",
          evidence_items: [
            {
              evidence_id: "ev-1",
              evidence_code: "EVID-01",
              source_type: "CDR",
              source_agency: "Synthetic Telecom Unit",
              occurred_at: "2026-01-18T14:20:00Z",
              ingested_at: "2026-01-18T15:00:00Z",
              canonical_sha256: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
              related_entity_labels: ["Arjun Mehta", "Bilal Khan"],
              related_relationship_count: 1,
              provenance_block_index: 1,
              provenance_block_hash: "c".repeat(64),
              provenance_status: "VERIFIED",
            },
          ],
          provenance_verification: {
            status: "VERIFIED",
            verified: true,
            case_block_count: 1,
            total_chain_blocks_checked: 1,
            issue_count: 0,
            issues: [],
            tamper_evident_notice: "SHA-256 hash chain verified across 1 block.",
            honesty_note:
              "PostgreSQL SHA-256 hash chain for tamper-evident provenance; not immutable storage or blockchain.",
          },
        },
        temporal_analysis: {
          status: "COMPUTED",
          unavailable_reason: null,
          earliest_observation_at: "2026-01-18T14:20:00Z",
          latest_observation_at: "2026-02-02T09:10:00Z",
          baseline_start: "2026-01-18T14:20:00Z",
          baseline_end: "2026-01-25T23:45:00Z",
          comparison_start: "2026-01-25T23:45:01Z",
          comparison_end: "2026-02-02T09:10:00Z",
          baseline_node_count: 2,
          baseline_observation_count: 1,
          comparison_node_count: 2,
          comparison_observation_count: 1,
          observed_new_entities: ["Chandan Verma"],
          observed_disappeared_entities: [],
          observed_frequency_changes: [],
          observed_centrality_changes: [],
          observed_community_changes: [],
          continuity_hypotheses: [],
          continuity_hypothesis_disclaimer:
            "Continuity candidates are heuristic hypotheses ONLY and NEVER confirmed identity matches.",
          alerts: [],
        },
        limitations_and_notes: {
          analyst_notes: body.analyst_notes?.trim() || null,
          case_review_notes: null,
          reviewed_at: null,
          missing_evidence_notices: ["All core tables populated."],
          unresolved_matches_notices: ["1 candidate awaits human review."],
          conflicting_or_restraint_notices: ["No contradictions flagged."],
          synthetic_data_disclaimer:
            "SYNTHETIC DEMONSTRATION DATA ONLY.",
          analytical_method_limitations: [
            "Noisy-OR assumes conditional source independence.",
          ],
        },
      },
    };
    generatedReports.unshift(created);
    return HttpResponse.json(created, { status: 201 });
  }),

  http.get("/api/v1/cases/:caseCode/reports/:reportId", ({ params }) => {
    if (params.caseCode === "FIR-999") {
      return HttpResponse.json(
        { error: { code: "CASE_ACCESS_DENIED", message: "Access denied" } },
        { status: 403 },
      );
    }
    const found = generatedReports.find(
      (r) => r.case_code === params.caseCode && r.id === params.reportId,
    );
    if (!found) {
      return HttpResponse.json(
        { error: { code: "NOT_FOUND", message: "Report not found" } },
        { status: 404 },
      );
    }
    return HttpResponse.json(found);
  }),

  http.get("/api/v1/cases/:caseCode/reports/:reportId/export/pdf", ({ params }) => {
    if (forcePdfExportFailure) {
      return HttpResponse.json(
        { error: { code: "EXPORT_FAILED", message: "Simulated PDF rendering failure" } },
        { status: 500 },
      );
    }
    const found = generatedReports.find(
      (r) => r.case_code === params.caseCode && r.id === params.reportId,
    );
    if (!found) {
      return HttpResponse.json(
        { error: { code: "NOT_FOUND", message: "Report not found" } },
        { status: 404 },
      );
    }
    return new HttpResponse(
      new Uint8Array(Buffer.from("%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n")),
      {
        status: 200,
        headers: {
          "Content-Type": "application/pdf",
          "Content-Disposition": `attachment; filename="${found.case_code}_${found.report_code}.pdf"`,
        },
      },
    );
  }),

  http.get("/api/v1/cases/:caseCode/reports/:reportId/export/json", ({ params }) => {
    const found = generatedReports.find(
      (r) => r.case_code === params.caseCode && r.id === params.reportId,
    );
    if (!found) {
      return HttpResponse.json(
        { error: { code: "NOT_FOUND", message: "Report not found" } },
        { status: 404 },
      );
    }
    const bytes = Buffer.from(JSON.stringify(found.document, null, 2));
    return new HttpResponse(new Uint8Array(bytes), {
      status: 200,
      headers: {
        "Content-Type": "application/json",
        "Content-Disposition": `attachment; filename="${found.case_code}_${found.report_code}.json"`,
      },
    });
  }),

  // -------------------------------------------------------------------------
  // Milestone 10: Workflow MSW Handlers
  // -------------------------------------------------------------------------
  http.post("/api/v1/cases/:caseCode/workflow/lifecycle", async ({ params, request }) => {
    if (params.caseCode === "FIR-999") {
      return HttpResponse.json(
        { error: { code: "CASE_ACCESS_DENIED", message: "Forbidden" } },
        { status: 403 },
      );
    }
    const body = (await request.json()) as {
      target_status: CaseLifecycleStatus;
      reason: string;
    };
    const role = activeRoleFromAuth(request);
    if (body.target_status === "CLOSED") {
      return HttpResponse.json(
        { error: { code: "CONFLICT", message: "Closure requires supervisor approval" } },
        { status: 409 },
      );
    }
    const prev = wfLifecycleStatus;
    wfLifecycleStatus = body.target_status;
    wfVersion += 1;
    wfReason = body.reason;
    wfSubmittedBy =
      body.target_status === "UNDER_REVIEW"
        ? role === "SUPERVISOR"
          ? DEMO_SUPERVISOR.username
          : DEMO_ANALYST.username
        : null;
    wfTimeline.unshift({
      id: `tl-${wfTimeline.length + 1}`,
      audit_code: `AUD-WF-${wfTimeline.length + 1}`,
      user_id: role === "SUPERVISOR" ? DEMO_SUPERVISOR.id : DEMO_ANALYST.id,
      actor_username: role === "SUPERVISOR" ? "Supervisor-01" : "Analyst-007",
      case_code_requested: String(params.caseCode),
      action: "CASE_LIFECYCLE_TRANSITION",
      resource: `/api/v1/cases/${String(params.caseCode)}/workflow/lifecycle`,
      query_summary: `Transitioned lifecycle ${prev} -> ${wfLifecycleStatus} (v${wfVersion})`,
      decision: "AUTHORIZED",
      decision_reason: body.reason,
      created_at: new Date().toISOString(),
    });
    return HttpResponse.json({
      case_code: String(params.caseCode),
      previous_status: prev,
      lifecycle_status: wfLifecycleStatus,
      workflow_version: wfVersion,
      reason: body.reason,
      updated_by_username: role === "SUPERVISOR" ? "Supervisor-01" : "Analyst-007",
      updated_at: new Date().toISOString(),
    });
  }),

  http.get("/api/v1/cases/:caseCode/assignments", () => HttpResponse.json(wfAssignments)),

  http.get("/api/v1/cases/:caseCode/assignments/history", () =>
    HttpResponse.json(wfAssignmentHistory),
  ),

  http.get("/api/v1/cases/:caseCode/team/candidates", () => {
    const cands: AssignableUserRead[] = [
      {
        id: DEMO_ANALYST.id,
        username: DEMO_ANALYST.username,
        full_name: DEMO_ANALYST.full_name,
        role: DEMO_ANALYST.role,
        is_active: true,
      },
      {
        id: DEMO_SUPERVISOR.id,
        username: DEMO_SUPERVISOR.username,
        full_name: DEMO_SUPERVISOR.full_name,
        role: DEMO_SUPERVISOR.role,
        is_active: true,
      },
    ];
    return HttpResponse.json(cands);
  }),

  http.post("/api/v1/cases/:caseCode/assignments", async ({ request }) => {
    const body = (await request.json()) as CaseAssignmentCreateRequest;
    const targetUser =
      body.user_id === DEMO_SUPERVISOR.id ? DEMO_SUPERVISOR : DEMO_ANALYST;
    const item: CaseAssignmentRead = {
      id: `assign-${wfAssignments.length + 1}`,
      user_id: targetUser.id,
      case_id: "case-402",
      access_level: body.access_level,
      granted_by: DEMO_SUPERVISOR.id,
      granted_at: new Date().toISOString(),
      expires_at: null,
      target_username: targetUser.username,
      target_full_name: targetUser.full_name,
      target_role: targetUser.role,
      target_is_active: true,
      granted_by_username: "Supervisor-01",
    };
    const idx = wfAssignments.findIndex((a) => a.user_id === targetUser.id);
    if (idx >= 0) wfAssignments[idx] = item;
    else wfAssignments.push(item);
    wfAssignmentHistory.unshift({
      id: `hist-${wfAssignmentHistory.length + 1}`,
      case_id: "case-402",
      target_user_id: targetUser.id,
      target_username: targetUser.username,
      action: idx >= 0 ? "UPDATED" : "ASSIGNED",
      access_level: body.access_level,
      actor_user_id: DEMO_SUPERVISOR.id,
      actor_username: "Supervisor-01",
      reason: body.reason ?? null,
      created_at: new Date().toISOString(),
    });
    return HttpResponse.json(item, { status: 201 });
  }),

  http.delete("/api/v1/cases/:caseCode/assignments/:userId", ({ params, request }) => {
    const idx = wfAssignments.findIndex((a) => a.user_id === params.userId);
    const removed = idx >= 0 ? wfAssignments.splice(idx, 1)[0]! : null;
    const reason = new URL(request.url).searchParams.get("reason") || "Revoked";
    wfAssignmentHistory.unshift({
      id: `hist-${wfAssignmentHistory.length + 1}`,
      case_id: "case-402",
      target_user_id: String(params.userId),
      target_username: removed?.target_username ?? String(params.userId),
      action: "REVOKED",
      access_level: removed?.access_level ?? "ANALYZE",
      actor_user_id: DEMO_SUPERVISOR.id,
      actor_username: "Supervisor-01",
      reason,
      created_at: new Date().toISOString(),
    });
    return new HttpResponse(null, { status: 204 });
  }),

  http.get("/api/v1/cases/:caseCode/workflow/tasks", ({ request }) => {
    const url = new URL(request.url);
    const status = url.searchParams.get("status");
    const priority = url.searchParams.get("priority");
    const filtered = wfTasks.filter(
      (t) => (!status || t.status === status) && (!priority || t.priority === priority),
    );
    return HttpResponse.json(filtered);
  }),

  http.post("/api/v1/cases/:caseCode/workflow/tasks", async ({ params, request }) => {
    if (wfLifecycleStatus === "CLOSED") {
      return HttpResponse.json(
        { error: { code: "CONFLICT", message: "Case is CLOSED" } },
        { status: 409 },
      );
    }
    const body = (await request.json()) as TaskCreateRequest;
    const role = activeRoleFromAuth(request);
    const created: InvestigationTaskRead = {
      id: `task-${wfTasks.length + 1}`,
      task_code: `TSK-000${wfTasks.length + 1}`,
      case_id: "case-402",
      case_code: String(params.caseCode),
      title: body.title,
      description: body.description ?? null,
      assigned_to_user_id: body.assigned_to_user_id ?? null,
      assigned_to_username: body.assigned_to_user_id ? "Analyst-007" : null,
      created_by_user_id: role === "SUPERVISOR" ? DEMO_SUPERVISOR.id : DEMO_ANALYST.id,
      created_by_username: role === "SUPERVISOR" ? "Supervisor-01" : "Analyst-007",
      priority: body.priority,
      status: "OPEN",
      due_at: body.due_at ?? null,
      is_overdue: Boolean(body.due_at && new Date(body.due_at).getTime() < Date.now()),
      completion_notes: null,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
      completed_at: null,
    };
    wfTasks.unshift(created);
    wfTimeline.unshift({
      id: `tl-${wfTimeline.length + 1}`,
      audit_code: `AUD-WF-${wfTimeline.length + 1}`,
      user_id: DEMO_ANALYST.id,
      actor_username: "Analyst-007",
      case_code_requested: String(params.caseCode),
      action: "TASK_CREATE",
      resource: `/api/v1/cases/${String(params.caseCode)}/workflow/tasks/${created.id}`,
      query_summary: `Created task '${created.task_code}' (${created.priority})`,
      decision: "AUTHORIZED",
      decision_reason: created.title,
      created_at: new Date().toISOString(),
    });
    return HttpResponse.json(created, { status: 201 });
  }),

  http.patch("/api/v1/cases/:caseCode/workflow/tasks/:taskId", async ({ params, request }) => {
    const body = (await request.json()) as TaskUpdateRequest;
    const t = wfTasks.find((item) => item.id === params.taskId);
    if (!t) {
      return HttpResponse.json(
        { error: { code: "NOT_FOUND", message: "Task not found" } },
        { status: 404 },
      );
    }
    if (body.status) t.status = body.status;
    if (body.priority) t.priority = body.priority;
    if (body.completion_notes) t.completion_notes = body.completion_notes;
    if (body.status === "COMPLETED") {
      t.is_overdue = false;
      t.completed_at = new Date().toISOString();
    }
    wfTimeline.unshift({
      id: `tl-${wfTimeline.length + 1}`,
      audit_code: `AUD-WF-${wfTimeline.length + 1}`,
      user_id: DEMO_ANALYST.id,
      actor_username: "Analyst-007",
      case_code_requested: String(params.caseCode),
      action: body.status === "COMPLETED" ? "TASK_COMPLETE" : "TASK_UPDATE",
      resource: `/api/v1/cases/${String(params.caseCode)}/workflow/tasks/${t.id}`,
      query_summary: `Updated '${t.task_code}' -> ${t.status}`,
      decision: "AUTHORIZED",
      decision_reason: t.completion_notes ?? "Updated",
      created_at: new Date().toISOString(),
    });
    return HttpResponse.json(t);
  }),

  http.get("/api/v1/cases/:caseCode/workflow/evidence-reviews", () =>
    HttpResponse.json(
      FIR402_EVIDENCE.map((ev) => {
        const reviews = wfEvidenceReviews.filter((r) => r.evidence_id === ev.id);
        return {
          evidence: ev,
          provenance_block_index: 1,
          provenance_block_hash: "c".repeat(64),
          current_review_status: reviews[0]?.review_status ?? "PENDING_REVIEW",
          review_count: reviews.length,
          reviews,
          epistemic_notice:
            "Analyst annotations are stored separately from immutable observed evidence.",
        };
      }),
    ),
  ),

  http.post(
    "/api/v1/cases/:caseCode/workflow/evidence-reviews/:evidenceCode",
    async ({ params, request }) => {
      const ev = FIR402_EVIDENCE.find((e) => e.evidence_code === params.evidenceCode);
      if (!ev) {
        return HttpResponse.json(
          { error: { code: "NOT_FOUND", message: "Evidence not found" } },
          { status: 404 },
        );
      }
      const body = (await request.json()) as EvidenceReviewCreateRequest;
      const role = activeRoleFromAuth(request);
      const created: EvidenceReviewItemRead = {
        id: `evr-${wfEvidenceReviews.length + 1}`,
        case_id: "case-402",
        evidence_id: ev.id,
        reviewer_user_id: role === "SUPERVISOR" ? DEMO_SUPERVISOR.id : DEMO_ANALYST.id,
        reviewer_username: role === "SUPERVISOR" ? "Supervisor-01" : "Analyst-007",
        reviewer_role: role,
        review_status: body.review_status,
        annotation: body.annotation,
        decision_summary: body.decision_summary ?? null,
        created_at: new Date().toISOString(),
      };
      wfEvidenceReviews.unshift(created);
      return HttpResponse.json(created, { status: 201 });
    },
  ),

  http.get("/api/v1/cases/:caseCode/workflow/readiness", ({ params, request }) => {
    const role = activeRoleFromAuth(request);
    const openTasks = wfTasks.filter(
      (t) => t.status === "OPEN" || t.status === "IN_PROGRESS",
    ).length;
    const blockedTasks = wfTasks.filter((t) => t.status === "BLOCKED").length;
    const pendingEv =
      wfEvidenceReviews.length === 0 ? FIR402_EVIDENCE.length : 0;
    const unresolvedRes = 1;
    const latestReport = generatedReports[0] ?? null;

    const mandatoryBlockers = [];
    if (blockedTasks > 0) {
      mandatoryBlockers.push({
        code: "BLOCKED_TASKS",
        severity: "MANDATORY_BLOCKER",
        title: "Blocked tasks present",
        detail: `${blockedTasks} blocked task(s) must be resolved.`,
      });
    }
    if (!latestReport) {
      mandatoryBlockers.push({
        code: "NO_FROZEN_REPORT",
        severity: "MANDATORY_BLOCKER",
        title: "Missing frozen report",
        detail: "At least one Milestone 9 report is required.",
      });
    }

    const overridableBlockers = [];
    if (openTasks > 0) {
      overridableBlockers.push({
        code: "OPEN_TASKS",
        severity: "OVERRIDABLE_BLOCKER",
        title: "Open tasks remain",
        detail: `${openTasks} open task(s) remain.`,
      });
    }
    if (pendingEv > 0) {
      overridableBlockers.push({
        code: "PENDING_EVIDENCE_REVIEWS",
        severity: "OVERRIDABLE_BLOCKER",
        title: "Pending evidence reviews",
        detail: `${pendingEv} evidence item(s) await review.`,
      });
    }
    if (unresolvedRes > 0) {
      overridableBlockers.push({
        code: "UNRESOLVED_ENTITY_CANDIDATES",
        severity: "OVERRIDABLE_BLOCKER",
        title: "Unresolved entity candidates",
        detail: `${unresolvedRes} entity resolution candidate(s) remain PENDING_REVIEW.`,
      });
    }

    return HttpResponse.json({
      case_code: String(params.caseCode),
      lifecycle_status: wfLifecycleStatus,
      workflow_version: wfVersion,
      submitted_for_review_by_username: wfSubmittedBy,
      submitted_for_review_at: wfSubmittedBy ? new Date().toISOString() : null,
      open_tasks_count: openTasks,
      blocked_tasks_count: blockedTasks,
      overdue_tasks_count: wfTasks.filter((t) => t.is_overdue).length,
      completed_tasks_count: wfTasks.filter((t) => t.status === "COMPLETED").length,
      pending_evidence_reviews_count: pendingEv,
      requires_further_investigation_count: 0,
      total_evidence_count: FIR402_EVIDENCE.length,
      unresolved_entity_candidates_count: unresolvedRes,
      reports_count: generatedReports.length,
      latest_report_code: latestReport?.report_code ?? null,
      latest_report_provenance_status: latestReport?.provenance_status ?? null,
      live_provenance_status: "VERIFIED",
      mandatory_blockers: mandatoryBlockers,
      overridable_blockers: overridableBlockers,
      is_ready_without_exception:
        mandatoryBlockers.length === 0 && overridableBlockers.length === 0,
      can_close_with_exception: mandatoryBlockers.length === 0,
      readiness_digest: "a".repeat(64),
      warnings: [...mandatoryBlockers, ...overridableBlockers].map((b) => b.detail),
      can_supervisor_review: role === "SUPERVISOR" && wfLifecycleStatus === "UNDER_REVIEW",
    });
  }),

  http.get("/api/v1/cases/:caseCode/workflow/supervisor-reviews", () =>
    HttpResponse.json(wfSupervisorReviews),
  ),

  http.post("/api/v1/cases/:caseCode/workflow/supervisor-review", async ({ params, request }) => {
    const role = activeRoleFromAuth(request);
    if (role !== "SUPERVISOR") {
      return HttpResponse.json(
        { error: { code: "CASE_ACCESS_DENIED", message: "Supervisor required" } },
        { status: 403 },
      );
    }
    const body = (await request.json()) as SupervisorReviewCreateRequest;
    const blockedTasks = wfTasks.filter((t) => t.status === "BLOCKED").length;
    if (
      body.decision === "APPROVED_FOR_CLOSURE" &&
      (blockedTasks > 0 || generatedReports.length === 0)
    ) {
      return HttpResponse.json(
        {
          error: {
            code: "CLOSURE_READINESS_BLOCKED",
            message: "Mandatory closure blocker(s) prevent approval.",
          },
        },
        { status: 409 },
      );
    }
    const hasOverridable = true;
    let exceptionApproved = false;
    let exceptionJustification: string | null = null;
    const overriddenBlockers: string[] = [];
    if (body.decision === "APPROVED_FOR_CLOSURE" && hasOverridable) {
      if (!body.allow_readiness_exception) {
        return HttpResponse.json(
          {
            error: {
              code: "CLOSURE_READINESS_BLOCKED",
              message: "Overridable readiness blockers require documented exception.",
            },
          },
          { status: 409 },
        );
      }
      const cleaned = (body.exception_justification ?? "").trim();
      if (cleaned.length < 15) {
        return HttpResponse.json(
          {
            error: {
              code: "INVALID_WORKFLOW_INPUT",
              message: "Exception justification must be at least 15 characters.",
            },
          },
          { status: 422 },
        );
      }
      exceptionApproved = true;
      exceptionJustification = cleaned;
      overriddenBlockers.push("UNRESOLVED_ENTITY_CANDIDATES");
    }

    wfLifecycleStatus =
      body.decision === "APPROVED_FOR_CLOSURE" ? "CLOSED" : "ACTIVE";
    wfClosureDecision = body.decision;
    wfVersion += 1;
    const item: CaseSupervisorReviewRead = {
      id: `sr-${wfSupervisorReviews.length + 1}`,
      case_id: "case-402",
      reviewer_user_id: DEMO_SUPERVISOR.id,
      reviewer_username: "Supervisor-01",
      submitted_by_user_id: DEMO_ANALYST.id,
      decision: body.decision,
      notes: body.notes,
      exception_approved: exceptionApproved,
      exception_justification: exceptionJustification,
      overridden_blockers: overriddenBlockers,
      readiness_digest: "a".repeat(64),
      readiness_snapshot: {},
      created_at: new Date().toISOString(),
    };
    wfSupervisorReviews.unshift(item);
    wfTimeline.unshift({
      id: `tl-${wfTimeline.length + 1}`,
      audit_code: `AUD-WF-${wfTimeline.length + 1}`,
      user_id: DEMO_SUPERVISOR.id,
      actor_username: "Supervisor-01",
      case_code_requested: String(params.caseCode),
      action: "SUPERVISOR_DECISION",
      resource: `/api/v1/cases/${String(params.caseCode)}/workflow/supervisor-review`,
      query_summary: `Supervisor decision ${body.decision} -> ${wfLifecycleStatus}`,
      decision: "AUTHORIZED",
      decision_reason: body.notes,
      created_at: new Date().toISOString(),
    });
    return HttpResponse.json(item, { status: 201 });
  }),

  http.get("/api/v1/cases/:caseCode/workflow/activity", ({ params, request }) => {
    const url = new URL(request.url);
    const action = url.searchParams.get("action") ?? "";
    const filtered = wfTimeline.filter((t) => !action || t.action.includes(action));
    return HttpResponse.json({
      case_code: String(params.caseCode),
      total: filtered.length,
      limit: 15,
      offset: 0,
      items: filtered.slice(0, 15),
    });
  }),

  http.get("/api/v1/cases/:caseCode/workflow/handover", ({ params, request }) => {
    const url = new URL(request.url);
    const notes = url.searchParams.get("analyst_notes") ?? null;
    return HttpResponse.json({
      handover_schema_version: "1.0",
      case_code: String(params.caseCode),
      case_title: FIR402_CASE.title,
      case_description: FIR402_CASE.description,
      lifecycle_status: wfLifecycleStatus,
      workflow_version: wfVersion,
      generated_at: new Date().toISOString(),
      author_username: "Analyst-007",
      author_role: "ANALYST",
      is_synthetic_demo: true,
      team_members: wfAssignments.map((a) => ({
        username: a.target_username,
        full_name: a.target_full_name,
        role: a.target_role,
        access_level: a.access_level,
      })),
      task_summary: { total: wfTasks.length },
      open_tasks: wfTasks.filter((t) => t.status !== "COMPLETED"),
      completed_tasks: wfTasks.filter((t) => t.status === "COMPLETED"),
      evidence_review_summary: { total: FIR402_EVIDENCE.length },
      unresolved_entity_candidates_count: 1,
      graph_findings_summary: { node_count: 3 },
      latest_report_reference: null,
      provenance_status: "VERIFIED",
      recent_activity: wfTimeline.slice(0, 10),
      outstanding_questions: ["1 candidate match pending review."],
      missing_information_notices: [],
      analyst_handover_notes: notes,
      restraint_and_completeness_notice:
        "Task completion does NOT establish case completeness or culpability.",
    });
  }),

  http.get("/api/v1/cases/:caseCode/workflow/handover/export/:fmt", ({ params }) => {
    const fmt = String(params.fmt);
    const body =
      fmt === "pdf"
        ? "%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
        : JSON.stringify({ case_code: params.caseCode, lifecycle_status: wfLifecycleStatus });
    return new HttpResponse(new Uint8Array(Buffer.from(body)), {
      status: 200,
      headers: {
        "Content-Type": fmt === "pdf" ? "application/pdf" : "application/json",
        "Content-Disposition": `attachment; filename="${String(params.caseCode)}_handover_v${wfVersion}.${fmt}"`,
      },
    });
  }),
];

export const server = setupServer(...handlers);
