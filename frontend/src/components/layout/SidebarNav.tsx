import {
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  Clock,
  FileSearch,
  FileText,
  FileUp,
  GitBranch,
  LayoutDashboard,
  Network,
  Users,
} from "lucide-react";
import { NavLink } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

interface SidebarNavProps {
  collapsed: boolean;
  onToggleCollapse?: () => void;
  onNavigate?: () => void;
  entityCount: number;
  evidenceCount: number;
  pendingResolutionCount: number;
  className?: string;
}

const NAV_GROUPS = [
  {
    title: "Dossier & Operations",
    items: [
      { to: "/workspace/overview", label: "Case Overview", icon: LayoutDashboard },
      { to: "/workspace/workflow", label: "Case Workflow", icon: ClipboardCheck },
    ],
  },
  {
    title: "Analytical Suite",
    items: [
      { to: "/workspace/graph", label: "Network Graph", icon: Network },
      { to: "/workspace/discovery", label: "Hidden Links", icon: GitBranch },
      { to: "/workspace/evidence", label: "Evidence Intel", icon: FileSearch },
      { to: "/workspace/temporal", label: "Temporal Analysis", icon: Clock },
      { to: "/workspace/resolution", label: "Entity Resolution", icon: Users },
    ],
  },
  {
    title: "Intake & Documentation",
    items: [
      { to: "/workspace/ingestion", label: "Data Ingestion", icon: FileUp },
      { to: "/workspace/reports", label: "Reports & Export", icon: FileText },
    ],
  },
] as const;

export function SidebarNav({
  collapsed,
  onToggleCollapse,
  onNavigate,
  entityCount,
  evidenceCount,
  pendingResolutionCount,
  className = "",
}: SidebarNavProps) {
  function badgeForRoute(to: string): { count: number; variant: "caution" | "muted" } | null {
    if (to === "/workspace/graph" && entityCount > 0) {
      return { count: entityCount, variant: "muted" };
    }
    if (to === "/workspace/evidence" && evidenceCount > 0) {
      return { count: evidenceCount, variant: "muted" };
    }
    if (to === "/workspace/resolution" && pendingResolutionCount > 0) {
      return { count: pendingResolutionCount, variant: "caution" };
    }
    return null;
  }

  return (
    <aside
      aria-label="Investigation Sidebar Navigation"
      className={`flex shrink-0 flex-col border-r border-border bg-surface transition-all ${
        collapsed ? "w-14" : "w-56"
      } ${className}`}
    >
      {onToggleCollapse && (
        <div className="flex items-center justify-between border-b border-border px-3 py-2">
          {!collapsed && <span className="editorial-kicker">Workstation Index</span>}
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="ml-auto h-7 w-7"
            onClick={onToggleCollapse}
            aria-label={collapsed ? "Expand Sidebar" : "Collapse Sidebar"}
            title={collapsed ? "Expand Sidebar" : "Collapse Sidebar"}
          >
            {collapsed ? (
              <ChevronRight className="h-3.5 w-3.5" />
            ) : (
              <ChevronLeft className="h-3.5 w-3.5" />
            )}
          </Button>
        </div>
      )}

      <nav className="flex-1 space-y-4 overflow-y-auto px-2 py-3" aria-label="Primary Workspace Sections">
        {NAV_GROUPS.map((group) => (
          <div key={group.title} className="space-y-1">
            {!collapsed && (
              <div className="editorial-kicker px-2 pb-0.5">{group.title}</div>
            )}
            {group.items.map((item) => {
              const Icon = item.icon;
              const badge = badgeForRoute(item.to);
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  title={collapsed ? item.label : undefined}
                  onClick={onNavigate}
                  className={({ isActive }) =>
                    `group flex items-center gap-2.5 rounded-sm border-l-2 px-2.5 py-2 text-xs transition-colors ${
                      isActive
                        ? "border-accent bg-surface-secondary font-semibold text-foreground"
                        : "border-transparent text-foreground-secondary hover:bg-surface-secondary/65 hover:text-foreground"
                    }`
                  }
                >
                  <Icon className="h-3.5 w-3.5 shrink-0" />
                  {!collapsed && (
                    <span className="flex min-w-0 flex-1 items-center justify-between gap-1.5">
                      <span className="truncate">{item.label}</span>
                      {badge && (
                        <Badge variant={badge.variant} className="px-1.5 py-0 text-[10px]">
                          {badge.count}
                        </Badge>
                      )}
                    </span>
                  )}
                </NavLink>
              );
            })}
          </div>
        ))}
      </nav>

      {!collapsed && (
        <div className="border-t border-border bg-surface-secondary/50 px-3 py-3 text-[11px] leading-relaxed text-foreground-secondary">
          <div className="editorial-kicker text-foreground">Epistemic Standard</div>
          <p className="mt-1">
            Observed evidence is cryptographically separated from analytical inference
            and human annotations.
          </p>
        </div>
      )}
    </aside>
  );
}
