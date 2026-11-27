import { lazy, Suspense, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useOutletContext } from "react-router-dom";

import {
  discoverHiddenLinks,
  evaluateEvidence,
  fetchCaseAuditLogs,
  fetchEntityMetrics,
  fetchEvidenceDetail,
  fetchTemporalContinuity,
  fetchTemporalGraph,
  reviewResolutionCandidate,
  verifyEvidenceProvenance,
} from "@/api/client";
import { AuditLogPanel } from "@/components/inspector/AuditLogPanel";
import { EntityResolutionPanel } from "@/components/inspector/EntityResolutionPanel";
import { EvidenceInspector } from "@/components/inspector/EvidenceInspector";
import { HiddenLinksPanel } from "@/components/inspector/HiddenLinksPanel";
import { ProvenancePanel } from "@/components/inspector/ProvenancePanel";
import type { WorkspaceOutletContext } from "@/components/layout/AppShell";
import { RouteFallback } from "@/components/layout/RouteFallback";
import { EntitySearchPanel } from "@/components/search/EntitySearchPanel";
import { TemporalTimelineBar } from "@/components/timeline/TemporalTimelineBar";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { extractErrorInfo } from "@/hooks/useCaseContext";
import { useAuthStore } from "@/store/authStore";
import {
  getWindowBounds,
  type InspectorTab,
  useWorkspaceStore,
} from "@/store/workspaceStore";
import type {
  EvidenceVerificationResponse,
  PathExplanationSchema,
  ResolutionCandidateStatus,
} from "@/types/api";

const CytoscapeCanvas = lazy(() =>
  import("@/components/graph/CytoscapeCanvas").then((m) => ({
    default: m.CytoscapeCanvas,
  })),
);

