import { useMemo } from "react";
import { Filter, GitCommitHorizontal } from "lucide-react";

import { ENTITY_TYPE_META } from "@/components/graph/graphStyles";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { SearchInput } from "@/components/ui/search-input";
import { Select } from "@/components/ui/select";
import type {
  AggregatedEdgeSchema,
  EntityRead,
  EntityType,
  GraphNodeMetricsSchema,
  RelationshipType,
} from "@/types/api";

interface EntitySearchPanelProps {
  entities: EntityRead[];
  graphNodes: GraphNodeMetricsSchema[];
  aggregatedEdges?: AggregatedEdgeSchema[];
  searchQuery: string;
  entityTypeFilter: EntityType | "ALL";
  relationTypeFilter: RelationshipType | "ALL";
  selectedEntityId: string | null;
  hiddenLinkSourceId: string;
  hiddenLinkTargetId: string;
  isLoading: boolean;
  onSearchChange: (q: string) => void;
  onTypeFilterChange: (t: EntityType | "ALL") => void;
  onRelationFilterChange: (r: RelationshipType | "ALL") => void;
  onSelectEntity: (entityId: string) => void;
  onSetPathSource: (entityId: string) => void;
  onSetPathTarget: (entityId: string) => void;
}

const ENTITY_TYPES: Array<{ value: EntityType | "ALL"; label: string }> = [
  { value: "ALL", label: "All Entity Types" },
  { value: "PERSON", label: "Person" },
  { value: "PHONE", label: "Phone" },
  { value: "VEHICLE", label: "Vehicle" },
  { value: "FINANCIAL_ACCOUNT", label: "Financial Account" },
  { value: "LOCATION", label: "Location" },
  { value: "ORGANIZATION", label: "Organization" },
];

const RELATION_TYPES: Array<{ value: RelationshipType | "ALL"; label: string }> = [
  { value: "ALL", label: "All Relationships" },
  { value: "CDR_CALL", label: "CDR Call" },
  { value: "UPI_TRANSFER", label: "UPI Transfer" },
  { value: "OWNS_PHONE", label: "Owns Phone" },
  { value: "OWNS_ACCOUNT", label: "Owns Account" },
  { value: "OWNS_VEHICLE", label: "Owns Vehicle" },
  { value: "ASSOCIATED_LOCATION", label: "Associated Location" },
  { value: "LOGISTICS_SIGHTING", label: "ANPR / Logistics" },
  { value: "PROPERTY_CUSTODY", label: "Property Custody" },
  { value: "POTENTIAL_CONTINUITY", label: "Potential Continuity" },
];

