import { useEffect, useMemo, useRef, useState } from "react";
import cytoscape, { type Core, type ElementDefinition } from "cytoscape";
import { AlertTriangle, FileCheck2, Loader2, X } from "lucide-react";

import { GraphLegend } from "@/components/graph/GraphLegend";
import { GraphToolbar } from "@/components/graph/GraphToolbar";
import {
  EDGE_TYPE_COLOR,
  ENTITY_TYPE_META,
  getCytoscapeStylesheet,
} from "@/components/graph/graphStyles";
import { Alert } from "@/components/ui/alert";
import type { EdgePairSelection, GraphLayoutName } from "@/store/workspaceStore";
import type {
  AggregatedEdgeSchema,
  EntityType,
  GraphObservationSchema,
  PathExplanationSchema,
  RelationshipType,
  TemporalGraphResponse,
} from "@/types/api";

interface CytoscapeCanvasProps {
  graph: TemporalGraphResponse | undefined;
  isLoading: boolean;
  errorMessage: string | null;
  selectedEntityId: string | null;
  selectedEdgePair: EdgePairSelection | null;
  highlightedPath: PathExplanationSchema | null;
  searchQuery: string;
  entityTypeFilter: EntityType | "ALL";
  relationTypeFilter: RelationshipType | "ALL";
  graphLayout: GraphLayoutName;
  onChangeLayout: (layout: GraphLayoutName) => void;
  onSelectEntity: (entityId: string | null) => void;
  onSelectEdgePair: (pair: EdgePairSelection | null) => void;
  onInspectEvidence: (evidenceCode: string) => void;
  onClearHighlights: () => void;
}

function canRenderCanvas(): boolean {
  if (
    typeof document === "undefined" ||
    (typeof navigator !== "undefined" && navigator.userAgent.includes("jsdom"))
  ) {
    return false;
  }
  try {
    const canvas = document.createElement("canvas");
    return Boolean(canvas.getContext("2d"));
  } catch {
    return false;
  }
}

