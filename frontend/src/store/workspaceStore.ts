import { create } from "zustand";

import type {
  EntityType,
  PathExplanationSchema,
  RelationshipType,
} from "@/types/api";

export type TimelinePreset = "ALL" | "JAN" | "FEB" | "MAR" | "APR" | "CUSTOM";
export type InspectorTab = "evidence" | "path" | "resolution" | "provenance" | "audit";
export type GraphLayoutName = "cose" | "concentric" | "circle" | "grid";

export interface EdgePairSelection {
  sourceId: string;
  targetId: string;
}

interface WorkspaceState {
  activeCaseCode: string;
  searchQuery: string;
  selectedEntityTypeFilter: EntityType | "ALL";
  selectedRelationTypeFilter: RelationshipType | "ALL";
  selectedEntityId: string | null;
  selectedEdgePair: EdgePairSelection | null;
  selectedEvidenceCode: string | null;
  highlightedPath: PathExplanationSchema | null;
  hiddenLinkSourceId: string;
  hiddenLinkTargetId: string;
  maxHops: number;
  timelinePreset: TimelinePreset;
  customStartAt: string;
  customEndAt: string;
  activeTab: InspectorTab;
  graphLayout: GraphLayoutName;
  sidebarCollapsed: boolean;

  setActiveCaseCode: (caseCode: string) => void;
  setSearchQuery: (q: string) => void;
  setSelectedEntityTypeFilter: (t: EntityType | "ALL") => void;
  setSelectedRelationTypeFilter: (r: RelationshipType | "ALL") => void;
  selectEntity: (entityId: string | null) => void;
  selectEdgePair: (pair: EdgePairSelection | null) => void;
  selectEvidence: (evidenceCode: string | null) => void;
  setHighlightedPath: (path: PathExplanationSchema | null) => void;
  setHiddenLinkPair: (sourceId: string, targetId: string) => void;
  setMaxHops: (hops: number) => void;
  setTimelinePreset: (preset: TimelinePreset) => void;
  setCustomRange: (startAt: string, endAt: string) => void;
  setActiveTab: (tab: InspectorTab) => void;
  setGraphLayout: (layout: GraphLayoutName) => void;
  toggleSidebar: () => void;
  clearCaseScopedState: () => void;
}

export const useWorkspaceStore = create<WorkspaceState>((set) => ({
  activeCaseCode: "FIR-402",
  searchQuery: "",
  selectedEntityTypeFilter: "ALL",
  selectedRelationTypeFilter: "ALL",
  selectedEntityId: null,
  selectedEdgePair: null,
  selectedEvidenceCode: null,
  highlightedPath: null,
  hiddenLinkSourceId: "",
  hiddenLinkTargetId: "",
  maxHops: 4,
  timelinePreset: "ALL",
  customStartAt: "2026-01-01",
  customEndAt: "2026-04-30",
  activeTab: "evidence",
  graphLayout: "cose",
  sidebarCollapsed: false,

  setActiveCaseCode: (activeCaseCode) =>
    set({
      activeCaseCode,
      selectedEntityId: null,
      selectedEdgePair: null,
      selectedEvidenceCode: null,
      highlightedPath: null,
      hiddenLinkSourceId: "",
      hiddenLinkTargetId: "",
    }),
  setSearchQuery: (searchQuery) => set({ searchQuery }),
  setSelectedEntityTypeFilter: (selectedEntityTypeFilter) =>
    set({ selectedEntityTypeFilter }),
  setSelectedRelationTypeFilter: (selectedRelationTypeFilter) =>
    set({ selectedRelationTypeFilter }),
  selectEntity: (selectedEntityId) =>
    set({ selectedEntityId, ...(selectedEntityId ? { selectedEdgePair: null } : {}) }),
  selectEdgePair: (selectedEdgePair) =>
    set({ selectedEdgePair, ...(selectedEdgePair ? { selectedEntityId: null } : {}) }),
  selectEvidence: (selectedEvidenceCode) => set({ selectedEvidenceCode }),
  setHighlightedPath: (highlightedPath) => set({ highlightedPath }),
  setHiddenLinkPair: (hiddenLinkSourceId, hiddenLinkTargetId) =>
    set({ hiddenLinkSourceId, hiddenLinkTargetId }),
  setMaxHops: (maxHops) => set({ maxHops }),
  setTimelinePreset: (timelinePreset) => set({ timelinePreset }),
  setCustomRange: (customStartAt, customEndAt) =>
    set({ timelinePreset: "CUSTOM", customStartAt, customEndAt }),
  setActiveTab: (activeTab) => set({ activeTab }),
  setGraphLayout: (graphLayout) => set({ graphLayout }),
  toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
  clearCaseScopedState: () =>
    set({
      selectedEntityId: null,
      selectedEdgePair: null,
      selectedEvidenceCode: null,
      highlightedPath: null,
      hiddenLinkSourceId: "",
      hiddenLinkTargetId: "",
    }),
}));

export function getWindowBounds(
  preset: TimelinePreset,
  customStart: string,
  customEnd: string,
): { startAt?: string; endAt?: string } {
  switch (preset) {
    case "JAN":
      return { startAt: "2026-01-01T00:00:00Z", endAt: "2026-01-31T23:59:59Z" };
    case "FEB":
      return { startAt: "2026-01-01T00:00:00Z", endAt: "2026-02-28T23:59:59Z" };
    case "MAR":
      return { startAt: "2026-01-01T00:00:00Z", endAt: "2026-03-31T23:59:59Z" };
    case "APR":
      return { startAt: "2026-01-01T00:00:00Z", endAt: "2026-04-30T23:59:59Z" };
    case "CUSTOM":
      return {
        startAt: customStart ? `${customStart}T00:00:00Z` : undefined,
        endAt: customEnd ? `${customEnd}T23:59:59Z` : undefined,
      };
    case "ALL":
    default:
      return {};
  }
}