export function EntitySearchPanel({
  entities,
  graphNodes,
  aggregatedEdges = [],
  searchQuery,
  entityTypeFilter,
  relationTypeFilter,
  selectedEntityId,
  hiddenLinkSourceId,
  hiddenLinkTargetId,
  isLoading,
  onSearchChange,
  onTypeFilterChange,
  onRelationFilterChange,
  onSelectEntity,
  onSetPathSource,
  onSetPathTarget,
}: EntitySearchPanelProps) {
  const metricsById = useMemo(() => {
    const map = new Map<string, GraphNodeMetricsSchema>();
    for (const node of graphNodes) {
      map.set(node.entity_id, node);
    }
    return map;
  }, [graphNodes]);

  const relMatchedEntityIds = useMemo(() => {
    if (relationTypeFilter === "ALL") {
      return null;
    }
    const set = new Set<string>();
    for (const edge of aggregatedEdges) {
      if (edge.relation_types.includes(relationTypeFilter)) {
        set.add(edge.source_entity_id);
        set.add(edge.target_entity_id);
      }
    }
    return set;
  }, [aggregatedEdges, relationTypeFilter]);

  const filtered = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return entities.filter((entity) => {
      if (entityTypeFilter !== "ALL" && entity.entity_type !== entityTypeFilter) {
        return false;
      }
      if (relMatchedEntityIds && !relMatchedEntityIds.has(entity.id)) {
        return false;
      }
      if (!q) {
        return true;
      }
      return (
        entity.display_label.toLowerCase().includes(q) ||
        entity.canonical_key.toLowerCase().includes(q)
      );
    });
  }, [entities, searchQuery, entityTypeFilter, relMatchedEntityIds]);

  return (
    <aside
      aria-label="Entity Search and Filter"
      className="flex h-full min-h-[280px] flex-col overflow-hidden rounded-md border border-border bg-surface lg:min-h-0"
    >
      <div className="border-b border-border px-3 py-2.5">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
            <Filter className="h-3.5 w-3.5 text-accent" />
            Entity Explorer
          </h2>
          <Badge variant="muted">{filtered.length} shown</Badge>
        </div>

        <div className="mt-2.5 space-y-2">
          <SearchInput
            aria-label="Search entities"
            placeholder="Search name or canonical key…"
            value={searchQuery}
            onValueChange={onSearchChange}
          />

          <Select
            aria-label="Filter entity type"
            value={entityTypeFilter}
            onChange={(e) => onTypeFilterChange(e.target.value as EntityType | "ALL")}
          >
            {ENTITY_TYPES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </Select>

          <Select
            aria-label="Filter relationship type"
            value={relationTypeFilter}
            onChange={(e) =>
              onRelationFilterChange(e.target.value as RelationshipType | "ALL")
            }
          >
            {RELATION_TYPES.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}
              </option>
            ))}
          </Select>
        </div>
      </div>

      <div className="flex-1 divide-y divide-border overflow-y-auto">
        {isLoading ? (
          <p className="py-6 text-center text-xs text-foreground-secondary">
            Loading case entities…
          </p>
        ) : filtered.length === 0 ? (
          <div className="p-4 text-center text-xs text-foreground-secondary">
            No entities match the current filter.
          </div>
        ) : (
          filtered.map((entity) => {
            const metric = metricsById.get(entity.id);
            const meta = ENTITY_TYPE_META[entity.entity_type];
            const isSelected = selectedEntityId === entity.id;
            const isSource = hiddenLinkSourceId === entity.id;
            const isTarget = hiddenLinkTargetId === entity.id;

            return (
              <div
                key={entity.id}
                className={`border-l-2 px-3 py-2 text-xs transition-colors ${
                  isSelected
                    ? "border-l-accent bg-accent-soft/70"
                    : "border-l-transparent hover:bg-surface-secondary/65"
                }`}
              >
                <button
                  type="button"
                  onClick={() => onSelectEntity(entity.id)}
                  className="w-full text-left"
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="font-medium text-foreground">
                      {entity.display_label}
                    </span>
                    <span className="inline-flex shrink-0 items-center gap-1 font-mono text-[10px] text-foreground-secondary">
                      <span
                        className="h-2 w-2 rounded-full"
                        style={{ backgroundColor: meta.color }}
                      />
                      {entity.entity_type}
                    </span>
                  </div>
                  <div className="mt-0.5 truncate font-mono text-[10px] text-foreground-secondary">
                    {entity.canonical_key}
                  </div>
                  {metric && (
                    <div className="mt-1 flex flex-wrap items-center gap-1.5 font-mono text-[10px] text-foreground-secondary">
                      <span>deg {metric.total_degree}</span>
                      <span>·</span>
                      <span>PR {metric.pagerank.toFixed(3)}</span>
                      {(metric.is_bridge || metric.is_articulation_point) && (
                        <Badge variant="caution" className="px-1 py-0 text-[9px]">
                          Bridge
                        </Badge>
                      )}
                    </div>
                  )}
                </button>

                <div className="mt-2 flex items-center gap-1 pt-1">
                  <Button
                    type="button"
                    size="sm"
                    variant={isSource ? "default" : "ghost"}
                    className="h-6 flex-1 px-1.5 text-[10px]"
                    onClick={() => onSetPathSource(entity.id)}
                  >
                    <GitCommitHorizontal className="h-3 w-3" />
                    {isSource ? "Source ✓" : "Set Source"}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant={isTarget ? "default" : "ghost"}
                    className="h-6 flex-1 px-1.5 text-[10px]"
                    onClick={() => onSetPathTarget(entity.id)}
                  >
                    <GitCommitHorizontal className="h-3 w-3" />
                    {isTarget ? "Target ✓" : "Set Target"}
                  </Button>
                </div>
              </div>
            );
          })
        )}
      </div>
    </aside>
  );
}
