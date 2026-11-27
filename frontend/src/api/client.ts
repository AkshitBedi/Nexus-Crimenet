import { useAuthStore } from "@/store/authStore";
import type {
  ApiErrorEnvelope,
  AssignableUserRead,
  AuditDecision,
  AuditLogRead,
  CaseActivityTimelineResponse,
  CaseAssignmentCreateRequest,
  CaseAssignmentHistoryRead,
  CaseAssignmentRead,
  CaseHandoverSummary,
  CaseLifecycleTransitionRequest,
  CaseLifecycleTransitionResponse,
  CaseRead,
  CaseSupervisorReviewRead,
  ClosureReadinessSchema,
  EntityNetworkMetricsResponse,
  EntityRead,
  EntityResolutionCandidateRead,
  EntityType,
  EvidenceEvaluationResponse,
  EvidenceRecordRead,
  EvidenceReviewCreateRequest,
  EvidenceReviewItemRead,
  EvidenceReviewQueueEntry,
  EvidenceVerificationResponse,
  HealthResponse,
  HiddenLinkDiscoveryResponse,
  IngestionBatchRequest,
  IngestionBatchResponse,
  InvestigationReportGenerateRequest,
  InvestigationReportRead,
  InvestigationReportSummary,
  InvestigationTaskRead,
  RelationshipRead,
  RelationshipType,
  ResolutionCandidateStatus,
  SupervisorReviewCreateRequest,
  TaskCreateRequest,
  TaskPriority,
  TaskStatus,
  TaskUpdateRequest,
  TemporalContinuityAnalysisResponse,
  TemporalGraphResponse,
  TokenResponse,
  UserRead,
} from "@/types/api";

const API_BASE =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") ?? "/api/v1";

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function requestJson<T>(
  path: string,
  options: RequestInit & { skipAuth?: boolean } = {},
): Promise<T> {
  const { skipAuth = false, headers: customHeaders, signal, ...rest } = options;
  const headers = new Headers(customHeaders);
  headers.set("Accept", "application/json");

  if (!skipAuth) {
    const token = useAuthStore.getState().accessToken;
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
  }

  if (rest.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const isJsdom =
    typeof navigator !== "undefined" && navigator.userAgent.includes("jsdom");
  const fetchInit: RequestInit = {
    ...rest,
    headers,
    ...(signal && !isJsdom ? { signal } : {}),
  };

  const response = await fetch(`${API_BASE}${path}`, fetchInit);

  if (!response.ok) {
    let errCode = `HTTP_${response.status}`;
    let errMsg = `Request failed with status ${response.status}`;
    let details: unknown = undefined;

    try {
      const parsed = (await response.json()) as Partial<ApiErrorEnvelope>;
      if (parsed.error) {
        errCode = parsed.error.code || errCode;
        errMsg = parsed.error.message || errMsg;
        details = parsed.error.details;
      }
    } catch {
      // ignore non-JSON error body
    }

    if (response.status === 401 && !skipAuth) {
      useAuthStore.getState().clearSession();
    }

    throw new ApiClientError(response.status, errCode, errMsg, details);
  }

  return (await response.json()) as T;
}

function qs(
  params: Record<
    string,
    string | number | boolean | readonly string[] | undefined
  >,
): string {
  const search = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === "") continue;
    if (Array.isArray(v)) {
      for (const item of v) {
        if (item) search.append(k, String(item));
      }
    } else {
      search.set(k, String(v));
    }
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : "";
}

export function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/health", { signal, skipAuth: true });
}

export function fetchReadiness(signal?: AbortSignal): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/ready", { signal, skipAuth: true });
}

export function login(username: string, password: string): Promise<TokenResponse> {
  return requestJson<TokenResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
    skipAuth: true,
  });
}

export function logout(): Promise<{ message: string }> {
  return requestJson<{ message: string }>("/auth/logout", { method: "POST" });
}

