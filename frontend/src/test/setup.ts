import "@testing-library/jest-dom/vitest";
import { afterAll, afterEach, beforeAll } from "vitest";

import { useAuthStore } from "@/store/authStore";
import { useWorkspaceStore } from "@/store/workspaceStore";
import { resetMswState, server } from "@/test/mswServer";

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
});

afterEach(() => {
  server.resetHandlers();
  resetMswState();
  useAuthStore.getState().clearSession();
  useWorkspaceStore.setState({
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
  });
});

afterAll(() => {
  server.close();
});
