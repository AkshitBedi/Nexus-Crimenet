import {
  AlertTriangle,
  FileCheck2,
  GitCommitHorizontal,
  Info,
  Scale,
  ShieldAlert,
} from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import type {
  EntityNetworkMetricsResponse,
  EntityRead,
  EvidenceEvaluationResponse,
  GraphObservationSchema,
} from "@/types/api";

interface EvidenceInspectorProps {
  selectedEntity: EntityRead | undefined;
  selectedEdgeObservations?: GraphObservationSchema[];
  entityMetrics: EntityNetworkMetricsResponse | undefined;
  metricsLoading: boolean;
  metricsError: string | null;
  evaluation: EvidenceEvaluationResponse | undefined;
  evaluationLoading: boolean;
  evaluationError: string | null;
  onInspectEvidence: (evidenceCode: string) => void;
}

export function EvidenceInspector({
  selectedEntity,
  selectedEdgeObservations = [],
  entityMetrics,
  metricsLoading,
  metricsError,
  evaluation,
  evaluationLoading,
  evaluationError,
  onInspectEvidence,
}: EvidenceInspectorProps) {
  return (
    <div className="space-y-3 text-xs">
      {selectedEdgeObservations.length > 0 && (
        <div className="rounded-md border border-accent/45 bg-accent-soft/65 p-3">
          <div className="flex items-center justify-between border-b border-border pb-2">
            <span className="flex items-center gap-1.5 font-semibold text-foreground">
              <GitCommitHorizontal className="h-3.5 w-3.5 text-accent" />
              Selected Relationship Evidence ({selectedEdgeObservations.length})
            </span>
            <Badge variant="info">Direct Observation</Badge>
          </div>
          <div className="mt-2 max-h-48 space-y-1.5 overflow-y-auto pr-1">
            {selectedEdgeObservations.map((obs) => (
              <div
                key={obs.observation_id}
                className="rounded-sm border border-border bg-surface p-2 text-[11px]"
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="font-mono font-medium text-foreground">
                    {obs.relation_type}
                  </span>
                  <Badge variant="muted">{obs.source_type}</Badge>
                </div>
                <p className="mt-0.5 text-foreground-secondary">{obs.label}</p>
                <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-foreground-secondary">
                  <span>
                    {obs.source_agency} ·{" "}
                    {new Date(obs.occurred_at).toLocaleDateString()}
                  </span>
                  <button
                    type="button"
                    onClick={() => onInspectEvidence(obs.evidence_code)}
                    className="inline-flex items-center gap-1 text-verified-foreground hover:underline"
                  >
                    <FileCheck2 className="h-3 w-3" />
                    {obs.evidence_code}
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="editorial-inset p-3">
        <div className="flex items-center justify-between border-b border-border pb-2">
          <span className="font-semibold text-foreground">Selected Entity</span>
          {selectedEntity && (
            <Badge variant="info">{selectedEntity.entity_type}</Badge>
          )}
        </div>

        {!selectedEntity ? (
          <p className="mt-2.5 text-foreground-secondary">
            Select a node or edge on the graph, or pick an entity in Entity Explorer to
            inspect network centrality, bridge status, and supporting evidence records.
          </p>
        ) : (
          <div className="mt-2.5 space-y-2.5">
            <div>
              <div className="text-sm font-semibold text-foreground">
                {selectedEntity.display_label}
              </div>
              <div className="font-mono text-[10px] text-foreground-secondary">
                {selectedEntity.canonical_key}
              </div>
            </div>

            {metricsLoading ? (
              <p className="text-foreground-secondary">
                Calculating entity network metrics…
              </p>
            ) : metricsError ? (
              <Alert variant="danger">{metricsError}</Alert>
            ) : entityMetrics ? (
              <>
                <div className="grid grid-cols-2 gap-1.5 text-[11px]">
                  <div className="rounded-sm border border-border bg-surface px-2.5 py-1.5">
                    <div className="text-[10px] text-foreground-secondary">PageRank</div>
                    <div className="font-mono font-semibold text-foreground">
                      {entityMetrics.metrics.pagerank.toFixed(4)}
                    </div>
                  </div>
                  <div className="rounded-sm border border-border bg-surface px-2.5 py-1.5">
                    <div className="text-[10px] text-foreground-secondary">Betweenness</div>
                    <div className="font-mono font-semibold text-foreground">
                      {entityMetrics.metrics.betweenness_centrality.toFixed(4)}
                    </div>
                  </div>
                  <div className="rounded-sm border border-border bg-surface px-2.5 py-1.5">
                    <div className="text-[10px] text-foreground-secondary">
                      Degree (In/Out)
                    </div>
                    <div className="font-mono font-semibold text-foreground">
                      {entityMetrics.metrics.total_degree} ({entityMetrics.metrics.in_degree}/
                      {entityMetrics.metrics.out_degree})
                    </div>
                  </div>
                  <div className="rounded-sm border border-border bg-surface px-2.5 py-1.5">
                    <div className="text-[10px] text-foreground-secondary">Community</div>
                    <div className="font-mono font-semibold text-foreground">
                      {entityMetrics.metrics.community_id ?? "N/A"}
                    </div>
                  </div>
                </div>

                {(entityMetrics.metrics.is_bridge ||
                  entityMetrics.metrics.is_articulation_point) && (
                  <Alert variant="caution" className="flex items-start gap-2">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning" />
                    <span>
                      Structural bridge / articulation node connecting otherwise separate
                      clusters in this time window.
                    </span>
                  </Alert>
                )}

                <div className="space-y-1.5">
                  <div className="font-semibold text-foreground">
                    Incident Observations ({entityMetrics.incident_observations.length})
                  </div>
                  <div className="max-h-40 space-y-1.5 overflow-y-auto pr-1">
                    {entityMetrics.incident_observations.map((obs) => (
                      <div
                        key={obs.observation_id}
                        className="rounded-sm border border-border bg-surface p-2 text-[11px]"
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-mono font-medium text-foreground">
                            {obs.relation_type}
                          </span>
                          <Badge variant="muted">{obs.source_type}</Badge>
                        </div>
                        <p className="mt-0.5 text-foreground-secondary">{obs.label}</p>
                        <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-foreground-secondary">
                          <span>{new Date(obs.occurred_at).toLocaleDateString()}</span>
                          <button
                            type="button"
                            onClick={() => onInspectEvidence(obs.evidence_code)}
                            className="inline-flex items-center gap-1 text-verified-foreground hover:underline"
                          >
                            <FileCheck2 className="h-3 w-3" />
                            {obs.evidence_code}
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </>
            ) : null}
          </div>
        )}
      </div>

      <div className="editorial-inset p-3">
        <div className="flex items-center justify-between border-b border-border pb-2">
          <span className="flex items-center gap-1.5 font-semibold text-foreground">
            <Scale className="h-3.5 w-3.5 text-accent" />
            Pairwise Evidence Evaluation
          </span>
          {evaluation && (
            <Badge variant={evaluation.restraint_applied ? "caution" : "verified"}>
              {evaluation.restraint_status}
            </Badge>
          )}
        </div>

        {evaluationLoading ? (
          <p className="mt-2.5 text-foreground-secondary">
            Running deterministic evidence restraint &amp; corroboration baseline…
          </p>
        ) : evaluationError ? (
          <Alert variant="danger" className="mt-2.5">
            {evaluationError}
          </Alert>
        ) : !evaluation ? (
          <p className="mt-2.5 text-foreground-secondary">
            Choose a Source and Target entity in Entity Explorer or the Path tab and run
            discovery to inspect supporting vs contradictory evidence and restraint status.
          </p>
        ) : (
          <div className="mt-2.5 space-y-2.5">
            <div className="flex items-center justify-between rounded-sm border border-border bg-surface px-2.5 py-2">
              <div>
                <div className="text-[11px] font-medium text-foreground">
                  {evaluation.source_label} ↔ {evaluation.target_label}
                </div>
                <div className="text-[10px] text-foreground-secondary">
                  Independent sources: {evaluation.independent_source_count} | Deduplicated
                  repeats: {evaluation.repeated_source_deduplicated_count}
                </div>
              </div>
              <div className="text-right">
                <div className="text-[10px] text-foreground-secondary">Heuristic Rank</div>
                <div className="font-mono text-sm font-semibold text-foreground">
                  {evaluation.ranking_score.toFixed(3)}
                </div>
              </div>
            </div>

            {evaluation.restraint_applied ? (
              <Alert variant="caution" className="flex items-start gap-2">
                <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning" />
                <div>
                  <div className="font-semibold">Evidence Restraint Applied</div>
                  <p>{evaluation.assessment_summary}</p>
                </div>
              </Alert>
            ) : (
              <Alert variant="verified" className="flex items-start gap-2">
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-verified" />
                <div>
                  <div className="font-semibold">Corroborated Analytical Signal</div>
                  <p>{evaluation.assessment_summary}</p>
                </div>
              </Alert>
            )}

            <p className="text-[10px] text-foreground-secondary">
              Deterministic ranking score only — not a statistical or criminal probability.
            </p>

            {evaluation.supporting_signals.length > 0 && (
              <div className="space-y-1">
                <div className="font-semibold text-verified-foreground">
                  Supporting Signals ({evaluation.supporting_signals.length})
                </div>
                {evaluation.supporting_signals.map((sig) => (
                  <div
                    key={sig.code}
                    className="rounded-sm border border-verified/35 bg-verified-soft p-2 text-[11px]"
                  >
                    <div className="font-medium text-foreground">{sig.summary}</div>
                    <p className="text-foreground-secondary">{sig.detail}</p>
                  </div>
                ))}
              </div>
            )}

            {evaluation.contradictory_signals.length > 0 && (
              <div className="space-y-1">
                <div className="font-semibold text-warning-foreground">
                  Contradictory / Cautionary Signals (
                  {evaluation.contradictory_signals.length})
                </div>
                {evaluation.contradictory_signals.map((sig) => (
                  <div
                    key={sig.code}
                    className="rounded-sm border border-warning/40 bg-warning-soft p-2 text-[11px]"
                  >
                    <div className="font-medium text-foreground">{sig.summary}</div>
                    <p className="text-foreground-secondary">{sig.detail}</p>
                  </div>
                ))}
              </div>
            )}

            {evaluation.feature_contributions.length > 0 && (
              <div className="space-y-1">
                <div className="editorial-kicker">Score Contributions</div>
                <div className="space-y-1">
                  {evaluation.feature_contributions.map((fc) => (
                    <div
                      key={fc.feature}
                      className="flex items-center justify-between rounded-sm border border-border bg-surface px-2 py-1 text-[10px]"
                    >
                      <span
                        className="truncate text-foreground-secondary"
                        title={fc.description}
                      >
                        {fc.feature} (val {fc.raw_value.toFixed(2)} × w{" "}
                        {fc.weight.toFixed(2)})
                      </span>
                      <span className="font-mono font-medium text-foreground">
                        {fc.contribution >= 0 ? "+" : ""}
                        {fc.contribution.toFixed(3)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {evaluation.evidence_references.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 pt-1">
                <span className="text-[10px] text-foreground-secondary">Evidence:</span>
                {evaluation.evidence_references.map((code) => (
                  <button
                    key={code}
                    type="button"
                    onClick={() => onInspectEvidence(code)}
                    className="rounded-sm border border-verified/35 bg-verified-soft px-1.5 py-0.5 font-mono text-[10px] text-verified-foreground hover:underline"
                  >
                    {code}
                  </button>
                ))}
              </div>
            )}

            {evaluation.analytical_limitations.length > 0 && (
              <div className="rounded-sm border border-border bg-surface p-2 text-[10px] text-foreground-secondary">
                <div className="font-medium text-foreground">Analytical Limitations</div>
                <ul className="mt-1 list-disc space-y-0.5 pl-4">
                  {evaluation.analytical_limitations.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
