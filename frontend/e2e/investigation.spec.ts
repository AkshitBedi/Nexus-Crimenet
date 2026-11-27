import fs from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";

function resolveAnalystPassword(): string {
  if (process.env.E2E_ANALYST_PASSWORD) {
    return process.env.E2E_ANALYST_PASSWORD;
  }
  const devCredPath = path.resolve(
    process.cwd(),
    "..",
    "backend",
    ".dev-credentials.json",
  );
  if (fs.existsSync(devCredPath)) {
    const parsed = JSON.parse(fs.readFileSync(devCredPath, "utf-8")) as {
      accounts?: Record<string, string>;
    };
    const pwd = parsed.accounts?.["Analyst-007"];
    if (pwd) {
      return pwd;
    }
  }
  throw new Error(
    "Set E2E_ANALYST_PASSWORD or generate backend/.dev-credentials.json via `python -m app.db.seed` before running E2E tests.",
  );
}

function resolveSupervisorPassword(): string {
  if (process.env.E2E_SUPERVISOR_PASSWORD) {
    return process.env.E2E_SUPERVISOR_PASSWORD;
  }
  const devCredPath = path.resolve(
    process.cwd(),
    "..",
    "backend",
    ".dev-credentials.json",
  );
  if (fs.existsSync(devCredPath)) {
    const parsed = JSON.parse(fs.readFileSync(devCredPath, "utf-8")) as {
      accounts?: Record<string, string>;
    };
    const pwd = parsed.accounts?.["Supervisor-01"];
    if (pwd) {
      return pwd;
    }
  }
  throw new Error("Set E2E_SUPERVISOR_PASSWORD or generate backend/.dev-credentials.json.");
}

async function captureScreen(
  page: import("@playwright/test").Page,
  filename: string,
) {
  const dir = process.env.E2E_SCREENSHOT_DIR;
  if (!dir) return;
  fs.mkdirSync(dir, { recursive: true });
  await page.screenshot({ path: path.join(dir, filename), fullPage: true });
}

