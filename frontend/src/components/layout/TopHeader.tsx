import { type FormEvent, useState } from "react";
import {
  Activity,
  ChevronRight,
  LogOut,
  Menu,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { StatusIndicator } from "@/components/ui/status-indicator";
import type { CaseRead, UserRead } from "@/types/api";

export type CaseAuthorizationStatus = "checking" | "authorized" | "denied";

interface TopHeaderProps {
  user: UserRead;
  cases: CaseRead[];
  activeCaseCode: string;
  sectionLabel: string;
  authorizationStatus: CaseAuthorizationStatus;
  backendReady?: boolean;
  onSelectCase: (caseCode: string) => void;
  onOpenMobileNav: () => void;
  onLogout: () => void;
  loggingOut?: boolean;
}

export function TopHeader({
  user,
  cases,
  activeCaseCode,
  sectionLabel,
  authorizationStatus,
  backendReady,
  onSelectCase,
  onOpenMobileNav,
  onLogout,
  loggingOut = false,
}: TopHeaderProps) {
  const [customCaseInput, setCustomCaseInput] = useState("");

  const hasRestrictedOption = cases.some((c) => c.case_code === "FIR-999");
  const hasActiveInList =
    cases.some((c) => c.case_code === activeCaseCode) ||
    (!hasRestrictedOption && activeCaseCode === "FIR-999");

  function handleCustomLookup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cleaned = customCaseInput.trim().toUpperCase();
    if (cleaned) {
      onSelectCase(cleaned);
      setCustomCaseInput("");
    }
  }

  return (
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-surface px-4 py-2.5">
      <div className="flex min-w-0 items-center gap-3">
        <Button
          type="button"
          variant="outline"
          size="icon"
          className="h-8 w-8 lg:hidden"
          onClick={onOpenMobileNav}
          aria-label="Open Navigation Menu"
        >
          <Menu className="h-4 w-4" />
        </Button>

        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold tracking-tight text-foreground">
              Nexus-CrimeNet 2.0
            </span>
            <span className="hidden h-3 w-px bg-border sm:inline-block" />
            <Badge variant="muted">Synthetic Data Only</Badge>
            {backendReady !== undefined && (
              <StatusIndicator
                className="hidden md:inline-flex"
                tone={backendReady ? "verified" : "warning"}
                icon={
                  <Activity
                    className={`h-3 w-3 ${
                      backendReady ? "text-verified" : "text-warning"
                    }`}
                  />
                }
                label={backendReady ? "API Ready" : "Degraded"}
              />
            )}
          </div>

          <nav
            aria-label="Breadcrumb"
            className="mt-0.5 flex flex-wrap items-center gap-1 text-[11px] text-foreground-secondary"
          >
            <span>Workspace</span>
            <ChevronRight className="h-3 w-3" />
            <span className="font-mono font-medium text-foreground">{activeCaseCode}</span>
            <ChevronRight className="h-3 w-3" />
            <span className="truncate font-medium text-[#3A4B40]">{sectionLabel}</span>
          </nav>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="flex items-center gap-1.5">
          <label
            htmlFor="case-selector"
            className="editorial-kicker hidden sm:inline"
          >
            Case
          </label>
          <Select
            id="case-selector"
            aria-label="Case Selector"
            value={activeCaseCode}
            onChange={(e) => onSelectCase(e.target.value)}
            className="w-52 sm:w-64"
          >
            {!hasActiveInList && (
              <option value={activeCaseCode}>{activeCaseCode} (Custom Lookup)</option>
            )}
            {cases.map((c) => (
              <option key={c.id} value={c.case_code}>
                {c.case_code} — {c.title}
              </option>
            ))}
            {!hasRestrictedOption && (
              <option value="FIR-999">
                FIR-999 — Restricted Case (Authorization Test)
              </option>
            )}
          </Select>
        </div>

        <form onSubmit={handleCustomLookup} className="hidden items-center gap-1 xl:flex">
          <Input
            aria-label="Lookup Case Code"
            placeholder="Code e.g. FIR-999"
            value={customCaseInput}
            onChange={(e) => setCustomCaseInput(e.target.value)}
            className="h-8 w-32 font-mono text-[11px]"
          />
          <Button type="submit" variant="secondary" size="sm">
            Load
          </Button>
        </form>

        {authorizationStatus === "denied" ? (
          <Badge variant="danger" data-testid="auth-status-badge">
            <ShieldAlert className="h-3 w-3" />
            Access Denied (403)
          </Badge>
        ) : authorizationStatus === "checking" ? (
          <Badge variant="muted" data-testid="auth-status-badge">
            Verifying Case Access…
          </Badge>
        ) : (
          <Badge variant="verified" data-testid="auth-status-badge">
            <ShieldCheck className="h-3 w-3" />
            Case Authorized
          </Badge>
        )}
      </div>

      <div className="flex items-center gap-2.5">
        <div className="hidden items-center gap-2 rounded-md border border-border bg-surface-secondary/70 px-2.5 py-1 sm:flex">
          <UserCheck className="h-3.5 w-3.5 text-accent" />
          <div className="text-right leading-tight">
            <div className="text-[11px] font-semibold text-foreground">{user.username}</div>
            <div className="text-[10px] text-foreground-secondary">{user.full_name}</div>
          </div>
          <Badge
            variant={
              user.role === "ADMIN"
                ? "caution"
                : user.role === "SUPERVISOR"
                  ? "info"
                  : "default"
            }
          >
            {user.role}
          </Badge>
        </div>

        <Button
          variant="outline"
          size="sm"
          onClick={onLogout}
          disabled={loggingOut}
          aria-label="Sign Out"
        >
          <LogOut className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">{loggingOut ? "Signing out…" : "Sign Out"}</span>
        </Button>
      </div>
    </header>
  );
}
