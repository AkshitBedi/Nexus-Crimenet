import { LocateFixed, RefreshCw, RotateCcw, ZoomIn, ZoomOut } from "lucide-react";

import type { GraphLayoutName } from "@/store/workspaceStore";
import type { TemporalGraphResponse } from "@/types/api";

interface GraphToolbarProps {
  graph: TemporalGraphResponse | undefined;
  hasPathHighlight: boolean;
  graphLayout: GraphLayoutName;
  onChangeLayout: (layout: GraphLayoutName) => void;
  onZoomIn: () => void;
  onZoomOut: () => void;
  onFit: () => void;
  onRelayout: () => void;
  onResetHighlights: () => void;
}

export function GraphToolbar({
  graph,
  hasPathHighlight,
  graphLayout,
  onChangeLayout,
  onZoomIn,
  onZoomOut,
  onFit,
  onRelayout,
  onResetHighlights,
}: GraphToolbarProps) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-graph-border bg-graph-panel px-3.5 py-2 text-graph-foreground">
      <div className="flex flex-wrap items-center gap-2.5">
        <span className="text-xs font-semibold tracking-tight text-graph-foreground">
          Temporal Evidence Graph
        </span>
        {graph && (
          <div className="flex flex-wrap items-center gap-2 font-mono text-[10px] text-[#A9B0AB]">
            <span>{graph.node_count} nodes</span>
            <span>·</span>
            <span>{graph.observation_count} observations</span>
            <span>·</span>
            <span>{graph.projected_edge_count} links</span>
            <span>·</span>
            <span>{graph.community_count} communities</span>
            {graph.bridge_entity_ids.length > 0 && (
              <>
                <span>·</span>
                <span className="rounded-sm border border-[#C99855]/45 bg-[#C99855]/15 px-1.5 py-0.5 text-[#E8C083]">
                  {graph.bridge_entity_ids.length} bridge{" "}
                  {graph.bridge_entity_ids.length === 1 ? "node" : "nodes"}
                </span>
              </>
            )}
            <span className="hidden sm:inline">
              ({graph.computation_ms.toFixed(1)} ms)
            </span>
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        <select
          aria-label="Graph Layout"
          value={graphLayout}
          onChange={(e) => onChangeLayout(e.target.value as GraphLayoutName)}
          className="h-7 rounded-sm border border-graph-border bg-graph-surface px-2 font-mono text-[11px] text-graph-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#8FA696]"
        >
          <option value="cose">Force (COSE)</option>
          <option value="concentric">Concentric</option>
          <option value="circle">Circle</option>
          <option value="grid">Grid</option>
        </select>

        {hasPathHighlight && (
          <button
            type="button"
            onClick={onResetHighlights}
            aria-label="Clear Path Highlight"
            className="inline-flex h-7 items-center gap-1 rounded-sm border border-[#9CC5CF]/45 bg-[#9CC5CF]/15 px-2 text-[11px] font-medium text-[#D8EEF3] hover:bg-[#9CC5CF]/25"
          >
            <RotateCcw className="h-3 w-3" />
            Clear Path
          </button>
        )}

        <button
          type="button"
          onClick={onZoomIn}
          aria-label="Zoom In"
          title="Zoom In"
          className="inline-flex h-7 w-7 items-center justify-center rounded-sm border border-graph-border bg-graph-surface text-graph-foreground hover:bg-[#242C28]"
        >
          <ZoomIn className="h-3.5 w-3.5" />
        </button>
        <button
          type="button"
          onClick={onZoomOut}
          aria-label="Zoom Out"
          title="Zoom Out"
          className="inline-flex h-7 w-7 items-center justify-center rounded-sm border border-graph-border bg-graph-surface text-graph-foreground hover:bg-[#242C28]"
        >
          <ZoomOut className="h-3.5 w-3.5" />
        </button>
        <button
          type="button"
          onClick={onFit}
          aria-label="Fit Graph"
          title="Fit Graph"
          className="inline-flex h-7 w-7 items-center justify-center rounded-sm border border-graph-border bg-graph-surface text-graph-foreground hover:bg-[#242C28]"
        >
          <LocateFixed className="h-3.5 w-3.5" />
        </button>
        <button
          type="button"
          onClick={onRelayout}
          aria-label="Recompute Layout"
          title="Recompute Graph Layout"
          className="inline-flex h-7 items-center gap-1 rounded-sm border border-graph-border bg-graph-surface px-2 text-[11px] font-medium text-graph-foreground hover:bg-[#242C28]"
        >
          <RefreshCw className="h-3 w-3" />
          Layout
        </button>
      </div>
    </div>
  );
}
