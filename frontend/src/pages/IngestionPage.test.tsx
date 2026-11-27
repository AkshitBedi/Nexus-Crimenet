import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import App from "@/App";
import { useAuthStore } from "@/store/authStore";
import { DEMO_ANALYST, DEMO_SUPERVISOR } from "@/test/mswServer";

function renderIngestionAs(role: "ANALYST" | "SUPERVISOR" = "ANALYST") {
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
      <MemoryRouter initialEntries={["/workspace/ingestion"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Synthetic Data Ingestion Workspace", () => {
  it("ingests FIR, CDR, UPI, and VEHICLE_ANPR samples and handles idempotent replay", async () => {
    renderIngestionAs("ANALYST");

    await waitFor(() => {
      expect(screen.getByLabelText("Ingestion Record Type")).toBeInTheDocument();
    });

    // Stage one record of each of the 4 supported synthetic types
    fireEvent.click(screen.getByRole("button", { name: /Add FIR Record to Batch/i }));

    fireEvent.change(screen.getByLabelText("Ingestion Record Type"), {
      target: { value: "CDR" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add CDR Record to Batch/i }));

    fireEvent.change(screen.getByLabelText("Ingestion Record Type"), {
      target: { value: "UPI" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add UPI Record to Batch/i }));

    fireEvent.change(screen.getByLabelText("Ingestion Record Type"), {
      target: { value: "VEHICLE_ANPR" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Add VEHICLE_ANPR Record to Batch/i }),
    );

    expect(screen.getByText(/2\. Staged Batch Preview \(4\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Submit 4 Record\(s\) to FIR-402/i }));

    await waitFor(() => {
      expect(screen.getByText(/3\. Ingestion Batch Summary/i)).toBeInTheDocument();
      expect(screen.getAllByText("INGESTED")).toHaveLength(4);
    });

    // Re-submit exact same batch -> idempotent replay!
    fireEvent.click(screen.getByRole("button", { name: /Submit 4 Record\(s\) to FIR-402/i }));

    await waitFor(() => {
      expect(screen.getAllByText("IDEMPOTENT_REPLAY")).toHaveLength(4);
    });
  });

  it("blocks invalid JSON and invalid record schemas on client, and reports backend 422 & 409 conflicts", async () => {
    renderIngestionAs("SUPERVISOR");

    // 1. Invalid JSON handling
    fireEvent.click(await screen.findByRole("button", { name: /JSON Upload \/ Editor/i }));
    fireEvent.change(screen.getByLabelText("Ingestion JSON Payload"), {
      target: { value: "{ broken json" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Parse & Stage JSON Batch/i }));
    expect(screen.getByText(/Invalid JSON syntax/i)).toBeInTheDocument();

    // 2. Client-side validation catches invalid CDR phone before submission
    fireEvent.change(screen.getByLabelText("Ingestion JSON Payload"), {
      target: {
        value: JSON.stringify({
          batch_label: "bad-batch",
          source_name: "synthetic_feed",
          records: [
            {
              source_type: "CDR",
              external_record_id: "BAD-CDR-1",
              source_agency: "Synthetic Telecom",
              occurred_at: "2026-04-15T12:00:00Z",
              caller_phone: "123",
              receiver_phone: "+91 98230 11223",
              duration_sec: -5,
            },
          ],
        }),
      },
    });
    fireEvent.click(screen.getByRole("button", { name: /Parse & Stage JSON Batch/i }));
    fireEvent.click(screen.getByRole("button", { name: /Submit 1 Record\(s\) to FIR-402/i }));

    expect(
      screen.getByText(/Client-Side Validation Blocked Submission/i),
    ).toBeInTheDocument();

    // 3. Bypass client check to verify backend 422 field-specific error reporting
    fireEvent.click(
      screen.getByLabelText(/Bypass client-side block to inspect server/i),
    );
    fireEvent.click(screen.getByRole("button", { name: /Submit 1 Record\(s\) to FIR-402/i }));

    await waitFor(() => {
      expect(screen.getByText(/Backend Rejected \(422/i)).toBeInTheDocument();
      expect(screen.getByText(/Invalid Indian mobile phone number format/i)).toBeInTheDocument();
    });

    // 4. Error recovery: submit valid CDR then conflict on altered payload (409)
    fireEvent.change(screen.getByLabelText("Ingestion JSON Payload"), {
      target: {
        value: JSON.stringify({
          batch_label: "valid-then-conflict",
          source_name: "synthetic_feed",
          records: [
            {
              source_type: "CDR",
              external_record_id: "SYN-CONFLICT-01",
              source_agency: "Synthetic Telecom",
              occurred_at: "2026-04-15T12:00:00Z",
              caller_phone: "+91 98720 54999",
              receiver_phone: "+91 98230 11223",
              duration_sec: 90,
            },
          ],
        }),
      },
    });
    fireEvent.click(screen.getByRole("button", { name: /Parse & Stage JSON Batch/i }));
    fireEvent.click(screen.getByRole("button", { name: /Submit 1 Record\(s\) to FIR-402/i }));

    await waitFor(() => {
      expect(screen.getByText(/3\. Ingestion Batch Summary/i)).toBeInTheDocument();
    });

    // Alter duration_sec with same external_record_id -> 409 Conflict!
    fireEvent.change(screen.getByLabelText("Ingestion JSON Payload"), {
      target: {
        value: JSON.stringify({
          batch_label: "conflict-replay",
          source_name: "synthetic_feed",
          records: [
            {
              source_type: "CDR",
              external_record_id: "SYN-CONFLICT-01",
              source_agency: "Synthetic Telecom",
              occurred_at: "2026-04-15T12:00:00Z",
              caller_phone: "+91 98720 54999",
              receiver_phone: "+91 98230 11223",
              duration_sec: 999,
            },
          ],
        }),
      },
    });
    fireEvent.click(screen.getByRole("button", { name: /Parse & Stage JSON Batch/i }));
    fireEvent.click(screen.getByRole("button", { name: /Submit 1 Record\(s\) to FIR-402/i }));

    await waitFor(() => {
      expect(screen.getByText(/Backend Rejected \(409/i)).toBeInTheDocument();
      expect(screen.getByText(/Atomic transaction rolled back/i)).toBeInTheDocument();
    });
  });

  it("blocks unauthorized case FIR-999 ingestion with HTTP 403", async () => {
    renderIngestionAs("ANALYST");

    await waitFor(() => {
      expect(screen.getByLabelText("Ingestion Record Type")).toBeInTheDocument();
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
  });
});