export function CytoscapeCanvas({
  graph,
  isLoading,
  errorMessage,
  selectedEntityId,
  selectedEdgePair,
  highlightedPath,
  searchQuery,
  entityTypeFilter,
  relationTypeFilter,
  graphLayout,
  onChangeLayout,
  onSelectEntity,
  onSelectEdgePair,
  onInspectEvidence,
  onClearHighlights,
}: CytoscapeCanvasProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);
  const positionsRef = useRef<Record<string, { x: number; y: number }>>({});
  const onSelectEntityRef = useRef(onSelectEntity);
  onSelectEntityRef.current = onSelectEntity;
  const onSelectEdgePairRef = useRef(onSelectEdgePair);
  onSelectEdgePairRef.current = onSelectEdgePair;

  const [layoutVersion, setLayoutVersion] = useState(0);

  const matchingNodeIds = useMemo(() => {
    if (!graph) {
      return new Set<string>();
    }
    const q = searchQuery.trim().toLowerCase();
    const relMatchedEntities = new Set<string>();
    if (relationTypeFilter !== "ALL") {
      for (const edge of graph.aggregated_edges) {
        if (edge.relation_types.includes(relationTypeFilter)) {
          relMatchedEntities.add(edge.source_entity_id);
          relMatchedEntities.add(edge.target_entity_id);
        }
      }
    }

    const matched = new Set<string>();
    for (const node of graph.nodes) {
      const typeOk =
        entityTypeFilter === "ALL" || node.entity_type === entityTypeFilter;
      const relOk =
        relationTypeFilter === "ALL" || relMatchedEntities.has(node.entity_id);
      const queryOk =
        !q ||
        node.display_label.toLowerCase().includes(q) ||
        node.canonical_key.toLowerCase().includes(q);
      if (typeOk && relOk && queryOk) {
        matched.add(node.entity_id);
      }
    }
    return matched;
  }, [graph, searchQuery, entityTypeFilter, relationTypeFilter]);

  const edgeObservations = useMemo<GraphObservationSchema[]>(() => {
    if (!graph || !selectedEdgePair) {
      return [];
    }
    return graph.observations.filter(
      (obs) =>
        (obs.source_entity_id === selectedEdgePair.sourceId &&
          obs.target_entity_id === selectedEdgePair.targetId) ||
        (obs.source_entity_id === selectedEdgePair.targetId &&
          obs.target_entity_id === selectedEdgePair.sourceId),
    );
  }, [graph, selectedEdgePair]);

  const elements = useMemo<ElementDefinition[]>(() => {
    if (!graph) {
      return [];
    }
    const nodeElements: ElementDefinition[] = graph.nodes.map((node) => {
      const meta = ENTITY_TYPE_META[node.entity_type] ?? ENTITY_TYPE_META.ORGANIZATION;
      const size = Math.min(46, Math.max(24, 24 + node.total_degree * 2.5));
      const savedPos = positionsRef.current[node.entity_id];
      return {
        data: {
          id: node.entity_id,
          label: node.display_label,
          entityType: node.entity_type,
          color: meta.color,
          borderColor: meta.border,
          shape: meta.shape,
          size,
          isBridge: node.is_bridge || node.is_articulation_point,
        },
        ...(savedPos ? { position: savedPos } : {}),
      };
    });

    const edgeElements: ElementDefinition[] = graph.aggregated_edges.map(
      (edge: AggregatedEdgeSchema) => {
        const primaryType = edge.relation_types[0] ?? "ASSOCIATED_LOCATION";
        const edgeColor = EDGE_TYPE_COLOR[primaryType] ?? "#9DA39F";
        const edgeWidth = Math.min(4.0, 1.3 + Math.log2(edge.observation_count + 1));
        const label =
          edge.relation_types.length === 1
            ? `${primaryType} (${edge.observation_count})`
            : `${edge.relation_types.length} types (${edge.observation_count})`;

        return {
          data: {
            id: `${edge.source_entity_id}__${edge.target_entity_id}`,
            source: edge.source_entity_id,
            target: edge.target_entity_id,
            edgeColor,
            edgeWidth,
            edgeLabel: label,
            relationTypes: edge.relation_types,
            isDashed:
              primaryType === "POTENTIAL_CONTINUITY" ||
              primaryType === "LOGISTICS_SIGHTING",
          },
        };
      },
    );

    return [...nodeElements, ...edgeElements];
  }, [graph]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || !graph) {
      return;
    }

    const headless = !canRenderCanvas();
    const cy = cytoscape({
      container: headless ? undefined : container,
      headless,
      elements,
      style: getCytoscapeStylesheet(),
      minZoom: 0.25,
      maxZoom: 3,
    });
    cyRef.current = cy;

    const allHaveSavedPos =
      graph.nodes.length > 0 &&
      graph.nodes.every((n) => positionsRef.current[n.entity_id] !== undefined);

    if (allHaveSavedPos && layoutVersion === 0) {
      cy.layout({ name: "preset", fit: false }).run();
    } else {
      const layoutOptions =
        graphLayout === "cose"
          ? {
              name: "cose" as const,
              animate: false,
              fit: true,
              padding: 36,
              nodeRepulsion: () => 6500,
              idealEdgeLength: () => 110,
            }
          : {
              name: graphLayout,
              animate: false,
              fit: true,
              padding: 36,
            };

      cy.layout(layoutOptions).run();
      cy.nodes().forEach((n) => {
        positionsRef.current[n.id()] = { ...n.position() };
      });
    }

    cy.on("tap", "node", (evt) => {
      const nodeId = evt.target.id();
      onSelectEdgePairRef.current(null);
      onSelectEntityRef.current(nodeId);
    });

    cy.on("tap", "edge", (evt) => {
      const data = evt.target.data() as { source: string; target: string };
      onSelectEdgePairRef.current({ sourceId: data.source, targetId: data.target });
    });

    cy.on("tap", (evt) => {
      if (evt.target === cy) {
        onSelectEdgePairRef.current(null);
      }
    });

    return () => {
      cy.nodes().forEach((n) => {
        positionsRef.current[n.id()] = { ...n.position() };
      });
      cy.destroy();
      cyRef.current = null;
    };
  }, [elements, graph, graphLayout, layoutVersion]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy || !graph) {
      return;
    }

    cy.batch(() => {
      cy.elements().removeClass(
        "active-selected edge-selected path-highlighted dimmed",
      );

      const filterActive =
        searchQuery.trim().length > 0 ||
        entityTypeFilter !== "ALL" ||
        relationTypeFilter !== "ALL";
      const pathEntitySet = new Set(highlightedPath?.path_entity_ids ?? []);
      const pathEdgePairs = new Set<string>();

      if (highlightedPath && highlightedPath.path_entity_ids.length > 1) {
        for (let i = 0; i < highlightedPath.path_entity_ids.length - 1; i += 1) {
          const a = highlightedPath.path_entity_ids[i];
          const b = highlightedPath.path_entity_ids[i + 1];
          if (a && b) {
            pathEdgePairs.add(`${a}__${b}`);
            pathEdgePairs.add(`${b}__${a}`);
          }
        }
      }

      if (highlightedPath) {
        cy.nodes().forEach((node) => {
          if (pathEntitySet.has(node.id())) {
            node.addClass("path-highlighted");
          } else {
            node.addClass("dimmed");
          }
        });
        cy.edges().forEach((edge) => {
          const s = edge.data("source") as string;
          const t = edge.data("target") as string;
          if (pathEdgePairs.has(`${s}__${t}`)) {
            edge.addClass("path-highlighted");
          } else {
            edge.addClass("dimmed");
          }
        });
      } else if (filterActive) {
        cy.nodes().forEach((node) => {
          if (!matchingNodeIds.has(node.id())) {
            node.addClass("dimmed");
          }
        });
        cy.edges().forEach((edge) => {
          const s = edge.data("source") as string;
          const t = edge.data("target") as string;
          const relTypes = (edge.data("relationTypes") as RelationshipType[]) ?? [];
          const relMatches =
            relationTypeFilter === "ALL" || relTypes.includes(relationTypeFilter);
          if (!relMatches || (!matchingNodeIds.has(s) && !matchingNodeIds.has(t))) {
            edge.addClass("dimmed");
          }
        });
      }

      if (selectedEntityId) {
        const selectedNode = cy.getElementById(selectedEntityId);
        if (selectedNode.nonempty()) {
          selectedNode.removeClass("dimmed").addClass("active-selected");
        }
      }

      if (selectedEdgePair) {
        cy.edges().forEach((edge) => {
          const s = edge.data("source") as string;
          const t = edge.data("target") as string;
          if (
            (s === selectedEdgePair.sourceId && t === selectedEdgePair.targetId) ||
            (s === selectedEdgePair.targetId && t === selectedEdgePair.sourceId)
          ) {
            edge.removeClass("dimmed").addClass("edge-selected");
          }
        });
      }
    });
  }, [
    graph,
    selectedEntityId,
    selectedEdgePair,
    highlightedPath,
    searchQuery,
    entityTypeFilter,
    relationTypeFilter,
    matchingNodeIds,
  ]);

  function handleZoomIn() {
    const cy = cyRef.current;
    if (!cy) return;
    cy.zoom({
      level: Math.min(3, cy.zoom() * 1.25),
      renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 },
    });
  }

  function handleZoomOut() {
    const cy = cyRef.current;
    if (!cy) return;
    cy.zoom({
      level: Math.max(0.25, cy.zoom() * 0.8),
      renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 },
    });
  }

  function handleFit() {
    cyRef.current?.fit(undefined, 36);
  }

  function handleRelayout() {
    positionsRef.current = {};
    setLayoutVersion((v) => v + 1);
  }

  function handleChangeLayout(next: GraphLayoutName) {
    positionsRef.current = {};
    onChangeLayout(next);
    setLayoutVersion((v) => v + 1);
  }

  return (
    <section
      aria-label="Network Graph Canvas"
      data-graph-surface="dark"
      className="relative flex min-h-[420px] flex-1 flex-col overflow-hidden rounded-md border border-graph-border bg-graph-surface lg:min-h-0"
    >
      <GraphToolbar
        graph={graph}
        hasPathHighlight={highlightedPath !== null}
        graphLayout={graphLayout}
        onChangeLayout={handleChangeLayout}
        onZoomIn={handleZoomIn}
        onZoomOut={handleZoomOut}
        onFit={handleFit}
        onRelayout={handleRelayout}
        onResetHighlights={onClearHighlights}
      />

      <div
        className="relative flex-1 overflow-hidden"
        data-testid="cytoscape-stage"
        data-node-count={graph?.node_count ?? 0}
        data-observation-count={graph?.observation_count ?? 0}
        data-highlighted-path={
          highlightedPath ? highlightedPath.path_entity_ids.join("->") : ""
        }
      >
        <div ref={containerRef} className="h-full min-h-[380px] w-full" />

        {isLoading && (
          <div className="absolute inset-0 flex items-center justify-center bg-graph-surface/80">
            <div className="flex items-center gap-2 rounded-md border border-graph-border bg-graph-panel px-3.5 py-2 text-xs text-graph-foreground">
              <Loader2 className="h-4 w-4 animate-spin text-[#8FA696]" />
              Loading persisted graph observations…
            </div>
          </div>
        )}

        {!isLoading && errorMessage && (
          <div className="absolute inset-0 flex items-center justify-center p-6">
            <Alert variant="danger" className="max-w-md space-y-1">
              <div className="flex items-center gap-2 font-semibold">
                <AlertTriangle className="h-4 w-4 text-danger" />
                Graph Retrieval Blocked
              </div>
              <p>{errorMessage}</p>
            </Alert>
          </div>
        )}

        {!isLoading && !errorMessage && graph && graph.nodes.length === 0 && (
          <div className="absolute inset-0 flex items-center justify-center p-6 text-center">
            <div className="max-w-sm space-y-1.5 rounded-md border border-graph-border bg-graph-panel px-4 py-3 text-graph-foreground">
              <p className="text-xs font-medium">
                No Entities in Active Temporal Window
              </p>
              <p className="text-[11px] text-[#A9B0AB]">
                Expand the temporal filter below to inspect persisted network observations.
              </p>
            </div>
          </div>
        )}

        {highlightedPath && (
          <div className="pointer-events-none absolute left-3 top-3 max-w-md rounded-md border border-[#9CC5CF]/45 bg-graph-panel/95 px-3 py-2 text-[11px] text-graph-foreground">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-[#D8EEF3]">
                Highlighted Path #{highlightedPath.rank} ({highlightedPath.hop_count}{" "}
                {highlightedPath.hop_count === 1 ? "hop" : "hops"})
              </span>
              <span className="rounded-sm border border-[#9CC5CF]/40 bg-[#9CC5CF]/15 px-1.5 py-0.5 font-mono text-[10px] text-[#D8EEF3]">
                Heuristic {highlightedPath.ranking_score.toFixed(3)}
              </span>
            </div>
            <p className="mt-1 text-[#B4BBB6]">
              {highlightedPath.path_labels.join(" → ")}
            </p>
          </div>
        )}

        {edgeObservations.length > 0 && (
          <div className="absolute bottom-3 left-3 z-20 max-h-56 w-80 overflow-y-auto rounded-md border border-graph-border bg-graph-panel/95 p-3 text-xs text-graph-foreground shadow-lg">
            <div className="flex items-center justify-between border-b border-graph-border pb-1.5">
              <span className="font-semibold">
                Edge Observations ({edgeObservations.length})
              </span>
              <button
                type="button"
                onClick={() => onSelectEdgePair(null)}
                aria-label="Close Edge Observations"
                className="rounded-sm p-1 text-[#A9B0AB] hover:bg-[#242C28] hover:text-graph-foreground"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
            <div className="mt-2 space-y-2">
              {edgeObservations.map((obs) => (
                <div
                  key={obs.observation_id}
                  className="space-y-1 rounded-sm border border-graph-border bg-graph-surface p-2 text-[11px]"
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-mono font-medium text-[#9CC5CF]">
                      {obs.relation_type}
                    </span>
                    <span className="font-mono text-[10px] text-[#A9B0AB]">
                      {obs.source_type}
                    </span>
                  </div>
                  <p className="text-[#C7CDC9]">{obs.label}</p>
                  <div className="flex items-center justify-between pt-0.5 font-mono text-[10px] text-[#A9B0AB]">
                    <span>{new Date(obs.occurred_at).toLocaleDateString()}</span>
                    <button
                      type="button"
                      onClick={() => onInspectEvidence(obs.evidence_code)}
                      className="inline-flex items-center gap-1 text-[#82B596] hover:underline"
                    >
                      <FileCheck2 className="h-3 w-3" />
                      {obs.evidence_code}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      <GraphLegend />
    </section>
  );
}
