import { type FormEvent } from "react";
import { FileCheck2, GitBranch, Info, Sparkles } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import type {
  EntityRead,
  HiddenLinkDiscoveryResponse,
  PathExplanationSchema,
} from "@/types/api";

interface HiddenLinksPanelProps {
  entities: EntityRead[];
  sourceEntityId: string;
  targetEntityId: string;
  maxHops: number;
  highlightedPath: PathExplanationSchema | null;
  result: HiddenLinkDiscoveryResponse | undefined;
  isLoading: boolean;
  errorMessage: string | null;
  onChangePair: (sourceId: string, targetId: string) => void;
  onChangeMaxHops: (hops: number) => void;
  onRunDiscovery: () => void;
  onHighlightPath: (path: PathExplanationSchema) => void;
  onInspectEvidence: (evidenceCode: string) => void;
  onOpenEvidenceEvaluation: () => void;
}

export function HiddenLinksPanel({
  entities,
  sourceEntityId,
  targetEntityId,
  maxHops,
  highlightedPath,
  result,
  isLoading,
  errorMessage,
  onChangePair,
  onChangeMaxHops,
  onRunDiscovery,
  onHighlightPath,
  onInspectEvidence,
  onOpenEvidenceEvaluation,
}: HiddenLinksPanelProps) {
  const canRun =
    Boolean(sourceEntityId) &&
    Boolean(targetEntityId) &&
    sourceEntityId !== targetEntityId;

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (canRun) {
      onRunDiscovery();
    }
  }

  return (
    <div className="space-y-3 text-xs">
      <form
        onSubmit={handleSubmit}
        className="editorial-inset space-y-2.5 p-3"
      >
        <div className="flex items-center justify-between">
          <span className="flex items-center gap-1.5 font-semibold text-foreground">
            <GitBranch className="h-3.5 w-3.5 text-accent" />
            Hidden-Link Path Discovery
          </span>
          <Badge variant="muted">Max Hops: {maxHops}</Badge>
        </div>

        <div className="space-y-2">
          <div>
            <label
              htmlFor="hidden-source"
              className="mb-1 block text-[11px] font-medium text-foreground-secondary"
            >
              Source Entity
            </label>
            <Select
              id="hidden-source"
              aria-label="Hidden Link Source Entity"
              value={sourceEntityId}
              onChange={(e) => onChangePair(e.target.value, targetEntityId)}
            >
              <option value="">Select source entity…</option>
              {entities.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.display_label} ({e.entity_type})
                </option>
              ))}
            </Select>
          </div>

          <div>
            <label
              htmlFor="hidden-target"
              className="mb-1 block text-[11px] font-medium text-foreground-secondary"
            >
              Target Entity
            </label>
            <Select
              id="hidden-target"
              aria-label="Hidden Link Target Entity"
              value={targetEntityId}
              onChange={(e) => onChangePair(sourceEntityId, e.target.value)}
            >
              <option value="">Select target entity…</option>
              {entities.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.display_label} ({e.entity_type})
                </option>
              ))}
            </Select>
          </div>

          <div>
            <label
              htmlFor="hidden-hops"
              className="mb-1 block text-[11px] font-medium text-foreground-secondary"
            >
              Maximum Hop Depth
            </label>
            <Select
              id="hidden-hops"
              aria-label="Maximum Hops"
              value={String(maxHops)}
              onChange={(e) => onChangeMaxHops(Number(e.target.value))}
            >
              <option value="2">2 hops</option>
              <option value="3">3 hops</option>
              <option value="4">4 hops</option>
              <option value="5">5 hops</option>
            </Select>
          </div>
        </div>

        {sourceEntityId && targetEntityId && sourceEntityId === targetEntityId && (
          <Alert variant="caution">
            Choose two distinct entities to evaluate indirect paths.
          </Alert>
        )}

        <div className="flex flex-wrap gap-1.5">
          <Button type="submit" disabled={!canRun || isLoading} className="flex-1">
            <Sparkles className="h-3.5 w-3.5" />
            {isLoading ? "Discovering…" : "Discover Paths"}
          </Button>
          <Button
            type="button"
            variant="secondary"
            disabled={!canRun}
            onClick={onOpenEvidenceEvaluation}
          >
            Evaluate Pair
          </Button>
        </div>
      </form>

      {errorMessage && <Alert variant="danger">{errorMessage}</Alert>}

      {result && (
        <div className="space-y-2.5">
          <Alert variant="info" className="flex items-start gap-2">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent" />
            <div className="space-y-1">
              <div className="font-medium text-foreground">
                {result.paths_found} path(s) discovered · {result.direct_observation_count}{" "}
                direct edge(s) · {result.computation_ms.toFixed(1)} ms
              </div>
              <p className="text-[11px] text-foreground-secondary">
                {result.methodology_note} Ranking scores are heuristic prioritization
                metrics, not statistical probabilities.
              </p>
            </div>
          </Alert>

          {result.paths.length === 0 ? (
            <div className="rounded-md border border-dashed border-border-strong p-4 text-center text-foreground-secondary">
              No connecting path within {result.max_hops} hops in the selected temporal
              window.
            </div>
          ) : (
            result.paths.map((path) => {
              const isHighlighted =
                highlightedPath?.rank === path.rank &&
                highlightedPath.path_entity_ids.join("->") ===
                  path.path_entity_ids.join("->");

              return (
                <div
                  key={`${path.rank}-${path.path_entity_ids.join("-")}`}
                  className={`space-y-2 rounded-md border p-3 ${
                    isHighlighted
                      ? "border-accent bg-accent-soft/60"
                      : "border-border bg-surface"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5">
                      <Badge variant="info">Path #{path.rank}</Badge>
                      <Badge variant="muted">{path.hop_count} hops</Badge>
                    </div>
                    <Badge variant="verified">
                      Heuristic Score {path.ranking_score.toFixed(3)}
                    </Badge>
                  </div>

                  <p className="font-medium text-foreground">
                    {path.path_labels.join(" → ")}
                  </p>

                  <div className="grid grid-cols-2 gap-1.5 font-mono text-[10px] text-foreground-secondary">
                    <span>
                      Independent:{" "}
                      <strong className="text-foreground">
                        {path.independent_source_count}
                      </strong>
                    </span>
                    <span>
                      Deduplicated:{" "}
                      <strong className="text-foreground">
                        {path.repeated_source_deduplicated_count}
                      </strong>
                    </span>
                  </div>

                  <Button
                    type="button"
                    size="sm"
                    variant={isHighlighted ? "default" : "secondary"}
                    className="w-full"
                    onClick={() => onHighlightPath(path)}
                  >
                    {isHighlighted ? "Highlighted on Graph ✓" : "Highlight on Graph"}
                  </Button>

                  <div className="space-y-1 border-t border-border pt-2">
                    <div className="editorial-kicker">
                      Observation Chain ({path.observations.length})
                    </div>
                    {path.observations.map((obs) => (
                      <div
                        key={obs.observation_id}
                        className="editorial-inset px-2 py-1.5 text-[11px]"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-mono font-medium text-foreground">
                            {obs.relation_type}
                          </span>
                          <button
                            type="button"
                            onClick={() => onInspectEvidence(obs.evidence_code)}
                            className="inline-flex items-center gap-1 font-mono text-[10px] text-verified-foreground hover:underline"
                          >
                            <FileCheck2 className="h-3 w-3" />
                            {obs.evidence_code}
                          </button>
                        </div>
                        <p className="text-foreground-secondary">{obs.label}</p>
                      </div>
                    ))}
                  </div>
                </div>
              );
            })
          )}
        </div>
      )}
    </div>
  );
}
