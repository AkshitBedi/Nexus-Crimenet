import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import App from "@/App";
import { useAuthStore } from "@/store/authStore";
import { DEMO_ANALYST, DEMO_SUPERVISOR } from "@/test/mswServer";

function renderRouteAs(
  route = "/workspace/graph",
  role: "ANALYST" | "SUPERVISOR" = "ANALYST",
) {
  if (role === "SUPERVISOR") {
    useAuthStore
      .getState()
      .setSession("token-supervisor", DEMO_SUPERVISOR, "2026-12-31T23:59:59Z");
  } else {
    useAuthStore
      .getState()
      .setSession("token-analyst", DEMO_ANALYST, "2026-12-31T23:59:59Z");
  }

  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });

  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function selectTab(name: string) {
  const tab = screen.getByRole("tab", { name });
  fireEvent.mouseDown(tab, { button: 0, ctrlKey: false });
  fireEvent.click(tab);
}

describe("Nexus-CrimeNet Redesigned Investigation Screens", () => {
  it("loads Graph Workspace, filters by relation type, changes layout, and inspects metrics", async () => {
    renderRouteAs("/workspace/graph", "ANALYST");

    await waitFor(
      () => {
        expect(screen.getByText("Arjun Mehta")).toBeInTheDocument();
        expect(screen.getByTestId("cytoscape-stage")).toHaveAttribute("data-node-count", "3");
      },
      { timeout: 4000 },
    );

    fireEvent.change(screen.getByLabelText("Graph Layout"), {
      target: { value: "concentric" },
    });
    expect(screen.getByLabelText("Graph Layout")).toHaveValue("concentric");

    fireEvent.change(screen.getByLabelText("Filter relationship type"), {
      target: { value: "CDR_CALL" },
    });
    expect(screen.getByText("Arjun Mehta")).toBeInTheDocument();
    expect(screen.queryByText("Chandan Verma")).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Filter relationship type"), {
      target: { value: "ALL" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Arjun Mehta/i }));

    await waitFor(() => {
      expect(screen.getByText(/Incident Observations/i)).toBeInTheDocument();
    });
  });

  it("navigates to Case Overview and shows real API stats and Analyst 403 audit notice", async () => {
    renderRouteAs("/workspace/overview", "ANALYST");

    await waitFor(() => {
      expect(screen.getByText(/Persisted Entities/i)).toBeInTheDocument();
      expect(screen.getByText(/Dated Observations/i)).toBeInTheDocument();
      expect(
        screen.getByText(/Supervisor \/ Admin Scope Required \(403\)/i),
      ).toBeInTheDocument();
    });
  });

  it("runs Hidden-Link Discovery workbench and highlights path back on Network Graph", async () => {
    renderRouteAs("/workspace/discovery", "ANALYST");

    await waitFor(() => {
      expect(screen.getByLabelText("Discovery Source Entity")).toHaveTextContent(
        /Arjun Mehta/,
      );
    });

    fireEvent.change(screen.getByLabelText("Discovery Source Entity"), {
      target: { value: "ent-arjun" },
    });
    fireEvent.change(screen.getByLabelText("Discovery Target Entity"), {
      target: { value: "ent-chandan" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Run Path Analysis/i }));

    await waitFor(() => {
      expect(screen.getAllByText(/Path #1/i).length).toBeGreaterThan(0);
      expect(screen.getByText(/Restraint Policy Applied/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Highlight on Network Graph/i }));

    await waitFor(() => {
      expect(screen.getByTestId("cytoscape-stage")).toHaveAttribute(
        "data-highlighted-path",
        "ent-arjun->ent-bilal->ent-chandan",
      );
    });
  });

  it("separates Observed Evidence & Provenance from Pairwise Analytical Inference", async () => {
    renderRouteAs("/workspace/evidence", "ANALYST");

    await waitFor(() => {
      expect(screen.getByText(/Observed Evidence Registry/i)).toBeInTheDocument();
      expect(screen.getByText(/Linked Entities & Observations/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Verify Hash & Chain/i }));
    await waitFor(() => {
      expect(screen.getByTestId("provenance-status-badge")).toHaveTextContent("HASH_VERIFIED");
    });

    fireEvent.change(screen.getByLabelText("Evaluation Source Entity"), {
      target: { value: "ent-arjun" },
    });
    fireEvent.change(screen.getByLabelText("Evaluation Target Entity"), {
      target: { value: "ent-chandan" },
    });

    await waitFor(() => {
      expect(screen.getByText(/CAUTION_SINGLE_HOP_INTERMEDIARY/i)).toBeInTheDocument();
    });
  });

  it("displays Temporal Analysis deltas, community transitions, and continuity cautions", async () => {
    renderRouteAs("/workspace/temporal", "ANALYST");

    await waitFor(() => {
      expect(screen.getByText(/low_support_caution/i)).toBeInTheDocument();
      expect(screen.getByText(/Unconfirmed Identity Hypothesis/i)).toBeInTheDocument();
    });

    selectTab("Frequency Deltas (1)");
    expect(screen.getByText(/Bilal Khan ↔ Chandan Verma/i)).toBeInTheDocument();
  });

  it("enforces RBAC on Entity Resolution review page (Analyst 403 guardrail vs Supervisor update)", async () => {
    renderRouteAs("/workspace/resolution", "ANALYST");

    await waitFor(() => {
      expect(
        screen.getByText(/Human-in-the-Loop Entity Resolution Policy/i),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: /Confirm Separate/i }),
      ).toBeDisabled();
    });
  });

  it("allows Supervisor to review resolution candidates and read Audit logs on Graph Workspace", async () => {
    renderRouteAs("/workspace/graph", "SUPERVISOR");

    await waitFor(() => {
      expect(screen.getByText("Arjun Mehta")).toBeInTheDocument();
    });

    selectTab("Resolution");
    const confirmBtn = await screen.findByRole("button", { name: /Confirm Separate/i });
    fireEvent.click(confirmBtn);
    await waitFor(() => {
      expect(screen.getByText("CONFIRMED_SEPARATE")).toBeInTheDocument();
    });

    selectTab("Audit");
    await waitFor(() => {
      expect(screen.getByText("GRAPH_ANALYZE")).toBeInTheDocument();
    });
  });

  it("enforces HTTP 403 on FIR-999 across redesigned shell and clears workspace state", async () => {
    renderRouteAs("/workspace/overview", "ANALYST");

    await waitFor(() => {
      expect(screen.getByText(/Persisted Entities/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText("Case Selector"), {
      target: { value: "FIR-999" },
    });

    await waitFor(() => {
      expect(screen.getByTestId("case-access-denied-alert")).toHaveTextContent(
        /FIR-999/,
      );
      expect(screen.getByTestId("auth-status-badge")).toHaveTextContent("Access Denied (403)");
    });

    expect(screen.queryByText(/Persisted Entities/i)).not.toBeInTheDocument();
  });
});
