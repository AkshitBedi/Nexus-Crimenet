import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  ArrowRight,
  ClipboardCheck,
  Clock,
  Database,
  FileText,
  GitBranch,
  Network,
  ScrollText,
  ShieldAlert,
  Users,
} from "lucide-react";
import { Link, useOutletContext } from "react-router-dom";

import {
  fetchCaseAssignments,
  fetchCaseAuditLogs,
  fetchClosureReadiness,
  fetchTemporalGraph,
  fetchWorkflowActivity,
  fetchWorkflowTasks,
  listCaseReports,
} from "@/api/client";
import type { WorkspaceOutletContext } from "@/components/layout/AppShell";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DataTable, type DataTableColumn } from "@/components/ui/data-table";
import { LoadingState } from "@/components/ui/empty-state";
import { MetadataGrid } from "@/components/ui/metadata-row";
import { PageHeader } from "@/components/ui/page-header";
import { SectionHeading } from "@/components/ui/section-heading";
import { extractErrorInfo } from "@/hooks/useCaseContext";
import { useAuthStore } from "@/store/authStore";
import type {
  ActivityTimelineItemSchema,
  EntityType,
  EvidenceRecordRead,
  EvidenceSourceType,
  InvestigationReportSummary,
  InvestigationTaskRead,
} from "@/types/api";