export function fetchMe(signal?: AbortSignal): Promise<UserRead> {
  return requestJson<UserRead>("/auth/me", { signal });
}

export function fetchAssignedCases(signal?: AbortSignal): Promise<CaseRead[]> {
  return requestJson<CaseRead[]>("/cases", { signal });
}

export function fetchCaseDetail(caseCode: string, signal?: AbortSignal): Promise<CaseRead> {
  return requestJson<CaseRead>(`/cases/${encodeURIComponent(caseCode)}`, { signal });
}

export function fetchCaseEntities(
  caseCode: string,
  params: { q?: string; entity_type?: string; limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<EntityRead[]> {
  return requestJson<EntityRead[]>(
    `/cases/${encodeURIComponent(caseCode)}/entities${qs(params)}`,
    { signal },
  );
}

export function fetchCaseRelationships(
  caseCode: string,
  params: { limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<RelationshipRead[]> {
  return requestJson<RelationshipRead[]>(
    `/cases/${encodeURIComponent(caseCode)}/relationships${qs(params)}`,
    { signal },
  );
}

export function fetchTemporalGraph(
  caseCode: string,
  params: {
    start_at?: string;
    end_at?: string;
    entity_types?: EntityType[];
    relation_types?: RelationshipType[];
    include_isolated?: boolean;
  } = {},
  signal?: AbortSignal,
): Promise<TemporalGraphResponse> {
  return requestJson<TemporalGraphResponse>(
    `/cases/${encodeURIComponent(caseCode)}/graph${qs(params)}`,
    { signal },
  );
}

export function fetchEntityMetrics(
  caseCode: string,
  entityId: string,
  params: { start_at?: string; end_at?: string } = {},
  signal?: AbortSignal,
): Promise<EntityNetworkMetricsResponse> {
  return requestJson<EntityNetworkMetricsResponse>(
    `/cases/${encodeURIComponent(caseCode)}/entities/${encodeURIComponent(entityId)}/network-metrics${qs(params)}`,
    { signal },
  );
}

export function discoverHiddenLinks(
  caseCode: string,
  params: {
    source_entity_id: string;
    target_entity_id: string;
    max_hops?: number;
    max_paths?: number;
    start_at?: string;
    end_at?: string;
  },
  signal?: AbortSignal,
): Promise<HiddenLinkDiscoveryResponse> {
  return requestJson<HiddenLinkDiscoveryResponse>(
    `/cases/${encodeURIComponent(caseCode)}/analysis/hidden-links${qs(params)}`,
    { signal },
  );
}

export function evaluateEvidence(
  caseCode: string,
  params: {
    source_entity_id: string;
    target_entity_id: string;
    max_hops?: number;
    start_at?: string;
    end_at?: string;
  },
  signal?: AbortSignal,
): Promise<EvidenceEvaluationResponse> {
  return requestJson<EvidenceEvaluationResponse>(
    `/cases/${encodeURIComponent(caseCode)}/analysis/evidence-evaluation${qs(params)}`,
    { signal },
  );
}

export function fetchTemporalContinuity(
  caseCode: string,
  params: {
    baseline_start: string;
    baseline_end: string;
    comparison_start: string;
    comparison_end: string;
    min_jaccard?: number;
  },
  signal?: AbortSignal,
): Promise<TemporalContinuityAnalysisResponse> {
  return requestJson<TemporalContinuityAnalysisResponse>(
    `/cases/${encodeURIComponent(caseCode)}/analysis/continuity${qs(params)}`,
    { signal },
  );
}

export function fetchResolutionCandidates(
  caseCode: string,
  signal?: AbortSignal,
): Promise<EntityResolutionCandidateRead[]> {
  return requestJson<EntityResolutionCandidateRead[]>(
    `/cases/${encodeURIComponent(caseCode)}/entity-resolution/candidates`,
    { signal },
  );
}

export function reviewResolutionCandidate(
  caseCode: string,
  candidateId: string,
  status: ResolutionCandidateStatus,
): Promise<EntityResolutionCandidateRead> {
  return requestJson<EntityResolutionCandidateRead>(
    `/cases/${encodeURIComponent(caseCode)}/entity-resolution/candidates/${encodeURIComponent(candidateId)}`,
    {
      method: "PATCH",
      body: JSON.stringify({ status }),
    },
  );
}

export function fetchCaseEvidenceList(
  caseCode: string,
  signal?: AbortSignal,
): Promise<EvidenceRecordRead[]> {
  return requestJson<EvidenceRecordRead[]>(
    `/cases/${encodeURIComponent(caseCode)}/evidence`,
    { signal },
  );
}

export function fetchEvidenceDetail(
  caseCode: string,
  evidenceCode: string,
  signal?: AbortSignal,
): Promise<EvidenceRecordRead> {
  return requestJson<EvidenceRecordRead>(
    `/cases/${encodeURIComponent(caseCode)}/evidence/${encodeURIComponent(evidenceCode)}`,
    { signal },
  );
}

export function verifyEvidenceProvenance(
  caseCode: string,
  evidenceCode: string,
  simulateTamper = false,
): Promise<EvidenceVerificationResponse> {
  return requestJson<EvidenceVerificationResponse>(
    `/cases/${encodeURIComponent(caseCode)}/evidence/${encodeURIComponent(evidenceCode)}/verify`,
    {
      method: "POST",
      body: JSON.stringify({ simulate_tamper: simulateTamper, verify_full_chain: true }),
    },
  );
}

export function fetchCaseAuditLogs(
  caseCode: string,
  signal?: AbortSignal,
): Promise<AuditLogRead[]> {
  return requestJson<AuditLogRead[]>(
    `/cases/${encodeURIComponent(caseCode)}/audit`,
    { signal },
  );
}

export function ingestSyntheticRecords(
  caseCode: string,
  payload: IngestionBatchRequest,
): Promise<IngestionBatchResponse> {
  return requestJson<IngestionBatchResponse>(
    `/cases/${encodeURIComponent(caseCode)}/ingestion/records`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function listCaseReports(
  caseCode: string,
  signal?: AbortSignal,
): Promise<InvestigationReportSummary[]> {
  return requestJson<InvestigationReportSummary[]>(
    `/cases/${encodeURIComponent(caseCode)}/reports`,
    { signal },
  );
}

export function generateCaseReport(
  caseCode: string,
  payload: InvestigationReportGenerateRequest = {},
): Promise<InvestigationReportRead> {
  return requestJson<InvestigationReportRead>(
    `/cases/${encodeURIComponent(caseCode)}/reports`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function fetchCaseReport(
  caseCode: string,
  reportId: string,
  signal?: AbortSignal,
): Promise<InvestigationReportRead> {
  return requestJson<InvestigationReportRead>(
    `/cases/${encodeURIComponent(caseCode)}/reports/${encodeURIComponent(reportId)}`,
    { signal },
  );
}

export async function downloadCaseReportExport(
  caseCode: string,
  reportId: string,
  format: "pdf" | "json",
): Promise<{ blob: Blob; filename: string }> {
  const headers = new Headers();
  headers.set("Accept", format === "pdf" ? "application/pdf" : "application/json");
  const token = useAuthStore.getState().accessToken;
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(
    `${API_BASE}/cases/${encodeURIComponent(caseCode)}/reports/${encodeURIComponent(reportId)}/export/${format}`,
    { method: "GET", headers },
  );

  if (!response.ok) {
    let errCode = `HTTP_${response.status}`;
    let errMsg = `Export failed with status ${response.status}`;
    let details: unknown = undefined;
    try {
      const parsed = (await response.json()) as Partial<ApiErrorEnvelope>;
      if (parsed.error) {
        errCode = parsed.error.code || errCode;
        errMsg = parsed.error.message || errMsg;
        details = parsed.error.details;
      }
    } catch {
      // ignore non-JSON body
    }
    if (response.status === 401) {
      useAuthStore.getState().clearSession();
    }
    throw new ApiClientError(response.status, errCode, errMsg, details);
  }

  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename="([^"]+)"/i.exec(disposition);
  const fallback = `${caseCode.replace(/[^A-Za-z0-9_.-]+/g, "_")}_report.${format}`;
  const filename = match?.[1] || fallback;
  const blob = await response.blob();
  return { blob, filename };
}

// ---------------------------------------------------------------------------
// Milestone 10: Case Workflow, Team Assignments, Tasks, Reviews, Timeline, Handover
// ---------------------------------------------------------------------------

export function transitionCaseLifecycle(
  caseCode: string,
  payload: CaseLifecycleTransitionRequest,
): Promise<CaseLifecycleTransitionResponse> {
  return requestJson<CaseLifecycleTransitionResponse>(
    `/cases/${encodeURIComponent(caseCode)}/workflow/lifecycle`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export function fetchCaseAssignments(
  caseCode: string,
  signal?: AbortSignal,
): Promise<CaseAssignmentRead[]> {
  return requestJson<CaseAssignmentRead[]>(
    `/cases/${encodeURIComponent(caseCode)}/assignments`,
    { signal },
  );
}

export function fetchAssignmentHistory(
  caseCode: string,
  signal?: AbortSignal,
): Promise<CaseAssignmentHistoryRead[]> {
  return requestJson<CaseAssignmentHistoryRead[]>(
    `/cases/${encodeURIComponent(caseCode)}/assignments/history`,
    { signal },
  );
}

export function fetchAssignableCandidates(
  caseCode: string,
  signal?: AbortSignal,
): Promise<AssignableUserRead[]> {
  return requestJson<AssignableUserRead[]>(
    `/cases/${encodeURIComponent(caseCode)}/team/candidates`,
    { signal },
  );
}

export function assignCaseTeamMember(
  caseCode: string,
  payload: CaseAssignmentCreateRequest,
): Promise<CaseAssignmentRead> {
  return requestJson<CaseAssignmentRead>(
    `/cases/${encodeURIComponent(caseCode)}/assignments`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export async function revokeCaseTeamMember(
  caseCode: string,
  userId: string,
  reason?: string,
): Promise<void> {
  const headers = new Headers();
  const token = useAuthStore.getState().accessToken;
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const query = qs({ reason });
  const response = await fetch(
    `${API_BASE}/cases/${encodeURIComponent(caseCode)}/assignments/${encodeURIComponent(userId)}${query}`,
    { method: "DELETE", headers },
  );
  if (!response.ok) {
    let errCode = `HTTP_${response.status}`;
    let errMsg = `Revoke failed with status ${response.status}`;
    try {
      const parsed = (await response.json()) as Partial<ApiErrorEnvelope>;
      if (parsed.error) {
        errCode = parsed.error.code || errCode;
        errMsg = parsed.error.message || errMsg;
      }
    } catch {
      // ignore non-JSON body
    }
    if (response.status === 401) {
      useAuthStore.getState().clearSession();
    }
    throw new ApiClientError(response.status, errCode, errMsg);
  }
}

export function fetchWorkflowTasks(
  caseCode: string,
  params: {
    status?: TaskStatus;
    priority?: TaskPriority;
    assigned_to_user_id?: string;
    overdue_only?: boolean;
  } = {},
  signal?: AbortSignal,
): Promise<InvestigationTaskRead[]> {
  return requestJson<InvestigationTaskRead[]>(
    `/cases/${encodeURIComponent(caseCode)}/workflow/tasks${qs(params)}`,
    { signal },
  );
}

export function createWorkflowTask(
  caseCode: string,
  payload: TaskCreateRequest,
): Promise<InvestigationTaskRead> {
  return requestJson<InvestigationTaskRead>(
    `/cases/${encodeURIComponent(caseCode)}/workflow/tasks`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export function updateWorkflowTask(
  caseCode: string,
  taskId: string,
  payload: TaskUpdateRequest,
): Promise<InvestigationTaskRead> {
  return requestJson<InvestigationTaskRead>(
    `/cases/${encodeURIComponent(caseCode)}/workflow/tasks/${encodeURIComponent(taskId)}`,
    { method: "PATCH", body: JSON.stringify(payload) },
  );
}

export function fetchEvidenceReviewQueue(
  caseCode: string,
  signal?: AbortSignal,
): Promise<EvidenceReviewQueueEntry[]> {
  return requestJson<EvidenceReviewQueueEntry[]>(
    `/cases/${encodeURIComponent(caseCode)}/workflow/evidence-reviews`,
    { signal },
  );
}

export function addEvidenceReview(
  caseCode: string,
  evidenceCode: string,
  payload: EvidenceReviewCreateRequest,
): Promise<EvidenceReviewItemRead> {
  return requestJson<EvidenceReviewItemRead>(
    `/cases/${encodeURIComponent(caseCode)}/workflow/evidence-reviews/${encodeURIComponent(evidenceCode)}`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export function fetchClosureReadiness(
  caseCode: string,
  signal?: AbortSignal,
): Promise<ClosureReadinessSchema> {
  return requestJson<ClosureReadinessSchema>(
    `/cases/${encodeURIComponent(caseCode)}/workflow/readiness`,
    { signal },
  );
}

export function fetchSupervisorReviews(
  caseCode: string,
  signal?: AbortSignal,
): Promise<CaseSupervisorReviewRead[]> {
  return requestJson<CaseSupervisorReviewRead[]>(
    `/cases/${encodeURIComponent(caseCode)}/workflow/supervisor-reviews`,
    { signal },
  );
}

export function submitSupervisorReview(
  caseCode: string,
  payload: SupervisorReviewCreateRequest,
): Promise<CaseSupervisorReviewRead> {
  return requestJson<CaseSupervisorReviewRead>(
    `/cases/${encodeURIComponent(caseCode)}/workflow/supervisor-review`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export function fetchWorkflowActivity(
  caseCode: string,
  params: {
    action?: string;
    decision?: AuditDecision;
    start_at?: string;
    end_at?: string;
    limit?: number;
    offset?: number;
  } = {},
  signal?: AbortSignal,
): Promise<CaseActivityTimelineResponse> {
  return requestJson<CaseActivityTimelineResponse>(
    `/cases/${encodeURIComponent(caseCode)}/workflow/activity${qs(params)}`,
    { signal },
  );
}

export function fetchCaseHandover(
  caseCode: string,
  analystNotes?: string,
  signal?: AbortSignal,
): Promise<CaseHandoverSummary> {
  return requestJson<CaseHandoverSummary>(
    `/cases/${encodeURIComponent(caseCode)}/workflow/handover${qs({ analyst_notes: analystNotes || undefined })}`,
    { signal },
  );
}

export async function downloadCaseHandoverExport(
  caseCode: string,
  format: "pdf" | "json",
  analystNotes?: string,
): Promise<{ blob: Blob; filename: string }> {
  const headers = new Headers();
  headers.set("Accept", format === "pdf" ? "application/pdf" : "application/json");
  const token = useAuthStore.getState().accessToken;
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const query = qs({ analyst_notes: analystNotes || undefined });
  const response = await fetch(
    `${API_BASE}/cases/${encodeURIComponent(caseCode)}/workflow/handover/export/${format}${query}`,
    { method: "GET", headers },
  );
  if (!response.ok) {
    throw new ApiClientError(response.status, `HTTP_${response.status}`, `Handover export failed (${response.status})`);
  }
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename="([^"]+)"/i.exec(disposition);
  const fallback = `${caseCode.replace(/[^A-Za-z0-9_.-]+/g, "_")}_handover.${format}`;
  return { blob: await response.blob(), filename: match?.[1] || fallback };
}
