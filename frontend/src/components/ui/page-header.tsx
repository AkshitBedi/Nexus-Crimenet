import * as React from "react";

import { cn } from "@/lib/utils";

export interface PageHeaderProps {
  kicker?: string;
  title: string;
  description?: string;
  badges?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}

export function PageHeader({
  kicker,
  title,
  description,
  badges,
  actions,
  className,
}: PageHeaderProps) {
  return (
    <header
      className={cn(
        "flex flex-wrap items-start justify-between gap-4 border-b border-border pb-4",
        className,
      )}
    >
      <div className="min-w-0 space-y-1">
        {kicker && <div className="editorial-kicker">{kicker}</div>}
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-lg font-semibold tracking-tight text-foreground sm:text-xl">
            {title}
          </h1>
          {badges}
        </div>
        {description && (
          <p className="max-w-3xl text-xs leading-relaxed text-foreground-secondary">
            {description}
          </p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}
