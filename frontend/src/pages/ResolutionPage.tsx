import { useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  CheckCircle2,
  HelpCircle,
  ShieldCheck,
  Users,
} from "lucide-react";
import { useOutletContext } from "react-router-dom";

import { reviewResolutionCandidate } from "@/api/client";
import type { WorkspaceOutletContext } from "@/components/layout/AppShell";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, LoadingState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { SectionHeading } from "@/components/ui/section-heading";
import { Select } from "@/components/ui/select";
import { extractErrorInfo } from "@/hooks/useCaseContext";
import { useAuthStore } from "@/store/authStore";
import type { EntityRead, ResolutionCandidateStatus } from "@/types/api";

function compareAttributes(a: EntityRead | undefined, b: EntityRead | undefined) {
  if (!a || !b) return { shared: [] as string[], differing: [] as string[] };
  const keys = new Set([
    ...Object.keys(a.attributes ?? {}),
    ...Object.keys(b.attributes ?? {}),
  ]);
  const shared: string[] = [];
  const differing: string[] = [];
  for (const key of keys) {
    const valA = a.attributes?.[key];
    const valB = b.attributes?.[key];
    if (valA !== undefined && valB !== undefined && String(valA) === String(valB)) {
      shared.push(`${key}: ${String(valA)}`);
    } else {
      differing.push(
        `${key}: "${valA === undefined ? "—" : String(valA)}" vs "${valB === undefined ? "—" : String(valB)}"`,
      );
    }
  }
  return { shared, differing };
}

