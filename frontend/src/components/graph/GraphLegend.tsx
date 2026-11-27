import { ENTITY_TYPE_META } from "@/components/graph/graphStyles";
import type { EntityType } from "@/types/api";

const ORDERED_TYPES: EntityType[] = [
  "PERSON",
  "PHONE",
  "VEHICLE",
  "FINANCIAL_ACCOUNT",
  "LOCATION",
  "ORGANIZATION",
];

export function GraphLegend() {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-graph-border bg-graph-panel px-3.5 py-2 text-[11px] text-[#B4BBB6]">
      {ORDERED_TYPES.map((type) => {
        const meta = ENTITY_TYPE_META[type];
        return (
          <span key={type} className="inline-flex items-center gap-1.5">
            <span
              className="h-2.5 w-2.5 rounded-full border"
              style={{
                backgroundColor: meta.color,
                borderColor: meta.border,
              }}
            />
            <span>{meta.label}</span>
          </span>
        );
      })}
      <span className="ml-auto flex flex-wrap items-center gap-3 font-mono text-[10px]">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full border-2 border-[#C99855]" />
          Bridge Node
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-3.5 bg-[#9CC5CF]" />
          Highlighted Path
        </span>
      </span>
    </div>
  );
}
