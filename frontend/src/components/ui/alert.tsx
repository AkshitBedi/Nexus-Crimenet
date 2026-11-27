import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils";

const alertVariants = cva(
  "relative w-full rounded-md border px-3.5 py-2.5 text-xs leading-relaxed",
  {
    variants: {
      variant: {
        default: "border-border bg-surface-secondary text-foreground",
        info: "border-accent/35 bg-accent-soft/80 text-foreground",
        verified: "border-verified/40 bg-verified-soft text-verified-foreground",
        caution: "border-warning/45 bg-warning-soft text-warning-foreground",
        danger: "border-danger/45 bg-danger-soft text-danger-foreground",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  },
);

export interface AlertProps
  extends React.HTMLAttributes<HTMLDivElement>,
    VariantProps<typeof alertVariants> {}

export function Alert({ className, variant, ...props }: AlertProps) {
  return (
    <div
      role="alert"
      className={cn(alertVariants({ variant }), className)}
      {...props}
    />
  );
}
