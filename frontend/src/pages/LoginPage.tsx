import { type FormEvent, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { AlertCircle, KeyRound, Lock, ShieldCheck, Terminal } from "lucide-react";

import { ApiClientError, login } from "@/api/client";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAuthStore } from "@/store/authStore";

export function LoginPage() {
  const demoUsername = import.meta.env.VITE_DEMO_USERNAME?.trim() || "Demo-Analyst";
  const demoPassword = import.meta.env.VITE_DEMO_PASSWORD ?? "";
  const navigate = useNavigate();
  const accessToken = useAuthStore((s) => s.accessToken);
  const user = useAuthStore((s) => s.user);
  const setSession = useAuthStore((s) => s.setSession);

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [errorStatus, setErrorStatus] = useState<number | null>(null);

  if (accessToken && user) {
    return <Navigate to="/workspace" replace />;
  }

  async function authenticate(targetUsername: string, targetPassword: string) {
    setSubmitting(true);
    setErrorMessage(null);
    setErrorStatus(null);

    try {
      const tokenRes = await login(targetUsername, targetPassword);
      setSession(tokenRes.access_token, tokenRes.user, tokenRes.expires_at);
      navigate("/workspace", { replace: true });
    } catch (err: unknown) {
      if (err instanceof ApiClientError) {
        setErrorStatus(err.status);
        if (err.status === 429) {
          setErrorMessage(
            "Too many authentication attempts. Login rate limiting is active; wait briefly and retry.",
          );
        } else {
          setErrorMessage(err.message);
        }
      } else {
        setErrorMessage(
          err instanceof Error ? err.message : "Authentication service unavailable.",
        );
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedUser = username.trim();
    if (!trimmedUser || !password) {
      setErrorMessage("Enter both username and password to authenticate.");
      setErrorStatus(null);
      return;
    }

    await authenticate(trimmedUser, password);
  }

  async function handleExploreDemo() {
    if (!demoPassword) {
      return;
    }
    setUsername(demoUsername);
    setPassword(demoPassword);
    await authenticate(demoUsername, demoPassword);
  }

  return (
    <main className="flex min-h-screen flex-col justify-between bg-background px-4 py-8 text-foreground sm:px-8">
      <div className="mx-auto flex w-full max-w-4xl items-center justify-between border-b border-border pb-4 text-xs">
        <div className="flex items-center gap-2.5">
          <span className="inline-block h-2.5 w-2.5 rounded-sm bg-accent" />
          <span className="font-semibold tracking-tight text-foreground">
            Nexus-CrimeNet 2.0
          </span>
          <span className="hidden text-foreground-secondary sm:inline">
            · Evidence-Grounded Network Intelligence Workstation
          </span>
        </div>
        <Badge variant="muted">Synthetic Environment</Badge>
      </div>

      <div className="mx-auto my-8 grid w-full max-w-4xl gap-8 md:grid-cols-12 md:items-start">
        <section className="space-y-4 md:col-span-5 md:pt-2">
          <div className="editorial-kicker">Authorized Session Entry</div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">
            Editorial Intelligence &amp; Case Dossier Workstation
          </h1>
          <p className="text-xs leading-relaxed text-foreground-secondary">
            Nexus-CrimeNet 2.0 separates cryptographically verifiable source records from
            network path heuristics and human review judgments. Authenticate with your
            assigned case role to inspect authorized investigations.
          </p>

          <div className="space-y-2.5 border-t border-border pt-4 text-[11px] text-foreground-secondary">
            <div className="flex items-start gap-2">
              <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-verified" />
              <span>
                Bearer JWT tokens stay strictly in process memory and are never written to{" "}
                <code>localStorage</code> or <code>sessionStorage</code>. Refreshing clears
                the active session.
              </span>
            </div>
            {import.meta.env.DEV && (
              <div className="flex items-start gap-2">
                <Terminal className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent" />
                <div className="min-w-0 space-y-1.5">
                  <p>
                    Seeded local-dev roles: <code>Analyst-007</code>,{" "}
                    <code>Supervisor-01</code>, <code>Admin-01</code>. Retrieve local
                    credentials cleanly via:
                  </p>
                  <pre className="overflow-x-auto rounded-sm border border-border bg-surface px-2.5 py-1.5 font-mono text-[10px] text-foreground">
                    python -m app.db.seed --show-dev-credentials
                  </pre>
                </div>
              </div>
            )}
          </div>
        </section>

        <section className="md:col-span-7">
          <div className="rounded-md border border-border-strong bg-surface p-6">
            <div className="border-b border-border pb-3">
              <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
                <Lock className="h-4 w-4 text-accent" />
                <span>Investigator Sign In</span>
              </div>
              <p className="mt-1 text-xs text-foreground-secondary">
                FastAPI JWT &amp; case-scoped RBAC authentication boundary.
              </p>
            </div>

            <div className="mt-4 space-y-4">
              {errorMessage && (
                <Alert variant="danger" className="flex items-start gap-2">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
                  <div className="space-y-0.5">
                    <div className="font-semibold">
                      {errorStatus === 429
                        ? "Rate Limit Exceeded (429)"
                        : errorStatus === 401
                          ? "Authentication Denied (401)"
                          : "Authentication Failed"}
                    </div>
                    <p>{errorMessage}</p>
                  </div>
                </Alert>
              )}

              <form onSubmit={handleSubmit} className="space-y-3.5" noValidate>
                <div className="space-y-1.5">
                  <label
                    htmlFor="login-username"
                    className="block text-xs font-medium text-foreground"
                  >
                    Username
                  </label>
                  <Input
                    id="login-username"
                    name="username"
                    type="text"
                    autoComplete="username"
                    placeholder="e.g. Analyst-007"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    disabled={submitting}
                    hasError={errorStatus === 401}
                  />
                </div>

                <div className="space-y-1.5">
                  <label
                    htmlFor="login-password"
                    className="block text-xs font-medium text-foreground"
                  >
                    Password
                  </label>
                  <Input
                    id="login-password"
                    name="password"
                    type="password"
                    autoComplete="current-password"
                    placeholder="Enter local dev or assigned password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    disabled={submitting}
                    hasError={errorStatus === 401}
                  />
                </div>

                <Button type="submit" className="w-full" size="lg" disabled={submitting}>
                  <KeyRound className="h-3.5 w-3.5" />
                  {submitting ? "Authenticating…" : "Sign In to Workspace"}
                </Button>
              </form>

              {demoPassword && (
                <div className="space-y-2.5 rounded-md border border-border bg-background/60 p-3.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-foreground">
                      Explore Public Recruiter Demo
                    </span>
                    <Badge variant="muted">Read-Only ANALYST · FIR-402</Badge>
                  </div>
                  <p className="text-[11px] text-foreground-secondary">
                    100% synthetic case data. Restricted to read-only inspection on{" "}
                    <code>FIR-402</code>; mutating and administrative actions are disabled.
                  </p>
                  <div className="grid gap-1.5 rounded-sm border border-border bg-surface px-2.5 py-2 font-mono text-[11px] sm:grid-cols-2">
                    <div>
                      <span className="text-foreground-secondary">Username: </span>
                      <code data-testid="demo-username">{demoUsername}</code>
                    </div>
                    <div>
                      <span className="text-foreground-secondary">Password: </span>
                      <code data-testid="demo-password">{demoPassword}</code>
                    </div>
                  </div>
                  <Button
                    type="button"
                    variant="secondary"
                    className="w-full"
                    size="lg"
                    disabled={submitting}
                    onClick={handleExploreDemo}
                    data-testid="explore-demo-button"
                  >
                    <ShieldCheck className="h-3.5 w-3.5" />
                    {submitting ? "Signing in to Demo…" : "Explore Demo"}
                  </Button>
                </div>
              )}
            </div>
          </div>
        </section>
      </div>

      <footer className="mx-auto flex w-full max-w-4xl flex-wrap items-center justify-between gap-2 border-t border-border pt-4 font-mono text-[10px] text-foreground-secondary">
        <span>Argon2id · Case-Scoped RBAC · SHA-256 Tamper-Evident Provenance</span>
        <span>Synthetic Dataset Inspection Only</span>
      </footer>
    </main>
  );
}
