import * as React from "react";

import { cn } from "@/lib/utils";

export interface SectionHeadingProps {
  title: string;
  subtitle?: string;
  icon?: React.ReactNode;
  meta?: React.ReactNode;
  className?: string;
}

export function SectionHeading({
  title,
  subtitle,
  icon,
  meta,
  className,
}: SectionHeadingProps) {
  return (
    <div
      className={cn(
        "flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2",
        className,
      )}
    >
      <div className="space-y-0.5">
        <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.06em] text-foreground">
          {icon}
          <span>{title}</span>
        </h2>
        {subtitle && (
          <p className="text-[11px] text-foreground-secondary">{subtitle}</p>
        )}
      </div>
      {meta && <div className="flex flex-wrap items-center gap-1.5">{meta}</div>}
    </div>
  );
}
