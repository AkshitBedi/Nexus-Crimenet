import { defineConfig } from "@playwright/test";

const useExternalStack = process.env.E2E_EXTERNAL === "1";
const frontendPort = process.env.E2E_FRONTEND_PORT ?? "5179";

if (!useExternalStack) {
  process.env.E2E_ANALYST_PASSWORD ??= "e2e-analyst-password";
  process.env.E2E_SUPERVISOR_PASSWORD ??= "e2e-supervisor-password";
}

export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  retries: 0,
  globalSetup: useExternalStack ? undefined : "./e2e/global-setup.ts",
  use: {
    baseURL: useExternalStack
      ? (process.env.E2E_BASE_URL ?? "http://127.0.0.1:5173")
      : `http://127.0.0.1:${frontendPort}`,
    headless: true,
    channel: process.env.CI ? undefined : "chrome",
    screenshot: "only-on-failure",
  },
});
