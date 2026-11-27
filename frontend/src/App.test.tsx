import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import App from "@/App";
import { useAuthStore } from "@/store/authStore";
import { DEMO_ANALYST, server } from "@/test/mswServer";

function renderApp(initialRoute = "/workspace") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initialRoute]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Authentication and lazy route session boundaries", () => {
  it("redirects unauthenticated users to /login", async () => {
    renderApp("/workspace");
    await waitFor(() => {
      expect(screen.getByText(/Investigator Sign In/i)).toBeInTheDocument();
    });
  });

  it("handles 401 and 429 errors without polluting storage", async () => {
    renderApp("/login");

    const usernameInput = await screen.findByLabelText("Username");
    fireEvent.change(usernameInput, { target: { value: "Analyst-007" } });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "wrong" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sign In to Workspace/i }));

    await waitFor(() => {
      expect(screen.getByText(/Authentication Denied \(401\)/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText("Username"), {
      target: { value: "locked-user" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sign In to Workspace/i }));

    await waitFor(() => {
      expect(screen.getByText(/Rate Limit Exceeded \(429\)/i)).toBeInTheDocument();
    });
  });

  it("authenticates, navigates across lazy routes preserving auth state, and logs out cleanly", async () => {
    renderApp("/login");

    const usernameInput = await screen.findByLabelText("Username");
    fireEvent.change(usernameInput, { target: { value: "Analyst-007" } });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "valid-pass" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sign In to Workspace/i }));

    await waitFor(
      () => {
        expect(screen.getByRole("button", { name: /Sign Out/i })).toBeInTheDocument();
        expect(screen.getByTestId("cytoscape-stage")).toBeInTheDocument();
      },
      { timeout: 5000 },
    );

    // Navigate across lazy-loaded routes while keeping in-memory auth intact
    fireEvent.click(screen.getByRole("link", { name: /Data Ingestion/i }));
    await waitFor(() => {
      expect(screen.getByText(/1\. Prepare Synthetic Ingestion Batch/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("link", { name: /Reports & Export/i }));
    await waitFor(() => {
      expect(screen.getByText(/1\. Generate Frozen Report/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("link", { name: /Case Workflow/i }));
    await waitFor(() => {
      expect(screen.getByTestId("workflow-lifecycle-badge")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("link", { name: /Case Overview/i }));
    await waitFor(() => {
      expect(screen.getByText(/Persisted Entities/i)).toBeInTheDocument();
    });

    expect(useAuthStore.getState().accessToken).toBe("token-analyst");
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);

    fireEvent.click(screen.getByRole("button", { name: /Sign Out/i }));

    await waitFor(() => {
      expect(screen.getByText(/Investigator Sign In/i)).toBeInTheDocument();
    });
    expect(useAuthStore.getState().accessToken).toBeNull();
  });

  it("displays public demo credentials and logs in with one click via Explore Demo", async () => {
    vi.stubEnv("VITE_DEMO_USERNAME", "Demo-Analyst");
    vi.stubEnv("VITE_DEMO_PASSWORD", "DemoRecruiterPass!2026");

    server.use(
      http.post("/api/v1/auth/login", async ({ request }) => {
        const body = (await request.json()) as { username: string; password: string };
        if (body.username === "Demo-Analyst" && body.password === "DemoRecruiterPass!2026") {
          return HttpResponse.json({
            access_token: "token-demo-analyst",
            token_type: "bearer",
            expires_at: "2026-12-31T23:59:59Z",
            user: { ...DEMO_ANALYST, username: "Demo-Analyst" },
          });
        }
        return HttpResponse.json({ error: { code: "INVALID", message: "Invalid" } }, { status: 401 });
      }),
    );

    try {
      renderApp("/login");
      expect(await screen.findByTestId("demo-username")).toHaveTextContent("Demo-Analyst");
      expect(screen.getByTestId("demo-password")).toHaveTextContent("DemoRecruiterPass!2026");

      fireEvent.click(screen.getByTestId("explore-demo-button"));

      await waitFor(() => {
        expect(screen.getByTestId("cytoscape-stage")).toBeInTheDocument();
      });
      expect(useAuthStore.getState().accessToken).toBe("token-demo-analyst");
    } finally {
      vi.unstubAllEnvs();
    }
  });
});
