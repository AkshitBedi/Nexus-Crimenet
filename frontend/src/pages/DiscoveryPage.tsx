import { type FormEvent, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  FileCheck2,
  GitBranch,
  Info,
  Network,
  Scale,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { useNavigate, useOutletContext } from "react-router-dom";

import { discoverHiddenLinks, evaluateEvidence } from "@/api/client";
import type { WorkspaceOutletContext } from "@/components/layout/AppShell";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DataTable, type DataTableColumn } from "@/components/ui/data-table";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { SectionHeading } from "@/components/ui/section-heading";
import { Select } from "@/components/ui/select";
import { extractErrorInfo } from "@/hooks/useCaseContext";
import { getWindowBounds, useWorkspaceStore } from "@/store/workspaceStore";
import type { GraphObservationSchema, PathExplanationSchema } from "@/types/api";

export function DiscoveryPage() {
  const navigate = useNavigate();
  const { activeCaseCode, entities, isCaseAuthorized } =
    useOutletContext<WorkspaceOutletContext>();

  const {
    hiddenLinkSourceId,
    hiddenLinkTargetId,
    maxHops,
    timelinePreset,
    customStartAt,
    customEndAt,
    highlightedPath,
    setHiddenLinkPair,
    setMaxHops,
    setHighlightedPath,
    selectEvidence,
  } = useWorkspaceStore();

  const [submittedRequest, setSubmittedRequest] = useState<{
    sourceId: string;
    targetId: string;
    hops: number;
  } | null>(() =>
    hiddenLinkSourceId && hiddenLinkTargetId && hiddenLinkSourceId !== hiddenLinkTargetId
      ? { sourceId: hiddenLinkSourceId, targetId: hiddenLinkTargetId, hops: maxHops }
      : null,
  );
  const [selectedPathRank, setSelectedPathRank] = useState<number>(1);

  const windowBounds = useMemo(
    () => getWindowBounds(timelinePreset, customStartAt, customEndAt),
    [timelinePreset, customStartAt, customEndAt],
  );

  const discoveryQuery = useQuery({
    queryKey: ["discovery-page-paths", activeCaseCode, submittedRequest, windowBounds],
    queryFn: ({ signal }) =>
      discoverHiddenLinks(
        activeCaseCode,
        {
          source_entity_id: submittedRequest!.sourceId,
          target_entity_id: submittedRequest!.targetId,
          max_hops: submittedRequest!.hops,
          max_paths: 8,
          start_at: windowBounds.startAt,
          end_at: windowBounds.endAt,
        },
        signal,
      ),
    enabled: Boolean(isCaseAuthorized && submittedRequest),
    retry: false,
  });

  const evaluationQuery = useQuery({
    queryKey: ["discovery-page-eval", activeCaseCode, submittedRequest, windowBounds],
    queryFn: ({ signal }) =>
      evaluateEvidence(
        activeCaseCode,
        {
          source_entity_id: submittedRequest!.sourceId,
          target_entity_id: submittedRequest!.targetId,
          max_hops: submittedRequest!.hops,
          start_at: windowBounds.startAt,
          end_at: windowBounds.endAt,
        },
        signal,
      ),
    enabled: Boolean(isCaseAuthorized && submittedRequest),
    retry: false,
  });

  const canSubmit =
    Boolean(hiddenLinkSourceId) &&
    Boolean(hiddenLinkTargetId) &&
    hiddenLinkSourceId !== hiddenLinkTargetId;

  function handleExecute(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSubmit) return;
    setSelectedPathRank(1);
    setSubmittedRequest({
      sourceId: hiddenLinkSourceId,
      targetId: hiddenLinkTargetId,
      hops: maxHops,
    });
  }

  function handleHighlightAndOpenGraph(path: PathExplanationSchema) {
    setHighlightedPath(path);
    navigate("/workspace/graph");
  }

  function handleOpenEvidence(evidenceCode: string) {
    selectEvidence(evidenceCode);
    navigate("/workspace/evidence");
  }

  const paths = discoveryQuery.data?.paths ?? [];
  const activePath = paths.find((p) => p.rank === selectedPathRank) ?? paths[0];
  const evaluation = evaluationQuery.data;
  const discoveryErr = extractErrorInfo(discoveryQuery.error).message;
  const evalErr = extractErrorInfo(evaluationQuery.error).message;

  const observationColumns: DataTableColumn<GraphObservationSchema>[] = [
    {
      key: "rel",
      header: "Relation",
      render: (obs) => (
        <div>
          <span className="font-mono font-medium text-foreground">
            {obs.relation_type}
          </span>
          <div className="text-[10px] text-foreground-secondary">
            {obs.source_type} · weight {obs.weight.toFixed(2)}
          </div>
        </div>
      ),
    },
    {
      key: "obs",
      header: "Observed Event",
      render: (obs) => (
        <div>
          <div className="text-foreground">{obs.label}</div>
          <div className="text-[10px] text-foreground-secondary">
            {obs.source_agency} · {new Date(obs.occurred_at).toLocaleString()}
          </div>
        </div>
      ),
    },
    {
      key: "ev",
      header: "Evidence",
      align: "right",
      render: (obs) => (
        <button
          type="button"
          onClick={() => handleOpenEvidence(obs.evidence_code)}
          className="inline-flex items-center gap-1 rounded-sm border border-verified/35 bg-verified-soft px-2 py-1 font-mono text-[10px] text-verified-foreground hover:underline"
        >
          <FileCheck2 className="h-3 w-3" />
          {obs.evidence_code}
        </button>
      ),
    },
  ];

  return (
    <div className="editorial-page">
      <PageHeader
        kicker={`Case ${activeCaseCode} · Multi-Hop Structural Exploration`}
        title="Hidden Relationship Discovery Workbench"
        description="Evaluate bounded multi-hop paths across persisted evidence graphs. Structural ranking scores reflect heuristic path support and source diversity — never probabilities of criminal culpability."
        badges={
          <Badge variant="caution">
            Deterministic Heuristic Ranking — Not Criminal Probability
          </Badge>
        }
      />

      <section className="editorial-panel p-4">
        <form onSubmit={handleExecute} className="grid gap-3 md:grid-cols-4">
          <div>
            <label
              htmlFor="disc-source"
              className="mb-1 block text-[11px] font-medium text-foreground-secondary"
            >
              Source Entity
            </label>
            <Select
              id="disc-source"
              aria-label="Discovery Source Entity"
              value={hiddenLinkSourceId}
              onChange={(e) => setHiddenLinkPair(e.target.value, hiddenLinkTargetId)}
            >
              <option value="">Select source entity…</option>
              {entities.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.display_label} ({e.entity_type})
                </option>
              ))}
            </Select>
          </div>

          <div>
            <label
              htmlFor="disc-target"
              className="mb-1 block text-[11px] font-medium text-foreground-secondary"
            >
              Target Entity
            </label>
            <Select
              id="disc-target"
              aria-label="Discovery Target Entity"
              value={hiddenLinkTargetId}
              onChange={(e) => setHiddenLinkPair(hiddenLinkSourceId, e.target.value)}
            >
              <option value="">Select target entity…</option>
              {entities.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.display_label} ({e.entity_type})
                </option>
              ))}
            </Select>
          </div>

          <div>
            <label
              htmlFor="disc-hops"
              className="mb-1 block text-[11px] font-medium text-foreground-secondary"
            >
              Maximum Hops
            </label>
            <Select
              id="disc-hops"
              aria-label="Discovery Max Hops"
              value={String(maxHops)}
              onChange={(e) => setMaxHops(Number(e.target.value))}
            >
              <option value="1">1 hop</option>
              <option value="2">2 hops</option>
              <option value="3">3 hops</option>
              <option value="4">4 hops</option>
              <option value="5">5 hops</option>
              <option value="6">6 hops</option>
            </Select>
          </div>

          <div className="flex items-end">
            <Button
              type="submit"
              disabled={!canSubmit || discoveryQuery.isFetching}
              className="w-full"
            >
              <Sparkles className="h-3.5 w-3.5" />
              {discoveryQuery.isFetching ? "Analyzing…" : "Run Path Analysis"}
            </Button>
          </div>
        </form>

        {hiddenLinkSourceId &&
          hiddenLinkTargetId &&
          hiddenLinkSourceId === hiddenLinkTargetId && (
            <Alert variant="caution" className="mt-3">
              Select two distinct entities to evaluate indirect network paths.
            </Alert>
          )}
      </section>

      {(discoveryErr || evalErr) && (
        <Alert variant="danger">{discoveryErr ?? evalErr}</Alert>
      )}

      {!discoveryQuery.data && !discoveryQuery.isFetching && (
        <EmptyState
          icon={<GitBranch className="h-5 w-5" />}
          title="Select a Source and Target Pair"
          description="Run bounded multi-hop analysis to inspect structural ranking scores, independent source counts, restraint assessments, and observation chains."
        />
      )}

      {discoveryQuery.data && (
        <div className="grid gap-5 lg:grid-cols-[360px_minmax(0,1fr)]">
          <section className="editorial-panel space-y-3 p-4">
            <SectionHeading
              title={`Ranked Candidate Paths (${paths.length})`}
              meta={
                <Badge variant="muted">
                  {discoveryQuery.data.computation_ms.toFixed(1)} ms
                </Badge>
              }
            />
            <p className="editorial-inset p-2.5 text-[11px] text-foreground-secondary">
              {discoveryQuery.data.methodology_note} Direct observations:{" "}
              {discoveryQuery.data.direct_observation_count}.
            </p>

            {paths.length === 0 ? (
              <EmptyState
                title={`No simple connecting path within ${discoveryQuery.data.max_hops} hops`}
              />
            ) : (
              <div className="space-y-2.5">
                {paths.map((path) => {
                  const isActive = activePath?.rank === path.rank;
                  const isGraphHighlighted =
                    highlightedPath?.path_entity_ids.join("->") ===
                    path.path_entity_ids.join("->");
                  return (
                    <div
                      key={`${path.rank}-${path.path_entity_ids.join("-")}`}
                      className={`rounded-md border p-3 text-xs transition-colors ${
                        isActive
                          ? "border-accent bg-accent-soft/65"
                          : "border-border bg-surface hover:bg-surface-secondary/50"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => setSelectedPathRank(path.rank)}
                        className="w-full text-left"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5">
                            <Badge variant="info">Path #{path.rank}</Badge>
                            <Badge variant="muted">{path.hop_count} hops</Badge>
                          </div>
                          <Badge variant="verified">
                            Score {path.ranking_score.toFixed(3)}
                          </Badge>
                        </div>
                        <p className="mt-1.5 font-medium text-foreground">
                          {path.path_labels.join(" → ")}
                        </p>
                        <p className="mt-1 font-mono text-[10px] text-foreground-secondary">
                          Independent: {path.independent_source_count} · Deduplicated:{" "}
                          {path.repeated_source_deduplicated_count}
                        </p>
                      </button>

                      <div className="mt-2.5 border-t border-border pt-2">
                        <Button
                          type="button"
                          size="sm"
                          variant={isGraphHighlighted ? "default" : "secondary"}
                          className="w-full"
                          onClick={() => handleHighlightAndOpenGraph(path)}
                        >
                          <Network className="h-3 w-3" />
                          Highlight on Network Graph
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          <div className="space-y-5">
            {evaluation && (
              <section className="editorial-panel space-y-3 p-4 text-xs">
                <SectionHeading
                  title="Corroboration, Restraint & Feature Contributions"
                  icon={<Scale className="h-3.5 w-3.5 text-accent" />}
                  meta={
                    <Badge
                      variant={evaluation.restraint_applied ? "caution" : "verified"}
                    >
                      {evaluation.restraint_status}
                    </Badge>
                  }
                />

                {evaluation.restraint_applied ? (
                  <Alert variant="caution" className="flex items-start gap-2">
                    <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
                    <div>
                      <div className="font-semibold">
                        Restraint Policy Applied (Heuristic Score:{" "}
                        {evaluation.ranking_score.toFixed(3)})
                      </div>
                      <p>{evaluation.assessment_summary}</p>
                    </div>
                  </Alert>
                ) : (
                  <Alert variant="verified" className="flex items-start gap-2">
                    <Info className="mt-0.5 h-4 w-4 shrink-0 text-verified" />
                    <div>
                      <div className="font-semibold">
                        Corroborated Analytical Signal (Heuristic Score:{" "}
                        {evaluation.ranking_score.toFixed(3)})
                      </div>
                      <p>{evaluation.assessment_summary}</p>
                    </div>
                  </Alert>
                )}

                <div className="grid gap-3 md:grid-cols-2">
                  <div className="space-y-1.5">
                    <div className="font-semibold text-verified-foreground">
                      Supporting Signals ({evaluation.supporting_signals.length})
                    </div>
                    {evaluation.supporting_signals.map((sig) => (
                      <div
                        key={sig.code}
                        className="rounded-sm border border-verified/35 bg-verified-soft p-2.5 text-[11px]"
                      >
                        <div className="font-medium text-foreground">{sig.summary}</div>
                        <p className="mt-0.5 text-foreground-secondary">{sig.detail}</p>
                      </div>
                    ))}
                  </div>

                  <div className="space-y-1.5">
                    <div className="font-semibold text-warning-foreground">
                      Contradictory / Cautionary Signals (
                      {evaluation.contradictory_signals.length})
                    </div>
                    {evaluation.contradictory_signals.length === 0 ? (
                      <p className="text-[11px] text-foreground-secondary">
                        No contradictory structural flags raised on this pair.
                      </p>
                    ) : (
                      evaluation.contradictory_signals.map((sig) => (
                        <div
                          key={sig.code}
                          className="rounded-sm border border-warning/40 bg-warning-soft p-2.5 text-[11px]"
                        >
                          <div className="font-medium text-foreground">{sig.summary}</div>
                          <p className="mt-0.5 text-foreground-secondary">{sig.detail}</p>
                        </div>
                      ))
                    )}
                  </div>
                </div>

                <div className="space-y-1.5">
                  <div className="editorial-kicker">
                    Deterministic Feature Contributions
                  </div>
                  <div className="grid gap-1.5 sm:grid-cols-2">
                    {evaluation.feature_contributions.map((fc) => (
                      <div
                        key={fc.feature}
                        className="editorial-inset flex items-center justify-between px-2.5 py-2 text-[11px]"
                      >
                        <div className="pr-2">
                          <div className="font-medium text-foreground">{fc.feature}</div>
                          <div className="text-[10px] text-foreground-secondary">
                            {fc.description}
                          </div>
                        </div>
                        <span className="font-mono font-semibold text-foreground">
                          {fc.contribution >= 0 ? "+" : ""}
                          {fc.contribution.toFixed(3)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                {evaluation.analytical_limitations.length > 0 && (
                  <div className="editorial-inset p-3 text-[11px] text-foreground-secondary">
                    <div className="flex items-center gap-1.5 font-semibold text-foreground">
                      <AlertTriangle className="h-3.5 w-3.5 text-warning" />
                      Analytical Limitations
                    </div>
                    <ul className="mt-1 list-disc space-y-0.5 pl-4">
                      {evaluation.analytical_limitations.map((lim, idx) => (
                        <li key={idx}>{lim}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </section>
            )}

            {activePath && (
              <section className="editorial-panel space-y-3 p-4">
                <SectionHeading
                  title={`Path #${activePath.rank} Observation Chain`}
                  meta={
                    <Badge variant="info">
                      Heuristic Score {activePath.ranking_score.toFixed(3)}
                    </Badge>
                  }
                />
                <DataTable
                  columns={observationColumns}
                  rows={activePath.observations}
                  rowKey={(obs) => obs.observation_id}
                />
              </section>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
