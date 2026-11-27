import * as React from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface TooltipProps {
  text: string;
  children: React.ReactNode;
  className?: string;
}

export function Tooltip({ text, children, className }: TooltipProps) {
  return (
    <span className={cn("group relative inline-flex", className)} title={text}>
      {children}
      <span
        role="tooltip"
        className="pointer-events-none absolute bottom-full left-1/2 z-40 mb-1.5 hidden -translate-x-1/2 whitespace-nowrap rounded-sm border border-border-strong bg-foreground px-2 py-1 text-[10px] font-medium text-surface shadow-sm group-hover:block group-focus-within:block"
      >
        {text}
      </span>
    </span>
  );
}

interface PaginationProps {
  offset: number;
  limit: number;
  total: number;
  countShown: number;
  onOffsetChange: (nextOffset: number) => void;
  className?: string;
}

export function Pagination({
  offset,
  limit,
  total,
  countShown,
  onOffsetChange,
  className,
}: PaginationProps) {
  const from = total === 0 ? 0 : offset + 1;
  const to = offset + countShown;

  return (
    <div
      className={cn(
        "flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3 text-[11px] text-foreground-secondary",
        className,
      )}
    >
      <span className="font-mono">
        Showing {from}–{to} of {total}
      </span>
      <div className="flex items-center gap-1.5">
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={offset === 0}
          onClick={() => onOffsetChange(Math.max(0, offset - limit))}
        >
          <ChevronLeft className="h-3.5 w-3.5" />
          Previous
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={offset + limit >= total}
          onClick={() => onOffsetChange(offset + limit)}
        >
          Next
          <ChevronRight className="h-3.5 w-3.5" />
        </Button>
      </div>
    </div>
  );
}
