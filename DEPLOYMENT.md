# Nexus-CrimeNet 2.0 — Production Deployment Guide

> **Synthetic Data Disclaimer**: The built-in seeder (`python -m app.db.seed`) populates 100% synthetic demonstration cases (`FIR-402` and `FIR-999`) and role accounts (`Analyst-007`, `Supervisor-01`, `Admin-01`). Never commit real secrets or `.dev-credentials.json`.

---

## 1. Required Environment Variables

### Backend (FastAPI / Alembic)
| Variable | Required | Description | Example / Notes |
|---|---|---|---|
| `ENVIRONMENT` | Yes | Runtime mode | `production` |
| `DATABASE_URL` | Yes | PostgreSQL 16 connection string (`postgres://`, `postgresql://`, or `postgresql+psycopg://` — normalized automatically to `postgresql+psycopg://`) | `postgresql://user:pass@host:5432/nexus_crimenet?sslmode=require` |
| `JWT_SECRET_KEY` | Yes | HS256 signing secret (>= 32 chars; default dev value rejected in `production`) | Generate with `openssl rand -hex 32` |
| `CORS_ORIGINS` | Yes | JSON array of allowed frontend origins (wildcard `*` and empty list rejected in `production`) | `["https://nexus-crimenet.vercel.app"]` |
| `LOG_LEVEL` | No | Logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) | `INFO` |
| `SQL_ECHO` | No | Must be `false` in `production` | `false` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | No | JWT lifetime in minutes (`1..1440`) | `60` |
| `RATE_LIMIT_ENABLED` | No | Enable login rate limiter | `true` |
| `LOGIN_RATE_LIMIT_ATTEMPTS` | No | Max failed login attempts per window | `5` |
| `LOGIN_RATE_LIMIT_WINDOW_SECONDS` | No | Rate-limit window in seconds | `60` |
| `DB_POOL_SIZE` | No | SQLAlchemy pool size | `10` |
| `DB_MAX_OVERFLOW` | No | SQLAlchemy overflow connections | `20` |
| `DB_POOL_TIMEOUT_SECONDS` | No | Pool checkout timeout | `30` |
| `DB_POOL_RECYCLE_SECONDS` | No | Connection recycle interval | `1800` |
| `SEED_ANALYST_PASSWORD` | For Prod Seed | Password for seeded `Analyst-007` demo account (never committed) | Set via secret manager |
| `SEED_SUPERVISOR_PASSWORD` | For Prod Seed | Password for seeded `Supervisor-01` demo account (never committed) | Set via secret manager |
| `SEED_ADMIN_PASSWORD` | For Prod Seed | Password for seeded `Admin-01` demo account (never committed) | Set via secret manager |
| `SEED_DEMO_PASSWORD` | For Public Demo | Password for read-only `Demo-Analyst` account (`--demo-only`, scoped to `FIR-402`) | Set via secret manager |

### Frontend (Vite / Vercel)
| Variable | Required | Description | Example |
|---|---|---|---|
| `VITE_API_BASE_URL` | Yes | Build-time FastAPI base URL (must include `/api/v1`) | `/api/v1` (Vercel same-origin) |
| `VITE_DEMO_USERNAME` | No | Public demo username shown in the "Explore Demo" login card | `Demo-Analyst` |
| `VITE_DEMO_PASSWORD` | No | When set, enables the visible "Explore Demo" one-click login card | Set in Vercel Env Vars |

---

## 2. Recommended Production Hosting Architecture

1. **Frontend — Vercel**
   - Connect the repository with **Root Directory** set to `frontend`.
   - Build command: `npm run build` | Output directory: `dist` (configured in `frontend/vercel.json` with SPA fallback rewrites and security headers).
   - Set `VITE_API_BASE_URL` in Vercel Environment Variables (Production + Preview) to your hosted FastAPI URL ending in `/api/v1`, then redeploy so Vite bakes it into the bundle.

2. **Backend — Hosted FastAPI (Render, Railway, or Fly.io)**
   - Build from `backend/Dockerfile` (runs as non-root `appuser`, executes `alembic upgrade head`, and starts `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}`).
   - Configure health check path: `/api/v1/ready` (or `/api/v1/health`).
   - Set `ENVIRONMENT=production`, `DATABASE_URL`, `JWT_SECRET_KEY`, and `CORS_ORIGINS=["https://<your-vercel-domain>.vercel.app"]` in the platform's secret manager.

3. **Database — Managed PostgreSQL 16 (Neon, AWS RDS, Supabase, or Render Postgres)**
   - Provision PostgreSQL 16 with TLS enabled (`?sslmode=require` in `DATABASE_URL`).
   - Run migrations automatically on container boot (`alembic upgrade head`) or as a release job before traffic cutover.

---

## 3. Exact Deployment & Verification Commands

### A. Docker Compose (Production-Style Local Verification)
```powershell
# 1. Create local .env from template and set strong secrets
Copy-Item .env.example .env

# 2. Validate compose configuration
docker compose config -q

# 3. Build production images (Nginx SPA frontend + FastAPI backend + PostgreSQL 16) and start
docker compose up -d --build

# 4. Verify health & readiness
curl http://localhost:8000/api/v1/health
curl http://localhost:8000/api/v1/ready
```

### B. Database Migrations & Safe Synthetic Demo Seeding
```powershell
# Apply schema migrations
cd backend
..\.venv\Scripts\python.exe -m alembic upgrade head

# Seed synthetic FIR-402 & FIR-999 demo dataset (in ENVIRONMENT=production, export
# SEED_ANALYST_PASSWORD, SEED_SUPERVISOR_PASSWORD, and SEED_ADMIN_PASSWORD first)
..\.venv\Scripts\python.exe -m app.db.seed

# Or provision ONLY the public read-only Demo-Analyst account + FIR-402 (never creates ADMIN/SUPERVISOR)
$env:SEED_DEMO_PASSWORD = "<public-demo-password>"
..\.venv\Scripts\python.exe -m app.db.seed --demo-only
```

### C. Standalone Production Build Verification
```powershell
# Frontend
cd frontend
npm ci
npm run typecheck
npm run lint
npm run build
npm test

# Backend
cd ..\backend
..\.venv\Scripts\ruff.exe check .
..\.venv\Scripts\pytest.exe -m "not postgres"
$env:REQUIRE_POSTGRES_TESTS = "1"
..\.venv\Scripts\pytest.exe -m postgres
```
