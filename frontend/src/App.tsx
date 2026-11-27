import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";

import { ProtectedRoute } from "@/components/auth/ProtectedRoute";
import { AppShell } from "@/components/layout/AppShell";
import { RouteFallback } from "@/components/layout/RouteFallback";

const LoginPage = lazy(() =>
  import("@/pages/LoginPage").then((m) => ({ default: m.LoginPage })),
);
const OverviewPage = lazy(() =>
  import("@/pages/OverviewPage").then((m) => ({ default: m.OverviewPage })),
);
const GraphWorkspacePage = lazy(() =>
  import("@/pages/GraphWorkspacePage").then((m) => ({ default: m.GraphWorkspacePage })),
);
const DiscoveryPage = lazy(() =>
  import("@/pages/DiscoveryPage").then((m) => ({ default: m.DiscoveryPage })),
);
const EvidenceIntelligencePage = lazy(() =>
  import("@/pages/EvidenceIntelligencePage").then((m) => ({
    default: m.EvidenceIntelligencePage,
  })),
);
const TemporalAnalysisPage = lazy(() =>
  import("@/pages/TemporalAnalysisPage").then((m) => ({
    default: m.TemporalAnalysisPage,
  })),
);
const ResolutionPage = lazy(() =>
  import("@/pages/ResolutionPage").then((m) => ({ default: m.ResolutionPage })),
);
const IngestionPage = lazy(() =>
  import("@/pages/IngestionPage").then((m) => ({ default: m.IngestionPage })),
);
const ReportsPage = lazy(() =>
  import("@/pages/ReportsPage").then((m) => ({ default: m.ReportsPage })),
);
const WorkflowPage = lazy(() =>
  import("@/pages/WorkflowPage").then((m) => ({ default: m.WorkflowPage })),
);

export function App() {
  return (
    <Suspense fallback={<RouteFallback label="Initializing workspace…" />}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<ProtectedRoute />}>
          <Route path="/workspace" element={<AppShell />}>
            <Route index element={<Navigate to="/workspace/graph" replace />} />
            <Route path="overview" element={<OverviewPage />} />
            <Route path="graph" element={<GraphWorkspacePage />} />
            <Route path="discovery" element={<DiscoveryPage />} />
            <Route path="evidence" element={<EvidenceIntelligencePage />} />
            <Route path="temporal" element={<TemporalAnalysisPage />} />
            <Route path="resolution" element={<ResolutionPage />} />
            <Route path="ingestion" element={<IngestionPage />} />
            <Route path="reports" element={<ReportsPage />} />
            <Route path="workflow" element={<WorkflowPage />} />
          </Route>
        </Route>
        <Route path="/" element={<Navigate to="/workspace/graph" replace />} />
        <Route path="*" element={<Navigate to="/workspace/graph" replace />} />
      </Routes>
    </Suspense>
  );
}

export default App;
