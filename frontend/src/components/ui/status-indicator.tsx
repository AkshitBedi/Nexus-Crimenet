import * as React from "react";

import { cn } from "@/lib/utils";

export type StatusTone = "neutral" | "accent" | "verified" | "warning" | "danger";

const TONE_CLASSES: Record<StatusTone, string> = {
  neutral: "text-foreground-secondary",
  accent: "text-[#3A4B40]",
  verified: "text-verified-foreground",
  warning: "text-warning-foreground",
  danger: "text-danger-foreground",
};

const DOT_CLASSES: Record<StatusTone, string> = {
  neutral: "bg-foreground-secondary/60",
  accent: "bg-accent",
  verified: "bg-verified",
  warning: "bg-warning",
  danger: "bg-danger",
};

interface StatusIndicatorProps {
  label: string;
  tone?: StatusTone;
  mono?: boolean;
  icon?: React.ReactNode;
  className?: string;
}

export function StatusIndicator({
  label,
  tone = "neutral",
  mono = true,
  icon,
  className,
}: StatusIndicatorProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 text-[11px] font-medium",
        mono && "font-mono",
        TONE_CLASSES[tone],
        className,
      )}
    >
      {icon ?? (
        <span
          aria-hidden="true"
          className={cn("h-1.5 w-1.5 shrink-0 rounded-full", DOT_CLASSES[tone])}
        />
      )}
      <span>{label}</span>
    </span>
  );
}
