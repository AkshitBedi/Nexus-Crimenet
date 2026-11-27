import * as React from "react";

import { cn } from "@/lib/utils";

export interface MetadataItem {
  label: string;
  value: React.ReactNode;
  mono?: boolean;
  span?: 1 | 2;
}

interface MetadataRowProps {
  items: MetadataItem[];
  columns?: 2 | 3 | 4;
  className?: string;
}

export function MetadataGrid({ items, columns = 2, className }: MetadataRowProps) {
  const gridCols =
    columns === 4
      ? "sm:grid-cols-2 lg:grid-cols-4"
      : columns === 3
        ? "sm:grid-cols-3"
        : "sm:grid-cols-2";

  return (
    <dl className={cn("grid gap-x-5 gap-y-3", gridCols, className)}>
      {items.map((item) => (
        <div
          key={item.label}
          className={cn(
            "min-w-0 border-l-2 border-border pl-2.5",
            item.span === 2 && "sm:col-span-2",
          )}
        >
          <dt className="editorial-kicker">{item.label}</dt>
          <dd
            className={cn(
              "mt-0.5 text-xs font-medium text-foreground break-words",
              item.mono && "font-mono text-[11px]",
            )}
          >
            {item.value}
          </dd>
        </div>
      ))}
    </dl>
  );
}