test.describe("Nexus-CrimeNet End-to-End Investigation Flow", () => {
  test("navigates all redesigned views, inspects graph/paths/evidence/temporal/resolution, and enforces 403 on FIR-999", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    const password = resolveAnalystPassword();

    // 1. Login screen
    await page.goto("/login");
    await captureScreen(page, "01-login.png");

    await page.getByLabel("Username").fill("Analyst-007");
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: /Sign In to Workspace/i }).click();

    // 2. Network Graph Workspace (default view)
    await expect(page.getByText("Arjun Mehta")).toBeVisible();
    await expect(page.getByTestId("auth-status-badge")).toHaveText(/Case Authorized/);
    const stage = page.getByTestId("cytoscape-stage");
    await expect(stage).toHaveAttribute("data-node-count", /[1-9]/);

    // Select an entity so right inspector renders centrality & observations, and fit graph
    await page.getByRole("button", { name: /Arjun Mehta/i }).click();
    await expect(page.getByText(/Incident Observations/i)).toBeVisible();
    await page.getByRole("button", { name: "Fit Graph" }).click();
    await captureScreen(page, "02-graph-workspace.png");

    const sidebar = page.getByRole("complementary", { name: "Investigation Sidebar" });

    // 3. Case Overview screen
    await sidebar.getByRole("link", { name: /Case Overview/i }).click();
    await expect(page.getByText(/Persisted Entities/i)).toBeVisible();
    await expect(page.getByText(/Supervisor \/ Admin Scope Required \(403\)/i)).toBeVisible();
    await captureScreen(page, "03-case-overview.png");

    // 4. Hidden Links Discovery screen -> Run & Highlight back on Network Graph
    await sidebar.getByRole("link", { name: /Hidden Links/i }).click();
    const sourceSelect = page.getByLabel("Discovery Source Entity");
    const targetSelect = page.getByLabel("Discovery Target Entity");

    const arjunValue = await sourceSelect
      .locator("option", { hasText: "Arjun Mehta" })
      .getAttribute("value");
    const chandanValue = await targetSelect
      .locator("option", { hasText: "Chandan Verma" })
      .getAttribute("value");
    expect(arjunValue).toBeTruthy();
    expect(chandanValue).toBeTruthy();

    await sourceSelect.selectOption(arjunValue!);
    await targetSelect.selectOption(chandanValue!);
    await page.getByRole("button", { name: /Run Path Analysis/i }).click();
    await expect(page.getByText(/Path #1/i).first()).toBeVisible();
    await captureScreen(page, "04-hidden-links.png");

    await page.getByRole("button", { name: /Highlight on Network Graph/i }).first().click();
    await expect(stage).toHaveAttribute("data-highlighted-path", /.+/);

    // 5. Evidence Intelligence & Provenance Verification
    await sidebar.getByRole("link", { name: /Evidence Intel/i }).click();
    await expect(page.getByText(/Observed Evidence Registry/i)).toBeVisible();
    await page.getByRole("button", { name: /Verify Hash & Chain/i }).click();
    await expect(page.getByTestId("provenance-status-badge")).toHaveText(/HASH_VERIFIED/);
    await captureScreen(page, "05-evidence-intelligence.png");

    // 6. Temporal Analysis screen
    await sidebar.getByRole("link", { name: /Temporal Analysis/i }).click();
    await expect(page.getByText(/Baseline Snapshot/i)).toBeVisible();
    await captureScreen(page, "06-temporal-analysis.png");

    // 7. Entity Resolution screen
    await sidebar.getByRole("link", { name: /Entity Resolution/i }).click();
    await expect(page.getByText(/Human-in-the-Loop Entity Resolution Policy/i)).toBeVisible();
    await captureScreen(page, "07-entity-resolution.png");

    // 8. Data Ingestion screen -> Stage sample UPI record, submit, verify INGESTED & replay
    await sidebar.getByRole("link", { name: /Data Ingestion/i }).click();
    await expect(page.getByText(/1\. Prepare Synthetic Ingestion Batch/i)).toBeVisible();
    await page.getByLabel("Ingestion Record Type").selectOption("UPI");
    await page.getByRole("button", { name: /Add UPI Record to Batch/i }).click();
    await page.getByRole("button", { name: /Submit 1 Record\(s\) to FIR-402/i }).click();
    await expect(page.getByText(/3\. Ingestion Batch Summary/i)).toBeVisible();
    await expect(page.getByText("INGESTED", { exact: true })).toBeVisible();
    await captureScreen(page, "09-ingestion.png");

    // 9. Investigation Reports & Export -> generate frozen report, verify preview, download PDF & JSON
    await sidebar.getByRole("link", { name: /Reports & Export/i }).click();
    await expect(page.getByText(/1\. Generate Frozen Report/i)).toBeVisible();
    await page.getByLabel("Analyst Notes").fill("E2E Milestone 9 live verification note.");
    await page.getByRole("button", { name: /Generate Frozen Report \(FIR-402\)/i }).click();
    await expect(page.getByTestId("report-provenance-badge")).toHaveText(/Provenance: VERIFIED/);
    await expect(page.locator("p", { hasText: "E2E Milestone 9 live verification note." })).toBeVisible();

    const pdfDownloadPromise = page.waitForEvent("download");
    await page.getByRole("button", { name: /Download PDF/i }).click();
    const pdfDownload = await pdfDownloadPromise;
    expect(pdfDownload.suggestedFilename()).toMatch(/^FIR-402_RPT-.*\.pdf$/);

    const jsonDownloadPromise = page.waitForEvent("download");
    await page.getByRole("button", { name: /Download JSON/i }).click();
    const jsonDownload = await jsonDownloadPromise;
    expect(jsonDownload.suggestedFilename()).toMatch(/^FIR-402_RPT-.*\.json$/);
    await captureScreen(page, "10-reports.png");

    // 10. Restricted FIR-999 real HTTP 403 enforcement & state clear, then return to FIR-402
    await page.getByLabel("Case Selector").selectOption("FIR-999");
    await expect(page.getByTestId("auth-status-badge")).toHaveText(/Access Denied \(403\)/);
    await expect(page.getByTestId("case-access-denied-alert")).toBeVisible();
    await captureScreen(page, "08-access-denied-403.png");
    await page.getByRole("button", { name: /Return to FIR-402/i }).click();
    await expect(page.getByTestId("auth-status-badge")).toHaveText(/Case Authorized/);

    // 11. Analyst Milestone 10 Workflow: Task -> Evidence Review -> Submit UNDER_REVIEW
    await sidebar.getByRole("link", { name: /Case Workflow/i }).click();
    await expect(page.getByTestId("workflow-lifecycle-badge")).toHaveText(/Lifecycle: ACTIVE/);

    await page.getByRole("tab", { name: "Tasks" }).click();
    await page.getByLabel("Task Title").fill("E2E Corroborate UPI Disbursal");
    await page.getByRole("button", { name: /Create Task/i }).click();
    await expect(page.getByText(/E2E Corroborate UPI Disbursal/i)).toBeVisible();
    await page.getByRole("button", { name: /Complete Task/i }).click();
    await expect(page.locator("span", { hasText: /^COMPLETED$/ })).toBeVisible();

    await page.getByRole("tab", { name: "Evidence Review" }).click();
    await page.getByLabel("Evidence Review Annotation").fill("E2E analyst verified source digest cleanly.");
    await page.getByRole("button", { name: /Save Review Annotation/i }).click();
    await expect(page.getByText(/E2E analyst verified source digest cleanly\./i)).toBeVisible();

    await page.getByRole("tab", { name: "Case Lifecycle" }).click();
    await page.getByLabel("Lifecycle Transition Reason").fill("E2E work items completed; ready for supervisor closure.");
    await page.getByRole("button", { name: /Submit for Supervisor Review/i }).click();
    await page.getByRole("button", { name: /Confirm Transition/i }).click();
    await expect(page.getByTestId("workflow-lifecycle-badge")).toHaveText(/Lifecycle: UNDER_REVIEW/);
    await captureScreen(page, "11-workflow-analyst.png");

    // 12. Sign in as Supervisor-01 -> Review readiness -> Approve Closure -> Closed + Audit Timeline
    await page.getByRole("button", { name: /Sign Out/i }).click();
    await expect(page.getByLabel("Username")).toBeVisible();
    const supPassword = resolveSupervisorPassword();
    await page.getByLabel("Username").fill("Supervisor-01");
    await page.getByLabel("Password").fill(supPassword);
    await page.getByRole("button", { name: /Sign In to Workspace/i }).click();

    await expect(page.getByTestId("auth-status-badge")).toHaveText(/Case Authorized/);
    await sidebar.getByRole("link", { name: /Case Workflow/i }).click();
    await expect(page.getByTestId("workflow-lifecycle-badge")).toHaveText(/Lifecycle: UNDER_REVIEW/);

    await page.getByRole("tab", { name: "Supervisor Review" }).click();
    await expect(page.getByTestId("closure-overridable-blockers")).toBeVisible();
    await page.getByLabel("Supervisor Closure Notes").fill("E2E supervisor approved closure after verification.");
    await page.getByLabel("Approve Closure With Readiness Exception").check();
    await page
      .getByLabel("Supervisor Exception Justification")
      .fill("Corroborated core evidence verified; remaining candidate aliases deferred cleanly.");
    await page.getByRole("button", { name: /Review & Confirm Decision/i }).click();
    await page.getByRole("button", { name: /Confirm Supervisor Decision/i }).click();
    await expect(page.getByTestId("workflow-lifecycle-badge")).toHaveText(/Lifecycle: CLOSED/);

    await page.getByRole("tab", { name: "Activity Timeline" }).click();
    await expect(page.getByText("SUPERVISOR_DECISION").first()).toBeVisible();
    await page.getByLabel("Filter Activity Action").fill("CASE_LIFECYCLE_TRANSITION");
    await expect(page.getByText("CASE_LIFECYCLE_TRANSITION").first()).toBeVisible();
    await captureScreen(page, "12-workflow-supervisor-closed.png");

    // 13. Responsive mobile drawer & zero horizontal overflow check (390x844)
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole("button", { name: "Open Navigation Menu" }).click();
    const mobileNav = page.getByRole("dialog", { name: "Nexus-CrimeNet Navigation" });
    await expect(mobileNav).toBeVisible();
    await mobileNav.getByRole("link", { name: /Case Overview/i }).click();
    await expect(page.getByText(/Persisted Entities/i)).toBeVisible();
    const hasOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    );
    expect(hasOverflow).toBe(false);
    await captureScreen(page, "13-mobile-responsive.png");
  });
});
