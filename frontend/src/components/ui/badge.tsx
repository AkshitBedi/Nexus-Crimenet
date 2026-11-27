import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-sm border px-1.5 py-0.5 font-mono text-[10px] font-medium leading-tight tracking-tight",
  {
    variants: {
      variant: {
        default: "border-border-strong bg-surface-secondary text-foreground",
        info: "border-accent/35 bg-accent-soft text-[#334338]",
        verified: "border-verified/35 bg-verified-soft text-verified-foreground",
        caution: "border-warning/45 bg-warning-soft text-warning-foreground",
        danger: "border-danger/45 bg-danger-soft text-danger-foreground",
        muted: "border-border bg-surface text-foreground-secondary",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  },
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}