export function OverviewPage() {
  const user = useAuthStore((s) => s.user);
  const {
    activeCaseCode,
    caseDetail,
    entities,
    relationships,
    evidenceList,
    resolutionCandidates,
    isCaseAuthorized,
  } = useOutletContext<WorkspaceOutletContext>();

  const isSupervisorOrAdmin = user?.role === "SUPERVISOR" || user?.role === "ADMIN";
  const isAdmin = user?.role === "ADMIN";

  const graphQuery = useQuery({
    queryKey: ["overview-graph", activeCaseCode],
    queryFn: ({ signal }) =>
      fetchTemporalGraph(activeCaseCode, { include_isolated: true }, signal),
    enabled: isCaseAuthorized,
    retry: false,
  });

  const auditQuery = useQuery({
    queryKey: ["overview-audit", activeCaseCode],
    queryFn: ({ signal }) => fetchCaseAuditLogs(activeCaseCode, signal),
    enabled: isCaseAuthorized,
    retry: false,
  });

  const tasksQuery = useQuery({
    queryKey: ["overview-tasks", activeCaseCode],
    queryFn: ({ signal }) => fetchWorkflowTasks(activeCaseCode, {}, signal),
    enabled: isCaseAuthorized && !isAdmin,
    retry: false,
  });

  const readinessQuery = useQuery({
    queryKey: ["overview-readiness", activeCaseCode],
    queryFn: ({ signal }) => fetchClosureReadiness(activeCaseCode, signal),
    enabled: isCaseAuthorized && !isAdmin,
    retry: false,
  });

  const activityQuery = useQuery({
    queryKey: ["overview-activity", activeCaseCode],
    queryFn: ({ signal }) =>
      fetchWorkflowActivity(activeCaseCode, { limit: 6, offset: 0 }, signal),
    enabled: isCaseAuthorized && !isAdmin,
    retry: false,
  });

  const reportsQuery = useQuery({
    queryKey: ["overview-reports", activeCaseCode],
    queryFn: ({ signal }) => listCaseReports(activeCaseCode, signal),
    enabled: isCaseAuthorized && !isAdmin,
    retry: false,
  });

  const assignmentsQuery = useQuery({
    queryKey: ["overview-assignments", activeCaseCode],
    queryFn: ({ signal }) => fetchCaseAssignments(activeCaseCode, signal),
    enabled: isCaseAuthorized && isSupervisorOrAdmin,
    retry: false,
  });

  const entityCountsByType = useMemo(() => {
    const counts: Partial<Record<EntityType, number>> = {};
    for (const ent of entities) {
      counts[ent.entity_type] = (counts[ent.entity_type] ?? 0) + 1;
    }
    return Object.entries(counts) as Array<[EntityType, number]>;
  }, [entities]);

  const evidenceCountsBySource = useMemo(() => {
    const counts: Partial<Record<EvidenceSourceType, number>> = {};
    for (const ev of evidenceList) {
      counts[ev.source_type] = (counts[ev.source_type] ?? 0) + 1;
    }
    return Object.entries(counts) as Array<[EvidenceSourceType, number]>;
  }, [evidenceList]);

  const sortedIngestFeed = useMemo(
    () =>
      [...evidenceList].sort(
        (a, b) => new Date(b.ingested_at).getTime() - new Date(a.ingested_at).getTime(),
      ),
    [evidenceList],
  );

  const openTasks = useMemo(
    () =>
      (tasksQuery.data ?? []).filter(
        (t) => t.status === "OPEN" || t.status === "IN_PROGRESS" || t.status === "BLOCKED",
      ),
    [tasksQuery.data],
  );

  const topNodes = useMemo(() => {
    if (!graphQuery.data) return [];
    return [...graphQuery.data.nodes]
      .sort((a, b) => b.pagerank - a.pagerank)
      .slice(0, 5);
  }, [graphQuery.data]);

  const pendingResolutionCount = resolutionCandidates.filter(
    (c) => c.status === "PENDING_REVIEW",
  ).length;
  const auditErr = extractErrorInfo(auditQuery.error);
  const graph = graphQuery.data;
  const readiness = readinessQuery.data;

  const reviewedCount = readiness
    ? Math.max(0, readiness.total_evidence_count - readiness.pending_evidence_reviews_count)
    : 0;
  const reviewPct =
    readiness && readiness.total_evidence_count > 0
      ? Math.round((reviewedCount / readiness.total_evidence_count) * 100)
      : 0;

  const taskColumns: DataTableColumn<InvestigationTaskRead>[] = [
    {
      key: "code",
      header: "Code",
      render: (t) => <span className="font-mono font-medium">{t.task_code}</span>,
    },
    {
      key: "title",
      header: "Task",
      render: (t) => (
        <div>
          <div className="font-medium text-foreground">{t.title}</div>
          {t.assigned_to_username && (
            <div className="text-[10px] text-foreground-secondary">
              Assignee: {t.assigned_to_username}
            </div>
          )}
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (t) => (
        <Badge
          variant={
            t.status === "BLOCKED"
              ? "danger"
              : t.is_overdue
                ? "caution"
                : "default"
          }
        >
          {t.is_overdue ? `${t.status} · OVERDUE` : t.status}
        </Badge>
      ),
    },
  ];

  const reportColumns: DataTableColumn<InvestigationReportSummary>[] = [
    {
      key: "code",
      header: "Report",
      render: (r) => <span className="font-mono font-medium">{r.report_code}</span>,
    },
    {
      key: "ver",
      header: "Ver",
      render: (r) => <span className="font-mono">v{r.report_version}</span>,
    },
    {
      key: "prov",
      header: "Provenance",
      render: (r) => (
        <Badge
          variant={
            r.provenance_status === "VERIFIED"
              ? "verified"
              : r.provenance_status === "FAILED"
                ? "danger"
                : "muted"
          }
        >
          {r.provenance_status}
        </Badge>
      ),
    },
    {
      key: "date",
      header: "Generated",
      render: (r) => (
        <span className="font-mono text-[11px] text-foreground-secondary">
          {new Date(r.generated_at).toLocaleDateString()}
        </span>
      ),
    },
  ];

  const ingestColumns: DataTableColumn<EvidenceRecordRead>[] = [
    {
      key: "code",
      header: "Evidence",
      render: (ev) => <span className="font-mono font-medium">{ev.evidence_code}</span>,
    },
    {
      key: "type",
      header: "Source",
      render: (ev) => <Badge variant="muted">{ev.source_type}</Badge>,
    },
    {
      key: "agency",
      header: "Agency",
      render: (ev) => <span className="text-foreground-secondary">{ev.source_agency}</span>,
    },
    {
      key: "occurred",
      header: "Occurred",
      align: "right",
      render: (ev) => (
        <span className="font-mono text-[11px] text-foreground-secondary">
          {new Date(ev.occurred_at).toLocaleDateString()}
        </span>
      ),
    },
  ];

  const activityColumns: DataTableColumn<ActivityTimelineItemSchema>[] = [
    {
      key: "action",
      header: "Action",
      render: (a) => (
        <div>
          <div className="font-mono text-[11px] font-medium text-foreground">
            {a.action}
          </div>
          <div className="text-[11px] text-foreground-secondary">{a.decision_reason}</div>
        </div>
      ),
    },
    {
      key: "actor",
      header: "Actor",
      render: (a) => (
        <span className="font-mono text-[11px] text-foreground-secondary">
          {a.actor_username ?? "System"}
        </span>
      ),
    },
    {
      key: "decision",
      header: "Decision",
      align: "right",
      render: (a) => (
        <Badge variant={a.decision === "AUTHORIZED" ? "verified" : "danger"}>
          {a.decision}
        </Badge>
      ),
    },
  ];

  return (
    <div className="editorial-page">
      <PageHeader
        kicker={`Case Dossier · ${caseDetail?.case_code ?? activeCaseCode}`}
        title={caseDetail?.title ?? `Investigation Case ${activeCaseCode}`}
        description={
          caseDetail?.description ||
          "Evidence-grounded dossier uniting persisted entities, network topology, review progress, and audited team workflow."
        }
        badges={
          caseDetail && (
            <>
              <Badge variant="info">Lifecycle: {caseDetail.lifecycle_status}</Badge>
              <Badge variant="muted">Workflow v{caseDetail.workflow_version}</Badge>
              <Badge variant="default">{caseDetail.status}</Badge>
            </>
          )
        }
        actions={
          <>
            <Button asChild variant="default" size="sm">
              <Link to="/workspace/graph">
                <Network className="h-3.5 w-3.5" />
                Open Network Graph
              </Link>
            </Button>
            <Button asChild variant="outline" size="sm">
              <Link to="/workspace/workflow">
                <ClipboardCheck className="h-3.5 w-3.5" />
                Case Workflow
              </Link>
            </Button>
            <Button asChild variant="outline" size="sm">
              <Link to="/workspace/reports">
                <FileText className="h-3.5 w-3.5" />
                Reports
              </Link>
            </Button>
          </>
        }
      />

      {/* Core Case Telemetry Strip — Structured Editorial Metadata */}
      <section aria-label="Case Summary Metrics" className="editorial-panel p-4">
        <MetadataGrid
          columns={4}
          items={[
            {
              label: "Persisted Entities",
              value: (
                <span>
                  <strong className="font-mono text-sm">{entities.length}</strong>{" "}
                  <span className="text-[11px] font-normal text-foreground-secondary">
                    ({entityCountsByType.length} modalities)
                  </span>
                </span>
              ),
            },
            {
              label: "Dated Observations",
              value: (
                <span>
                  <strong className="font-mono text-sm">{relationships.length}</strong>{" "}
                  <span className="text-[11px] font-normal text-foreground-secondary">
                    ({graph ? `${graph.projected_edge_count} projected links` : "computing…"})
                  </span>
                </span>
              ),
            },
            {
              label: "Evidence Records",
              value: (
                <span>
                  <strong className="font-mono text-sm">{evidenceList.length}</strong>{" "}
                  <span className="text-[11px] font-normal text-foreground-secondary">
                    (
                    {evidenceCountsBySource.map(([t, c]) => `${t}:${c}`).join(" · ") ||
                      "none"}
                    )
                  </span>
                </span>
              ),
            },
            {
              label: "Network Topology",
              value: graph ? (
                <span className="font-mono text-[11px]">
                  {graph.community_count} communities · density{" "}
                  {graph.network_density.toFixed(3)} · {graph.bridge_entity_ids.length}{" "}
                  bridge(s)
                </span>
              ) : (
                "Computing graph metrics…"
              ),
            },
            {
              label: "Created Timestamp",
              mono: true,
              value: caseDetail
                ? new Date(caseDetail.created_at).toLocaleString()
                : "Loading…",
            },
            {
              label: "Entity Resolution Queue",
              value: (
                <Link
                  to="/workspace/resolution"
                  className="inline-flex items-center gap-1.5 font-medium text-foreground hover:underline"
                >
                  <Badge variant={pendingResolutionCount > 0 ? "caution" : "verified"}>
                    {pendingResolutionCount} PENDING_REVIEW
                  </Badge>
                  <span className="text-[11px] text-foreground-secondary">
                    / {resolutionCandidates.length} pairs
                  </span>
                </Link>
              ),
            },
            {
              label: "Live Provenance",
              value: readiness ? (
                <Badge
                  variant={
                    readiness.live_provenance_status === "VERIFIED"
                      ? "verified"
                      : readiness.live_provenance_status === "FAILED"
                        ? "danger"
                        : "muted"
                  }
                >
                  {readiness.live_provenance_status}
                </Badge>
              ) : (
                "—"
              ),
            },
            {
              label: "Case Lifecycle Reason",
              value: caseDetail?.lifecycle_reason || caseDetail?.review_notes || "Active investigation",
            },
          ]}
        />
      </section>

      <div className="grid gap-5 lg:grid-cols-12">
        {/* Left Column: Workflow Tasks, Evidence Review Progress, Team */}
        <div className="space-y-5 lg:col-span-6">
          <section className="editorial-panel space-y-3 p-4">
            <SectionHeading
              title="Evidence Review & Closure Readiness"
              icon={<ClipboardCheck className="h-3.5 w-3.5 text-accent" />}
              meta={
                <Link
                  to="/workspace/workflow"
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-[#3A4B40] hover:underline"
                >
                  Open Workflow <ArrowRight className="h-3 w-3" />
                </Link>
              }
            />
            {isAdmin ? (
              <p className="text-xs text-foreground-secondary">
                Operational evidence review and readiness controls are scoped to assigned
                Analysts and Supervisors.
              </p>
            ) : readiness ? (
              <div className="space-y-3 text-xs">
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="font-medium text-foreground">
                      Evidence Review Progress
                    </span>
                    <span className="font-mono text-foreground-secondary">
                      {reviewedCount} / {readiness.total_evidence_count} reviewed ({reviewPct}
                      %)
                    </span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-sm bg-surface-secondary">
                    <div
                      className="h-full bg-accent transition-all"
                      style={{ width: `${reviewPct}%` }}
                    />
                  </div>
                </div>
                <div className="grid grid-cols-3 gap-2 font-mono text-[11px]">
                  <div className="editorial-inset px-2.5 py-1.5">
                    <div className="text-[10px] text-foreground-secondary">Pending</div>
                    <div className="font-semibold text-foreground">
                      {readiness.pending_evidence_reviews_count}
                    </div>
                  </div>
                  <div className="editorial-inset px-2.5 py-1.5">
                    <div className="text-[10px] text-foreground-secondary">Flagged</div>
                    <div className="font-semibold text-warning-foreground">
                      {readiness.requires_further_investigation_count}
                    </div>
                  </div>
                  <div className="editorial-inset px-2.5 py-1.5">
                    <div className="text-[10px] text-foreground-secondary">Completed Tasks</div>
                    <div className="font-semibold text-verified-foreground">
                      {readiness.completed_tasks_count}
                    </div>
                  </div>
                </div>
              </div>
            ) : (
              <LoadingState label="Computing closure readiness…" />
            )}
          </section>

          {!isAdmin && (
            <section className="editorial-panel space-y-3 p-4">
              <SectionHeading
                title={`Pending Investigation Tasks (${openTasks.length})`}
                icon={<Clock className="h-3.5 w-3.5 text-accent" />}
                meta={
                  <Link
                    to="/workspace/workflow"
                    className="inline-flex items-center gap-1 text-[11px] font-medium text-[#3A4B40] hover:underline"
                  >
                    Manage Tasks <ArrowRight className="h-3 w-3" />
                  </Link>
                }
              />
              {tasksQuery.isPending ? (
                <LoadingState label="Loading investigation tasks…" />
              ) : (
                <DataTable
                  columns={taskColumns}
                  rows={openTasks.slice(0, 6)}
                  rowKey={(t) => t.id}
                  emptyMessage="No OPEN, IN_PROGRESS, or BLOCKED tasks in this case."
                />
              )}
            </section>
          )}

          <section className="editorial-panel space-y-3 p-4">
            <SectionHeading
              title="Assigned Team Members"
              icon={<Users className="h-3.5 w-3.5 text-accent" />}
            />
            {isSupervisorOrAdmin ? (
              assignmentsQuery.isPending ? (
                <LoadingState label="Loading case assignments…" />
              ) : (assignmentsQuery.data?.length ?? 0) === 0 ? (
                <p className="text-xs text-foreground-secondary">
                  No active user assignments returned for this case.
                </p>
              ) : (
                <div className="divide-y divide-border rounded-md border border-border">
                  {assignmentsQuery.data!.map((a) => (
                    <div
                      key={a.id}
                      className="flex items-center justify-between gap-2 px-3 py-2 text-xs"
                    >
                      <div>
                        <span className="font-medium text-foreground">
                          {a.target_username ?? a.user_id}
                        </span>{" "}
                        {a.target_full_name && (
                          <span className="text-foreground-secondary">
                            · {a.target_full_name}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1.5">
                        <Badge variant="muted">{a.target_role ?? "USER"}</Badge>
                        <Badge variant="info">{a.access_level}</Badge>
                      </div>
                    </div>
                  ))}
                </div>
              )
            ) : (
              <p className="text-xs text-foreground-secondary">
                Case roster management is scoped to Supervisor / Admin roles. Active session
                actor: <strong className="text-foreground">{user?.username}</strong> (
                {user?.role}).
              </p>
            )}
          </section>
        </div>

        {/* Right Column: Analytical Findings, Entity Composition, Recent Reports */}
        <div className="space-y-5 lg:col-span-6">
          <section className="editorial-panel space-y-3 p-4">
            <SectionHeading
              title="Important Network Findings & Composition"
              icon={<GitBranch className="h-3.5 w-3.5 text-accent" />}
              meta={
                <Link
                  to="/workspace/discovery"
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-[#3A4B40] hover:underline"
                >
                  Hidden Links <ArrowRight className="h-3 w-3" />
                </Link>
              }
            />
            <div className="grid gap-2 sm:grid-cols-3">
              {entityCountsByType.map(([type, count]) => (
                <div
                  key={type}
                  className="editorial-inset flex items-center justify-between px-2.5 py-1.5 text-xs"
                >
                  <span className="text-[11px] text-foreground-secondary">{type}</span>
                  <span className="font-mono font-semibold text-foreground">{count}</span>
                </div>
              ))}
            </div>

            {topNodes.length > 0 && (
              <div className="space-y-1.5 pt-1">
                <div className="editorial-kicker">Top Centrality Entities (PageRank)</div>
                <div className="divide-y divide-border rounded-md border border-border text-xs">
                  {topNodes.map((n) => (
                    <div
                      key={n.entity_id}
                      className="flex items-center justify-between gap-2 px-3 py-1.5"
                    >
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-foreground">
                          {n.display_label}
                        </span>
                        {(n.is_bridge || n.is_articulation_point) && (
                          <Badge variant="caution">Bridge</Badge>
                        )}
                      </div>
                      <span className="font-mono text-[11px] text-foreground-secondary">
                        deg {n.total_degree} · PR {n.pagerank.toFixed(3)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </section>

          {!isAdmin && (
            <section className="editorial-panel space-y-3 p-4">
              <SectionHeading
                title={`Recent Frozen Reports (${reportsQuery.data?.length ?? 0})`}
                icon={<FileText className="h-3.5 w-3.5 text-accent" />}
                meta={
                  <Link
                    to="/workspace/reports"
                    className="inline-flex items-center gap-1 text-[11px] font-medium text-[#3A4B40] hover:underline"
                  >
                    Reports &amp; Export <ArrowRight className="h-3 w-3" />
                  </Link>
                }
              />
              {reportsQuery.isPending ? (
                <LoadingState label="Loading report snapshots…" />
              ) : (
                <DataTable
                  columns={reportColumns}
                  rows={(reportsQuery.data ?? []).slice(0, 5)}
                  rowKey={(r) => r.id}
                  emptyMessage="No Milestone 9 frozen investigation reports generated yet."
                />
              )}
            </section>
          )}

          <section className="editorial-panel space-y-3 p-4">
            <SectionHeading
              title={`Ingestion & Evidence Registry (${sortedIngestFeed.length})`}
              icon={<Database className="h-3.5 w-3.5 text-accent" />}
              meta={
                <Link
                  to="/workspace/evidence"
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-[#3A4B40] hover:underline"
                >
                  Inspect Evidence <ArrowRight className="h-3 w-3" />
                </Link>
              }
            />
            <DataTable
              columns={ingestColumns}
              rows={sortedIngestFeed.slice(0, 6)}
              rowKey={(ev) => ev.id}
              emptyMessage="No ingested evidence records in this case."
            />
          </section>
        </div>
      </div>

      {/* Bottom Row: Audited Case Activity & Security Audit Trail */}
      <div className="grid gap-5 lg:grid-cols-2">
        {!isAdmin && (
          <section className="editorial-panel space-y-3 p-4">
            <SectionHeading
              title="Recent Workflow Activity"
              icon={<Activity className="h-3.5 w-3.5 text-accent" />}
            />
            {activityQuery.isPending ? (
              <LoadingState label="Loading activity timeline…" />
            ) : (
              <DataTable
                columns={activityColumns}
                rows={activityQuery.data?.items ?? []}
                rowKey={(a) => a.id}
                emptyMessage="No persisted workflow activity entries yet."
              />
            )}
          </section>
        )}

        <section className="editorial-panel space-y-3 p-4">
          <SectionHeading
            title="Case Audit Events (Supervisor / Admin)"
            icon={<ScrollText className="h-3.5 w-3.5 text-accent" />}
            meta={
              !auditErr.status ? (
                <Badge variant="muted">{auditQuery.data?.length ?? 0} entries</Badge>
              ) : null
            }
          />
          {auditQuery.isPending ? (
            <LoadingState label="Loading audit trail…" />
          ) : auditErr.status === 403 ? (
            <Alert variant="caution" className="flex items-start gap-2">
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
              <div>
                <div className="font-semibold">
                  Supervisor / Admin Scope Required (403)
                </div>
                <p>{auditErr.message}</p>
              </div>
            </Alert>
          ) : auditErr.message ? (
            <Alert variant="danger">{auditErr.message}</Alert>
          ) : (
            <div className="divide-y divide-border rounded-md border border-border text-xs">
              {(auditQuery.data ?? []).slice(0, 6).map((log) => (
                <div
                  key={log.id}
                  className="flex items-center justify-between gap-2 px-3 py-2"
                >
                  <div className="min-w-0">
                    <div className="font-mono text-[11px] font-medium text-foreground">
                      {log.action}
                    </div>
                    <div className="truncate text-[11px] text-foreground-secondary">
                      {log.decision_reason}
                    </div>
                  </div>
                  <Badge variant={log.decision === "AUTHORIZED" ? "verified" : "danger"}>
                    {log.decision}
                  </Badge>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
