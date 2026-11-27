import { useMemo, useState } from "react";
import { ScrollText, ShieldAlert } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import type { AuditDecision, AuditLogRead } from "@/types/api";

interface AuditLogPanelProps {
  logs: AuditLogRead[];
  isLoading: boolean;
  errorStatus: number | null;
  errorMessage: string | null;
}

export function AuditLogPanel({
  logs,
  isLoading,
  errorStatus,
  errorMessage,
}: AuditLogPanelProps) {
  const [decisionFilter, setDecisionFilter] = useState<AuditDecision | "ALL">("ALL");
  const [searchText, setSearchText] = useState("");

  const filteredLogs = useMemo(() => {
    const q = searchText.trim().toLowerCase();
    return logs.filter((entry) => {
      if (decisionFilter !== "ALL" && entry.decision !== decisionFilter) {
        return false;
      }
      if (!q) {
        return true;
      }
      return (
        entry.action.toLowerCase().includes(q) ||
        entry.resource.toLowerCase().includes(q) ||
        entry.query_summary.toLowerCase().includes(q) ||
        entry.decision_reason.toLowerCase().includes(q)
      );
    });
  }, [logs, decisionFilter, searchText]);

  return (
    <div className="space-y-3 text-xs">
      <div className="flex items-center justify-between">
        <span className="flex items-center gap-1.5 font-semibold text-foreground">
          <ScrollText className="h-3.5 w-3.5 text-accent" />
          Case Audit Trail
        </span>
        {!errorStatus && <Badge variant="muted">{filteredLogs.length} events</Badge>}
      </div>

      {isLoading ? (
        <p className="text-foreground-secondary">Loading persistent case audit entries…</p>
      ) : errorStatus === 403 ? (
        <Alert variant="caution" className="flex items-start gap-2">
          <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning" />
          <div className="space-y-1">
            <div className="font-semibold">Supervisor / Admin Scope Required (403)</div>
            <p>
              {errorMessage ||
                "Audit trail inspection requires Supervisor or Administrator permissions."}
            </p>
          </div>
        </Alert>
      ) : errorMessage ? (
        <Alert variant="danger">{errorMessage}</Alert>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2">
            <Input
              aria-label="Filter audit logs"
              placeholder="Filter action or resource…"
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
            />
            <Select
              aria-label="Filter audit decision"
              value={decisionFilter}
              onChange={(e) =>
                setDecisionFilter(e.target.value as AuditDecision | "ALL")
              }
            >
              <option value="ALL">All Decisions</option>
              <option value="AUTHORIZED">AUTHORIZED</option>
              <option value="DENIED">DENIED</option>
            </Select>
          </div>

          <div className="max-h-[420px] space-y-2 overflow-y-auto pr-1">
            {filteredLogs.length === 0 ? (
              <div className="rounded-md border border-dashed border-border-strong p-4 text-center text-foreground-secondary">
                No audit log events match the active filter.
              </div>
            ) : (
              filteredLogs.map((entry) => (
                <div
                  key={entry.id}
                  className="editorial-inset space-y-1 p-2.5 text-[11px]"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-medium text-foreground">
                      {entry.action}
                    </span>
                    <Badge
                      variant={
                        entry.decision === "AUTHORIZED" ? "verified" : "danger"
                      }
                    >
                      {entry.decision}
                    </Badge>
                  </div>
                  <div className="truncate font-mono text-[10px] text-foreground-secondary">
                    {entry.resource}
                  </div>
                  <p className="text-foreground">{entry.decision_reason}</p>
                  <div className="flex items-center justify-between pt-0.5 font-mono text-[10px] text-foreground-secondary">
                    <span>{new Date(entry.created_at).toLocaleString()}</span>
                    <span>{entry.entry_hash.slice(0, 12)}…</span>
                  </div>
                </div>
              ))
            )}
          </div>
        </>
      )}
    </div>
  );
}
