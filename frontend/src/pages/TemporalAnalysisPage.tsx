import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Clock, GitCompare, Network } from "lucide-react";
import { useNavigate, useOutletContext } from "react-router-dom";

import { fetchTemporalContinuity, fetchTemporalGraph } from "@/api/client";
import type { WorkspaceOutletContext } from "@/components/layout/AppShell";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DataTable, type DataTableColumn } from "@/components/ui/data-table";
import { LoadingState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { MetadataGrid } from "@/components/ui/metadata-row";
import { PageHeader } from "@/components/ui/page-header";
import { SectionHeading } from "@/components/ui/section-heading";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { extractErrorInfo } from "@/hooks/useCaseContext";
import { useWorkspaceStore } from "@/store/workspaceStore";
import type { CentralityDeltaSchema, FrequencyDeltaSchema } from "@/types/api";

export function TemporalAnalysisPage() {
  const navigate = useNavigate();
  const { activeCaseCode, entities, isCaseAuthorized } =
    useOutletContext<WorkspaceOutletContext>();
  const setCustomRange = useWorkspaceStore((s) => s.setCustomRange);

  const [baselineStart, setBaselineStart] = useState("2026-01-01");
  const [baselineEnd, setBaselineEnd] = useState("2026-01-31");
  const [comparisonStart, setComparisonStart] = useState("2026-02-01");
  const [comparisonEnd, setComparisonEnd] = useState("2026-04-30");
  const [minJaccard, setMinJaccard] = useState(0.25);

  const entityMap = useMemo(
    () => new Map(entities.map((e) => [e.id, e.display_label])),
    [entities],
  );

  const continuityQuery = useQuery({
    queryKey: [
      "temporal-page-continuity",
      activeCaseCode,
      baselineStart,
      baselineEnd,
      comparisonStart,
      comparisonEnd,
      minJaccard,
    ],
    queryFn: ({ signal }) =>
      fetchTemporalContinuity(
        activeCaseCode,
        {
          baseline_start: `${baselineStart}T00:00:00Z`,
          baseline_end: `${baselineEnd}T23:59:59Z`,
          comparison_start: `${comparisonStart}T00:00:00Z`,
          comparison_end: `${comparisonEnd}T23:59:59Z`,
          min_jaccard: minJaccard,
        },
        signal,
      ),
    enabled: Boolean(
      isCaseAuthorized &&
        baselineStart &&
        baselineEnd &&
        comparisonStart &&
        comparisonEnd,
    ),
    retry: false,
  });

  const comparisonGraphQuery = useQuery({
    queryKey: ["temporal-page-snapshot", activeCaseCode, comparisonStart, comparisonEnd],
    queryFn: ({ signal }) =>
      fetchTemporalGraph(
        activeCaseCode,
        {
          start_at: `${comparisonStart}T00:00:00Z`,
          end_at: `${comparisonEnd}T23:59:59Z`,
          include_isolated: false,
        },
        signal,
      ),
    enabled: Boolean(isCaseAuthorized && comparisonStart && comparisonEnd),
    retry: false,
  });

  function applyPreset(
    bStart: string,
    bEnd: string,
    cStart: string,
    cEnd: string,
  ) {
    setBaselineStart(bStart);
    setBaselineEnd(bEnd);
    setComparisonStart(cStart);
    setComparisonEnd(cEnd);
  }

  function openWindowInGraph() {
    setCustomRange(comparisonStart, comparisonEnd);
    navigate("/workspace/graph");
  }

  const data = continuityQuery.data;
  const errMsg = extractErrorInfo(continuityQuery.error).message;

  const frequencyColumns: DataTableColumn<FrequencyDeltaSchema>[] = [
    {
      key: "pair",
      header: "Entity Pair",
      render: (r) => (
        <span className="font-medium text-foreground">
          {r.entity_a_label} ↔ {r.entity_b_label}
        </span>
      ),
    },
    {
      key: "base",
      header: "Baseline",
      align: "right",
      render: (r) => <span className="font-mono">{r.baseline_count}</span>,
    },
    {
      key: "comp",
      header: "Comparison",
      align: "right",
      render: (r) => <span className="font-mono">{r.comparison_count}</span>,
    },
    {
      key: "delta",
      header: "Delta",
      align: "right",
      render: (r) => (
        <span
          className={`font-mono font-semibold ${
            r.delta > 0
              ? "text-verified-foreground"
              : r.delta < 0
                ? "text-warning-foreground"
                : "text-foreground-secondary"
          }`}
        >
          {r.delta > 0 ? `+${r.delta}` : r.delta}
        </span>
      ),
    },
  ];

  const centralityColumns: DataTableColumn<CentralityDeltaSchema>[] = [
    {
      key: "entity",
      header: "Entity",
      render: (c) => <span className="font-medium text-foreground">{c.display_label}</span>,
    },
    {
      key: "pr",
      header: "PageRank Shift",
      render: (c) => (
        <span className="font-mono text-[11px]">
          {c.baseline_pagerank.toFixed(3)} → {c.comparison_pagerank.toFixed(3)} (
          {c.delta_pagerank >= 0 ? "+" : ""}
          {c.delta_pagerank.toFixed(3)})
        </span>
      ),
    },
    {
      key: "bt",
      header: "Betweenness Shift",
      render: (c) => (
        <span className="font-mono text-[11px]">
          {c.baseline_betweenness.toFixed(3)} → {c.comparison_betweenness.toFixed(3)} (
          {c.delta_betweenness >= 0 ? "+" : ""}
          {c.delta_betweenness.toFixed(3)})
        </span>
      ),
    },
  ];

  return (
    <div className="editorial-page">
      <PageHeader
        kicker={`Case ${activeCaseCode} · Longitudinal Graph Delta`}
        title="Temporal Window & Network Continuity Comparison"
        description="Compare baseline and subsequent time intervals across entities, edge frequencies, centrality shifts, and unconfirmed structural continuity candidates."
        actions={
          <>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() =>
                applyPreset("2026-01-01", "2026-01-31", "2026-02-01", "2026-04-30")
              }
            >
              Jan vs Feb–Apr
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() =>
                applyPreset("2026-01-01", "2026-02-28", "2026-03-01", "2026-04-30")
              }
            >
              Jan–Feb vs Mar–Apr
            </Button>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              onClick={openWindowInGraph}
            >
              <Network className="h-3.5 w-3.5" />
              Open Comparison Snapshot in Graph
            </Button>
          </>
        }
      />

      <section className="editorial-panel p-4">
        <div className="grid gap-3 text-xs md:grid-cols-5">
          <div>
            <label
              htmlFor="t-bstart"
              className="mb-1 block text-[11px] font-medium text-foreground-secondary"
            >
              Baseline Start
            </label>
            <Input
              id="t-bstart"
              type="date"
              value={baselineStart}
              onChange={(e) => setBaselineStart(e.target.value)}
            />
          </div>
          <div>
            <label
              htmlFor="t-bend"
              className="mb-1 block text-[11px] font-medium text-foreground-secondary"
            >
              Baseline End
            </label>
            <Input
              id="t-bend"
              type="date"
              value={baselineEnd}
              onChange={(e) => setBaselineEnd(e.target.value)}
            />
          </div>
          <div>
            <label
              htmlFor="t-cstart"
              className="mb-1 block text-[11px] font-medium text-foreground-secondary"
            >
              Comparison Start
            </label>
            <Input
              id="t-cstart"
              type="date"
              value={comparisonStart}
              onChange={(e) => setComparisonStart(e.target.value)}
            />
          </div>
          <div>
            <label
              htmlFor="t-cend"
              className="mb-1 block text-[11px] font-medium text-foreground-secondary"
            >
              Comparison End
            </label>
            <Input
              id="t-cend"
              type="date"
              value={comparisonEnd}
              onChange={(e) => setComparisonEnd(e.target.value)}
            />
          </div>
          <div>
            <label
              htmlFor="t-jacc"
              className="mb-1 block text-[11px] font-medium text-foreground-secondary"
            >
              Min Jaccard ({minJaccard.toFixed(2)})
            </label>
            <input
              id="t-jacc"
              type="range"
              min="0.10"
              max="0.90"
              step="0.05"
              value={minJaccard}
              onChange={(e) => setMinJaccard(Number(e.target.value))}
              className="mt-2 w-full accent-[#556A5C]"
            />
          </div>
        </div>
      </section>

      {errMsg && <Alert variant="danger">{errMsg}</Alert>}

      {continuityQuery.isFetching ? (
        <LoadingState label="Computing temporal deltas…" />
      ) : data ? (
        <>
          <section className="editorial-panel p-4">
            <MetadataGrid
              columns={4}
              items={[
                {
                  label: "Baseline Snapshot",
                  mono: true,
                  value: `${data.baseline_node_count} nodes · ${data.baseline_observation_count} obs`,
                },
                {
                  label: "Comparison Snapshot",
                  mono: true,
                  value: `${data.comparison_node_count} nodes · ${data.comparison_observation_count} obs`,
                },
                {
                  label: "Entity & Relation Churn",
                  mono: true,
                  value: `+${data.new_entity_ids.length} new / -${data.disappeared_entity_ids.length} retired`,
                },
                {
                  label: "Comparison Density",
                  mono: true,
                  value: comparisonGraphQuery.data
                    ? `${comparisonGraphQuery.data.network_density.toFixed(3)} (${comparisonGraphQuery.data.community_count} communities)`
                    : "—",
                },
              ]}
            />
          </section>

          {data.alerts.length > 0 && (
            <Alert variant="caution" className="space-y-1 text-xs">
              <div className="flex items-center gap-1.5 font-semibold">
                <GitCompare className="h-4 w-4 text-warning" />
                Structural Evolution Alerts
              </div>
              {data.alerts.map((a, idx) => (
                <p key={idx}>• {a}</p>
              ))}
            </Alert>
          )}

          <section className="editorial-panel p-4">
            <SectionHeading
              title="Window Delta Ledger"
              icon={<Clock className="h-3.5 w-3.5 text-accent" />}
              className="mb-3"
            />
            <Tabs defaultValue="candidates">
              <TabsList>
                <TabsTrigger value="candidates">
                  Continuity Candidates ({data.continuity_candidates.length})
                </TabsTrigger>
                <TabsTrigger value="frequency">
                  Frequency Deltas ({data.frequency_changes.length})
                </TabsTrigger>
                <TabsTrigger value="centrality">
                  Centrality Shifts ({data.centrality_changes.length})
                </TabsTrigger>
                <TabsTrigger value="churn">
                  New / Disappeared &amp; Communities
                </TabsTrigger>
              </TabsList>

              <TabsContent value="candidates" className="space-y-2.5 pt-2 text-xs">
                {data.continuity_candidates.length === 0 ? (
                  <p className="text-foreground-secondary">
                    No structural continuity candidates detected above Jaccard{" "}
                    {minJaccard.toFixed(2)}.
                  </p>
                ) : (
                  data.continuity_candidates.map((cand) => (
                    <div
                      key={`${cand.retired_entity_id}-${cand.candidate_entity_id}`}
                      className="space-y-1.5 rounded-md border border-warning/40 bg-warning-soft p-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-foreground">
                          {cand.retired_entity_label} → {cand.candidate_entity_label}
                        </span>
                        <div className="flex items-center gap-1.5">
                          <Badge variant="caution">
                            Unconfirmed Identity Hypothesis
                          </Badge>
                          <Badge variant="info">
                            Jaccard {cand.jaccard_similarity.toFixed(2)}
                          </Badge>
                        </div>
                      </div>
                      {cand.low_support_caution && (
                        <div className="flex items-center gap-1.5 text-[11px] font-medium text-warning-foreground">
                          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                          low_support_caution — shared neighborhood overlap is small; treat
                          as exploratory clue only
                        </div>
                      )}
                      <p className="text-[11px] text-foreground-secondary">
                        Shared neighbors:{" "}
                        {cand.shared_neighbor_labels.join(", ") || "None"} ·{" "}
                        {cand.assessment}
                      </p>
                    </div>
                  ))
                )}
              </TabsContent>

              <TabsContent value="frequency" className="pt-2">
                <DataTable
                  columns={frequencyColumns}
                  rows={data.frequency_changes}
                  rowKey={(row) => `${row.entity_a_id}-${row.entity_b_id}`}
                  emptyMessage="No edge frequency shifts recorded."
                />
              </TabsContent>

              <TabsContent value="centrality" className="pt-2">
                <DataTable
                  columns={centralityColumns}
                  rows={data.centrality_changes}
                  rowKey={(c) => c.entity_id}
                  emptyMessage="No centrality shifts recorded."
                />
              </TabsContent>

              <TabsContent value="churn" className="space-y-3 pt-2 text-xs">
                <div className="grid gap-3 md:grid-cols-2">
                  <div className="editorial-inset p-3">
                    <div className="font-semibold text-foreground">
                      New Entities ({data.new_entity_ids.length})
                    </div>
                    <ul className="mt-1.5 space-y-1 text-[11px] text-verified-foreground">
                      {data.new_entity_ids.map((id) => (
                        <li key={id}>+ {entityMap.get(id) ?? id}</li>
                      ))}
                    </ul>
                  </div>
                  <div className="editorial-inset p-3">
                    <div className="font-semibold text-foreground">
                      Disappeared Entities ({data.disappeared_entity_ids.length}) &amp;
                      Relations ({data.disappeared_relation_signatures.length})
                    </div>
                    <ul className="mt-1.5 space-y-1 text-[11px] text-warning-foreground">
                      {data.disappeared_entity_ids.map((id) => (
                        <li key={id}>- {entityMap.get(id) ?? id}</li>
                      ))}
                      {data.disappeared_relation_signatures.map((sig, i) => (
                        <li key={i} className="text-foreground-secondary">
                          • {sig}
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>

                {data.community_changes.length > 0 && (
                  <div className="editorial-inset p-3">
                    <div className="font-semibold text-foreground">
                      Community Transitions ({data.community_changes.length})
                    </div>
                    <div className="mt-2 grid gap-1.5 text-[11px] sm:grid-cols-2">
                      {data.community_changes.map((cc) => (
                        <div
                          key={cc.entity_id}
                          className="flex items-center justify-between rounded-sm border border-border bg-surface px-2.5 py-1.5"
                        >
                          <span className="font-medium text-foreground">
                            {cc.display_label}
                          </span>
                          <span className="font-mono text-foreground-secondary">
                            C{cc.baseline_community_id ?? "—"} → C
                            {cc.comparison_community_id ?? "—"} ({cc.transition_type})
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </TabsContent>
            </Tabs>
          </section>
        </>
      ) : null}
    </div>
  );
}
