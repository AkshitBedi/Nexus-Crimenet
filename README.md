# Nexus-CrimeNet 2.0

An **evidence-grounded network intelligence platform** built as a modular monolith with FastAPI, PostgreSQL 16, SQLAlchemy 2, Alembic, NetworkX, and a React + TypeScript + Cytoscape.js investigation workspace.

> **Synthetic Data Disclaimer**: All demonstration datasets, case identifiers (`FIR-402`, `FIR-999`), phone numbers, UPI accounts, vehicles, and entity records are **100% synthetic**. No real law-enforcement, telecom, or financial data is included.

---

## Core Architecture

- **Backend (`backend/`)**: FastAPI, SQLAlchemy 2 (`JSONB` on PostgreSQL, `JSON` variant on SQLite), Alembic, Argon2id (`argon2-cffi`), PyJWT, NetworkX, scikit-learn (experimental synthetic evaluation only).
- **Database**: PostgreSQL 16 with explicit foreign keys, case-consistency composite FKs, unique/check constraints, and indexes.
- **Provenance**: PostgreSQL-backed SHA-256 hash chain (`ProvenanceBlock`) using transaction-scoped advisory locks (`pg_advisory_xact_lock`) for concurrent serialization. *(Tamper-evident database provenance; not distributed blockchain consensus or absolute immutability.)*
- **Frontend (`frontend/`)**: React 18, TypeScript, Vite, Tailwind CSS, shadcn/ui + Radix Primitives, TanStack Query, Zustand (strictly in-memory JWT token storage), Cytoscape.js.

---

## Environment Configuration

Copy `.env.example` to `.env` before starting Docker or local servers:

```bash
cp .env.example .env
```

Key runtime variables:
- `ENVIRONMENT`: `development` | `test` | `production`
- `DATABASE_URL`: PostgreSQL 16 SQLAlchemy URL (e.g., `postgresql+psycopg://<user>:<password>@localhost:5432/nexus_crimenet`)
- `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT_SECONDS`, `DB_POOL_RECYCLE_SECONDS`: PostgreSQL connection pool tuning
- `JWT_SECRET_KEY`: Signing key (in `production`, startup validation rejects default placeholder values or secrets shorter than 32 characters)
- `CORS_ORIGINS`: JSON array of allowed origins (wildcard `*` is rejected in `production` when credentials are enabled)
- `SEED_ANALYST_PASSWORD`, `SEED_SUPERVISOR_PASSWORD`, `SEED_ADMIN_PASSWORD`: Optional synthetic seeder passwords; omitted in dev to generate ephemeral local passwords stored in gitignored `backend/.dev-credentials.json`

Never commit real secrets, `.env`, or `.dev-credentials.json` to version control.

---

## Local Docker Compose Startup

Build and launch PostgreSQL 16 (`localhost:5432`), FastAPI (`localhost:8000`), and Vite frontend (`localhost:5173`):

```powershell
docker compose up --build
```

Apply Alembic migrations (automatically executed by the backend container command, or manually) and seed synthetic demo accounts (`Analyst-007`, `Supervisor-01`, `Admin-01`) and cases (`FIR-402`, `FIR-999`):

```powershell
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.db.seed
docker compose exec backend python -m app.db.seed --show-dev-credentials
```

---

## Database Migrations & Isolated Test Database Setup

### Running Migrations Manually

```powershell
cd backend
..\.venv\Scripts\python.exe -m alembic upgrade head
```

### Dedicated PostgreSQL 16 Integration Test Database

PostgreSQL integration tests **never** run against the development database (`nexus_crimenet`). The test harness in [tests/postgres/conftest.py](file:///c:/Users/akshi/OneDrive/Documents/Desktop/SIH-antigravity/backend/tests/postgres/conftest.py) enforces a safety check requiring a dedicated `*_test` or `*_ci` database (defaulting to `nexus_crimenet_test`) and refuses execution if `nexus_crimenet` is targeted.

---

## Health & Readiness Endpoints

- `GET /api/v1/health`: Returns service metadata (`status`, `version`, `environment`) and live database connectivity (`database.connected`). Returns `HTTP 503` if the database probe fails. (In `production`, raw driver errors are omitted from `database.detail`.)
- `GET /api/v1/ready`: Readiness probe verifying PostgreSQL connectivity (`SELECT 1`), returning `HTTP 200` when ready or `HTTP 503` when degraded.

---

## Automated Testing Commands

### Backend Lint

```powershell
cd backend
..\.venv\Scripts\python.exe -m ruff check .
```

### Fast Unit & SQLite API Tests

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -m "not postgres"
```

### PostgreSQL 16 Integration Tests (isolated `nexus_crimenet_test` DB)

```powershell
cd backend
$env:REQUIRE_POSTGRES_TESTS="1"
# Optional if using custom credentials/host:
# $env:POSTGRES_TEST_URL="postgresql+psycopg://<user>:<password>@localhost:5432/nexus_crimenet_test"
..\.venv\Scripts\python.exe -m pytest -m postgres
```

### Frontend Verification

```powershell
cd frontend
npm run lint
npm run typecheck
npm test
npm run build
```

---

## Troubleshooting

- **Docker build `npm error ECONNRESET` or oversized context**: Both [frontend/Dockerfile](file:///c:/Users/akshi/OneDrive/Documents/Desktop/SIH-antigravity/frontend/Dockerfile) and [frontend/.dockerignore](file:///c:/Users/akshi/OneDrive/Documents/Desktop/SIH-antigravity/frontend/.dockerignore) use `npm ci`, bounded socket concurrency (`maxsockets=4`), retry/timeout flags, and exclude `node_modules/` and build/test artifacts. Rebuild with `docker compose build --no-cache`.
- **`Connection refused` on PostgreSQL tests**: Confirm PostgreSQL 16 is listening on `127.0.0.1:5432` (`docker compose up -d db`) and verify `POSTGRES_TEST_URL` credentials match your PostgreSQL instance.
- **`Refusing to run destructive PostgreSQL tests against database 'nexus_crimenet'`**: Ensure `POSTGRES_TEST_URL` (or `DATABASE_URL`) targets a database ending in `_test` or `_ci` so seeded dev data and volumes stay untouched.
- **PowerShell command chaining**: Windows PowerShell 5.1 does not support `&&`; separate sequential commands with `;` or newlines.

---

## Known Limitations

- **Process-local login rate limiter**: `LoginRateLimiter` tracks sliding-window attempts in memory per Python process with bounded eviction (`max_tracked_keys=10000`). Multi-worker or multi-replica deployments do not share rate-limit state across processes.
- **Client IP detection behind proxies**: `request.client.host` reflects the immediate peer unless trusted reverse-proxy header forwarding is explicitly configured.
- **In-memory frontend JWT state**: Tokens are intentionally excluded from `localStorage`/`sessionStorage`; browser reload requires re-authentication.
- **Database-backed provenance**: Provenance checks detect hash mismatches and missing/reordered rows relative to PostgreSQL tables; they rely on PostgreSQL integrity rather than external immutable consensus.
- **Heuristic & experimental analytics**: Path discovery and evidence evaluation compute deterministic heuristic ranking scores (not criminal probabilities). The synthetic logistic-regression endpoint (`/analysis/experimental-ml`) is strictly isolated from live scoring.
