import { Loader2 } from "lucide-react";

interface RouteFallbackProps {
  label?: string;
}

export function RouteFallback({ label = "Loading investigation module…" }: RouteFallbackProps) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex min-h-[260px] flex-1 items-center justify-center p-6"
    >
      <div className="flex items-center gap-2.5 rounded-md border border-border bg-surface px-4 py-2.5 text-xs text-foreground-secondary">
        <Loader2 className="h-3.5 w-3.5 animate-spin text-accent" />
        <span>{label}</span>
      </div>
    </div>
  );
}
