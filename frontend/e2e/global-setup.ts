import { execFileSync, spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const DEFAULT_TEST_DB_URL =
  "postgresql+psycopg://nexus:nexus_dev_password_change_me@127.0.0.1:5432/nexus_crimenet_test";

function resolvePythonExecutable(repoRoot: string): string {
  const candidates = [
    path.join(repoRoot, ".venv", "Scripts", "python.exe"),
    path.join(repoRoot, ".venv", "bin", "python"),
  ];
  for (const candidate of candidates) {
    if (fs.existsSync(candidate)) {
      return candidate;
    }
  }
  return process.platform === "win32" ? "python" : "python3";
}

function buildDsnPair(sqlalchemyUrl: string): {
  dbName: string;
  psycopgTestDsn: string;
  psycopgAdminDsn: string;
} {
  const normalized = sqlalchemyUrl.replace("postgresql+psycopg://", "postgresql://");
  const parsed = new URL(normalized);
  const dbName = parsed.pathname.replace(/^\//, "");
  if (!dbName || dbName === "nexus_crimenet" || !dbName.endsWith("_test")) {
    throw new Error(
      `Refusing E2E run against non-isolated database '${dbName || "(empty)"}'. E2E_DATABASE_URL must target an isolated '*_test' database (never 'nexus_crimenet').`,
    );
  }
  const adminUrl = new URL(parsed.toString());
  adminUrl.pathname = "/postgres";
  return {
    dbName,
    psycopgTestDsn: parsed.toString(),
    psycopgAdminDsn: adminUrl.toString(),
  };
}

function runPythonDbAction(
  pythonExe: string,
  backendDir: string,
  action: "prepare-test" | "reset-test",
  dsnPair: { dbName: string; psycopgTestDsn: string; psycopgAdminDsn: string },
): void {
  const script = [
    "import os, psycopg",
    "action = os.environ['E2E_DB_ACTION']",
    "db_name = os.environ['E2E_DB_NAME']",
    "admin_dsn = os.environ['E2E_ADMIN_DSN']",
    "test_dsn = os.environ['E2E_TEST_DSN']",
    "if action == 'prepare-test':",
    "    with psycopg.connect(admin_dsn, autocommit=True) as conn:",
    "        with conn.cursor() as cur:",
    "            cur.execute('SELECT 1 FROM pg_database WHERE datname = %s', (db_name,))",
    "            if not cur.fetchone():",
    "                cur.execute(f'CREATE DATABASE \"{db_name}\"')",
    "with psycopg.connect(test_dsn, autocommit=True) as conn:",
    "    with conn.cursor() as cur:",
    "        cur.execute('DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;')",
  ].join("\n");

  execFileSync(pythonExe, ["-c", script], {
    cwd: backendDir,
    env: {
      ...process.env,
      E2E_DB_ACTION: action,
      E2E_DB_NAME: dsnPair.dbName,
      E2E_ADMIN_DSN: dsnPair.psycopgAdminDsn,
      E2E_TEST_DSN: dsnPair.psycopgTestDsn,
    },
    stdio: "pipe",
  });
}

async function waitForHttpReady(
  url: string,
  proc: ChildProcess,
  label: string,
  logPath: string,
): Promise<void> {
  const deadline = Date.now() + 30_000;
  while (Date.now() < deadline) {
    if (proc.exitCode !== null) {
      const logTail = fs.existsSync(logPath)
        ? fs.readFileSync(logPath, "utf-8").slice(-1500)
        : "";
      throw new Error(
        `${label} exited early with code ${proc.exitCode}.\n${logTail}`,
      );
    }
    try {
      const res = await fetch(url);
      if (res.ok) {
        return;
      }
    } catch {
      // Service still binding
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  const logTail = fs.existsSync(logPath)
    ? fs.readFileSync(logPath, "utf-8").slice(-1500)
    : "";
  throw new Error(`${label} did not become ready at ${url} within 30s.\n${logTail}`);
}

function terminateProcessTree(proc: ChildProcess | null): void {
  if (!proc || proc.pid === undefined || proc.exitCode !== null) {
    return;
  }
  try {
    if (process.platform === "win32") {
      execFileSync("taskkill", ["/PID", String(proc.pid), "/T", "/F"], {
        stdio: "ignore",
      });
    } else {
      proc.kill("SIGKILL");
    }
  } catch {
    // Process already stopped
  }
}

export default async function globalSetup() {
  if (process.env.E2E_EXTERNAL === "1") {
    return async () => {};
  }

  const frontendDir = path.resolve(process.cwd());
  const repoRoot = path.resolve(frontendDir, "..");
  const backendDir = path.join(repoRoot, "backend");
  const pythonExe = resolvePythonExecutable(repoRoot);

  const testDbUrl = process.env.E2E_DATABASE_URL ?? DEFAULT_TEST_DB_URL;
  const dsnPair = buildDsnPair(testDbUrl);

  const backendPort = process.env.E2E_BACKEND_PORT ?? "8011";
  const frontendPort = process.env.E2E_FRONTEND_PORT ?? "5179";

  const analystPassword = process.env.E2E_ANALYST_PASSWORD ?? "e2e-analyst-password";
  const supervisorPassword =
    process.env.E2E_SUPERVISOR_PASSWORD ?? "e2e-supervisor-password";
  const adminPassword = process.env.E2E_ADMIN_PASSWORD ?? "e2e-admin-password";

  const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-e2e-"));
  const credsPath = path.join(tempDir, "e2e-dev-credentials.json");
  const uvLogPath = path.join(tempDir, "uvicorn-e2e.log");
  const viteLogPath = path.join(tempDir, "vite-e2e.log");

  const backendEnv: NodeJS.ProcessEnv = {
    ...process.env,
    DATABASE_URL: testDbUrl,
    ENVIRONMENT: "development",
    CORS_ORIGINS: JSON.stringify([
      `http://127.0.0.1:${frontendPort}`,
      `http://localhost:${frontendPort}`,
    ]),
    SEED_ANALYST_PASSWORD: analystPassword,
    SEED_SUPERVISOR_PASSWORD: supervisorPassword,
    SEED_ADMIN_PASSWORD: adminPassword,
    DEV_CREDENTIALS_FILE: credsPath,
  };

  let uvProc: ChildProcess | null = null;
  let viteProc: ChildProcess | null = null;

  try {
    runPythonDbAction(pythonExe, backendDir, "prepare-test", dsnPair);

    execFileSync(pythonExe, ["-m", "alembic", "upgrade", "head"], {
      cwd: backendDir,
      env: backendEnv,
      stdio: "pipe",
    });

    execFileSync(pythonExe, ["-m", "app.db.seed", "--reset-passwords"], {
      cwd: backendDir,
      env: backendEnv,
      stdio: "pipe",
    });

    const uvOut = fs.openSync(uvLogPath, "w");
    uvProc = spawn(
      pythonExe,
      ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", backendPort],
      {
        cwd: backendDir,
        env: backendEnv,
        stdio: ["ignore", uvOut, uvOut],
        windowsHide: true,
      },
    );
    fs.closeSync(uvOut);

    const viteOut = fs.openSync(viteLogPath, "w");
    viteProc = spawn(
      process.execPath,
      [
        path.join(frontendDir, "node_modules", "vite", "bin", "vite.js"),
        "--host",
        "127.0.0.1",
        "--port",
        frontendPort,
        "--strictPort",
      ],
      {
        cwd: frontendDir,
        env: {
          ...process.env,
          VITE_API_BASE_URL: `http://127.0.0.1:${backendPort}/api/v1`,
        },
        stdio: ["ignore", viteOut, viteOut],
        windowsHide: true,
      },
    );
    fs.closeSync(viteOut);

    await waitForHttpReady(
      `http://127.0.0.1:${backendPort}/api/v1/health`,
      uvProc,
      "Isolated E2E FastAPI backend",
      uvLogPath,
    );
    await waitForHttpReady(
      `http://127.0.0.1:${frontendPort}/`,
      viteProc,
      "Isolated E2E Vite frontend",
      viteLogPath,
    );
  } catch (err) {
    terminateProcessTree(viteProc);
    terminateProcessTree(uvProc);
    try {
      runPythonDbAction(pythonExe, backendDir, "reset-test", dsnPair);
    } catch {
      // Best-effort cleanup
    }
    throw err;
  }

  return async () => {
    terminateProcessTree(viteProc);
    terminateProcessTree(uvProc);
    try {
      runPythonDbAction(pythonExe, backendDir, "reset-test", dsnPair);
    } finally {
      try {
        fs.rmSync(tempDir, { recursive: true, force: true });
      } catch {
        // Ignore temp dir removal errors
      }
    }
  };
}
