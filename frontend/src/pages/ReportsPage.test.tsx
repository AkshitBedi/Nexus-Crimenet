import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "@/App";
import { useAuthStore } from "@/store/authStore";
import { useWorkspaceStore } from "@/store/workspaceStore";
import {
  DEMO_ANALYST,
  setMswPdfExportFailure,
} from "@/test/mswServer";

function renderReportsApp() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  useAuthStore
    .getState()
    .setSession("token-analyst", DEMO_ANALYST, "2026-12-31T23:59:59Z");
  useWorkspaceStore.getState().setActiveCaseCode("FIR-402");
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/workspace/reports"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Investigation Reports & Evidence Export Page", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    setMswPdfExportFailure(false);
  });

  it("shows empty state, generates a frozen report with preview & section tabs, and downloads PDF/JSON", async () => {
    const originalCreateObjectUrl = URL.createObjectURL;
    const originalRevokeObjectUrl = URL.revokeObjectURL;
    const createObjectUrlSpy = vi.fn().mockReturnValue("blob:mock-report-url");
    URL.createObjectURL = createObjectUrlSpy;
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    try {

    renderReportsApp();

    // Empty state before any report is created
    expect(await screen.findByTestId("reports-empty-state")).toBeInTheDocument();

    // Fill optional analyst notes and generate frozen snapshot
    fireEvent.change(screen.getByLabelText("Analyst Notes"), {
      target: { value: "Verify CDR/UPI overlap before hearing." },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Generate Frozen Report \(FIR-402\)/i }),
    );

    await waitFor(() => {
      expect(screen.getByTestId("report-provenance-badge")).toHaveTextContent(
        /Provenance: VERIFIED/i,
      );
    });
    expect(
      screen.getByText(/Verify CDR\/UPI overlap before hearing\./i, {
        selector: "p",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Observed Dated Relationships/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/NOT probabilities of criminality/i),
    ).toBeInTheDocument();

    // Section navigation filtering
    fireEvent.click(screen.getByRole("tab", { name: /F\. Evidence & Provenance/i }));
    expect(
      screen.getByText(/F\. Evidence Assessment & Provenance Verification/i),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/D\. Relationship Intelligence/i),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: /All Sections/i }));
    expect(screen.getByText(/D\. Relationship Intelligence/i)).toBeInTheDocument();

    // PDF & JSON export downloads
    fireEvent.click(screen.getByRole("button", { name: /Download JSON/i }));
    await waitFor(() => {
      expect(screen.getByTestId("report-export-success")).toHaveTextContent(/\.json/i);
    });

    fireEvent.click(screen.getByRole("button", { name: /Download PDF/i }));
    await waitFor(() => {
      expect(screen.getByTestId("report-export-success")).toHaveTextContent(/\.pdf/i);
    });
    expect(createObjectUrlSpy).toHaveBeenCalledTimes(2);
    } finally {
      URL.createObjectURL = originalCreateObjectUrl;
      URL.revokeObjectURL = originalRevokeObjectUrl;
    }
  });

  it("handles generation errors, export failures, role separation, and FIR-999 403 block", async () => {
    renderReportsApp();

    expect(await screen.findByTestId("reports-empty-state")).toBeInTheDocument();

    // Trigger backend 422 validation failure cleanly
    fireEvent.change(screen.getByLabelText("Analyst Notes"), {
      target: { value: "__FORCE_422__" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Generate Frozen Report \(FIR-402\)/i }),
    );
    await waitFor(() => {
      expect(screen.getByTestId("report-generate-error")).toHaveTextContent(
        /Simulated invalid report parameter/i,
      );
    });

    // Generate valid report then simulate PDF export failure (500)
    fireEvent.change(screen.getByLabelText("Analyst Notes"), {
      target: { value: "Normal notes" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Generate Frozen Report \(FIR-402\)/i }),
    );
    await waitFor(() => {
      expect(screen.getByTestId("report-provenance-badge")).toBeInTheDocument();
    });

    setMswPdfExportFailure(true);
    fireEvent.click(screen.getByRole("button", { name: /Download PDF/i }));
    await waitFor(() => {
      expect(screen.getByTestId("report-export-error")).toHaveTextContent(
        /Simulated PDF rendering failure/i,
      );
    });

    // Switch to unassigned restricted case FIR-999 -> clears workspace with HTTP 403
    fireEvent.change(screen.getByLabelText("Case Selector"), {
      target: { value: "FIR-999" },
    });
    await waitFor(() => {
      expect(screen.getByTestId("auth-status-badge")).toHaveTextContent(
        /Access Denied \(403\)/i,
      );
      expect(screen.getByTestId("case-access-denied-alert")).toBeInTheDocument();
    });
  });

  it("enforces separation-of-duties notice for ADMIN role on Reports page", async () => {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    useAuthStore.getState().setSession(
      "token-admin",
      {
        id: "admin-1",
        username: "Admin-01",
        full_name: "Admin-01 (System Admin)",
        role: "ADMIN",
        is_active: true,
        created_at: "2026-01-01T00:00:00Z",
      },
      "2026-12-31T23:59:59Z",
    );
    useWorkspaceStore.getState().setActiveCaseCode("FIR-402");

    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/workspace/reports"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(await screen.findByTestId("reports-role-restricted")).toBeInTheDocument();
  });
});
