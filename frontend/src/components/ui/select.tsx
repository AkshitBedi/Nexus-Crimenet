import * as React from "react";

import { cn } from "@/lib/utils";

export interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  hasError?: boolean;
}

export const Select = React.forwardRef<HTMLSelectElement, SelectProps>(
  ({ className, children, hasError = false, ...props }, ref) => (
    <select
      ref={ref}
      aria-invalid={hasError || props["aria-invalid"]}
      className={cn(
        "flex h-8 w-full rounded-md border bg-surface px-2.5 py-1 text-xs text-foreground transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:border-accent disabled:cursor-not-allowed disabled:bg-surface-secondary disabled:opacity-60",
        hasError
          ? "border-danger focus-visible:ring-danger"
          : "border-border-strong hover:border-foreground-secondary/60",
        className,
      )}
      {...props}
    >
      {children}
    </select>
  ),
);
Select.displayName = "Select";
