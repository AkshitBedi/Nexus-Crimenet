import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "@/App";
import { useAuthStore } from "@/store/authStore";
import { useWorkspaceStore } from "@/store/workspaceStore";
import { DEMO_ANALYST, DEMO_SUPERVISOR } from "@/test/mswServer";

function renderWorkflowAs(role: "ANALYST" | "SUPERVISOR" = "ANALYST") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  if (role === "SUPERVISOR") {
    useAuthStore
      .getState()
      .setSession("token-supervisor", DEMO_SUPERVISOR, "2026-12-31T23:59:59Z");
  } else {
    useAuthStore
      .getState()
      .setSession("token-analyst", DEMO_ANALYST, "2026-12-31T23:59:59Z");
  }
  useWorkspaceStore.getState().setActiveCaseCode("FIR-402");
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/workspace/workflow"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Investigation Workflow & Case Management Page", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("manages tasks, evidence review, lifecycle transition, timeline, handover export, and RBAC for Analyst", async () => {
    const createObjectUrlSpy = vi.fn().mockReturnValue("blob:handover-url");
    URL.createObjectURL = createObjectUrlSpy;
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    renderWorkflowAs("ANALYST");

    expect(await screen.findByTestId("workflow-lifecycle-badge")).toHaveTextContent(
      /Lifecycle: ACTIVE/i,
    );

    // 1. Tasks tab: create and complete a task
    fireEvent.click(screen.getByRole("tab", { name: "Tasks" }));
    fireEvent.change(await screen.findByLabelText("Task Title"), {
      target: { value: "Verify UPI beneficiary bank branch" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Create Task/i }));
    await waitFor(() => {
      expect(screen.getByText(/Verify UPI beneficiary bank branch/i)).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /Complete Task/i }));
    await waitFor(() => {
      expect(screen.getByText("COMPLETED")).toBeInTheDocument();
    });

    // 2. Evidence Review tab: submit commentary preserving original evidence
    fireEvent.click(screen.getByRole("tab", { name: "Evidence Review" }));
    fireEvent.change(await screen.findByLabelText("Evidence Review Annotation"), {
      target: { value: "Cross-checked telecom tower timestamp." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Review Annotation/i }));
    await waitFor(() => {
      expect(
        screen.getByText(/Cross-checked telecom tower timestamp\./i),
      ).toBeInTheDocument();
    });

    // 3. Supervisor Review tab shows separation-of-duties notice for Analyst
    fireEvent.click(screen.getByRole("tab", { name: "Supervisor Review" }));
    expect(
      await screen.findByTestId("supervisor-separation-notice"),
    ).toBeInTheDocument();

    // 4. Case Lifecycle tab: ACTIVE -> UNDER_REVIEW
    fireEvent.click(screen.getByRole("tab", { name: "Case Lifecycle" }));
    fireEvent.change(screen.getByLabelText("Lifecycle Transition Reason"), {
      target: { value: "All tasks and evidence commentary finished." },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Submit for Supervisor Review/i }),
    );
    fireEvent.click(screen.getByRole("button", { name: /Confirm Transition/i }));
    await waitFor(() => {
      expect(screen.getByTestId("workflow-lifecycle-badge")).toHaveTextContent(
        /Lifecycle: UNDER_REVIEW/i,
      );
    });

    // 5. Activity Timeline & Case Handover export
    fireEvent.click(screen.getByRole("tab", { name: "Activity Timeline" }));
    expect(await screen.findByText(/CASE_LIFECYCLE_TRANSITION/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Case Handover" }));
    expect(await screen.findByText(/Consolidated Case Handover Summary/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Download Handover JSON/i }));
    await waitFor(() => {
      expect(screen.getByTestId("workflow-banner-ok")).toHaveTextContent(/\.json/i);
    });
    fireEvent.click(screen.getByRole("button", { name: /Download Handover PDF/i }));
    await waitFor(() => {
      expect(screen.getByTestId("workflow-banner-ok")).toHaveTextContent(/\.pdf/i);
      expect(createObjectUrlSpy).toHaveBeenCalledTimes(2);
    });

    // 6. Switching to restricted FIR-999 triggers 403 block
    fireEvent.change(screen.getByLabelText("Case Selector"), {
      target: { value: "FIR-999" },
    });
    await waitFor(() => {
      expect(screen.getByTestId("case-access-denied-alert")).toBeInTheDocument();
    });
  });

  it("allows Supervisor to manage team assignments, enforce readiness blockers, and approve closure with documented exception", async () => {
    // Generate frozen report & submit UNDER_REVIEW from Analyst before Supervisor mounts
    renderWorkflowAs("ANALYST");
    expect(await screen.findByTestId("workflow-lifecycle-badge")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("link", { name: /Reports & Export/i }));
    fireEvent.click(await screen.findByRole("button", { name: /Generate Frozen Report/i }));
    await waitFor(() => {
      expect(screen.getByTestId("report-provenance-badge")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("link", { name: /Case Workflow/i }));
    fireEvent.change(await screen.findByLabelText("Lifecycle Transition Reason"), {
      target: { value: "Ready for supervisor closure verification" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Submit for Supervisor Review/i }),
    );
    fireEvent.click(screen.getByRole("button", { name: /Confirm Transition/i }));
    await waitFor(() => {
      expect(screen.getByTestId("workflow-lifecycle-badge")).toHaveTextContent(
        /UNDER_REVIEW/i,
      );
    });

    // Unmount Analyst tree and mount fresh Supervisor-01 session
    cleanup();
    renderWorkflowAs("SUPERVISOR");
    await waitFor(() => {
      expect(screen.getByTestId("workflow-lifecycle-badge")).toHaveTextContent(
        /UNDER_REVIEW/i,
      );
    });

    // Team tab: add & remove assignment with auditable reason
    fireEvent.click(screen.getByRole("tab", { name: "Investigation Team" }));
    fireEvent.change(await screen.findByLabelText("Eligible Active User"), {
      target: { value: DEMO_SUPERVISOR.id },
    });
    fireEvent.change(screen.getByLabelText("Assignment Rationale"), {
      target: { value: "Supervisor oversight" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Case Assignment/i }));
    await waitFor(() => {
      expect(screen.getByText(/Supervisor oversight/i)).toBeInTheDocument();
    });

    // Supervisor Review tab: blocker prevents closure without documented exception justification
    fireEvent.click(screen.getByRole("tab", { name: "Supervisor Review" }));
    expect(await screen.findByTestId("closure-overridable-blockers")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Supervisor Closure Notes"), {
      target: { value: "Verified tasks, evidence reviews, and provenance chain." },
    });
    expect(
      screen.getByRole("button", { name: /Review & Confirm Decision/i }),
    ).toBeDisabled();

    // Documented exception unlocks review confirmation and persists justification
    fireEvent.click(screen.getByLabelText("Approve Closure With Readiness Exception"));
    fireEvent.change(screen.getByLabelText("Supervisor Exception Justification"), {
      target: {
        value:
          "Remaining fuzzy alias candidate deferred without affecting corroborated case closure.",
      },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Review & Confirm Decision/i }),
    );
    fireEvent.click(
      screen.getByRole("button", { name: /Confirm Supervisor Decision/i }),
    );
    await waitFor(() => {
      expect(screen.getByTestId("workflow-lifecycle-badge")).toHaveTextContent(
        /Lifecycle: CLOSED/i,
      );
    });
    expect(
      screen.getByText(
        /Remaining fuzzy alias candidate deferred without affecting corroborated case closure\./i,
      ),
    ).toBeInTheDocument();
  });
});
