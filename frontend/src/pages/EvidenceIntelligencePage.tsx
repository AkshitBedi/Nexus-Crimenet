import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  CheckCircle2,
  FileLock2,
  FileSearch,
  MessageSquareText,
  Scale,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { useOutletContext } from "react-router-dom";

import {
  evaluateEvidence,
  fetchEvidenceDetail,
  fetchEvidenceReviewQueue,
  verifyEvidenceProvenance,
} from "@/api/client";
import type { WorkspaceOutletContext } from "@/components/layout/AppShell";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { MetadataGrid } from "@/components/ui/metadata-row";
import { PageHeader } from "@/components/ui/page-header";
import { SearchInput } from "@/components/ui/search-input";
import { SectionHeading } from "@/components/ui/section-heading";
import { Select } from "@/components/ui/select";
import { extractErrorInfo } from "@/hooks/useCaseContext";
import { useAuthStore } from "@/store/authStore";
import { useWorkspaceStore } from "@/store/workspaceStore";
import type { EvidenceSourceType, EvidenceVerificationResponse } from "@/types/api";

export function EvidenceIntelligencePage() {
  const user = useAuthStore((s) => s.user);
  const { activeCaseCode, entities, relationships, evidenceList, isCaseAuthorized } =
    useOutletContext<WorkspaceOutletContext>();

  const {
    selectedEvidenceCode,
    hiddenLinkSourceId,
    hiddenLinkTargetId,
    maxHops,
    selectEvidence,
    setHiddenLinkPair,
  } = useWorkspaceStore();

  const [sourceFilter, setSourceFilter] = useState<EvidenceSourceType | "ALL">("ALL");
  const [searchText, setSearchText] = useState("");
  const [simulateTamper, setSimulateTamper] = useState(false);
  const [verificationResult, setVerificationResult] =
    useState<EvidenceVerificationResponse | null>(null);
  const [verificationError, setVerificationError] = useState<string | null>(null);

  const entityLabelMap = useMemo(
    () => new Map(entities.map((e) => [e.id, e.display_label])),
    [entities],
  );

  const filteredEvidence = useMemo(() => {
    const q = searchText.trim().toLowerCase();
    return evidenceList.filter((ev) => {
      if (sourceFilter !== "ALL" && ev.source_type !== sourceFilter) {
        return false;
      }
      if (!q) return true;
      return (
        ev.evidence_code.toLowerCase().includes(q) ||
        ev.source_agency.toLowerCase().includes(q) ||
        ev.canonical_sha256.toLowerCase().includes(q)
      );
    });
  }, [evidenceList, sourceFilter, searchText]);

  const activeEvidenceCode =
    selectedEvidenceCode ?? filteredEvidence[0]?.evidence_code ?? null;

  const activeRecord =
    evidenceList.find((e) => e.evidence_code === activeEvidenceCode) ??
    filteredEvidence[0];

  const evidenceDetailQuery = useQuery({
    queryKey: ["evidence-intel-detail", activeCaseCode, activeEvidenceCode],
    queryFn: ({ signal }) =>
      fetchEvidenceDetail(activeCaseCode, activeEvidenceCode!, signal),
    enabled: Boolean(isCaseAuthorized && activeEvidenceCode),
    retry: false,
  });

  const reviewQueueQuery = useQuery({
    queryKey: ["evidence-intel-reviews", activeCaseCode],
    queryFn: ({ signal }) => fetchEvidenceReviewQueue(activeCaseCode, signal),
    enabled: Boolean(isCaseAuthorized && user?.role !== "ADMIN"),
    retry: false,
  });

  const canEvaluatePair =
    Boolean(hiddenLinkSourceId) &&
    Boolean(hiddenLinkTargetId) &&
    hiddenLinkSourceId !== hiddenLinkTargetId;

  const evaluationQuery = useQuery({
    queryKey: [
      "evidence-intel-eval",
      activeCaseCode,
      hiddenLinkSourceId,
      hiddenLinkTargetId,
      maxHops,
    ],
    queryFn: ({ signal }) =>
      evaluateEvidence(
        activeCaseCode,
        {
          source_entity_id: hiddenLinkSourceId,
          target_entity_id: hiddenLinkTargetId,
          max_hops: maxHops,
        },
        signal,
      ),
    enabled: Boolean(isCaseAuthorized && canEvaluatePair),
    retry: false,
  });

  const verifyMutation = useMutation({
    mutationFn: ({
      code,
      tamper,
    }: {
      code: string;
      tamper: boolean;
    }) => verifyEvidenceProvenance(activeCaseCode, code, tamper),
    onSuccess: (data) => {
      setVerificationError(null);
      setVerificationResult(data);
    },
    onError: (err: unknown) => {
      setVerificationError(
        extractErrorInfo(err).message ?? "Provenance verification failed.",
      );
      setVerificationResult(null);
    },
  });

  const relatedObservations = useMemo(() => {
    if (!activeRecord) return [];
    return relationships.filter((rel) => rel.evidence_id === activeRecord.id);
  }, [relationships, activeRecord]);

  const detail = evidenceDetailQuery.data ?? activeRecord;
  const evaluation = evaluationQuery.data;
  const activeReviewEntry = useMemo(
    () =>
      (reviewQueueQuery.data ?? []).find(
        (entry) => entry.evidence.evidence_code === detail?.evidence_code,
      ) ?? null,
    [reviewQueueQuery.data, detail],
  );

  return (
    <div className="editorial-page">
      <PageHeader
        kicker={`Case ${activeCaseCode} · Epistemic Evidence Workspace`}
        title="Evidence Intelligence & Cryptographic Provenance"
        description="Inspect immutable source payloads alongside PostgreSQL SHA-256 hash-chain verification, separate analyst annotations, and deterministic pairwise inference."
        badges={<Badge variant="verified">Direct Observation Isolated</Badge>}
      />

      <div className="grid gap-5 lg:grid-cols-[380px_minmax(0,1fr)]">
        {/* Left Rail: Observed Evidence Registry */}
        <section className="editorial-panel flex flex-col p-4">
          <SectionHeading
            title={`Observed Evidence Registry (${filteredEvidence.length})`}
            icon={<FileSearch className="h-3.5 w-3.5 text-accent" />}
            meta={<Badge variant="verified">Direct Observation</Badge>}
          />
          <div className="mt-3 grid grid-cols-2 gap-2">
            <SearchInput
              aria-label="Filter evidence"
              placeholder="Code, agency, SHA-256…"
              value={searchText}
              onValueChange={setSearchText}
            />
            <Select
              aria-label="Filter evidence source type"
              value={sourceFilter}
              onChange={(e) =>
                setSourceFilter(e.target.value as EvidenceSourceType | "ALL")
              }
            >
              <option value="ALL">All Source Types</option>
              <option value="FIR">FIR</option>
              <option value="CDR">CDR</option>
              <option value="UPI">UPI</option>
              <option value="VEHICLE_ANPR">VEHICLE_ANPR</option>
              <option value="LOCATION_GEO">LOCATION_GEO</option>
              <option value="CCTNS_RECORD">CCTNS_RECORD</option>
            </Select>
          </div>

          <div className="mt-3 max-h-[580px] flex-1 space-y-2 overflow-y-auto pr-1 text-xs">
            {filteredEvidence.length === 0 ? (
              <EmptyState title="No evidence records match this filter." />
            ) : (
              filteredEvidence.map((ev) => {
                const isSelected = detail?.evidence_code === ev.evidence_code;
                return (
                  <button
                    key={ev.id}
                    type="button"
                    onClick={() => {
                      selectEvidence(ev.evidence_code);
                      setVerificationResult(null);
                      setVerificationError(null);
                    }}
                    className={`w-full rounded-md border p-2.5 text-left transition-colors ${
                      isSelected
                        ? "border-accent bg-accent-soft/65"
                        : "border-border bg-surface hover:bg-surface-secondary/55"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-foreground">
                        {ev.evidence_code}
                      </span>
                      <Badge variant="muted">{ev.source_type}</Badge>
                    </div>
                    <div className="mt-0.5 text-[11px] text-foreground-secondary">
                      {ev.source_agency} · {new Date(ev.occurred_at).toLocaleString()}
                    </div>
                    <div className="mt-1 truncate font-mono text-[10px] text-foreground-secondary">
                      SHA-256: {ev.canonical_sha256}
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </section>

        {/* Right Detail Dossier */}
        <div className="space-y-5">
          {/* 1. Observed Record & Provenance */}
          <section className="editorial-panel space-y-4 p-4 text-xs">
            <SectionHeading
              title="1. Observed Record & Cryptographic Provenance"
              icon={<FileLock2 className="h-3.5 w-3.5 text-verified" />}
              meta={detail && <Badge variant="muted">{detail.source_type}</Badge>}
            />

            {!detail ? (
              <EmptyState
                title="Select an Evidence Record"
                description="Inspect normalized metadata, linked entities, raw payload, and SHA-256 hash-chain verification."
              />
            ) : (
              <>
                <MetadataGrid
                  columns={2}
                  items={[
                    { label: "Evidence Code", value: detail.evidence_code, mono: true },
                    { label: "Source Agency", value: detail.source_agency },
                    {
                      label: "Occurred At",
                      value: new Date(detail.occurred_at).toLocaleString(),
                      mono: true,
                    },
                    {
                      label: "Ingested At",
                      value: new Date(detail.ingested_at).toLocaleString(),
                      mono: true,
                    },
                    {
                      label: "Canonical Payload SHA-256",
                      value: (
                        <span className="break-all text-verified-foreground">
                          {detail.canonical_sha256}
                        </span>
                      ),
                      mono: true,
                      span: 2,
                    },
                  ]}
                />

                <div className="space-y-1.5">
                  <div className="editorial-kicker">
                    Linked Entities &amp; Observations ({relatedObservations.length})
                  </div>
                  {relatedObservations.length === 0 ? (
                    <p className="text-[11px] text-foreground-secondary">
                      No relationship edges directly cite this evidence record.
                    </p>
                  ) : (
                    <div className="grid gap-2 sm:grid-cols-2">
                      {relatedObservations.map((rel) => (
                        <div
                          key={rel.id}
                          className="editorial-inset p-2.5 text-[11px]"
                        >
                          <div className="font-mono font-medium text-foreground">
                            {rel.relation_type}
                          </div>
                          <div className="mt-0.5 font-medium text-foreground">
                            {entityLabelMap.get(rel.source_entity_id) ??
                              rel.source_entity_id}{" "}
                            →{" "}
                            {entityLabelMap.get(rel.target_entity_id) ??
                              rel.target_entity_id}
                          </div>
                          <div className="text-[10px] text-foreground-secondary">
                            {rel.label} (w={rel.weight.toFixed(2)})
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div>
                  <div className="editorial-kicker mb-1">Persisted Raw Payload</div>
                  <pre className="max-h-40 overflow-auto rounded-sm border border-border bg-surface-secondary p-3 font-mono text-[10px] text-foreground">
                    {JSON.stringify(detail.raw_payload, null, 2)}
                  </pre>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                  <label className="flex items-center gap-2 text-[11px] text-foreground-secondary">
                    <input
                      type="checkbox"
                      checked={simulateTamper}
                      onChange={(e) => setSimulateTamper(e.target.checked)}
                      className="h-3.5 w-3.5 accent-[#B57E37]"
                    />
                    <span>Simulate payload tamper check (non-destructive)</span>
                  </label>

                  <Button
                    type="button"
                    disabled={verifyMutation.isPending}
                    onClick={() =>
                      verifyMutation.mutate({
                        code: detail.evidence_code,
                        tamper: simulateTamper,
                      })
                    }
                  >
                    <ShieldCheck className="h-3.5 w-3.5" />
                    {verifyMutation.isPending
                      ? "Verifying…"
                      : simulateTamper
                        ? "Verify Provenance (Simulate Tamper)"
                        : "Verify Hash & Chain"}
                  </Button>
                </div>

                {verificationError && (
                  <Alert variant="danger">{verificationError}</Alert>
                )}

                {verificationResult && (
                  <div className="editorial-inset space-y-2 p-3">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-foreground">
                        PostgreSQL Hash-Chain Verification
                      </span>
                      <Badge
                        variant={
                          verificationResult.verified &&
                          verificationResult.chain_verified
                            ? "verified"
                            : "danger"
                        }
                        data-testid="provenance-status-badge"
                      >
                        {verificationResult.verified &&
                        verificationResult.chain_verified ? (
                          <CheckCircle2 className="h-3 w-3" />
                        ) : (
                          <ShieldAlert className="h-3 w-3" />
                        )}
                        {verificationResult.status}
                      </Badge>
                    </div>
                    <div className="font-mono text-[10px] text-foreground-secondary">
                      Block #{verificationResult.block_index} · Checked{" "}
                      {verificationResult.total_blocks_checked} block(s)
                    </div>
                    <p className="text-[10px] text-foreground-secondary">
                      {verificationResult.honesty_note}
                    </p>
                  </div>
                )}
              </>
            )}
          </section>

          {/* 2. Analyst Commentary (Explicitly Separated from Observed Record) */}
          {user?.role !== "ADMIN" && (
            <section className="editorial-panel space-y-3 p-4 text-xs">
              <SectionHeading
                title="2. Analyst Commentary & Review Annotations"
                icon={<MessageSquareText className="h-3.5 w-3.5 text-accent" />}
                meta={
                  activeReviewEntry && (
                    <Badge variant="muted">
                      {activeReviewEntry.current_review_status}
                    </Badge>
                  )
                }
              />
              {!activeReviewEntry || activeReviewEntry.reviews.length === 0 ? (
                <p className="text-[11px] text-foreground-secondary">
                  No analyst annotations recorded for{" "}
                  <span className="font-mono">{detail?.evidence_code ?? "selection"}</span>
                  . Commentary can be added in Case Workflow without modifying original
                  evidence digests.
                </p>
              ) : (
                <div className="space-y-2">
                  {activeReviewEntry.reviews.map((rev) => (
                    <div key={rev.id} className="editorial-inset p-2.5 text-[11px]">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-foreground">
                          {rev.reviewer_username} ({rev.reviewer_role})
                        </span>
                        <Badge variant="default">{rev.review_status}</Badge>
                      </div>
                      <p className="mt-1 text-foreground">{rev.annotation}</p>
                      <div className="mt-1 font-mono text-[10px] text-foreground-secondary">
                        {new Date(rev.created_at).toLocaleString()}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          )}

          {/* 3. Pairwise Analytical Inference */}
          <section className="editorial-panel space-y-3 p-4 text-xs">
            <SectionHeading
              title="3. Analytical Inference Comparison (Separated from Direct Observation)"
              icon={<Scale className="h-3.5 w-3.5 text-warning" />}
              meta={
                evaluation && (
                  <Badge variant={evaluation.restraint_applied ? "caution" : "verified"}>
                    {evaluation.restraint_status}
                  </Badge>
                )
              }
            />

            <div className="grid gap-2.5 sm:grid-cols-2">
              <Select
                aria-label="Evaluation Source Entity"
                value={hiddenLinkSourceId}
                onChange={(e) => setHiddenLinkPair(e.target.value, hiddenLinkTargetId)}
              >
                <option value="">Select source entity…</option>
                {entities.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.display_label}
                  </option>
                ))}
              </Select>
              <Select
                aria-label="Evaluation Target Entity"
                value={hiddenLinkTargetId}
                onChange={(e) => setHiddenLinkPair(hiddenLinkSourceId, e.target.value)}
              >
                <option value="">Select target entity…</option>
                {entities.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.display_label}
                  </option>
                ))}
              </Select>
            </div>

            {!canEvaluatePair ? (
              <p className="text-foreground-secondary">
                Choose a pair of entities above to compare analytical path inference,
                source independence, and restraint status against observed evidence.
              </p>
            ) : evaluationQuery.isFetching ? (
              <p className="text-foreground-secondary">Evaluating pairwise evidence…</p>
            ) : evaluation ? (
              <div className="space-y-2.5">
                <Alert variant={evaluation.restraint_applied ? "caution" : "verified"}>
                  <div className="font-semibold">
                    Heuristic Score {evaluation.ranking_score.toFixed(3)} · Independent
                    sources: {evaluation.independent_source_count}
                  </div>
                  <p>{evaluation.assessment_summary}</p>
                </Alert>
                <div className="grid gap-2.5 sm:grid-cols-2">
                  <div className="rounded-sm border border-verified/35 bg-verified-soft p-2.5 text-[11px]">
                    <div className="font-semibold text-verified-foreground">
                      Supporting ({evaluation.supporting_signals.length})
                    </div>
                    {evaluation.supporting_signals.map((s) => (
                      <p key={s.code} className="mt-1 text-foreground-secondary">
                        • {s.summary}
                      </p>
                    ))}
                  </div>
                  <div className="rounded-sm border border-warning/40 bg-warning-soft p-2.5 text-[11px]">
                    <div className="font-semibold text-warning-foreground">
                      Contradictory / Cautions ({evaluation.contradictory_signals.length})
                    </div>
                    {evaluation.contradictory_signals.map((s) => (
                      <p key={s.code} className="mt-1 text-foreground-secondary">
                        • {s.summary}
                      </p>
                    ))}
                  </div>
                </div>
              </div>
            ) : null}
          </section>
        </div>
      </div>
    </div>
  );
}
