import { useState } from "react";
import { AlertTriangle, Calendar, ChevronDown, ChevronUp, Clock, GitCompare } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { TimelinePreset } from "@/store/workspaceStore";
import type { TemporalContinuityAnalysisResponse } from "@/types/api";

interface TemporalTimelineBarProps {
  preset: TimelinePreset;
  customStartAt: string;
  customEndAt: string;
  continuity: TemporalContinuityAnalysisResponse | undefined;
  continuityLoading: boolean;
  continuityError: string | null;
  onSelectPreset: (preset: TimelinePreset) => void;
  onCustomRangeChange: (startAt: string, endAt: string) => void;
}

const PRESETS: Array<{ id: TimelinePreset; label: string; hint: string }> = [
  { id: "ALL", label: "All History", hint: "Full window" },
  { id: "JAN", label: "Jan 2026", hint: "Through Jan 31" },
  { id: "FEB", label: "Feb 2026", hint: "Through Feb 28" },
  { id: "MAR", label: "Mar 2026", hint: "Through Mar 31" },
  { id: "APR", label: "Apr 2026", hint: "Through Apr 30" },
];

export function TemporalTimelineBar({
  preset,
  customStartAt,
  customEndAt,
  continuity,
  continuityLoading,
  continuityError,
  onSelectPreset,
  onCustomRangeChange,
}: TemporalTimelineBarProps) {
  const [showContinuity, setShowContinuity] = useState(false);

  return (
    <section
      aria-label="Temporal Timeline and Evolution"
      className="rounded-md border border-border bg-surface px-3.5 py-2.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
            <Clock className="h-3.5 w-3.5 text-accent" />
            Temporal Window
          </span>

          <div
            className="flex flex-wrap items-center gap-1"
            role="group"
            aria-label="Time Window Presets"
          >
            {PRESETS.map((item) => (
              <Button
                key={item.id}
                type="button"
                size="sm"
                variant={preset === item.id ? "default" : "outline"}
                onClick={() => onSelectPreset(item.id)}
                title={item.hint}
              >
                {item.label}
              </Button>
            ))}
            <Button
              type="button"
              size="sm"
              variant={preset === "CUSTOM" ? "default" : "outline"}
              onClick={() => onCustomRangeChange(customStartAt, customEndAt)}
            >
              <Calendar className="h-3 w-3" />
              Custom
            </Button>
          </div>

          {preset === "CUSTOM" && (
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <Input
                type="date"
                aria-label="Custom Start Date"
                value={customStartAt}
                onChange={(e) => onCustomRangeChange(e.target.value, customEndAt)}
                className="h-7 w-36 text-[11px]"
              />
              <span className="text-foreground-secondary">to</span>
              <Input
                type="date"
                aria-label="Custom End Date"
                value={customEndAt}
                onChange={(e) => onCustomRangeChange(customStartAt, e.target.value)}
                className="h-7 w-36 text-[11px]"
              />
            </div>
          )}
        </div>

        <div className="flex items-center gap-2">
          {continuity && (
            <div className="hidden items-center gap-1.5 text-[11px] lg:flex">
              <Badge variant="muted">
                +{continuity.new_entity_ids.length} new entities
              </Badge>
              <Badge variant="muted">
                -{continuity.disappeared_entity_ids.length} disappeared
              </Badge>
              {continuity.continuity_candidates.length > 0 && (
                <Badge variant="caution">
                  {continuity.continuity_candidates.length} continuity candidate(s)
                </Badge>
              )}
            </div>
          )}

          <Button
            type="button"
            size="sm"
            variant="secondary"
            onClick={() => setShowContinuity((prev) => !prev)}
            aria-expanded={showContinuity}
          >
            <GitCompare className="h-3.5 w-3.5 text-accent" />
            Continuity &amp; Evolution
            {showContinuity ? (
              <ChevronDown className="h-3.5 w-3.5" />
            ) : (
              <ChevronUp className="h-3.5 w-3.5" />
            )}
          </Button>
        </div>
      </div>

      {showContinuity && (
        <div className="mt-3 space-y-2.5 border-t border-border pt-2.5 text-xs">
          {continuityLoading ? (
            <p className="text-foreground-secondary">
              Computing Jan baseline vs Feb–Apr network evolution…
            </p>
          ) : continuityError ? (
            <Alert variant="danger">{continuityError}</Alert>
          ) : continuity ? (
            <div className="grid gap-3 md:grid-cols-3">
              <div className="editorial-inset space-y-1.5 p-2.5">
                <div className="font-semibold text-foreground">Snapshot Comparison</div>
                <p className="font-mono text-[11px] text-foreground-secondary">
                  Baseline (Jan): {continuity.baseline_node_count} entities /{" "}
                  {continuity.baseline_observation_count} obs
                  <br />
                  Comparison (Feb–Apr): {continuity.comparison_node_count} entities /{" "}
                  {continuity.comparison_observation_count} obs
                </p>
                {continuity.alerts.map((alert, idx) => (
                  <Alert key={idx} variant="caution" className="px-2 py-1 text-[11px]">
                    {alert}
                  </Alert>
                ))}
              </div>

              <div className="editorial-inset space-y-1.5 p-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-foreground">
                    Structural &amp; Centrality Shifts
                  </span>
                  <Badge variant="muted">
                    {continuity.centrality_changes.length} tracked
                  </Badge>
                </div>
                <div className="max-h-32 space-y-1 overflow-y-auto pr-1 text-[11px]">
                  {continuity.centrality_changes.slice(0, 5).map((delta) => (
                    <div
                      key={delta.entity_id}
                      className="flex items-center justify-between gap-2 border-b border-border pb-1"
                    >
                      <span className="truncate text-foreground">
                        {delta.display_label}
                      </span>
                      <span
                        className={`font-mono ${
                          delta.delta_pagerank >= 0
                            ? "text-verified-foreground"
                            : "text-warning-foreground"
                        }`}
                      >
                        PR {delta.delta_pagerank >= 0 ? "+" : ""}
                        {delta.delta_pagerank.toFixed(3)}
                      </span>
                    </div>
                  ))}
                  {continuity.centrality_changes.length === 0 && (
                    <p className="text-foreground-secondary">
                      No centrality deltas recorded.
                    </p>
                  )}
                </div>
              </div>

              <div className="editorial-inset space-y-1.5 p-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-foreground">
                    Continuity Candidates (Unconfirmed)
                  </span>
                  <Badge variant="caution">Hypothesis Only</Badge>
                </div>
                <div className="max-h-32 space-y-1.5 overflow-y-auto pr-1 text-[11px]">
                  {continuity.continuity_candidates.map((cand) => (
                    <div
                      key={`${cand.retired_entity_id}-${cand.candidate_entity_id}`}
                      className="space-y-1 rounded-sm border border-warning/40 bg-warning-soft p-2"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-1">
                        <span className="font-medium text-foreground">
                          {cand.retired_entity_label} → {cand.candidate_entity_label}
                        </span>
                        <Badge variant="caution">
                          Jaccard {cand.jaccard_similarity.toFixed(2)}
                        </Badge>
                      </div>
                      {cand.low_support_caution && (
                        <div className="flex items-center gap-1 text-[10px] font-medium text-warning-foreground">
                          <AlertTriangle className="h-3 w-3 shrink-0" />
                          low_support_caution — treat as unconfirmed clue only
                        </div>
                      )}
                      <p className="text-[10px] text-foreground-secondary">
                        Shared neighbors:{" "}
                        {cand.shared_neighbor_labels.join(", ") || "None"}.{" "}
                        {cand.assessment}
                      </p>
                    </div>
                  ))}
                  {continuity.continuity_candidates.length === 0 && (
                    <p className="text-foreground-secondary">
                      No structural continuity candidates detected in this interval.
                    </p>
                  )}
                </div>
              </div>
            </div>
          ) : null}
        </div>
      )}
    </section>
  );
}