export function GraphWorkspacePage() {
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.user);
  const {
    activeCaseCode,
    entities,
    entitiesQuery,
    evidenceList,
    resolutionCandidates,
    resolutionQuery,
    isDenied,
    isCaseAuthorized,
  } = useOutletContext<WorkspaceOutletContext>();

  const {
    searchQuery,
    selectedEntityTypeFilter,
    selectedRelationTypeFilter,
    selectedEntityId,
    selectedEdgePair,
    selectedEvidenceCode,
    highlightedPath,
    hiddenLinkSourceId,
    hiddenLinkTargetId,
    maxHops,
    timelinePreset,
    customStartAt,
    customEndAt,
    activeTab,
    graphLayout,
    setSearchQuery,
    setSelectedEntityTypeFilter,
    setSelectedRelationTypeFilter,
    selectEntity,
    selectEdgePair,
    selectEvidence,
    setHighlightedPath,
    setHiddenLinkPair,
    setMaxHops,
    setTimelinePreset,
    setCustomRange,
    setActiveTab,
    setGraphLayout,
  } = useWorkspaceStore();

  const [discoveryPair, setDiscoveryPair] = useState<{
    sourceId: string;
    targetId: string;
    hops: number;
  } | null>(null);
  const [evaluationPair, setEvaluationPair] = useState<{
    sourceId: string;
    targetId: string;
    hops: number;
  } | null>(null);
  const [verificationResult, setVerificationResult] =
    useState<EvidenceVerificationResponse | null>(null);
  const [verificationError, setVerificationError] = useState<string | null>(null);
  const [resolutionActionError, setResolutionActionError] = useState<string | null>(
    null,
  );

  const windowBounds = useMemo(
    () => getWindowBounds(timelinePreset, customStartAt, customEndAt),
    [timelinePreset, customStartAt, customEndAt],
  );

  const graphQuery = useQuery({
    queryKey: ["case-graph", activeCaseCode, windowBounds],
    queryFn: ({ signal }) =>
      fetchTemporalGraph(
        activeCaseCode,
        {
          start_at: windowBounds.startAt,
          end_at: windowBounds.endAt,
          include_isolated: true,
        },
        signal,
      ),
    enabled: !isDenied,
    retry: false,
  });

  const entityMetricsQuery = useQuery({
    queryKey: ["entity-metrics", activeCaseCode, selectedEntityId, windowBounds],
    queryFn: ({ signal }) =>
      fetchEntityMetrics(
        activeCaseCode,
        selectedEntityId!,
        {
          start_at: windowBounds.startAt,
          end_at: windowBounds.endAt,
        },
        signal,
      ),
    enabled: Boolean(isCaseAuthorized && selectedEntityId),
    retry: false,
  });

  const hiddenLinksQuery = useQuery({
    queryKey: ["hidden-links", activeCaseCode, discoveryPair, windowBounds],
    queryFn: ({ signal }) =>
      discoverHiddenLinks(
        activeCaseCode,
        {
          source_entity_id: discoveryPair!.sourceId,
          target_entity_id: discoveryPair!.targetId,
          max_hops: discoveryPair!.hops,
          max_paths: 5,
          start_at: windowBounds.startAt,
          end_at: windowBounds.endAt,
        },
        signal,
      ),
    enabled: Boolean(isCaseAuthorized && discoveryPair),
    retry: false,
  });

  const evaluationQuery = useQuery({
    queryKey: ["evidence-evaluation", activeCaseCode, evaluationPair, windowBounds],
    queryFn: ({ signal }) =>
      evaluateEvidence(
        activeCaseCode,
        {
          source_entity_id: evaluationPair!.sourceId,
          target_entity_id: evaluationPair!.targetId,
          max_hops: evaluationPair!.hops,
          start_at: windowBounds.startAt,
          end_at: windowBounds.endAt,
        },
        signal,
      ),
    enabled: Boolean(isCaseAuthorized && evaluationPair),
    retry: false,
  });

  const continuityQuery = useQuery({
    queryKey: ["continuity", activeCaseCode],
    queryFn: ({ signal }) =>
      fetchTemporalContinuity(
        activeCaseCode,
        {
          baseline_start: "2026-01-01T00:00:00Z",
          baseline_end: "2026-01-31T23:59:59Z",
          comparison_start: "2026-02-01T00:00:00Z",
          comparison_end: "2026-04-30T23:59:59Z",
          min_jaccard: 0.25,
        },
        signal,
      ),
    enabled: isCaseAuthorized,
    retry: false,
  });

  const activeEvidenceCode =
    selectedEvidenceCode ?? evidenceList[0]?.evidence_code ?? null;

  const evidenceDetailQuery = useQuery({
    queryKey: ["evidence-detail", activeCaseCode, activeEvidenceCode],
    queryFn: ({ signal }) =>
      fetchEvidenceDetail(activeCaseCode, activeEvidenceCode!, signal),
    enabled: Boolean(isCaseAuthorized && activeEvidenceCode),
    retry: false,
  });

  const auditQuery = useQuery({
    queryKey: ["audit-logs", activeCaseCode],
    queryFn: ({ signal }) => fetchCaseAuditLogs(activeCaseCode, signal),
    enabled: Boolean(isCaseAuthorized && activeTab === "audit"),
    retry: false,
  });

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
      setResolutionActionError(null);
      void queryClient.invalidateQueries({
        queryKey: ["resolution-candidates", activeCaseCode],
      });
    },
    onError: (err: unknown) => {
      const info = extractErrorInfo(err);
      setResolutionActionError(info.message ?? "Failed to update resolution status.");
    },
  });

  const verifyMutation = useMutation({
    mutationFn: ({
      evidenceCode,
      simulateTamper,
    }: {
      evidenceCode: string;
      simulateTamper: boolean;
    }) => verifyEvidenceProvenance(activeCaseCode, evidenceCode, simulateTamper),
    onSuccess: (data) => {
      setVerificationError(null);
      setVerificationResult(data);
    },
    onError: (err: unknown) => {
      const info = extractErrorInfo(err);
      setVerificationError(info.message ?? "Verification failed.");
      setVerificationResult(null);
    },
  });

  const selectedEdgeObservations = useMemo(() => {
    const graph = graphQuery.data;
    if (!graph || !selectedEdgePair) return [];
    return graph.observations.filter(
      (obs) =>
        (obs.source_entity_id === selectedEdgePair.sourceId &&
          obs.target_entity_id === selectedEdgePair.targetId) ||
        (obs.source_entity_id === selectedEdgePair.targetId &&
          obs.target_entity_id === selectedEdgePair.sourceId),
    );
  }, [graphQuery.data, selectedEdgePair]);

  const selectedEntity = entities.find((e) => e.id === selectedEntityId);
  const graphErr = extractErrorInfo(graphQuery.error);
  const auditErr = extractErrorInfo(auditQuery.error);

  function handleInspectEvidence(evidenceCode: string) {
    selectEvidence(evidenceCode);
    setVerificationResult(null);
    setVerificationError(null);
    setActiveTab("provenance");
  }

  function handleRunDiscovery() {
    if (!hiddenLinkSourceId || !hiddenLinkTargetId) return;
    const req = {
      sourceId: hiddenLinkSourceId,
      targetId: hiddenLinkTargetId,
      hops: maxHops,
    };
    setDiscoveryPair(req);
    setEvaluationPair(req);
  }

  function handleOpenEvidenceEvaluation() {
    if (!hiddenLinkSourceId || !hiddenLinkTargetId) return;
    setEvaluationPair({
      sourceId: hiddenLinkSourceId,
      targetId: hiddenLinkTargetId,
      hops: maxHops,
    });
    setActiveTab("evidence");
  }

  function handleHighlightPath(path: PathExplanationSchema) {
    setHighlightedPath(path);
    setEvaluationPair({
      sourceId: hiddenLinkSourceId || path.path_entity_ids[0] || "",
      targetId:
        hiddenLinkTargetId ||
        path.path_entity_ids[path.path_entity_ids.length - 1] ||
        "",
      hops: maxHops,
    });
  }

  if (!user) return null;

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3 lg:overflow-hidden">
      <div className="grid min-h-0 flex-1 gap-3 lg:grid-cols-[260px_minmax(0,1fr)_380px]">
        <EntitySearchPanel
          entities={entities}
          graphNodes={graphQuery.data?.nodes ?? []}
          aggregatedEdges={graphQuery.data?.aggregated_edges ?? []}
          searchQuery={searchQuery}
          entityTypeFilter={selectedEntityTypeFilter}
          relationTypeFilter={selectedRelationTypeFilter}
          selectedEntityId={selectedEntityId}
          hiddenLinkSourceId={hiddenLinkSourceId}
          hiddenLinkTargetId={hiddenLinkTargetId}
          isLoading={entitiesQuery.isPending}
          onSearchChange={setSearchQuery}
          onTypeFilterChange={setSelectedEntityTypeFilter}
          onRelationFilterChange={setSelectedRelationTypeFilter}
          onSelectEntity={(id) => {
            selectEntity(id);
            setActiveTab("evidence");
          }}
          onSetPathSource={(id) => {
            setHiddenLinkPair(id, hiddenLinkTargetId);
            setActiveTab("path");
          }}
          onSetPathTarget={(id) => {
            setHiddenLinkPair(hiddenLinkSourceId, id);
            setActiveTab("path");
          }}
        />

        <Suspense fallback={<RouteFallback label="Loading Cytoscape graph engine…" />}>
          <CytoscapeCanvas
            graph={graphQuery.data}
            isLoading={graphQuery.isPending}
            errorMessage={graphErr.message}
            selectedEntityId={selectedEntityId}
            selectedEdgePair={selectedEdgePair}
            highlightedPath={highlightedPath}
            searchQuery={searchQuery}
            entityTypeFilter={selectedEntityTypeFilter}
            relationTypeFilter={selectedRelationTypeFilter}
            graphLayout={graphLayout}
            onChangeLayout={setGraphLayout}
            onSelectEntity={(id) => {
              selectEntity(id);
              if (id) setActiveTab("evidence");
            }}
            onSelectEdgePair={(pair) => {
              selectEdgePair(pair);
              if (pair) setActiveTab("evidence");
            }}
            onInspectEvidence={handleInspectEvidence}
            onClearHighlights={() => setHighlightedPath(null)}
          />
        </Suspense>

        <aside
          aria-label="Investigation Inspector"
          className="flex min-h-[380px] flex-col overflow-hidden rounded-md border border-border bg-surface p-3 lg:min-h-0"
        >
          <Tabs
            value={activeTab}
            onValueChange={(value) => setActiveTab(value as InspectorTab)}
            className="flex min-h-0 flex-1 flex-col"
          >
            <TabsList className="shrink-0">
              <TabsTrigger value="evidence">Evidence</TabsTrigger>
              <TabsTrigger value="path">Path</TabsTrigger>
              <TabsTrigger value="resolution">Resolution</TabsTrigger>
              <TabsTrigger value="provenance">Provenance</TabsTrigger>
              <TabsTrigger value="audit">Audit</TabsTrigger>
            </TabsList>

            <div className="mt-2 min-h-0 flex-1 overflow-y-auto pr-0.5">
              <TabsContent value="evidence">
                <EvidenceInspector
                  selectedEntity={selectedEntity}
                  selectedEdgeObservations={selectedEdgeObservations}
                  entityMetrics={entityMetricsQuery.data}
                  metricsLoading={entityMetricsQuery.isFetching}
                  metricsError={extractErrorInfo(entityMetricsQuery.error).message}
                  evaluation={evaluationQuery.data}
                  evaluationLoading={evaluationQuery.isFetching}
                  evaluationError={extractErrorInfo(evaluationQuery.error).message}
                  onInspectEvidence={handleInspectEvidence}
                />
              </TabsContent>

              <TabsContent value="path">
                <HiddenLinksPanel
                  entities={entities}
                  sourceEntityId={hiddenLinkSourceId}
                  targetEntityId={hiddenLinkTargetId}
                  maxHops={maxHops}
                  highlightedPath={highlightedPath}
                  result={hiddenLinksQuery.data}
                  isLoading={hiddenLinksQuery.isFetching}
                  errorMessage={extractErrorInfo(hiddenLinksQuery.error).message}
                  onChangePair={setHiddenLinkPair}
                  onChangeMaxHops={setMaxHops}
                  onRunDiscovery={handleRunDiscovery}
                  onHighlightPath={handleHighlightPath}
                  onInspectEvidence={handleInspectEvidence}
                  onOpenEvidenceEvaluation={handleOpenEvidenceEvaluation}
                />
              </TabsContent>

              <TabsContent value="resolution">
                <EntityResolutionPanel
                  candidates={resolutionCandidates}
                  entities={entities}
                  userRole={user.role}
                  isLoading={resolutionQuery.isPending}
                  errorMessage={extractErrorInfo(resolutionQuery.error).message}
                  mutatingCandidateId={
                    reviewMutation.isPending
                      ? (reviewMutation.variables?.candidateId ?? null)
                      : null
                  }
                  actionError={resolutionActionError}
                  onReviewCandidate={(candidateId, status) =>
                    reviewMutation.mutate({ candidateId, status })
                  }
                />
              </TabsContent>

              <TabsContent value="provenance">
                <ProvenancePanel
                  evidenceList={evidenceList}
                  selectedEvidenceCode={activeEvidenceCode}
                  evidenceDetail={evidenceDetailQuery.data}
                  verification={verificationResult ?? undefined}
                  verifying={verifyMutation.isPending}
                  verificationError={verificationError}
                  onSelectEvidence={(code) => {
                    selectEvidence(code);
                    setVerificationResult(null);
                    setVerificationError(null);
                  }}
                  onVerify={(evidenceCode, simulateTamper) =>
                    verifyMutation.mutate({ evidenceCode, simulateTamper })
                  }
                />
              </TabsContent>

              <TabsContent value="audit">
                <AuditLogPanel
                  logs={auditQuery.data ?? []}
                  isLoading={auditQuery.isPending}
                  errorStatus={auditErr.status}
                  errorMessage={auditErr.message}
                />
              </TabsContent>
            </div>
          </Tabs>
        </aside>
      </div>

      <TemporalTimelineBar
        preset={timelinePreset}
        customStartAt={customStartAt}
        customEndAt={customEndAt}
        continuity={continuityQuery.data}
        continuityLoading={continuityQuery.isFetching}
        continuityError={extractErrorInfo(continuityQuery.error).message}
        onSelectPreset={setTimelinePreset}
        onCustomRangeChange={setCustomRange}
      />
    </div>
  );
}
