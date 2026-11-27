import * as React from "react";
import { Loader2 } from "lucide-react";

import { cn } from "@/lib/utils";

interface EmptyStateProps extends React.HTMLAttributes<HTMLDivElement> {
  title: string;
  description?: string;
  icon?: React.ReactNode;
  action?: React.ReactNode;
}

export function EmptyState({
  title,
  description,
  icon,
  action,
  className,
  ...props
}: EmptyStateProps) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center rounded-md border border-dashed border-border-strong bg-surface-secondary/45 px-5 py-8 text-center",
        className,
      )}
      {...props}
    >
      {icon && <div className="mb-2 text-foreground-secondary">{icon}</div>}
      <p className="text-xs font-semibold text-foreground">{title}</p>
      {description && (
        <p className="mt-1 max-w-md text-[11px] leading-relaxed text-foreground-secondary">
          {description}
        </p>
      )}
      {action && <div className="mt-3">{action}</div>}
    </div>
  );
}

interface LoadingStateProps {
  label?: string;
  className?: string;
}

export function LoadingState({
  label = "Loading workspace records…",
  className,
}: LoadingStateProps) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "flex items-center gap-2 rounded-md border border-border bg-surface px-3.5 py-2.5 text-xs text-foreground-secondary",
        className,
      )}
    >
      <Loader2 className="h-3.5 w-3.5 animate-spin text-accent" />
      <span>{label}</span>
    </div>
  );
}
