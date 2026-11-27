import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Download,
  FileJson,
  FileSearch,
  Lock,
  Plus,
  ShieldAlert,
  ShieldCheck,
  UserMinus,
  UserPlus,
  Users,
} from "lucide-react";
import { useOutletContext } from "react-router-dom";

import {
  addEvidenceReview,
  assignCaseTeamMember,
  createWorkflowTask,
  downloadCaseHandoverExport,
  fetchAssignableCandidates,
  fetchAssignmentHistory,
  fetchCaseAssignments,
  fetchCaseHandover,
  fetchClosureReadiness,
  fetchEvidenceReviewQueue,
  fetchSupervisorReviews,
  fetchWorkflowActivity,
  fetchWorkflowTasks,
  revokeCaseTeamMember,
  submitSupervisorReview,
  transitionCaseLifecycle,
  updateWorkflowTask,
} from "@/api/client";
import type { WorkspaceOutletContext } from "@/components/layout/AppShell";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmationPanel } from "@/components/ui/dialog";
import { EmptyState, LoadingState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { MetadataGrid } from "@/components/ui/metadata-row";
import { PageHeader } from "@/components/ui/page-header";
import { Pagination } from "@/components/ui/pagination";
import { SectionHeading } from "@/components/ui/section-heading";
import { Select } from "@/components/ui/select";
import { extractErrorInfo } from "@/hooks/useCaseContext";
import { useAuthStore } from "@/store/authStore";
import type {
  AccessLevel,
  AuditDecision,
  CaseLifecycleStatus,
  EvidenceReviewStatus,
  SupervisorReviewDecision,
  TaskPriority,
  TaskStatus,
} from "@/types/api";

type WorkflowTab =
  | "lifecycle"
  | "team"
  | "tasks"
  | "evidence"
  | "supervisor"
  | "timeline"
  | "handover";

const WORKFLOW_TABS: Array<{ id: WorkflowTab; label: string }> = [
  { id: "lifecycle", label: "Case Lifecycle" },
  { id: "team", label: "Investigation Team" },
  { id: "tasks", label: "Tasks" },
  { id: "evidence", label: "Evidence Review" },
  { id: "supervisor", label: "Supervisor Review" },
  { id: "timeline", label: "Activity Timeline" },
  { id: "handover", label: "Case Handover" },
];

function lifecycleBadgeVariant(
  status?: CaseLifecycleStatus,
): "info" | "verified" | "caution" | "muted" {
  if (status === "ACTIVE") return "info";
  if (status === "UNDER_REVIEW") return "caution";
  if (status === "CLOSED") return "verified";
  return "muted";
}

function taskStatusVariant(
  status: TaskStatus,
): "verified" | "caution" | "danger" | "info" | "muted" {
  if (status === "COMPLETED") return "verified";
  if (status === "BLOCKED") return "danger";
  if (status === "IN_PROGRESS") return "info";
  if (status === "CANCELLED") return "muted";
  return "caution";
}

function evidenceReviewVariant(
  status: EvidenceReviewStatus,
): "verified" | "caution" | "danger" | "info" | "muted" {
  if (status === "REVIEWED") return "verified";
  if (status === "REQUIRES_FURTHER_INVESTIGATION") return "danger";
  if (status === "UNDER_REVIEW") return "info";
  return "caution";
}

function triggerDownload(blob: Blob, filename: string) {
  if (typeof URL.createObjectURL !== "function") return;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function WorkflowPage() {
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.user);
  const { activeCaseCode, caseDetail, isCaseAuthorized } =
    useOutletContext<WorkspaceOutletContext>();

  const [activeTab, setActiveTab] = useState<WorkflowTab>("lifecycle");
  const [banner, setBanner] = useState<{ kind: "ok" | "err"; text: string } | null>(
    null,
  );

  // Lifecycle state
  const [lifecycleReason, setLifecycleReason] = useState("");
  const [pendingTargetStatus, setPendingTargetStatus] =
    useState<CaseLifecycleStatus | null>(null);

  // Team management state
  const [assignUserId, setAssignUserId] = useState("");
  const [assignLevel, setAssignLevel] = useState<AccessLevel>("ANALYZE");
  const [assignReason, setAssignReason] = useState("");
  const [revokeTarget, setRevokeTarget] = useState<{
    userId: string;
    username: string;
  } | null>(null);
  const [revokeReason, setRevokeReason] = useState("");

  // Task state
  const [taskStatusFilter, setTaskStatusFilter] = useState<"" | TaskStatus>("");
  const [taskPriorityFilter, setTaskPriorityFilter] = useState<"" | TaskPriority>("");
  const [taskOverdueOnly, setTaskOverdueOnly] = useState(false);
  const [newTaskTitle, setNewTaskTitle] = useState("");
  const [newTaskDesc, setNewTaskDesc] = useState("");
  const [newTaskPriority, setNewTaskPriority] = useState<TaskPriority>("HIGH");
  const [newTaskDueAt, setNewTaskDueAt] = useState("");
  const [newTaskAssigneeId, setNewTaskAssigneeId] = useState("");
  const [taskCompletionDraft, setTaskCompletionDraft] = useState<
    Record<string, string>
  >({});

  // Evidence review state
  const [selectedEvCode, setSelectedEvCode] = useState<string | null>(null);
  const [evReviewStatus, setEvReviewStatus] =
    useState<EvidenceReviewStatus>("REVIEWED");
  const [evAnnotation, setEvAnnotation] = useState("");
  const [evDecisionSummary, setEvDecisionSummary] = useState("");

  // Supervisor closure state
  const [supDecision, setSupDecision] =
    useState<SupervisorReviewDecision>("APPROVED_FOR_CLOSURE");
  const [supNotes, setSupNotes] = useState("");
  const [allowException, setAllowException] = useState(false);
  const [exceptionJustification, setExceptionJustification] = useState("");
  const [confirmClosureOpen, setConfirmClosureOpen] = useState(false);

  // Timeline state
  const [timelineActionFilter, setTimelineActionFilter] = useState("");
  const [timelineDecisionFilter, setTimelineDecisionFilter] = useState<
    "" | AuditDecision
  >("");
  const [timelineOffset, setTimelineOffset] = useState(0);

  // Handover state
  const [handoverNotes, setHandoverNotes] = useState("");
  const [handoverBusy, setHandoverBusy] = useState<"json" | "pdf" | null>(null);

  useEffect(() => {
    setBanner(null);
    setPendingTargetStatus(null);
    setRevokeTarget(null);
    setSelectedEvCode(null);
    setConfirmClosureOpen(false);
    setAllowException(false);
    setExceptionJustification("");
    setTimelineOffset(0);
    setAssignUserId("");
    setNewTaskAssigneeId("");
  }, [activeCaseCode]);

  const isSupervisorOrAdmin = user?.role === "SUPERVISOR" || user?.role === "ADMIN";
  const isSupervisor = user?.role === "SUPERVISOR";
  const isAdmin = user?.role === "ADMIN";
  const lifecycleStatus: CaseLifecycleStatus = caseDetail?.lifecycle_status ?? "ACTIVE";
  const isClosed = lifecycleStatus === "CLOSED";

  const readinessQuery = useQuery({
    queryKey: ["workflow-readiness", activeCaseCode],
    queryFn: ({ signal }) => fetchClosureReadiness(activeCaseCode, signal),
    enabled: isCaseAuthorized && !isAdmin,
    retry: false,
  });

  const assignmentsQuery = useQuery({
    queryKey: ["workflow-assignments", activeCaseCode],
    queryFn: ({ signal }) => fetchCaseAssignments(activeCaseCode, signal),
    enabled: isCaseAuthorized && isSupervisorOrAdmin,
    retry: false,
  });

  const assignmentHistoryQuery = useQuery({
    queryKey: ["workflow-assignment-history", activeCaseCode],
    queryFn: ({ signal }) => fetchAssignmentHistory(activeCaseCode, signal),
    enabled: isCaseAuthorized && isSupervisorOrAdmin,
    retry: false,
  });

  const candidatesQuery = useQuery({
    queryKey: ["workflow-team-candidates", activeCaseCode],
    queryFn: ({ signal }) => fetchAssignableCandidates(activeCaseCode, signal),
    enabled: isCaseAuthorized && isSupervisorOrAdmin,
    retry: false,
  });

  const tasksQuery = useQuery({
    queryKey: [
      "workflow-tasks",
      activeCaseCode,
      taskStatusFilter,
      taskPriorityFilter,
      taskOverdueOnly,
    ],
    queryFn: ({ signal }) =>
      fetchWorkflowTasks(
        activeCaseCode,
        {
          status: taskStatusFilter || undefined,
          priority: taskPriorityFilter || undefined,
          overdue_only: taskOverdueOnly || undefined,
        },
        signal,
      ),
    enabled: isCaseAuthorized && !isAdmin,
    retry: false,
  });

  const evQueueQuery = useQuery({
    queryKey: ["workflow-evidence-reviews", activeCaseCode],
    queryFn: ({ signal }) => fetchEvidenceReviewQueue(activeCaseCode, signal),
    enabled: isCaseAuthorized && !isAdmin,
    retry: false,
  });

  const supReviewsQuery = useQuery({
    queryKey: ["workflow-supervisor-reviews", activeCaseCode],
    queryFn: ({ signal }) => fetchSupervisorReviews(activeCaseCode, signal),
    enabled: isCaseAuthorized && !isAdmin,
    retry: false,
  });

  const activityQuery = useQuery({
    queryKey: [
      "workflow-activity",
      activeCaseCode,
      timelineActionFilter,
      timelineDecisionFilter,
      timelineOffset,
    ],
    queryFn: ({ signal }) =>
      fetchWorkflowActivity(
        activeCaseCode,
        {
          action: timelineActionFilter || undefined,
          decision: timelineDecisionFilter || undefined,
          limit: 15,
          offset: timelineOffset,
        },
        signal,
      ),
    enabled: isCaseAuthorized && !isAdmin,
    retry: false,
  });

  const handoverQuery = useQuery({
    queryKey: ["workflow-handover", activeCaseCode, handoverNotes],
    queryFn: ({ signal }) =>
      fetchCaseHandover(activeCaseCode, handoverNotes.trim() || undefined, signal),
    enabled: isCaseAuthorized && !isAdmin && activeTab === "handover",
    retry: false,
  });

  async function refreshWorkflowQueries() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["case-detail", activeCaseCode] }),
      queryClient.invalidateQueries({ queryKey: ["cases"] }),
      queryClient.invalidateQueries({ queryKey: ["workflow-readiness", activeCaseCode] }),
      queryClient.invalidateQueries({ queryKey: ["workflow-tasks", activeCaseCode] }),
      queryClient.invalidateQueries({
        queryKey: ["workflow-evidence-reviews", activeCaseCode],
      }),
      queryClient.invalidateQueries({
        queryKey: ["workflow-supervisor-reviews", activeCaseCode],
      }),
      queryClient.invalidateQueries({ queryKey: ["workflow-activity", activeCaseCode] }),
      queryClient.invalidateQueries({ queryKey: ["workflow-assignments", activeCaseCode] }),
      queryClient.invalidateQueries({
        queryKey: ["workflow-assignment-history", activeCaseCode],
      }),
      queryClient.invalidateQueries({ queryKey: ["workflow-handover", activeCaseCode] }),
    ]);
  }

  const lifecycleMutation = useMutation({
    mutationFn: (targetStatus: CaseLifecycleStatus) =>
      transitionCaseLifecycle(activeCaseCode, {
        target_status: targetStatus,
        reason: lifecycleReason.trim(),
        expected_version: caseDetail?.workflow_version,
      }),
    onSuccess: async (res) => {
      setBanner({
        kind: "ok",
        text: `Case lifecycle transitioned ${res.previous_status} -> ${res.lifecycle_status} (v${res.workflow_version}).`,
      });
      setLifecycleReason("");
      setPendingTargetStatus(null);
      await refreshWorkflowQueries();
    },
    onError: (err) => {
      const info = extractErrorInfo(err);
      setBanner({ kind: "err", text: info.message || "Lifecycle transition failed." });
    },
  });

  const assignMutation = useMutation({
    mutationFn: () =>
      assignCaseTeamMember(activeCaseCode, {
        user_id: assignUserId,
        access_level: assignLevel,
        reason: assignReason.trim() || null,
      }),
    onSuccess: async (saved) => {
      setBanner({
        kind: "ok",
        text: `Assigned ${saved.target_username ?? saved.user_id} (${saved.access_level}).`,
      });
      setAssignReason("");
      await refreshWorkflowQueries();
    },
    onError: (err) => {
      const info = extractErrorInfo(err);
      setBanner({ kind: "err", text: info.message || "Assignment failed." });
    },
  });

  const revokeMutation = useMutation({
    mutationFn: () =>
      revokeCaseTeamMember(
        activeCaseCode,
        revokeTarget!.userId,
        revokeReason.trim() || undefined,
      ),
    onSuccess: async () => {
      setBanner({
        kind: "ok",
        text: `Revoked assignment for ${revokeTarget?.username}.`,
      });
      setRevokeTarget(null);
      setRevokeReason("");
      await refreshWorkflowQueries();
    },
    onError: (err) => {
      const info = extractErrorInfo(err);
      setBanner({ kind: "err", text: info.message || "Revoke failed." });
    },
  });

  const createTaskMutation = useMutation({
    mutationFn: () =>
      createWorkflowTask(activeCaseCode, {
        title: newTaskTitle.trim(),
        description: newTaskDesc.trim() || null,
        priority: newTaskPriority,
        assigned_to_user_id: newTaskAssigneeId || null,
        due_at: newTaskDueAt ? new Date(newTaskDueAt).toISOString() : null,
      }),
    onSuccess: async (t) => {
      setBanner({ kind: "ok", text: `Created task ${t.task_code}: ${t.title}.` });
      setNewTaskTitle("");
      setNewTaskDesc("");
      setNewTaskDueAt("");
      setNewTaskAssigneeId("");
      await refreshWorkflowQueries();
    },
    onError: (err) => {
      const info = extractErrorInfo(err);
      setBanner({ kind: "err", text: info.message || "Task creation failed." });
    },
  });

  const updateTaskMutation = useMutation({
    mutationFn: (vars: {
      taskId: string;
      status?: TaskStatus;
      priority?: TaskPriority;
      completionNotes?: string;
    }) =>
      updateWorkflowTask(activeCaseCode, vars.taskId, {
        status: vars.status,
        priority: vars.priority,
        completion_notes: vars.completionNotes,
      }),
    onSuccess: async (t) => {
      setBanner({ kind: "ok", text: `Updated task ${t.task_code} -> ${t.status}.` });
      await refreshWorkflowQueries();
    },
    onError: (err) => {
      const info = extractErrorInfo(err);
      setBanner({ kind: "err", text: info.message || "Task update failed." });
    },
  });

  const evReviewMutation = useMutation({
    mutationFn: (evidenceCode: string) =>
      addEvidenceReview(activeCaseCode, evidenceCode, {
        review_status: evReviewStatus,
        annotation: evAnnotation.trim(),
        decision_summary: evDecisionSummary.trim() || null,
      }),
    onSuccess: async (rev) => {
      setBanner({
        kind: "ok",
        text: `Recorded review status ${rev.review_status} without altering original evidence.`,
      });
      setEvAnnotation("");
      setEvDecisionSummary("");
      await refreshWorkflowQueries();
    },
    onError: (err) => {
      const info = extractErrorInfo(err);
      setBanner({ kind: "err", text: info.message || "Evidence review failed." });
    },
  });

  const supReviewMutation = useMutation({
    mutationFn: () =>
      submitSupervisorReview(activeCaseCode, {
        decision: supDecision,
        notes: supNotes.trim(),
        expected_version:
          readinessQuery.data?.workflow_version ?? caseDetail?.workflow_version,
        expected_readiness_digest: readinessQuery.data?.readiness_digest ?? null,
        allow_readiness_exception:
          supDecision === "APPROVED_FOR_CLOSURE" ? allowException : false,
        exception_justification:
          supDecision === "APPROVED_FOR_CLOSURE" && allowException
            ? exceptionJustification.trim()
            : null,
      }),
    onSuccess: async (res) => {
      setBanner({
        kind: "ok",
        text: `Supervisor decision recorded: ${res.decision}${
          res.exception_approved ? " (with documented readiness exception)" : ""
        }.`,
      });
      setSupNotes("");
      setAllowException(false);
      setExceptionJustification("");
      setConfirmClosureOpen(false);
      await refreshWorkflowQueries();
    },
    onError: (err) => {
      const info = extractErrorInfo(err);
      setBanner({ kind: "err", text: info.message || "Supervisor review failed." });
      setConfirmClosureOpen(false);
    },
  });

  async function handleHandoverExport(format: "pdf" | "json") {
    setHandoverBusy(format);
    try {
      const { blob, filename } = await downloadCaseHandoverExport(
        activeCaseCode,
        format,
        handoverNotes.trim() || undefined,
      );
      triggerDownload(blob, filename);
      setBanner({
        kind: "ok",
        text: `Downloaded ${filename} (${format.toUpperCase()} handover exported & audited).`,
      });
      await refreshWorkflowQueries();
    } catch (err) {
      const info = extractErrorInfo(err);
      setBanner({ kind: "err", text: info.message || "Handover export failed." });
    } finally {
      setHandoverBusy(null);
    }
  }

  const evQueue = evQueueQuery.data ?? [];
  const activeEvEntry =
    evQueue.find((e) => e.evidence.evidence_code === selectedEvCode) ??
    evQueue[0] ??
    null;
  const readiness = readinessQuery.data;

  return (
    <div className="editorial-page">
      <PageHeader
        kicker={`Case ${activeCaseCode} · Operations & Governance`}
        title={`Investigation Workflow & Case Management — ${activeCaseCode}`}
        description="Controlled case transitions, team assignments, investigative tasks, non-mutating evidence commentary, backend-gated supervisor closure approval, audit timeline, and handover."
        badges={
          <>
            <Badge
              variant={lifecycleBadgeVariant(lifecycleStatus)}
              data-testid="workflow-lifecycle-badge"
            >
              Lifecycle: {lifecycleStatus}
            </Badge>
            <Badge variant="muted">v{caseDetail?.workflow_version ?? 1}</Badge>
          </>
        }
        actions={
          <Badge variant="muted">
            {user?.username} ({user?.role})
          </Badge>
        }
      />

      {banner && (
        <Alert
          variant={banner.kind === "ok" ? "verified" : "danger"}
          data-testid={
            banner.kind === "ok" ? "workflow-banner-ok" : "workflow-banner-err"
          }
        >
          <div className="flex items-center gap-2 text-xs">
            {banner.kind === "ok" ? (
              <CheckCircle2 className="h-4 w-4 shrink-0 text-verified" />
            ) : (
              <ShieldAlert className="h-4 w-4 shrink-0 text-danger" />
            )}
            <span>{banner.text}</span>
          </div>
        </Alert>
      )}

      {/* Editorial Navigation Tabs */}
      <div
        className="flex flex-wrap gap-1 border-b border-border pb-0"
        role="tablist"
        aria-label="Case Management Sections"
      >
        {WORKFLOW_TABS.map((t) => {
          if (isAdmin && t.id !== "team") return null;
          const active = activeTab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setActiveTab(t.id)}
              className={`border-b-2 px-3 py-2 text-xs font-medium transition-colors ${
                active
                  ? "border-accent bg-surface text-foreground"
                  : "border-transparent text-foreground-secondary hover:text-foreground"
              }`}
            >
              {t.label}
            </button>
          );
        })}
      </div>

      {isAdmin && activeTab !== "team" && (
        <Alert variant="caution">
          Administrators manage case creation and user/role assignments under separation
          of duties. Switch to the Investigation Team tab or sign in as an assigned
          Analyst or Supervisor for operational workflow execution.
        </Alert>
      )}

      {/* 1. CASE LIFECYCLE */}
      {activeTab === "lifecycle" && !isAdmin && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <section className="editorial-panel space-y-4 p-4 text-xs lg:col-span-7">
            <SectionHeading
              title="Case Lifecycle State Machine"
              meta={
                <Badge variant={lifecycleBadgeVariant(lifecycleStatus)}>
                  {lifecycleStatus}
                </Badge>
              }
            />

            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {(["DRAFT", "ACTIVE", "UNDER_REVIEW", "CLOSED"] as const).map((st) => (
                <div
                  key={st}
                  className={`rounded-sm border px-2.5 py-2 text-center font-mono text-[11px] ${
                    lifecycleStatus === st
                      ? "border-accent bg-accent-soft font-semibold text-foreground"
                      : "border-border bg-surface-secondary/50 text-foreground-secondary"
                  }`}
                >
                  {st}
                </div>
              ))}
            </div>

            {caseDetail?.lifecycle_reason && (
              <div className="editorial-inset p-3">
                <div className="editorial-kicker">Last Transition Reason</div>
                <p className="mt-1 text-foreground">{caseDetail.lifecycle_reason}</p>
              </div>
            )}

            {isClosed ? (
              <Alert variant="verified" data-testid="workflow-closed-notice">
                <div className="flex items-start gap-2">
                  <Lock className="mt-0.5 h-4 w-4 shrink-0 text-verified" />
                  <div>
                    <div className="font-semibold">
                      Case CLOSED ({caseDetail?.closure_decision ?? "APPROVED_FOR_CLOSURE"})
                    </div>
                    <p className="mt-0.5 text-foreground-secondary">
                      Approved closed cases cannot be reopened or modified via standard
                      workflow actions. Persisted reports, evidence, and audit logs
                      remain read-only.
                    </p>
                  </div>
                </div>
              </Alert>
            ) : (
              <div className="editorial-inset space-y-3 p-3.5">
                <label
                  htmlFor="lifecycle-reason-input"
                  className="block text-[11px] font-medium text-foreground-secondary"
                >
                  Transition Justification (Required, min 3 characters)
                </label>
                <Input
                  id="lifecycle-reason-input"
                  aria-label="Lifecycle Transition Reason"
                  value={lifecycleReason}
                  onChange={(e) => setLifecycleReason(e.target.value)}
                  placeholder="State reason for activating or submitting case for review..."
                />

                <div className="flex flex-wrap gap-2">
                  {lifecycleStatus === "DRAFT" && (
                    <Button
                      type="button"
                      disabled={
                        lifecycleReason.trim().length < 3 || lifecycleMutation.isPending
                      }
                      onClick={() => setPendingTargetStatus("ACTIVE")}
                    >
                      Activate Case (DRAFT → ACTIVE)
                    </Button>
                  )}
                  {lifecycleStatus === "ACTIVE" && (
                    <Button
                      type="button"
                      disabled={
                        lifecycleReason.trim().length < 3 || lifecycleMutation.isPending
                      }
                      onClick={() => setPendingTargetStatus("UNDER_REVIEW")}
                    >
                      Submit for Supervisor Review (ACTIVE → UNDER_REVIEW)
                    </Button>
                  )}
                  {lifecycleStatus === "UNDER_REVIEW" && isSupervisor && (
                    <Button
                      type="button"
                      variant="outline"
                      disabled={
                        lifecycleReason.trim().length < 3 || lifecycleMutation.isPending
                      }
                      onClick={() => setPendingTargetStatus("ACTIVE")}
                    >
                      Return Case to Active (UNDER_REVIEW → ACTIVE)
                    </Button>
                  )}
                </div>

                {pendingTargetStatus && (
                  <ConfirmationPanel
                    message={
                      <span>
                        Confirm audited lifecycle change:{" "}
                        <strong>
                          {lifecycleStatus} → {pendingTargetStatus}
                        </strong>
                      </span>
                    }
                    confirmLabel="Confirm Transition"
                    busy={lifecycleMutation.isPending}
                    onCancel={() => setPendingTargetStatus(null)}
                    onConfirm={() => lifecycleMutation.mutate(pendingTargetStatus)}
                  />
                )}
              </div>
            )}
          </section>

          <section className="editorial-panel space-y-3 p-4 text-xs lg:col-span-5">
            <SectionHeading
              title="Persisted Closure Readiness"
              icon={<ClipboardCheck className="h-3.5 w-3.5 text-accent" />}
            />
            {readiness ? (
              <>
                <MetadataGrid
                  columns={2}
                  items={[
                    {
                      label: "Open / Overdue Tasks",
                      mono: true,
                      value: `${readiness.open_tasks_count + readiness.blocked_tasks_count} (${readiness.overdue_tasks_count} overdue)`,
                    },
                    {
                      label: "Pending Ev. Reviews",
                      mono: true,
                      value: `${readiness.pending_evidence_reviews_count} / ${readiness.total_evidence_count}`,
                    },
                    {
                      label: "Unresolved Entities",
                      mono: true,
                      value: String(readiness.unresolved_entity_candidates_count),
                    },
                    {
                      label: "Live / Report Prov",
                      mono: true,
                      value: `${readiness.live_provenance_status} / ${readiness.latest_report_provenance_status ?? "None"}`,
                    },
                  ]}
                />
                {readiness.warnings.length > 0 && (
                  <ul className="list-disc space-y-1 pl-4 text-warning-foreground">
                    {readiness.warnings.map((w, idx) => (
                      <li key={idx}>{w}</li>
                    ))}
                  </ul>
                )}
              </>
            ) : (
              <LoadingState label="Loading readiness signals…" />
            )}
          </section>
        </div>
      )}

      {/* 2. INVESTIGATION TEAM */}
      {activeTab === "team" && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          {!isSupervisorOrAdmin ? (
            <div className="lg:col-span-12">
              <Alert variant="caution">
                Team assignment inspection and modification require Supervisor or Admin
                authority under case RBAC.
              </Alert>
            </div>
          ) : (
            <>
              <section className="editorial-panel space-y-3 p-4 text-xs lg:col-span-5">
                <SectionHeading
                  title="Assign Case Member"
                  icon={<UserPlus className="h-3.5 w-3.5 text-accent" />}
                />
                <div className="space-y-1">
                  <label
                    htmlFor="assign-user-select"
                    className="block text-[11px] font-medium text-foreground-secondary"
                  >
                    Eligible Active User
                  </label>
                  <Select
                    id="assign-user-select"
                    aria-label="Eligible Active User"
                    value={assignUserId}
                    onChange={(e) => setAssignUserId(e.target.value)}
                  >
                    <option value="">Select active user…</option>
                    {(candidatesQuery.data ?? []).map((u) => (
                      <option key={u.id} value={u.id}>
                        {u.username} — {u.role}
                      </option>
                    ))}
                  </Select>
                </div>

                <div className="space-y-1">
                  <label
                    htmlFor="assign-level-select"
                    className="block text-[11px] font-medium text-foreground-secondary"
                  >
                    Case Access Level
                  </label>
                  <Select
                    id="assign-level-select"
                    aria-label="Case Access Level"
                    value={assignLevel}
                    onChange={(e) => setAssignLevel(e.target.value as AccessLevel)}
                  >
                    <option value="READ">READ</option>
                    <option value="ANALYZE">ANALYZE</option>
                    {isAdmin && <option value="ADMIN">ADMIN (Admins only)</option>}
                  </Select>
                </div>

                <div className="space-y-1">
                  <label
                    htmlFor="assign-reason-input"
                    className="block text-[11px] font-medium text-foreground-secondary"
                  >
                    Assignment Rationale
                  </label>
                  <Input
                    id="assign-reason-input"
                    aria-label="Assignment Rationale"
                    value={assignReason}
                    onChange={(e) => setAssignReason(e.target.value)}
                    placeholder="e.g. Primary CDR/UPI analytical review"
                  />
                </div>

                <Button
                  type="button"
                  disabled={!assignUserId || assignMutation.isPending}
                  onClick={() => assignMutation.mutate()}
                >
                  <UserPlus className="h-3.5 w-3.5" />
                  Save Case Assignment
                </Button>
              </section>

              <section className="editorial-panel space-y-4 p-4 text-xs lg:col-span-7">
                <SectionHeading
                  title="Active Team & Assignment History"
                  icon={<Users className="h-3.5 w-3.5 text-accent" />}
                />

                <div className="space-y-2">
                  <div className="font-semibold text-foreground">
                    Current Assigned Investigators
                  </div>
                  {(assignmentsQuery.data?.length ?? 0) === 0 ? (
                    <p className="text-foreground-secondary">No active assignments.</p>
                  ) : (
                    <div className="divide-y divide-border rounded-md border border-border">
                      {assignmentsQuery.data!.map((a) => (
                        <div
                          key={a.id}
                          className="flex flex-wrap items-center justify-between gap-2 px-3 py-2"
                        >
                          <div>
                            <span className="font-medium text-foreground">
                              {a.target_username ?? a.user_id}
                            </span>{" "}
                            <Badge variant="muted">{a.target_role ?? "USER"}</Badge>{" "}
                            <Badge variant="info">{a.access_level}</Badge>
                          </div>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() =>
                              setRevokeTarget({
                                userId: a.user_id,
                                username: a.target_username ?? a.user_id,
                              })
                            }
                          >
                            <UserMinus className="h-3.5 w-3.5 text-danger" />
                            Remove
                          </Button>
                        </div>
                      ))}
                    </div>
                  )}

                  {revokeTarget && (
                    <Alert variant="caution">
                      <div className="space-y-2">
                        <div>
                          Confirm removing <strong>{revokeTarget.username}</strong> from{" "}
                          {activeCaseCode}:
                        </div>
                        <Input
                          aria-label="Revocation Reason"
                          value={revokeReason}
                          onChange={(e) => setRevokeReason(e.target.value)}
                          placeholder="Auditable reason for removal..."
                        />
                        <div className="flex gap-2">
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() => setRevokeTarget(null)}
                          >
                            Cancel
                          </Button>
                          <Button
                            type="button"
                            variant="destructive"
                            size="sm"
                            disabled={revokeMutation.isPending}
                            onClick={() => revokeMutation.mutate()}
                          >
                            Confirm Removal
                          </Button>
                        </div>
                      </div>
                    </Alert>
                  )}
                </div>

                <div className="space-y-1.5 border-t border-border pt-3">
                  <div className="font-semibold text-foreground">Assignment History</div>
                  {(assignmentHistoryQuery.data ?? []).slice(0, 8).map((h) => (
                    <div
                      key={h.id}
                      className="editorial-inset flex items-center justify-between px-2.5 py-1.5 text-[11px]"
                    >
                      <span>
                        <strong>{h.action}</strong> {h.target_username} ({h.access_level})
                        by {h.actor_username}
                        {h.reason ? ` — "${h.reason}"` : ""}
                      </span>
                      <span className="font-mono text-foreground-secondary">
                        {new Date(h.created_at).toLocaleString()}
                      </span>
                    </div>
                  ))}
                </div>
              </section>
            </>
          )}
        </div>
      )}

      {/* 3. TASKS */}
      {activeTab === "tasks" && !isAdmin && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <section className="editorial-panel space-y-3 p-4 text-xs lg:col-span-4">
            <SectionHeading
              title="Create Investigation Task"
              icon={<Plus className="h-3.5 w-3.5 text-accent" />}
            />
            <div className="space-y-1">
              <label
                htmlFor="task-title"
                className="block text-[11px] font-medium text-foreground-secondary"
              >
                Task Title *
              </label>
              <Input
                id="task-title"
                aria-label="Task Title"
                disabled={isClosed}
                value={newTaskTitle}
                onChange={(e) => setNewTaskTitle(e.target.value)}
                placeholder="e.g. Corroborate CDR-1828 tower coordinates"
              />
            </div>
            <div className="space-y-1">
              <label
                htmlFor="task-desc"
                className="block text-[11px] font-medium text-foreground-secondary"
              >
                Description
              </label>
              <textarea
                id="task-desc"
                aria-label="Task Description"
                rows={2}
                disabled={isClosed}
                value={newTaskDesc}
                onChange={(e) => setNewTaskDesc(e.target.value)}
                className="w-full rounded-md border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1">
                <label
                  htmlFor="task-priority"
                  className="block text-[11px] font-medium text-foreground-secondary"
                >
                  Priority
                </label>
                <Select
                  id="task-priority"
                  aria-label="Task Priority"
                  disabled={isClosed}
                  value={newTaskPriority}
                  onChange={(e) => setNewTaskPriority(e.target.value as TaskPriority)}
                >
                  <option value="LOW">LOW</option>
                  <option value="MEDIUM">MEDIUM</option>
                  <option value="HIGH">HIGH</option>
                  <option value="CRITICAL">CRITICAL</option>
                </Select>
              </div>
              <div className="space-y-1">
                <label
                  htmlFor="task-due"
                  className="block text-[11px] font-medium text-foreground-secondary"
                >
                  Due Date (Local)
                </label>
                <Input
                  id="task-due"
                  aria-label="Task Due Date"
                  type="datetime-local"
                  disabled={isClosed}
                  value={newTaskDueAt}
                  onChange={(e) => setNewTaskDueAt(e.target.value)}
                />
              </div>
            </div>
            <div className="space-y-1">
              <label
                htmlFor="task-assignee"
                className="block text-[11px] font-medium text-foreground-secondary"
              >
                Assign to Case Member (Optional)
              </label>
              <Select
                id="task-assignee"
                aria-label="Task Assignee"
                disabled={isClosed}
                value={newTaskAssigneeId}
                onChange={(e) => setNewTaskAssigneeId(e.target.value)}
              >
                <option value="">Self / Unassigned</option>
                {user && <option value={user.id}>{user.username} (Self)</option>}
                {(assignmentsQuery.data ?? [])
                  .filter((a) => a.user_id !== user?.id)
                  .map((a) => (
                    <option key={a.user_id} value={a.user_id}>
                      {a.target_username ?? a.user_id} ({a.access_level})
                    </option>
                  ))}
              </Select>
            </div>
            <Button
              type="button"
              className="w-full"
              disabled={
                isClosed ||
                newTaskTitle.trim().length < 3 ||
                createTaskMutation.isPending
              }
              onClick={() => createTaskMutation.mutate()}
            >
              <Plus className="h-3.5 w-3.5" />
              Create Task
            </Button>
          </section>

          <section className="editorial-panel space-y-3 p-4 text-xs lg:col-span-8">
            <SectionHeading
              title="Case Investigation Tasks"
              meta={
                <div className="flex flex-wrap items-center gap-2">
                  <Select
                    aria-label="Filter Task Status"
                    value={taskStatusFilter}
                    onChange={(e) => setTaskStatusFilter(e.target.value as "" | TaskStatus)}
                    className="h-7 text-[11px]"
                  >
                    <option value="">All Statuses</option>
                    <option value="OPEN">OPEN</option>
                    <option value="IN_PROGRESS">IN_PROGRESS</option>
                    <option value="BLOCKED">BLOCKED</option>
                    <option value="COMPLETED">COMPLETED</option>
                    <option value="CANCELLED">CANCELLED</option>
                  </Select>
                  <Select
                    aria-label="Filter Task Priority"
                    value={taskPriorityFilter}
                    onChange={(e) =>
                      setTaskPriorityFilter(e.target.value as "" | TaskPriority)
                    }
                    className="h-7 text-[11px]"
                  >
                    <option value="">All Priorities</option>
                    <option value="LOW">LOW</option>
                    <option value="MEDIUM">MEDIUM</option>
                    <option value="HIGH">HIGH</option>
                    <option value="CRITICAL">CRITICAL</option>
                  </Select>
                  <label className="flex items-center gap-1 text-[11px] text-foreground-secondary">
                    <input
                      type="checkbox"
                      checked={taskOverdueOnly}
                      onChange={(e) => setTaskOverdueOnly(e.target.checked)}
                    />
                    Overdue only
                  </label>
                </div>
              }
            />

            {tasksQuery.isLoading ? (
              <LoadingState label="Loading tasks…" />
            ) : (tasksQuery.data?.length ?? 0) === 0 ? (
              <EmptyState
                data-testid="tasks-empty-state"
                title={`No investigation tasks match the current filters for ${activeCaseCode}.`}
              />
            ) : (
              <div className="space-y-2.5">
                {tasksQuery.data!.map((t) => (
                  <div key={t.id} className="editorial-inset space-y-2 p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono font-medium text-foreground">
                          {t.task_code}
                        </span>
                        <span className="font-semibold text-foreground">{t.title}</span>
                        <Badge variant={taskStatusVariant(t.status)}>{t.status}</Badge>
                        <Badge variant="muted">{t.priority}</Badge>
                        {t.is_overdue && <Badge variant="danger">OVERDUE</Badge>}
                      </div>
                      <span className="text-[11px] text-foreground-secondary">
                        Assignee: {t.assigned_to_username ?? "Unassigned"}
                      </span>
                    </div>
                    {t.description && (
                      <p className="text-[11px] text-foreground-secondary">
                        {t.description}
                      </p>
                    )}
                    {t.completion_notes && (
                      <p className="rounded-sm border border-verified/35 bg-verified-soft px-2.5 py-1 text-[11px] text-verified-foreground">
                        Completion notes: {t.completion_notes}
                      </p>
                    )}
                    {!isClosed && (
                      <div className="flex flex-wrap items-center gap-2 border-t border-border pt-2">
                        <Input
                          placeholder="Completion or update note..."
                          aria-label={`Notes for ${t.task_code}`}
                          value={taskCompletionDraft[t.id] ?? ""}
                          onChange={(e) =>
                            setTaskCompletionDraft((prev) => ({
                              ...prev,
                              [t.id]: e.target.value,
                            }))
                          }
                          className="h-7 flex-1 text-[11px]"
                        />
                        {t.status !== "IN_PROGRESS" && t.status !== "COMPLETED" && (
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() =>
                              updateTaskMutation.mutate({
                                taskId: t.id,
                                status: "IN_PROGRESS",
                              })
                            }
                          >
                            Start
                          </Button>
                        )}
                        {t.status !== "COMPLETED" && (
                          <Button
                            type="button"
                            size="sm"
                            onClick={() =>
                              updateTaskMutation.mutate({
                                taskId: t.id,
                                status: "COMPLETED",
                                completionNotes: taskCompletionDraft[t.id] || undefined,
                              })
                            }
                          >
                            Complete Task
                          </Button>
                        )}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}

      {/* 4. EVIDENCE REVIEW */}
      {activeTab === "evidence" && !isAdmin && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <section className="editorial-panel space-y-3 p-4 text-xs lg:col-span-5">
            <SectionHeading
              title="Evidence Review Queue"
              icon={<FileSearch className="h-3.5 w-3.5 text-accent" />}
            />
            {evQueueQuery.isLoading ? (
              <LoadingState label="Loading evidence queue…" />
            ) : evQueue.length === 0 ? (
              <EmptyState title={`No evidence items in ${activeCaseCode}.`} />
            ) : (
              <div className="space-y-2">
                {evQueue.map((entry) => {
                  const selected =
                    activeEvEntry?.evidence.evidence_code ===
                    entry.evidence.evidence_code;
                  return (
                    <button
                      key={entry.evidence.id}
                      type="button"
                      onClick={() => setSelectedEvCode(entry.evidence.evidence_code)}
                      className={`w-full rounded-md border px-3 py-2 text-left transition-colors ${
                        selected
                          ? "border-accent bg-accent-soft/65"
                          : "border-border bg-surface hover:bg-surface-secondary/55"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono font-semibold text-foreground">
                          {entry.evidence.evidence_code}
                        </span>
                        <Badge variant={evidenceReviewVariant(entry.current_review_status)}>
                          {entry.current_review_status}
                        </Badge>
                      </div>
                      <div className="mt-1 flex justify-between text-[11px] text-foreground-secondary">
                        <span>
                          {entry.evidence.source_type} · {entry.evidence.source_agency}
                        </span>
                        <span className="font-mono">{entry.review_count} review(s)</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </section>

          <section className="editorial-panel space-y-4 p-4 text-xs lg:col-span-7">
            <SectionHeading
              title="Original Observed Evidence vs. Analyst Commentary"
              meta={
                activeEvEntry && (
                  <Badge variant={evidenceReviewVariant(activeEvEntry.current_review_status)}>
                    {activeEvEntry.current_review_status}
                  </Badge>
                )
              }
            />
            {!activeEvEntry ? (
              <EmptyState title="Select an evidence item from the queue." />
            ) : (
              <>
                <Alert variant="caution">{activeEvEntry.epistemic_notice}</Alert>
                <div className="editorial-inset space-y-2 p-3">
                  <div className="editorial-kicker text-verified-foreground">
                    Immutable Original Evidence Record (Read-Only)
                  </div>
                  <MetadataGrid
                    columns={2}
                    items={[
                      {
                        label: "Code",
                        mono: true,
                        value: activeEvEntry.evidence.evidence_code,
                      },
                      {
                        label: "Provenance Block",
                        mono: true,
                        value:
                          activeEvEntry.provenance_block_index !== null
                            ? `#${activeEvEntry.provenance_block_index}`
                            : "Unavailable",
                      },
                      {
                        label: "Canonical SHA-256",
                        mono: true,
                        span: 2,
                        value: (
                          <span className="break-all">
                            {activeEvEntry.evidence.canonical_sha256}
                          </span>
                        ),
                      },
                    ]}
                  />
                  <pre className="max-h-40 overflow-auto rounded-sm border border-border bg-surface p-2 font-mono text-[11px] text-foreground">
                    {JSON.stringify(activeEvEntry.evidence.raw_payload, null, 2)}
                  </pre>
                </div>

                {!isClosed && (
                  <div className="editorial-inset space-y-2.5 p-3">
                    <div className="editorial-kicker text-foreground">
                      Append Analyst / Supervisor Review Decision
                    </div>
                    <Select
                      aria-label="Evidence Review Decision Status"
                      value={evReviewStatus}
                      onChange={(e) =>
                        setEvReviewStatus(e.target.value as EvidenceReviewStatus)
                      }
                    >
                      <option value="PENDING_REVIEW">PENDING_REVIEW</option>
                      <option value="UNDER_REVIEW">UNDER_REVIEW</option>
                      <option value="REVIEWED">REVIEWED</option>
                      <option value="REQUIRES_FURTHER_INVESTIGATION">
                        REQUIRES_FURTHER_INVESTIGATION
                      </option>
                    </Select>
                    <textarea
                      aria-label="Evidence Review Annotation"
                      rows={3}
                      value={evAnnotation}
                      onChange={(e) => setEvAnnotation(e.target.value)}
                      placeholder="Record evidentiary commentary (stored separately from original evidence digest)..."
                      className="w-full rounded-md border border-border-strong bg-surface px-2.5 py-2 text-xs text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                    />
                    <Input
                      aria-label="Evidence Review Summary"
                      value={evDecisionSummary}
                      onChange={(e) => setEvDecisionSummary(e.target.value)}
                      placeholder="Concise decision summary (optional)..."
                    />
                    <Button
                      type="button"
                      disabled={evAnnotation.trim().length < 3 || evReviewMutation.isPending}
                      onClick={() =>
                        evReviewMutation.mutate(activeEvEntry.evidence.evidence_code)
                      }
                    >
                      Save Review Annotation
                    </Button>
                  </div>
                )}

                <div className="space-y-2 border-t border-border pt-3">
                  <div className="font-semibold text-foreground">
                    Persisted Review History ({activeEvEntry.reviews.length})
                  </div>
                  {activeEvEntry.reviews.map((rev) => (
                    <div key={rev.id} className="editorial-inset p-2.5">
                      <div className="flex items-center justify-between gap-2">
                        <span>
                          <strong>{rev.reviewer_username}</strong> ({rev.reviewer_role})
                        </span>
                        <Badge variant={evidenceReviewVariant(rev.review_status)}>
                          {rev.review_status}
                        </Badge>
                      </div>
                      <p className="mt-1 text-foreground">{rev.annotation}</p>
                      <div className="mt-1 font-mono text-[10px] text-foreground-secondary">
                        {new Date(rev.created_at).toLocaleString()}
                      </div>
                    </div>
                  ))}
                </div>
              </>
            )}
          </section>
        </div>
      )}

      {/* 5. SUPERVISOR CLOSURE */}
      {activeTab === "supervisor" && !isAdmin && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <section className="editorial-panel space-y-3 p-4 text-xs lg:col-span-6">
            <SectionHeading
              title="Supervisor Closure Review Gate"
              icon={<ShieldCheck className="h-3.5 w-3.5 text-verified" />}
            />

            {readiness && (
              <div className="editorial-inset space-y-3 p-3">
                <MetadataGrid
                  columns={2}
                  items={[
                    {
                      label: "Submitted for Review By",
                      value: readiness.submitted_for_review_by_username ?? "Not submitted",
                    },
                    {
                      label: "Open / Blocked Tasks",
                      mono: true,
                      value: `${readiness.open_tasks_count + readiness.blocked_tasks_count} (${readiness.overdue_tasks_count} overdue)`,
                    },
                    {
                      label: "Pending Ev / Flagged",
                      mono: true,
                      value: `${readiness.pending_evidence_reviews_count} / ${readiness.requires_further_investigation_count}`,
                    },
                    {
                      label: "Unresolved Entity Matches",
                      mono: true,
                      value: String(readiness.unresolved_entity_candidates_count),
                    },
                    {
                      label: "Latest Report",
                      mono: true,
                      value: `${readiness.latest_report_code ?? "None"} (${readiness.latest_report_provenance_status ?? "UNAVAILABLE"})`,
                    },
                    {
                      label: "Live Hash-Chain Provenance",
                      mono: true,
                      value: (
                        <span
                          className={
                            readiness.live_provenance_status === "VERIFIED"
                              ? "font-semibold text-verified-foreground"
                              : "font-semibold text-danger-foreground"
                          }
                        >
                          {readiness.live_provenance_status}
                        </span>
                      ),
                    },
                  ]}
                />

                {readiness.mandatory_blockers.length > 0 && (
                  <Alert variant="danger" data-testid="closure-mandatory-blockers">
                    <div className="space-y-1">
                      <div className="font-semibold">
                        Mandatory Closure Blockers (Cannot Override)
                      </div>
                      <ul className="list-disc pl-4">
                        {readiness.mandatory_blockers.map((b) => (
                          <li key={b.code}>
                            <strong>{b.code}:</strong> {b.detail}
                          </li>
                        ))}
                      </ul>
                    </div>
                  </Alert>
                )}

                {readiness.overridable_blockers.length > 0 && (
                  <Alert variant="caution" data-testid="closure-overridable-blockers">
                    <div className="space-y-1">
                      <div className="font-semibold">
                        Readiness Blockers (Requires Resolution or Documented Exception)
                      </div>
                      <ul className="list-disc pl-4">
                        {readiness.overridable_blockers.map((b) => (
                          <li key={b.code}>
                            <strong>{b.code}:</strong> {b.detail}
                          </li>
                        ))}
                      </ul>
                    </div>
                  </Alert>
                )}
              </div>
            )}

            {!isSupervisor ? (
              <Alert variant="caution" data-testid="supervisor-separation-notice">
                Separation of duties enforced: Only an assigned Supervisor (who did not
                submit the review request) can issue closure approval (
                <code>APPROVED_FOR_CLOSURE</code> or{" "}
                <code>RETURNED_FOR_FURTHER_WORK</code>).
              </Alert>
            ) : lifecycleStatus !== "UNDER_REVIEW" ? (
              <Alert variant="info">
                Case must be in <strong>UNDER_REVIEW</strong> lifecycle state before a
                supervisor closure decision can be recorded (current: {lifecycleStatus}).
              </Alert>
            ) : (
              <div className="editorial-inset space-y-3 p-3.5">
                <Select
                  aria-label="Supervisor Closure Decision"
                  value={supDecision}
                  onChange={(e) => {
                    setSupDecision(e.target.value as SupervisorReviewDecision);
                    setConfirmClosureOpen(false);
                  }}
                >
                  <option value="APPROVED_FOR_CLOSURE">
                    APPROVED_FOR_CLOSURE (UNDER_REVIEW → CLOSED)
                  </option>
                  <option value="RETURNED_FOR_FURTHER_WORK">
                    RETURNED_FOR_FURTHER_WORK (UNDER_REVIEW → ACTIVE)
                  </option>
                </Select>
                <textarea
                  aria-label="Supervisor Closure Notes"
                  rows={3}
                  value={supNotes}
                  onChange={(e) => setSupNotes(e.target.value)}
                  placeholder="Document formal supervisor findings and closure authorization rationale (min 5 characters)..."
                  className="w-full rounded-md border border-border-strong bg-surface px-2.5 py-2 text-xs text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                />

                {supDecision === "APPROVED_FOR_CLOSURE" &&
                  readiness &&
                  readiness.mandatory_blockers.length === 0 &&
                  readiness.overridable_blockers.length > 0 && (
                    <div className="space-y-2 rounded-md border border-warning/45 bg-warning-soft p-3">
                      <label className="flex items-start gap-2 text-xs text-warning-foreground">
                        <input
                          type="checkbox"
                          aria-label="Approve Closure With Readiness Exception"
                          checked={allowException}
                          onChange={(e) => {
                            setAllowException(e.target.checked);
                            setConfirmClosureOpen(false);
                          }}
                          className="mt-0.5 accent-[#B57E37]"
                        />
                        <span>
                          Approve closure with explicit Supervisor Readiness Exception
                          (audits and persists overridden blockers:{" "}
                          {readiness.overridable_blockers.map((b) => b.code).join(", ")})
                        </span>
                      </label>
                      {allowException && (
                        <textarea
                          aria-label="Supervisor Exception Justification"
                          rows={2}
                          value={exceptionJustification}
                          onChange={(e) => setExceptionJustification(e.target.value)}
                          placeholder="Explain why remaining open tasks, pending evidence reviews, or unresolved entity candidates do not preclude case closure (min 15 characters)..."
                          className="w-full rounded-md border border-warning/50 bg-surface px-2.5 py-2 text-xs text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                        />
                      )}
                    </div>
                  )}

                {!confirmClosureOpen ? (
                  <Button
                    type="button"
                    disabled={
                      supNotes.trim().length < 5 ||
                      (supDecision === "APPROVED_FOR_CLOSURE" &&
                        Boolean(
                          readiness &&
                            (readiness.mandatory_blockers.length > 0 ||
                              (readiness.overridable_blockers.length > 0 &&
                                (!allowException ||
                                  exceptionJustification.trim().length < 15))),
                        ))
                    }
                    onClick={() => setConfirmClosureOpen(true)}
                  >
                    Review &amp; Confirm Decision
                  </Button>
                ) : (
                  <ConfirmationPanel
                    message={
                      <span>
                        Confirm supervisor decision <strong>{supDecision}</strong> on{" "}
                        {activeCaseCode}? Approved closure locks the case cleanly.
                      </span>
                    }
                    confirmLabel="Confirm Supervisor Decision"
                    busy={supReviewMutation.isPending}
                    onCancel={() => setConfirmClosureOpen(false)}
                    onConfirm={() => supReviewMutation.mutate()}
                  />
                )}
              </div>
            )}
          </section>

          <section className="editorial-panel space-y-3 p-4 text-xs lg:col-span-6">
            <SectionHeading
              title="Supervisor Decision Log"
              icon={<Clock className="h-3.5 w-3.5 text-accent" />}
            />
            {(supReviewsQuery.data?.length ?? 0) === 0 ? (
              <EmptyState
                title={`No formal supervisor closure decisions recorded for ${activeCaseCode}.`}
              />
            ) : (
              <div className="space-y-2">
                {supReviewsQuery.data!.map((sr) => (
                  <div key={sr.id} className="editorial-inset space-y-1.5 p-3">
                    <div className="flex items-center justify-between gap-2">
                      <strong>{sr.reviewer_username}</strong>
                      <Badge
                        variant={
                          sr.decision === "APPROVED_FOR_CLOSURE"
                            ? "verified"
                            : "caution"
                        }
                      >
                        {sr.decision}
                      </Badge>
                    </div>
                    <p className="text-foreground">{sr.notes}</p>
                    {sr.exception_approved && sr.exception_justification && (
                      <div className="rounded-sm border border-warning/40 bg-warning-soft px-2.5 py-1.5 text-[11px] text-warning-foreground">
                        <strong>
                          Documented Exception ({sr.overridden_blockers.join(", ")}):
                        </strong>{" "}
                        {sr.exception_justification}
                      </div>
                    )}
                    <div className="font-mono text-[10px] text-foreground-secondary">
                      {new Date(sr.created_at).toLocaleString()}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}

      {/* 6. ACTIVITY TIMELINE */}
      {activeTab === "timeline" && !isAdmin && (
        <section className="editorial-panel space-y-3 p-4 text-xs">
          <SectionHeading
            title={`Persisted Case Activity Timeline (${activityQuery.data?.total ?? 0})`}
            icon={<Activity className="h-3.5 w-3.5 text-accent" />}
            meta={
              <div className="flex flex-wrap items-center gap-2">
                <Input
                  aria-label="Filter Activity Action"
                  value={timelineActionFilter}
                  onChange={(e) => {
                    setTimelineActionFilter(e.target.value);
                    setTimelineOffset(0);
                  }}
                  placeholder="Filter action (e.g. TASK, REPORT, LIFECYCLE)..."
                  className="h-7 w-52 text-[11px]"
                />
                <Select
                  aria-label="Filter Activity Decision"
                  value={timelineDecisionFilter}
                  onChange={(e) => {
                    setTimelineDecisionFilter(e.target.value as "" | AuditDecision);
                    setTimelineOffset(0);
                  }}
                  className="h-7 w-36 text-[11px]"
                >
                  <option value="">All Decisions</option>
                  <option value="AUTHORIZED">AUTHORIZED</option>
                  <option value="DENIED">DENIED</option>
                </Select>
              </div>
            }
          />

          {(activityQuery.data?.items.length ?? 0) === 0 ? (
            <EmptyState title="No persisted audit activity matched filters." />
          ) : (
            <div className="divide-y divide-border rounded-md border border-border">
              {activityQuery.data!.items.map((item) => (
                <div
                  key={item.id}
                  className="flex flex-wrap items-start justify-between gap-2 px-3 py-2.5"
                >
                  <div className="space-y-0.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge
                        variant={item.decision === "AUTHORIZED" ? "verified" : "danger"}
                      >
                        {item.decision}
                      </Badge>
                      <span className="font-mono font-semibold text-foreground">
                        {item.action}
                      </span>
                      <span className="text-foreground-secondary">
                        by{" "}
                        <strong className="text-foreground">
                          {item.actor_username ?? "SYSTEM"}
                        </strong>
                      </span>
                    </div>
                    <div className="text-foreground">{item.query_summary}</div>
                    <div className="text-[11px] text-foreground-secondary">
                      {item.decision_reason}
                    </div>
                  </div>
                  <div className="font-mono text-[10px] text-foreground-secondary">
                    {new Date(item.created_at).toLocaleString()}
                  </div>
                </div>
              ))}
            </div>
          )}

          <Pagination
            offset={timelineOffset}
            limit={15}
            total={activityQuery.data?.total ?? 0}
            countShown={activityQuery.data?.items.length ?? 0}
            onOffsetChange={setTimelineOffset}
          />
        </section>
      )}

      {/* 7. CASE HANDOVER */}
      {activeTab === "handover" && !isAdmin && (
        <section className="editorial-panel space-y-4 p-4 text-xs">
          <SectionHeading
            title="Consolidated Case Handover Summary"
            meta={
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={handoverBusy !== null}
                  onClick={() => handleHandoverExport("json")}
                >
                  <FileJson className="h-3.5 w-3.5 text-accent" />
                  Download Handover JSON
                </Button>
                <Button
                  type="button"
                  size="sm"
                  disabled={handoverBusy !== null}
                  onClick={() => handleHandoverExport("pdf")}
                >
                  <Download className="h-3.5 w-3.5" />
                  Download Handover PDF
                </Button>
              </div>
            }
          />

          <div className="space-y-1">
            <label
              htmlFor="handover-notes-input"
              className="block text-[11px] font-medium text-foreground-secondary"
            >
              Analyst Handover Notes (Included in live preview &amp; JSON/PDF handover
              export)
            </label>
            <textarea
              id="handover-notes-input"
              aria-label="Handover Notes"
              rows={2}
              value={handoverNotes}
              onChange={(e) => setHandoverNotes(e.target.value)}
              placeholder="Summarize shift handoff context or open leads..."
              className="w-full rounded-md border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            />
          </div>

          {handoverQuery.data && (
            <div className="space-y-3">
              <Alert variant="caution">
                <div className="flex items-start gap-2">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning" />
                  <span>{handoverQuery.data.restraint_and_completeness_notice}</span>
                </div>
              </Alert>
              <MetadataGrid
                columns={4}
                items={[
                  {
                    label: "Team Size",
                    mono: true,
                    value: String(handoverQuery.data.team_members.length),
                  },
                  {
                    label: "Open / Done Tasks",
                    mono: true,
                    value: `${handoverQuery.data.open_tasks.length} / ${handoverQuery.data.completed_tasks.length}`,
                  },
                  {
                    label: "Unresolved Matches",
                    mono: true,
                    value: String(handoverQuery.data.unresolved_entity_candidates_count),
                  },
                  {
                    label: "Provenance Status",
                    mono: true,
                    value: handoverQuery.data.provenance_status,
                  },
                ]}
              />
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                <div className="editorial-inset p-3">
                  <div className="font-semibold text-foreground">
                    Outstanding Questions
                  </div>
                  <ul className="mt-1 list-disc space-y-1 pl-4 text-foreground-secondary">
                    {handoverQuery.data.outstanding_questions.map((q, i) => (
                      <li key={i}>{q}</li>
                    ))}
                  </ul>
                </div>
                <div className="editorial-inset p-3">
                  <div className="font-semibold text-foreground">
                    Missing Information Notices
                  </div>
                  <ul className="mt-1 list-disc space-y-1 pl-4 text-foreground-secondary">
                    {(handoverQuery.data.missing_information_notices.length > 0
                      ? handoverQuery.data.missing_information_notices
                      : ["All core records populated."]
                    ).map((m, i) => (
                      <li key={i}>{m}</li>
                    ))}
                  </ul>
                </div>
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
