import { AlertCircle, CheckCircle2, HelpCircle, Users } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type {
  EntityRead,
  EntityResolutionCandidateRead,
  ResolutionCandidateStatus,
  UserRole,
} from "@/types/api";

interface EntityResolutionPanelProps {
  candidates: EntityResolutionCandidateRead[];
  entities: EntityRead[];
  userRole: UserRole;
  isLoading: boolean;
  errorMessage: string | null;
  mutatingCandidateId: string | null;
  actionError: string | null;
  onReviewCandidate: (
    candidateId: string,
    status: Extract<
      ResolutionCandidateStatus,
      "CONFIRMED_SEPARATE" | "NEEDS_INVESTIGATION"
    >,
  ) => void;
}

export function EntityResolutionPanel({
  candidates,
  entities,
  userRole,
  isLoading,
  errorMessage,
  mutatingCandidateId,
  actionError,
  onReviewCandidate,
}: EntityResolutionPanelProps) {
  const canReview = userRole === "SUPERVISOR" || userRole === "ADMIN";
  const labelMap = new Map(entities.map((e) => [e.id, e.display_label]));

  return (
    <div className="space-y-3 text-xs">
      <div className="flex items-center justify-between">
        <span className="flex items-center gap-1.5 font-semibold text-foreground">
          <Users className="h-3.5 w-3.5 text-accent" />
          Resolution Candidates ({candidates.length})
        </span>
        <Badge variant="caution">Non-Destructive Review</Badge>
      </div>

      {!canReview && (
        <Alert variant="info">
          Signed in as <strong>{userRole}</strong>. Viewing candidates is permitted;
          marking review status requires <strong>SUPERVISOR</strong> or{" "}
          <strong>ADMIN</strong> authorization (enforced by backend RBAC).
        </Alert>
      )}

      {actionError && (
        <Alert variant="danger" className="flex items-start gap-2">
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-danger" />
          <span>{actionError}</span>
        </Alert>
      )}

      {isLoading ? (
        <p className="text-foreground-secondary">
          Loading entity resolution candidates…
        </p>
      ) : errorMessage ? (
        <Alert variant="danger">{errorMessage}</Alert>
      ) : candidates.length === 0 ? (
        <div className="rounded-md border border-dashed border-border-strong p-4 text-center text-foreground-secondary">
          No candidate duplicate entities detected in this case.
        </div>
      ) : (
        <div className="space-y-2.5">
          {candidates.map((cand) => {
            const sourceLabel =
              labelMap.get(cand.source_entity_id) ?? cand.source_entity_id;
            const targetLabel =
              labelMap.get(cand.candidate_entity_id) ?? cand.candidate_entity_id;
            const busy = mutatingCandidateId === cand.id;

            return (
              <div
                key={cand.id}
                className="editorial-inset space-y-2 p-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Badge variant="muted">{cand.entity_type}</Badge>
                  <div className="flex items-center gap-1.5">
                    <Badge variant="info">
                      Similarity {(cand.similarity_score * 100).toFixed(0)}%
                    </Badge>
                    <Badge
                      variant={
                        cand.status === "CONFIRMED_SEPARATE"
                          ? "verified"
                          : cand.status === "NEEDS_INVESTIGATION"
                            ? "caution"
                            : "default"
                      }
                    >
                      {cand.status}
                    </Badge>
                  </div>
                </div>

                <div className="font-medium text-foreground">
                  {sourceLabel} ↔ {targetLabel}
                </div>

                <p className="text-[11px] text-foreground-secondary">
                  {cand.explanation}
                </p>

                <div className="rounded-sm border border-border bg-surface px-2.5 py-1.5 text-[10px]">
                  <div className="editorial-kicker">Feature Breakdown</div>
                  <div className="mt-1 grid grid-cols-2 gap-1 font-mono text-foreground">
                    {Object.entries(cand.feature_breakdown).map(([k, v]) => (
                      <div key={k} className="truncate">
                        {k}: {typeof v === "number" ? v.toFixed(2) : String(v)}
                      </div>
                    ))}
                  </div>
                </div>

                <div className="flex flex-wrap gap-1.5 pt-1">
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    className="flex-1"
                    disabled={!canReview || busy}
                    onClick={() => onReviewCandidate(cand.id, "CONFIRMED_SEPARATE")}
                  >
                    <CheckCircle2 className="h-3 w-3 text-verified" />
                    Confirm Separate
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className="flex-1"
                    disabled={!canReview || busy}
                    onClick={() => onReviewCandidate(cand.id, "NEEDS_INVESTIGATION")}
                  >
                    <HelpCircle className="h-3 w-3 text-warning" />
                    Needs Investigation
                  </Button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
