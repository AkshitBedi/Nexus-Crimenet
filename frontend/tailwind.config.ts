import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: ["class"],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Inter"', "ui-sans-serif", "system-ui", "-apple-system", "sans-serif"],
        mono: ['"IBM Plex Mono"', "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      colors: {
        background: "rgb(var(--background-rgb) / <alpha-value>)",
        surface: "rgb(var(--surface-rgb) / <alpha-value>)",
        "surface-secondary": "rgb(var(--surface-secondary-rgb) / <alpha-value>)",
        card: {
          DEFAULT: "rgb(var(--surface-rgb) / <alpha-value>)",
          foreground: "rgb(var(--foreground-rgb) / <alpha-value>)",
        },
        foreground: "rgb(var(--foreground-rgb) / <alpha-value>)",
        "foreground-secondary": "rgb(var(--foreground-secondary-rgb) / <alpha-value>)",
        muted: {
          DEFAULT: "rgb(var(--surface-secondary-rgb) / <alpha-value>)",
          foreground: "rgb(var(--foreground-secondary-rgb) / <alpha-value>)",
        },
        border: "rgb(var(--border-rgb) / <alpha-value>)",
        "border-strong": "rgb(var(--border-strong-rgb) / <alpha-value>)",
        primary: {
          DEFAULT: "rgb(var(--accent-rgb) / <alpha-value>)",
          hover: "rgb(var(--accent-hover-rgb) / <alpha-value>)",
          foreground: "rgb(var(--accent-foreground-rgb) / <alpha-value>)",
        },
        accent: {
          DEFAULT: "rgb(var(--accent-rgb) / <alpha-value>)",
          hover: "rgb(var(--accent-hover-rgb) / <alpha-value>)",
          soft: "rgb(var(--accent-soft-rgb) / <alpha-value>)",
          foreground: "rgb(var(--accent-foreground-rgb) / <alpha-value>)",
        },
        warning: {
          DEFAULT: "rgb(var(--warning-rgb) / <alpha-value>)",
          soft: "rgb(var(--warning-soft-rgb) / <alpha-value>)",
          foreground: "rgb(var(--warning-foreground-rgb) / <alpha-value>)",
        },
        danger: {
          DEFAULT: "rgb(var(--danger-rgb) / <alpha-value>)",
          soft: "rgb(var(--danger-soft-rgb) / <alpha-value>)",
          foreground: "rgb(var(--danger-foreground-rgb) / <alpha-value>)",
        },
        verified: {
          DEFAULT: "rgb(var(--verified-rgb) / <alpha-value>)",
          soft: "rgb(var(--verified-soft-rgb) / <alpha-value>)",
          foreground: "rgb(var(--verified-foreground-rgb) / <alpha-value>)",
        },
        "graph-surface": "rgb(var(--graph-bg-rgb) / <alpha-value>)",
        "graph-panel": "rgb(var(--graph-panel-rgb) / <alpha-value>)",
        "graph-border": "rgb(var(--graph-border-rgb) / <alpha-value>)",
        "graph-foreground": "rgb(var(--graph-foreground-rgb) / <alpha-value>)",
      },
      borderRadius: {
        lg: "var(--radius-lg)",
        md: "var(--radius-md)",
        sm: "var(--radius-sm)",
      },
    },
  },
  plugins: [],
};

export default config;
