import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Download,
  FileJson,
  FileSpreadsheet,
  FileText,
  Lock,
  ShieldCheck,
  ShieldX,
} from "lucide-react";
import { useOutletContext } from "react-router-dom";

import {
  downloadCaseReportExport,
  fetchCaseReport,
  generateCaseReport,
  listCaseReports,
} from "@/api/client";
import type { WorkspaceOutletContext } from "@/components/layout/AppShell";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, LoadingState } from "@/components/ui/empty-state";
import { MetadataGrid } from "@/components/ui/metadata-row";
import { PageHeader } from "@/components/ui/page-header";
import { SectionHeading } from "@/components/ui/section-heading";
import { Select } from "@/components/ui/select";
import { extractErrorInfo } from "@/hooks/useCaseContext";
import { useAuthStore } from "@/store/authStore";
import type {
  InvestigationReportRead,
  ReportProvenanceStatus,
} from "@/types/api";

type ReportSectionFilter =
  | "all"
  | "metadata"
  | "summary"
  | "entities"
  | "relationships"
  | "network"
  | "evidence"
  | "temporal"
  | "limitations";

const SECTION_TABS: Array<{ id: ReportSectionFilter; label: string }> = [
  { id: "all", label: "All Sections" },
  { id: "metadata", label: "A. Metadata" },
  { id: "summary", label: "B. Summary" },
  { id: "entities", label: "C. Entities" },
  { id: "relationships", label: "D. Relationships" },
  { id: "network", label: "E. Network" },
  { id: "evidence", label: "F. Evidence & Provenance" },
  { id: "temporal", label: "G. Temporal" },
  { id: "limitations", label: "H. Limitations" },
];

function provenanceBadgeVariant(
  status: ReportProvenanceStatus | string,
): "verified" | "danger" | "muted" {
  if (status === "VERIFIED") return "verified";
  if (status === "FAILED") return "danger";
  return "muted";
}

function triggerBrowserDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function ReportsPage() {
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.user);
  const { activeCaseCode, entities, isCaseAuthorized } =
    useOutletContext<WorkspaceOutletContext>();

  const [selectedReportId, setSelectedReportId] = useState<string | null>(null);
  const [sectionFilter, setSectionFilter] = useState<ReportSectionFilter>("all");
  const [analystNotes, setAnalystNotes] = useState("");
  const [includeHiddenPaths, setIncludeHiddenPaths] = useState(true);
  const [focusSourceId, setFocusSourceId] = useState("");
  const [focusTargetId, setFocusTargetId] = useState("");
  const [maxHops, setMaxHops] = useState("4");
  const [exportState, setExportState] = useState<{
    busy: "pdf" | "json" | null;
    message: string | null;
    error: string | null;
  }>({ busy: null, message: null, error: null });

  useEffect(() => {
    setSelectedReportId(null);
    setSectionFilter("all");
    setFocusSourceId("");
    setFocusTargetId("");
    setExportState({ busy: null, message: null, error: null });
  }, [activeCaseCode]);

  const isAdminRole = user?.role === "ADMIN";

  const reportsListQuery = useQuery({
    queryKey: ["case-reports", activeCaseCode],
    queryFn: ({ signal }) => listCaseReports(activeCaseCode, signal),
    enabled: isCaseAuthorized && !isAdminRole,
    retry: false,
  });

  const resolvedReportId = useMemo(() => {
    const rows = reportsListQuery.data ?? [];
    if (selectedReportId && rows.some((r) => r.id === selectedReportId)) {
      return selectedReportId;
    }
    return rows[0]?.id ?? null;
  }, [reportsListQuery.data, selectedReportId]);

  const reportDetailQuery = useQuery({
    queryKey: ["case-report-detail", activeCaseCode, resolvedReportId],
    queryFn: ({ signal }) =>
      fetchCaseReport(activeCaseCode, resolvedReportId!, signal),
    enabled: isCaseAuthorized && !isAdminRole && Boolean(resolvedReportId),
    retry: false,
  });

  const generateMutation = useMutation({
    mutationFn: () => {
      const hasCustomPair = Boolean(focusSourceId && focusTargetId);
      return generateCaseReport(activeCaseCode, {
        analyst_notes: analystNotes.trim() || null,
        include_hidden_paths: includeHiddenPaths,
        focus_source_entity_id: hasCustomPair ? focusSourceId : null,
        focus_target_entity_id: hasCustomPair ? focusTargetId : null,
        max_hops: Number(maxHops),
      });
    },
    onSuccess: async (created: InvestigationReportRead) => {
      setSelectedReportId(created.id);
      setExportState({
        busy: null,
        message: `Generated frozen snapshot ${created.report_code} (v${created.report_version}).`,
        error: null,
      });
      await queryClient.invalidateQueries({
        queryKey: ["case-reports", activeCaseCode],
      });
      queryClient.setQueryData(
        ["case-report-detail", activeCaseCode, created.id],
        created,
      );
      await queryClient.invalidateQueries({
        queryKey: ["audit-logs", activeCaseCode],
      });
    },
  });

  async function handleExport(format: "pdf" | "json") {
    const activeReport = reportDetailQuery.data;
    if (!activeReport) return;

    setExportState({ busy: format, message: null, error: null });
    try {
      const { blob, filename } = await downloadCaseReportExport(
        activeCaseCode,
        activeReport.id,
        format,
      );
      triggerBrowserDownload(blob, filename);
      setExportState({
        busy: null,
        message: `Downloaded ${filename} (${format.toUpperCase()} export recorded in AuditLog).`,
        error: null,
      });
      await queryClient.invalidateQueries({
        queryKey: ["audit-logs", activeCaseCode],
      });
    } catch (err) {
      const info = extractErrorInfo(err);
      setExportState({
        busy: null,
        message: null,
        error:
          info.message || `Failed to export ${format.toUpperCase()} report.`,
      });
    }
  }

  const listError = extractErrorInfo(reportsListQuery.error);
  const detailError = extractErrorInfo(reportDetailQuery.error);
  const generateError = extractErrorInfo(generateMutation.error);
  const activeReport = reportDetailQuery.data;
  const doc = activeReport?.document;
  const showSection = (id: Exclude<ReportSectionFilter, "all">) =>
    sectionFilter === "all" || sectionFilter === id;

  const pairSelectionInvalid =
    (Boolean(focusSourceId) && !focusTargetId) ||
    (!focusSourceId && Boolean(focusTargetId)) ||
    (Boolean(focusSourceId) && focusSourceId === focusTargetId);

  if (isAdminRole) {
    return (
      <div className="editorial-page max-w-4xl">
        <Alert variant="caution" data-testid="reports-role-restricted">
          <div className="flex items-start gap-2.5">
            <Lock className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
            <div className="space-y-1">
              <div className="font-semibold">
                Investigative Reports Scoped to Assigned Analysts &amp; Supervisors
              </div>
              <p className="text-xs text-foreground-secondary">
                Role <span className="font-mono text-foreground">{user?.role}</span>{" "}
                retains audit and assignment governance permissions without direct
                investigative evidence extraction. Switch to an authorized Analyst or
                Supervisor account to generate or export case reports.
              </p>
            </div>
          </div>
        </Alert>
      </div>
    );
  }

  return (
    <div className="editorial-page">
      <PageHeader
        kicker={`Case ${activeCaseCode} · Frozen Case Deliverables`}
        title={`Investigation Reports & Evidence Export — ${activeCaseCode}`}
        description="Generate tamper-evident, SHA-256 verified frozen snapshots backed exclusively by persisted case records, network rankings, and temporal analysis."
        badges={<Badge variant="caution">Synthetic Data Only</Badge>}
        actions={
          <Badge variant="muted">
            {user?.username} ({user?.role})
          </Badge>
        }
      />

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Left Rail */}
        <div className="space-y-5 lg:col-span-4">
          <section className="editorial-panel space-y-3 p-4 text-xs">
            <SectionHeading
              title="1. Generate Frozen Report"
              meta={<Badge variant="muted">Schema v1.0</Badge>}
            />

            <div className="space-y-1">
              <label
                htmlFor="report-analyst-notes"
                className="block text-[11px] font-medium text-foreground-secondary"
              >
                Analyst Notes (Optional, included in Section H)
              </label>
              <textarea
                id="report-analyst-notes"
                aria-label="Analyst Notes"
                rows={3}
                maxLength={4000}
                value={analystNotes}
                onChange={(e) => setAnalystNotes(e.target.value)}
                placeholder="Document investigative scope, pending verification leads, or caveats..."
                className="w-full rounded-md border border-border-strong bg-surface px-2.5 py-2 text-xs text-foreground placeholder:text-foreground-secondary/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              />
            </div>

            <div className="flex items-center gap-2 pt-0.5">
              <input
                id="report-include-paths"
                type="checkbox"
                checked={includeHiddenPaths}
                onChange={(e) => setIncludeHiddenPaths(e.target.checked)}
                className="h-3.5 w-3.5 accent-[#556A5C]"
              />
              <label htmlFor="report-include-paths" className="text-xs text-foreground">
                Include hidden-link discovery &amp; pairwise restraint evaluation
              </label>
            </div>

            {includeHiddenPaths && (
              <div className="editorial-inset grid grid-cols-1 gap-2.5 p-3">
                <div className="space-y-1">
                  <label
                    htmlFor="report-focus-source"
                    className="editorial-kicker block"
                  >
                    Focus Source Entity (Optional)
                  </label>
                  <Select
                    id="report-focus-source"
                    aria-label="Focus Source Entity"
                    value={focusSourceId}
                    onChange={(e) => setFocusSourceId(e.target.value)}
                  >
                    <option value="">Auto-select highest PageRank entity</option>
                    {entities.map((ent) => (
                      <option key={ent.id} value={ent.id}>
                        {ent.display_label} ({ent.entity_type})
                      </option>
                    ))}
                  </Select>
                </div>

                <div className="space-y-1">
                  <label
                    htmlFor="report-focus-target"
                    className="editorial-kicker block"
                  >
                    Focus Target Entity (Optional)
                  </label>
                  <Select
                    id="report-focus-target"
                    aria-label="Focus Target Entity"
                    value={focusTargetId}
                    onChange={(e) => setFocusTargetId(e.target.value)}
                  >
                    <option value="">Auto-select comparison entity</option>
                    {entities.map((ent) => (
                      <option key={ent.id} value={ent.id}>
                        {ent.display_label} ({ent.entity_type})
                      </option>
                    ))}
                  </Select>
                </div>

                <div className="space-y-1">
                  <label
                    htmlFor="report-max-hops"
                    className="editorial-kicker block"
                  >
                    Max Discovery Hops
                  </label>
                  <Select
                    id="report-max-hops"
                    aria-label="Max Discovery Hops"
                    value={maxHops}
                    onChange={(e) => setMaxHops(e.target.value)}
                  >
                    <option value="2">2 hops</option>
                    <option value="3">3 hops</option>
                    <option value="4">4 hops (default)</option>
                    <option value="5">5 hops</option>
                    <option value="6">6 hops</option>
                  </Select>
                </div>
              </div>
            )}

            {pairSelectionInvalid && (
              <Alert variant="caution">
                Select both a distinct Source and Target entity, or leave both on
                Auto-select.
              </Alert>
            )}

            {generateError.message && (
              <Alert variant="danger" data-testid="report-generate-error">
                Report generation failed ({generateError.status ?? "Error"}):{" "}
                {generateError.message}
              </Alert>
            )}

            <Button
              type="button"
              variant="default"
              className="w-full"
              disabled={generateMutation.isPending || pairSelectionInvalid}
              onClick={() => generateMutation.mutate()}
            >
              <FileText className="h-3.5 w-3.5" />
              {generateMutation.isPending
                ? `Generating Snapshot for ${activeCaseCode}…`
                : `Generate Frozen Report (${activeCaseCode})`}
            </Button>
          </section>

          <section className="editorial-panel space-y-3 p-4 text-xs">
            <SectionHeading
              title="2. Saved Case Snapshots"
              meta={<Badge variant="muted">{reportsListQuery.data?.length ?? 0}</Badge>}
            />

            {reportsListQuery.isLoading ? (
              <LoadingState label={`Loading saved reports for ${activeCaseCode}…`} />
            ) : listError.message ? (
              <Alert variant="danger">
                Failed to load reports ({listError.status ?? "Error"}):{" "}
                {listError.message}
              </Alert>
            ) : (reportsListQuery.data?.length ?? 0) === 0 ? (
              <div
                className="rounded-md border border-dashed border-border-strong bg-surface-secondary/45 p-4 text-xs text-foreground-secondary"
                data-testid="reports-empty-state"
              >
                No investigation reports have been generated for {activeCaseCode} yet.
                Generate a frozen snapshot above to preview and export PDF/JSON artifacts.
              </div>
            ) : (
              <div className="space-y-2">
                {reportsListQuery.data!.map((item) => {
                  const isSelected = item.id === resolvedReportId;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        setSelectedReportId(item.id);
                        setExportState({ busy: null, message: null, error: null });
                      }}
                      className={`w-full rounded-md border px-3 py-2.5 text-left text-xs transition-colors ${
                        isSelected
                          ? "border-accent bg-accent-soft/65 text-foreground"
                          : "border-border bg-surface text-foreground-secondary hover:bg-surface-secondary/60"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono font-semibold text-foreground">
                          {item.report_code}
                        </span>
                        <Badge
                          variant={provenanceBadgeVariant(item.provenance_status)}
                        >
                          {item.provenance_status}
                        </Badge>
                      </div>
                      <div className="mt-1 flex items-center justify-between text-[10px]">
                        <span>
                          v{item.report_version} · {item.generated_by_username} (
                          {item.generated_by_role})
                        </span>
                        <span className="font-mono">
                          {new Date(item.generated_at).toLocaleString()}
                        </span>
                      </div>
                      <div className="mt-1 font-mono text-[10px] text-foreground-secondary">
                        {item.entity_count} entities · {item.relationship_count} rels ·{" "}
                        {item.evidence_count} evidence
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </section>
        </div>

        {/* Right Document Sheet */}
        <div className="lg:col-span-8">
          <section className="editorial-panel space-y-4 p-5">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-3">
              <div className="space-y-1">
                <h2 className="text-sm font-semibold text-foreground">
                  3. Report Preview &amp; Verified Exports
                </h2>
                {activeReport && (
                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-foreground-secondary">
                    <span className="font-mono font-semibold text-foreground">
                      {activeReport.report_code}
                    </span>
                    <span>· Version {activeReport.report_version}</span>
                    <span>· Schema v{activeReport.report_schema_version}</span>
                    <Badge
                      variant={provenanceBadgeVariant(activeReport.provenance_status)}
                      data-testid="report-provenance-badge"
                    >
                      Provenance: {activeReport.provenance_status}
                    </Badge>
                  </div>
                )}
              </div>

              {activeReport && (
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={exportState.busy !== null}
                    onClick={() => handleExport("json")}
                  >
                    <FileJson className="h-3.5 w-3.5 text-accent" />
                    {exportState.busy === "json" ? "Exporting JSON…" : "Download JSON"}
                  </Button>
                  <Button
                    type="button"
                    variant="default"
                    size="sm"
                    disabled={exportState.busy !== null}
                    onClick={() => handleExport("pdf")}
                  >
                    <Download className="h-3.5 w-3.5" />
                    {exportState.busy === "pdf" ? "Rendering PDF…" : "Download PDF"}
                  </Button>
                </div>
              )}
            </div>

            {exportState.message && (
              <Alert variant="verified" data-testid="report-export-success">
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-verified" />
                  <span>{exportState.message}</span>
                </div>
              </Alert>
            )}

            {exportState.error && (
              <Alert variant="danger" data-testid="report-export-error">
                {exportState.error}
              </Alert>
            )}

            {detailError.message && (
              <Alert variant="danger">
                Failed to load report snapshot ({detailError.status ?? "Error"}):{" "}
                {detailError.message}
              </Alert>
            )}

            {!resolvedReportId ? (
              <EmptyState
                title={`No Report Snapshot Selected (${activeCaseCode})`}
                description="Generate a frozen snapshot on the left or select an existing saved snapshot to inspect all 8 analytical sections and download PDF/JSON deliverables."
              />
            ) : reportDetailQuery.isLoading ? (
              <LoadingState label="Loading frozen report snapshot…" />
            ) : doc ? (
              <div className="space-y-5">
                <div
                  className="flex flex-wrap gap-1 border-b border-border pb-3"
                  role="tablist"
                  aria-label="Report Sections"
                >
                  {SECTION_TABS.map((tab) => (
                    <button
                      key={tab.id}
                      type="button"
                      role="tab"
                      aria-selected={sectionFilter === tab.id}
                      onClick={() => setSectionFilter(tab.id)}
                      className={`rounded-sm border px-2.5 py-1 text-[11px] font-medium transition-colors ${
                        sectionFilter === tab.id
                          ? "border-accent bg-accent-soft text-foreground"
                          : "border-border bg-surface text-foreground-secondary hover:text-foreground"
                      }`}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>

                {/* Section A */}
                {showSection("metadata") && (
                  <section className="editorial-inset space-y-3 p-4">
                    <div className="flex items-center justify-between">
                      <h3 className="editorial-kicker text-foreground">
                        A. Report Metadata &amp; Integrity Snapshot
                      </h3>
                      <Badge variant="caution">
                        {doc.metadata.is_synthetic_demo ? "Synthetic Case" : "Operational"}
                      </Badge>
                    </div>
                    <MetadataGrid
                      columns={2}
                      items={[
                        {
                          label: "Case",
                          value: `${doc.metadata.case_code} — ${doc.metadata.case_title}`,
                        },
                        {
                          label: "Report ID",
                          mono: true,
                          value: `${doc.metadata.report_code} (v${doc.metadata.report_version})`,
                        },
                        {
                          label: "Generated (UTC)",
                          mono: true,
                          value: new Date(doc.metadata.generated_at).toISOString(),
                        },
                        {
                          label: "Actor",
                          value: `${doc.metadata.generated_by.username} (${doc.metadata.generated_by.role})`,
                        },
                        {
                          label: "Snapshot SHA-256",
                          mono: true,
                          span: 2,
                          value: (
                            <span className="break-all">
                              {doc.metadata.snapshot_sha256}
                            </span>
                          ),
                        },
                      ]}
                    />
                    <Alert variant="caution">{doc.metadata.synthetic_disclaimer}</Alert>
                  </section>
                )}

                {/* Section B */}
                {showSection("summary") && (
                  <section className="editorial-inset space-y-3 p-4">
                    <h3 className="editorial-kicker text-foreground">
                      B. Executive Summary
                    </h3>
                    <p className="text-xs leading-relaxed text-foreground">
                      {doc.executive_summary.case_overview}
                    </p>
                    <MetadataGrid
                      columns={4}
                      items={[
                        {
                          label: "Entities",
                          mono: true,
                          value: String(doc.executive_summary.entity_count),
                        },
                        {
                          label: "Observations",
                          mono: true,
                          value: String(doc.executive_summary.relationship_count),
                        },
                        {
                          label: "Evidence Artifacts",
                          mono: true,
                          value: String(doc.executive_summary.evidence_count),
                        },
                        {
                          label: "Pending Matches",
                          mono: true,
                          value: String(doc.executive_summary.pending_resolution_count),
                        },
                      ]}
                    />
                    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                      <div className="space-y-1 text-xs">
                        <div className="font-semibold text-foreground">
                          Key Persisted Findings
                        </div>
                        <ul className="list-disc space-y-1 pl-4 text-foreground-secondary">
                          {doc.executive_summary.key_findings.map((item, i) => (
                            <li key={i}>{item}</li>
                          ))}
                        </ul>
                      </div>
                      <div className="space-y-1 text-xs">
                        <div className="font-semibold text-foreground">
                          Limitations &amp; Unresolved Questions
                        </div>
                        <ul className="list-disc space-y-1 pl-4 text-foreground-secondary">
                          {doc.executive_summary.unresolved_questions.map((item, i) => (
                            <li key={`uq-${i}`}>{item}</li>
                          ))}
                          {doc.executive_summary.important_limitations.map((item, i) => (
                            <li key={`lim-${i}`}>{item}</li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  </section>
                )}

                {/* Section C */}
                {showSection("entities") && (
                  <section className="editorial-inset space-y-3 p-4">
                    <div className="flex items-center justify-between">
                      <h3 className="editorial-kicker text-foreground">
                        C. Entity Intelligence ({doc.entity_intelligence.included_count}{" "}
                        of {doc.entity_intelligence.total_count})
                      </h3>
                      <Badge variant="muted">
                        {doc.entity_intelligence.resolution_candidates.length} resolution
                        candidate(s)
                      </Badge>
                    </div>
                    {doc.entity_intelligence.items.length === 0 ? (
                      <p className="text-xs text-foreground-secondary">
                        No persisted entities exist for this case.
                      </p>
                    ) : (
                      <div className="overflow-x-auto rounded-sm border border-border bg-surface">
                        <table className="w-full border-collapse text-left text-[11px]">
                          <thead className="border-b border-border bg-surface-secondary font-mono text-[10px] uppercase text-foreground-secondary">
                            <tr>
                              <th className="px-2.5 py-1.5">Display Label</th>
                              <th className="px-2.5 py-1.5">Type</th>
                              <th className="px-2.5 py-1.5">Canonical Key</th>
                              <th className="px-2.5 py-1.5">Evidence Refs</th>
                              <th className="px-2.5 py-1.5">Resolution Status</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-border">
                            {doc.entity_intelligence.items.slice(0, 40).map((ent) => (
                              <tr key={ent.entity_id}>
                                <td className="px-2.5 py-1.5 font-medium text-foreground">
                                  {ent.display_label}
                                </td>
                                <td className="px-2.5 py-1.5">
                                  <Badge variant="muted">{ent.entity_type}</Badge>
                                </td>
                                <td className="px-2.5 py-1.5 font-mono text-foreground-secondary">
                                  {ent.canonical_key}
                                </td>
                                <td className="px-2.5 py-1.5 font-mono text-foreground">
                                  {ent.evidence_codes.join(", ") || "—"}
                                </td>
                                <td className="px-2.5 py-1.5 text-foreground-secondary">
                                  {ent.resolution_status}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </section>
                )}

                {/* Section D */}
                {showSection("relationships") && (
                  <section className="editorial-inset space-y-3 p-4">
                    <h3 className="editorial-kicker text-foreground">
                      D. Relationship Intelligence (Observed vs. Aggregated)
                    </h3>
                    <p className="text-xs text-foreground-secondary">
                      {doc.relationship_intelligence.distinction_note}
                    </p>

                    <div className="space-y-1.5">
                      <div className="text-xs font-semibold text-foreground">
                        Observed Dated Relationships (
                        {doc.relationship_intelligence.observed_included_count})
                      </div>
                      {doc.relationship_intelligence.observed_relationships.length === 0 ? (
                        <p className="text-xs text-foreground-secondary">
                          No persisted relationship observations recorded.
                        </p>
                      ) : (
                        <div className="overflow-x-auto rounded-sm border border-border bg-surface">
                          <table className="w-full border-collapse text-left text-[11px]">
                            <thead className="border-b border-border bg-surface-secondary font-mono text-[10px] uppercase text-foreground-secondary">
                              <tr>
                                <th className="px-2.5 py-1.5">Directed Pair</th>
                                <th className="px-2.5 py-1.5">Relation Type</th>
                                <th className="px-2.5 py-1.5">Timestamp (UTC)</th>
                                <th className="px-2.5 py-1.5">Weight</th>
                                <th className="px-2.5 py-1.5">Evidence Ref</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-border">
                              {doc.relationship_intelligence.observed_relationships
                                .slice(0, 35)
                                .map((rel) => (
                                  <tr key={rel.observation_id}>
                                    <td className="px-2.5 py-1.5 text-foreground">
                                      {rel.source_label} → {rel.target_label}
                                    </td>
                                    <td className="px-2.5 py-1.5 font-mono text-foreground-secondary">
                                      {rel.relation_type}
                                    </td>
                                    <td className="px-2.5 py-1.5 font-mono text-foreground-secondary">
                                      {new Date(rel.occurred_at).toISOString()}
                                    </td>
                                    <td className="px-2.5 py-1.5 font-mono">
                                      {rel.weight.toFixed(2)}
                                    </td>
                                    <td className="px-2.5 py-1.5 font-mono text-foreground">
                                      {rel.evidence_code} ({rel.source_type})
                                    </td>
                                  </tr>
                                ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>

                    <div className="space-y-1.5 border-t border-border pt-3">
                      <div className="flex items-center gap-2 text-xs font-semibold text-foreground">
                        <FileSpreadsheet className="h-3.5 w-3.5 text-warning" />
                        <span>
                          Analytical Aggregated Relationships (
                          {doc.relationship_intelligence.aggregated_included_count})
                        </span>
                      </div>
                      {doc.relationship_intelligence.analytical_aggregated_relationships
                        .length === 0 ? (
                        <p className="text-xs text-foreground-secondary">
                          No aggregated projections computed.
                        </p>
                      ) : (
                        <div className="overflow-x-auto rounded-sm border border-border bg-surface">
                          <table className="w-full border-collapse text-left text-[11px]">
                            <thead className="border-b border-border bg-surface-secondary font-mono text-[10px] uppercase text-foreground-secondary">
                              <tr>
                                <th className="px-2.5 py-1.5">Projected Pair</th>
                                <th className="px-2.5 py-1.5">Support</th>
                                <th className="px-2.5 py-1.5">Noisy-OR Weight</th>
                                <th className="px-2.5 py-1.5">Evidence Codes</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-border">
                              {doc.relationship_intelligence.analytical_aggregated_relationships
                                .slice(0, 25)
                                .map((agg, idx) => (
                                  <tr
                                    key={`${agg.source_entity_id}-${agg.target_entity_id}-${idx}`}
                                  >
                                    <td className="px-2.5 py-1.5 text-foreground">
                                      {agg.source_label} → {agg.target_label}
                                    </td>
                                    <td className="px-2.5 py-1.5 font-mono text-foreground-secondary">
                                      {agg.observation_count} obs /{" "}
                                      {agg.distinct_source_count} src
                                    </td>
                                    <td className="px-2.5 py-1.5 font-mono">
                                      {agg.aggregated_weight.toFixed(3)}
                                    </td>
                                    <td className="px-2.5 py-1.5 font-mono text-foreground">
                                      {agg.evidence_codes.join(", ")}
                                    </td>
                                  </tr>
                                ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  </section>
                )}

                {/* Section E */}
                {showSection("network") && (
                  <section className="editorial-inset space-y-3 p-4">
                    <h3 className="editorial-kicker text-foreground">
                      E. Network Analysis &amp; Path Ranking
                    </h3>
                    <Alert variant="caution">
                      <div className="flex items-start gap-2">
                        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning" />
                        <span>{doc.network_analysis.scoring_restraint_notice}</span>
                      </div>
                    </Alert>
                    <p className="text-xs text-foreground-secondary">
                      {doc.network_analysis.methodology_note}
                    </p>
                    {doc.network_analysis.hidden_link_findings.length > 0 ? (
                      <div className="space-y-2">
                        <div className="text-xs font-semibold text-foreground">
                          Candidate Multi-Hop Paths (
                          {doc.network_analysis.analyzed_pair_label})
                        </div>
                        {doc.network_analysis.hidden_link_findings.map((path) => (
                          <div
                            key={path.rank}
                            className="rounded-sm border border-border bg-surface p-2.5 text-xs"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="font-medium text-foreground">
                                #{path.rank}: {path.path_labels.join(" → ")}
                              </span>
                              <Badge variant="muted">
                                Score {path.ranking_score.toFixed(3)} · {path.hop_count}{" "}
                                hop(s) · {path.independent_source_count} source(s)
                              </Badge>
                            </div>
                            <div className="mt-1 font-mono text-[11px] text-foreground-secondary">
                              Evidence: {path.evidence_codes.join(", ")}
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="text-xs text-foreground-secondary">
                        No multi-hop hidden path findings available for this case or
                        selected pair.
                      </p>
                    )}
                  </section>
                )}

                {/* Section F */}
                {showSection("evidence") && (
                  <section className="editorial-inset space-y-3 p-4">
                    <h3 className="editorial-kicker text-foreground">
                      F. Evidence Assessment &amp; Provenance Verification
                    </h3>
                    <Alert
                      variant={
                        doc.evidence_assessment.provenance_verification.status ===
                        "VERIFIED"
                          ? "verified"
                          : doc.evidence_assessment.provenance_verification.status ===
                              "FAILED"
                            ? "danger"
                            : "default"
                      }
                    >
                      <div className="flex items-start gap-2">
                        {doc.evidence_assessment.provenance_verification.status ===
                        "FAILED" ? (
                          <ShieldX className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
                        ) : (
                          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-verified" />
                        )}
                        <div className="space-y-0.5 text-xs">
                          <div className="font-semibold">
                            Status:{" "}
                            {doc.evidence_assessment.provenance_verification.status} (
                            {
                              doc.evidence_assessment.provenance_verification
                                .case_block_count
                            }{" "}
                            case blocks /{" "}
                            {
                              doc.evidence_assessment.provenance_verification
                                .total_chain_blocks_checked
                            }{" "}
                            total checked)
                          </div>
                          <p>
                            {
                              doc.evidence_assessment.provenance_verification
                                .tamper_evident_notice
                            }
                          </p>
                          <p className="text-foreground-secondary">
                            {doc.evidence_assessment.provenance_verification.honesty_note}
                          </p>
                        </div>
                      </div>
                    </Alert>

                    {doc.evidence_assessment.evidence_items.length === 0 ? (
                      <p className="text-xs text-foreground-secondary">
                        No evidence records exist for this case.
                      </p>
                    ) : (
                      <div className="overflow-x-auto rounded-sm border border-border bg-surface">
                        <table className="w-full border-collapse text-left text-[11px]">
                          <thead className="border-b border-border bg-surface-secondary font-mono text-[10px] uppercase text-foreground-secondary">
                            <tr>
                              <th className="px-2.5 py-1.5">Code</th>
                              <th className="px-2.5 py-1.5">Type</th>
                              <th className="px-2.5 py-1.5">Agency</th>
                              <th className="px-2.5 py-1.5">Occurred (UTC)</th>
                              <th className="px-2.5 py-1.5">Prov Status</th>
                              <th className="px-2.5 py-1.5">Block / SHA-256</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-border">
                            {doc.evidence_assessment.evidence_items.map((ev) => (
                              <tr key={ev.evidence_id}>
                                <td className="px-2.5 py-1.5 font-mono font-medium text-foreground">
                                  {ev.evidence_code}
                                </td>
                                <td className="px-2.5 py-1.5">{ev.source_type}</td>
                                <td className="px-2.5 py-1.5 text-foreground-secondary">
                                  {ev.source_agency}
                                </td>
                                <td className="px-2.5 py-1.5 font-mono text-foreground-secondary">
                                  {new Date(ev.occurred_at).toISOString()}
                                </td>
                                <td className="px-2.5 py-1.5">
                                  <Badge
                                    variant={provenanceBadgeVariant(ev.provenance_status)}
                                  >
                                    {ev.provenance_status}
                                  </Badge>
                                </td>
                                <td className="px-2.5 py-1.5 font-mono text-foreground-secondary">
                                  {ev.provenance_block_index !== null
                                    ? `Blk #${ev.provenance_block_index}`
                                    : "No block"}{" "}
                                  · {ev.canonical_sha256.slice(0, 14)}…
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </section>
                )}

                {/* Section G */}
                {showSection("temporal") && (
                  <section className="editorial-inset space-y-3 p-4">
                    <div className="flex items-center gap-2">
                      <Clock className="h-3.5 w-3.5 text-accent" />
                      <h3 className="editorial-kicker text-foreground">
                        G. Temporal Analysis &amp; Continuity Hypotheses
                      </h3>
                      <Badge variant="muted">{doc.temporal_analysis.status}</Badge>
                    </div>
                    {doc.temporal_analysis.status === "UNAVAILABLE" ? (
                      <p className="text-xs text-foreground-secondary">
                        {doc.temporal_analysis.unavailable_reason}
                      </p>
                    ) : (
                      <div className="space-y-2.5 text-xs">
                        <MetadataGrid
                          columns={2}
                          items={[
                            {
                              label: "Baseline Snapshot",
                              mono: true,
                              value: `${doc.temporal_analysis.baseline_node_count} nodes · ${doc.temporal_analysis.baseline_observation_count} obs`,
                            },
                            {
                              label: "Comparison Snapshot",
                              mono: true,
                              value: `${doc.temporal_analysis.comparison_node_count} nodes · ${doc.temporal_analysis.comparison_observation_count} obs`,
                            },
                          ]}
                        />
                        <Alert variant="caution">
                          {doc.temporal_analysis.continuity_hypothesis_disclaimer}
                        </Alert>
                        {doc.temporal_analysis.continuity_hypotheses.length > 0 && (
                          <ul className="space-y-1 text-xs">
                            {doc.temporal_analysis.continuity_hypotheses.map(
                              (cand, idx) => (
                                <li
                                  key={idx}
                                  className="rounded-sm border border-border bg-surface px-2.5 py-1.5"
                                >
                                  <span className="font-medium text-foreground">
                                    {cand.retired_entity_label} →{" "}
                                    {cand.candidate_entity_label}
                                  </span>{" "}
                                  <span className="font-mono text-warning-foreground">
                                    (Jaccard {cand.jaccard_similarity.toFixed(2)})
                                  </span>{" "}
                                  — {cand.assessment}
                                </li>
                              ),
                            )}
                          </ul>
                        )}
                      </div>
                    )}
                  </section>
                )}

                {/* Section H */}
                {showSection("limitations") && (
                  <section className="editorial-inset space-y-3 p-4">
                    <h3 className="editorial-kicker text-foreground">
                      H. Limitations &amp; Analyst Notes
                    </h3>
                    {doc.limitations_and_notes.analyst_notes && (
                      <div className="rounded-sm border border-border bg-surface p-3 text-xs">
                        <div className="font-semibold text-foreground">
                          Generating Analyst Notes
                        </div>
                        <p className="mt-1 whitespace-pre-wrap text-foreground-secondary">
                          {doc.limitations_and_notes.analyst_notes}
                        </p>
                      </div>
                    )}
                    {doc.limitations_and_notes.case_review_notes && (
                      <div className="rounded-sm border border-border bg-surface p-3 text-xs">
                        <div className="font-semibold text-foreground">
                          Supervisor Case Review Notes
                        </div>
                        <p className="mt-1 text-foreground-secondary">
                          {doc.limitations_and_notes.case_review_notes}
                        </p>
                      </div>
                    )}
                    <ul className="list-disc space-y-1 pl-4 text-xs text-foreground-secondary">
                      {doc.limitations_and_notes.missing_evidence_notices.map((n, i) => (
                        <li key={`m-${i}`}>{n}</li>
                      ))}
                      {doc.limitations_and_notes.unresolved_matches_notices.map(
                        (n, i) => (
                          <li key={`u-${i}`}>{n}</li>
                        ),
                      )}
                      {doc.limitations_and_notes.conflicting_or_restraint_notices.map(
                        (n, i) => (
                          <li key={`c-${i}`}>{n}</li>
                        ),
                      )}
                      {doc.limitations_and_notes.analytical_method_limitations.map(
                        (n, i) => (
                          <li key={`a-${i}`}>{n}</li>
                        ),
                      )}
                    </ul>
                  </section>
                )}
              </div>
            ) : null}
          </section>
        </div>
      </div>
    </div>
  );
}
