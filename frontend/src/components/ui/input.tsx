import * as React from "react";

import { cn } from "@/lib/utils";

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  hasError?: boolean;
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ className, type = "text", hasError = false, ...props }, ref) => (
    <input
      type={type}
      ref={ref}
      aria-invalid={hasError || props["aria-invalid"]}
      className={cn(
        "flex h-8 w-full rounded-md border bg-surface px-2.5 py-1 text-xs text-foreground placeholder:text-foreground-secondary/70 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:border-accent disabled:cursor-not-allowed disabled:bg-surface-secondary disabled:opacity-60",
        hasError
          ? "border-danger focus-visible:ring-danger"
          : "border-border-strong hover:border-foreground-secondary/60",
        className,
      )}
      {...props}
    />
  ),
);
Input.displayName = "Input";