export function ResolutionPage() {
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.user);
  const {
    activeCaseCode,
    entities,
    resolutionCandidates,
    resolutionQuery,
  } = useOutletContext<WorkspaceOutletContext>();

  const [statusFilter, setStatusFilter] = useState<ResolutionCandidateStatus | "ALL">(
    "ALL",
  );
  const [selectedCandidateId, setSelectedCandidateId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const reviewMutation = useMutation({
    mutationFn: ({
      candidateId,
      status,
    }: {
      candidateId: string;
      status: Extract<
        ResolutionCandidateStatus,
        "CONFIRMED_SEPARATE" | "NEEDS_INVESTIGATION"
      >;
    }) => reviewResolutionCandidate(activeCaseCode, candidateId, status),
    onSuccess: () => {
      setActionError(null);
      void queryClient.invalidateQueries({
        queryKey: ["resolution-candidates", activeCaseCode],
      });
    },
    onError: (err: unknown) => {
      setActionError(
        extractErrorInfo(err).message ?? "Failed to update resolution status.",
      );
    },
  });

  const entityMap = useMemo(
    () => new Map(entities.map((e) => [e.id, e])),
    [entities],
  );

  const filtered = useMemo(
    () =>
      resolutionCandidates.filter(
        (c) => statusFilter === "ALL" || c.status === statusFilter,
      ),
    [resolutionCandidates, statusFilter],
  );

  const activeCandidate =
    filtered.find((c) => c.id === selectedCandidateId) ?? filtered[0];

  const sourceEntity = activeCandidate
    ? entityMap.get(activeCandidate.source_entity_id)
    : undefined;
  const candidateEntity = activeCandidate
    ? entityMap.get(activeCandidate.candidate_entity_id)
    : undefined;
  const attrDiff = compareAttributes(sourceEntity, candidateEntity);

  const canReview = user?.role === "SUPERVISOR" || user?.role === "ADMIN";
  const queryErr = extractErrorInfo(resolutionQuery.error).message;

  return (
    <div className="editorial-page">
      <PageHeader
        kicker={`Case ${activeCaseCode} · Disambiguation Queue`}
        title="Entity Resolution & Human Adjudication"
        description="Inspect surfaced alias and identifier near-matches side by side. Automated identity merging is disabled; resolution decisions remain auditable human determinations."
        badges={<Badge variant="caution">Non-Destructive Policy</Badge>}
      />

      <Alert variant="info" className="flex items-start gap-2">
        <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
        <div>
          <div className="font-semibold">Human-in-the-Loop Entity Resolution Policy</div>
          <p className="text-foreground-secondary">
            Uncertain near-matches remain isolated as candidate pairs until human review.
            Automatic destructive entity merging is permanently disabled.
          </p>
        </div>
      </Alert>

      {!canReview && user && (
        <Alert variant="caution">
          Signed in as <strong>{user.role}</strong>. You may inspect resolution candidates
          and feature breakdowns; submitting review decisions requires{" "}
          <strong>SUPERVISOR</strong> or <strong>ADMIN</strong> privileges.
        </Alert>
      )}

      {actionError && (
        <Alert variant="danger" className="flex items-start gap-2">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
          <span>{actionError}</span>
        </Alert>
      )}

      {queryErr && <Alert variant="danger">{queryErr}</Alert>}

      <div className="grid gap-5 lg:grid-cols-[370px_minmax(0,1fr)]">
        <section className="editorial-panel space-y-3 p-4">
          <SectionHeading
            title={`Candidate Pairs (${filtered.length})`}
            icon={<Users className="h-3.5 w-3.5 text-accent" />}
          />
          <Select
            aria-label="Filter candidate status"
            value={statusFilter}
            onChange={(e) =>
              setStatusFilter(e.target.value as ResolutionCandidateStatus | "ALL")
            }
          >
            <option value="ALL">All Statuses</option>
            <option value="PENDING_REVIEW">PENDING_REVIEW</option>
            <option value="CONFIRMED_SEPARATE">CONFIRMED_SEPARATE</option>
            <option value="NEEDS_INVESTIGATION">NEEDS_INVESTIGATION</option>
          </Select>

          <div className="space-y-2 text-xs">
            {resolutionQuery.isPending ? (
              <LoadingState label="Loading candidates…" />
            ) : filtered.length === 0 ? (
              <EmptyState title="No entity resolution candidates in this view." />
            ) : (
              filtered.map((cand) => {
                const src = entityMap.get(cand.source_entity_id);
                const tgt = entityMap.get(cand.candidate_entity_id);
                const isSelected = activeCandidate?.id === cand.id;
                return (
                  <button
                    key={cand.id}
                    type="button"
                    onClick={() => setSelectedCandidateId(cand.id)}
                    className={`w-full rounded-md border p-3 text-left transition-colors ${
                      isSelected
                        ? "border-accent bg-accent-soft/65"
                        : "border-border bg-surface hover:bg-surface-secondary/55"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1.5">
                      <Badge variant="muted">{cand.entity_type}</Badge>
                      <Badge
                        variant={
                          cand.status === "CONFIRMED_SEPARATE"
                            ? "verified"
                            : cand.status === "NEEDS_INVESTIGATION"
                              ? "caution"
                              : "default"
                        }
                      >
                        {cand.status}
                      </Badge>
                    </div>
                    <div className="mt-1.5 font-medium text-foreground">
                      {src?.display_label ?? cand.source_entity_id} ↔{" "}
                      {tgt?.display_label ?? cand.candidate_entity_id}
                    </div>
                    <div className="mt-1 font-mono text-[11px] text-foreground-secondary">
                      Similarity: {(cand.similarity_score * 100).toFixed(0)}%
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </section>

        <section className="editorial-panel space-y-4 p-4 text-xs">
          <SectionHeading
            title="Candidate Comparison & Review"
            meta={
              activeCandidate && (
                <Badge variant="info">
                  Similarity {(activeCandidate.similarity_score * 100).toFixed(1)}%
                </Badge>
              )
            }
          />

          {!activeCandidate ? (
            <EmptyState
              title="No Candidate Selected"
              description="Select a candidate pair to inspect normalized attributes, matching features, and investigator review controls."
            />
          ) : (
            <>
              <div className="grid gap-3 md:grid-cols-2">
                {[
                  { title: "Source Entity", entity: sourceEntity },
                  { title: "Candidate Entity", entity: candidateEntity },
                ].map(({ title, entity }) => (
                  <div key={title} className="editorial-inset space-y-1.5 p-3">
                    <div className="editorial-kicker">{title}</div>
                    <div className="text-sm font-semibold text-foreground">
                      {entity?.display_label ?? "Unknown Entity"}
                    </div>
                    <div className="font-mono text-[10px] text-foreground-secondary">
                      {entity?.canonical_key}
                    </div>
                    <pre className="overflow-x-auto rounded-sm border border-border bg-surface p-2 font-mono text-[10px] text-foreground">
                      {JSON.stringify(entity?.attributes ?? {}, null, 2)}
                    </pre>
                  </div>
                ))}
              </div>

              <div className="editorial-inset space-y-2 p-3">
                <div className="font-semibold text-foreground">
                  Explanation &amp; Matching Feature Breakdown
                </div>
                <p className="text-foreground-secondary">{activeCandidate.explanation}</p>
                <div className="grid gap-1.5 font-mono text-[11px] sm:grid-cols-3">
                  {Object.entries(activeCandidate.feature_breakdown).map(([k, v]) => (
                    <div
                      key={k}
                      className="rounded-sm border border-border bg-surface px-2.5 py-1.5"
                    >
                      <span className="text-foreground-secondary">{k}: </span>
                      <span className="font-medium text-foreground">
                        {typeof v === "number" ? v.toFixed(3) : String(v)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="grid gap-3 md:grid-cols-2">
                <div className="rounded-md border border-verified/35 bg-verified-soft p-3 text-[11px]">
                  <div className="font-semibold text-verified-foreground">
                    Supporting Attribute Matches ({attrDiff.shared.length})
                  </div>
                  {attrDiff.shared.length === 0 ? (
                    <p className="mt-1 text-foreground-secondary">
                      No identical attribute fields observed.
                    </p>
                  ) : (
                    attrDiff.shared.map((item, idx) => (
                      <p key={idx} className="mt-1 text-foreground">
                        • {item}
                      </p>
                    ))
                  )}
                </div>

                <div className="rounded-md border border-warning/40 bg-warning-soft p-3 text-[11px]">
                  <div className="font-semibold text-warning-foreground">
                    Contradictory / Differing Attributes ({attrDiff.differing.length})
                  </div>
                  {attrDiff.differing.length === 0 ? (
                    <p className="mt-1 text-foreground-secondary">
                      No differing attribute keys observed.
                    </p>
                  ) : (
                    attrDiff.differing.map((item, idx) => (
                      <p key={idx} className="mt-1 text-foreground-secondary">
                        • {item}
                      </p>
                    ))
                  )}
                </div>
              </div>

              <div className="flex flex-wrap gap-2 border-t border-border pt-3">
                <Button
                  type="button"
                  variant="secondary"
                  disabled={!canReview || reviewMutation.isPending}
                  onClick={() =>
                    reviewMutation.mutate({
                      candidateId: activeCandidate.id,
                      status: "CONFIRMED_SEPARATE",
                    })
                  }
                >
                  <CheckCircle2 className="h-3.5 w-3.5 text-verified" />
                  Confirm Separate
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  disabled={!canReview || reviewMutation.isPending}
                  onClick={() =>
                    reviewMutation.mutate({
                      candidateId: activeCandidate.id,
                      status: "NEEDS_INVESTIGATION",
                    })
                  }
                >
                  <HelpCircle className="h-3.5 w-3.5 text-warning" />
                  Needs Investigation
                </Button>
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
