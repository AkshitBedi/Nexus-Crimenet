import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ShieldAlert } from "lucide-react";
import { Outlet, useLocation } from "react-router-dom";

import { logout } from "@/api/client";
import { SidebarNav } from "@/components/layout/SidebarNav";
import { TopHeader } from "@/components/layout/TopHeader";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { useCaseContext } from "@/hooks/useCaseContext";
import { useAuthStore } from "@/store/authStore";
import { useWorkspaceStore } from "@/store/workspaceStore";

function resolveSectionLabel(pathname: string): string {
  if (pathname.includes("/overview")) return "Case Overview";
  if (pathname.includes("/discovery")) return "Hidden Relationship Discovery";
  if (pathname.includes("/evidence")) return "Evidence Intelligence";
  if (pathname.includes("/temporal")) return "Temporal Analysis";
  if (pathname.includes("/resolution")) return "Entity Resolution";
  if (pathname.includes("/ingestion")) return "Data Ingestion";
  if (pathname.includes("/reports")) return "Reports & Export";
  if (pathname.includes("/workflow")) return "Case Workflow";
  return "Network Graph Workspace";
}

export type WorkspaceOutletContext = ReturnType<typeof useCaseContext>;

export function AppShell() {
  const queryClient = useQueryClient();
  const location = useLocation();
  const user = useAuthStore((s) => s.user);
  const clearSession = useAuthStore((s) => s.clearSession);

  const setActiveCaseCode = useWorkspaceStore((s) => s.setActiveCaseCode);
  const clearCaseScopedState = useWorkspaceStore((s) => s.clearCaseScopedState);
  const sidebarCollapsed = useWorkspaceStore((s) => s.sidebarCollapsed);
  const toggleSidebar = useWorkspaceStore((s) => s.toggleSidebar);

  const [loggingOut, setLoggingOut] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  const ctx = useCaseContext();
  const sectionLabel = resolveSectionLabel(location.pathname);

  if (!user) {
    return null;
  }

  const pendingResolutionCount = ctx.resolutionCandidates.filter(
    (c) => c.status === "PENDING_REVIEW",
  ).length;
  const fallbackAssignedCase = ctx.cases[0]?.case_code ?? "FIR-402";

  async function handleLogout() {
    setLoggingOut(true);
    try {
      await logout();
    } catch {
      // Stateless/expired session cleanup proceeds cleanly
    } finally {
      clearCaseScopedState();
      clearSession();
      queryClient.clear();
      setLoggingOut(false);
    }
  }

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-background text-foreground">
      <TopHeader
        user={user}
        cases={ctx.cases}
        activeCaseCode={ctx.activeCaseCode}
        sectionLabel={sectionLabel}
        authorizationStatus={ctx.authorizationStatus}
        backendReady={ctx.readinessQuery.data?.database.connected}
        onSelectCase={setActiveCaseCode}
        onOpenMobileNav={() => setMobileNavOpen(true)}
        onLogout={handleLogout}
        loggingOut={loggingOut}
      />

      <Drawer
        open={mobileNavOpen}
        onClose={() => setMobileNavOpen(false)}
        title="Nexus-CrimeNet Navigation"
      >
        <SidebarNav
          collapsed={false}
          onNavigate={() => setMobileNavOpen(false)}
          entityCount={ctx.entities.length}
          evidenceCount={ctx.evidenceList.length}
          pendingResolutionCount={pendingResolutionCount}
          className="w-full border-r-0"
        />
      </Drawer>

      <div className="flex min-h-0 flex-1 overflow-hidden">
        <SidebarNav
          collapsed={sidebarCollapsed}
          onToggleCollapse={toggleSidebar}
          entityCount={ctx.entities.length}
          evidenceCount={ctx.evidenceList.length}
          pendingResolutionCount={pendingResolutionCount}
          className="hidden lg:flex"
        />

        {ctx.isDenied ? (
          <main className="flex flex-1 items-center justify-center p-6">
            <div className="w-full max-w-xl space-y-4 rounded-md border border-danger/45 border-l-4 border-l-danger bg-surface p-6">
              <div className="flex items-start gap-3">
                <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-danger/35 bg-danger-soft text-danger-foreground">
                  <ShieldAlert className="h-4 w-4" />
                </div>
                <div className="space-y-1">
                  <h1 className="text-sm font-semibold text-foreground">
                    Case Access Denied — HTTP 403 ({ctx.activeCaseCode})
                  </h1>
                  <p className="text-xs leading-relaxed text-foreground-secondary">
                    Backend case-bound authorization rejected access for{" "}
                    <strong className="text-foreground">{user.username}</strong> (
                    {user.role}). Restricted entities, relationships, evidence records,
                    and analytical results have been cleared from the workspace.
                  </p>
                </div>
              </div>

              <Alert variant="danger" data-testid="case-access-denied-alert">
                {ctx.deniedReason}
              </Alert>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3 text-xs text-foreground-secondary">
                <span className="font-mono text-[11px]">
                  Persisted to AuditLog as DENIED
                </span>
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => setActiveCaseCode(fallbackAssignedCase)}
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Return to {fallbackAssignedCase}
                </Button>
              </div>
            </div>
          </main>
        ) : (
          <main className="flex min-h-0 flex-1 flex-col overflow-y-auto">
            {ctx.caseDetail && (
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-surface-secondary/75 px-4 py-1.5 text-xs sm:px-6">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <span className="font-mono font-semibold text-foreground">
                    {ctx.caseDetail.case_code}
                  </span>
                  <span className="text-foreground-secondary">·</span>
                  <span className="truncate font-medium text-foreground">
                    {ctx.caseDetail.title}
                  </span>
                  {ctx.caseDetail.description && (
                    <span className="hidden truncate text-foreground-secondary xl:inline">
                      — {ctx.caseDetail.description}
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant="muted">
                    Lifecycle: {ctx.caseDetail.lifecycle_status}
                  </Badge>
                  <Badge variant="muted">Status: {ctx.caseDetail.status}</Badge>
                </div>
              </div>
            )}
            <Outlet context={ctx} />
          </main>
        )}
      </div>
    </div>
  );
}
