# IntelliDeploy

AI-assisted DevOps automation and cloud reliability platform.

## Prerequisites

- Node.js 20.9 or newer and npm
- Python 3.12+ (for local backend development and tests)
- Docker Desktop with Docker Compose

## Local setup

1. Copy `.env.example` to `.env` and set strong random values for `SESSION_SECRET` and `GITHUB_WEBHOOK_SECRET`. Keep `.env` private; it is ignored by Git.
   - Leave `COOKIE_SECURE=false` for local HTTP development (`http://localhost:3000`).
   - In production (`APP_ENV=production`), `SESSION_SECRET` (at least 32 characters), `CORS_ORIGINS`, and `COOKIE_SECURE=true` are strictly required at startup.
2. Start PostgreSQL and the API:
   ```bash
   docker compose up --build -d
   ```
   On startup, the API runs Alembic database migrations (`alembic upgrade head`). If an existing pre-Alembic database volume (`users`, `projects`, `repositories`, `webhook_events`) is detected, it automatically stamps the baseline `0001_initial_schema` revision and upgrades cleanly without losing existing data.
3. Start the Next.js dashboard in a separate terminal:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
4. Open <http://localhost:3000>. API health: <http://localhost:8000/api/health>; OpenAPI docs: <http://localhost:8000/docs>.

## Implemented Modules

- **Authentication & Security**: Signed HTTP-only session cookies backed by `user_sessions` (with server-side revocation on logout), CSRF token + Origin verification, sliding-window rate limiting and lockout on auth endpoints, and `audit_logs`.
- **Projects & Repositories**: Owner-scoped CRUD (`GET` with pagination, `POST`, `PATCH`, `DELETE`), project `health_url` validation, GitHub repository `owner/repo` and HTTPS URL normalization, and conflict detection (`409`).
- **GitHub Webhooks & Dashboard Activity**: `POST /api/webhooks/github` verifies `X-Hub-Signature-256` on raw bytes, guarantees delivery idempotency by `X-GitHub-Delivery`, maps `ping`, `push`, `pull_request`, `workflow_run`, `deployment`, `deployment_status`, and `issues` events into readable activity entries, and surfaces them in **Overview** and **Projects**. See [docs/GITHUB_WEBHOOK_SETUP.md](docs/GITHUB_WEBHOOK_SETUP.md).
- **CI/CD Pipelines & Deployments**: Track pipelines, queue and retry run records, and record deployments and rollbacks. Executing those actions in GitHub Actions or a cloud provider requires a runner integration.
- **Live Monitoring & Health Probes**: Execute live HTTP health probes against explicitly configured project `health_url` endpoints, ingest telemetry metrics, and evaluate threshold alerts.
- **AI Intelligence Engine**: Scikit-learn `IsolationForest` anomaly detection, linear-trend failure prediction, and a grounded DevOps troubleshooting assistant backed strictly by recorded platform state.
- **Self-Healing, Security, Incidents & Cost Estimates**: Policy evaluation and recovery records (cooldowns, retry limits, approval gates), Trivy JSON import and config checks, incident tracking, and estimated costs.

## Docker inventory

Use **Operations → Docker** to sign in to Docker Hub, import public repositories, or pair a local Docker Engine. See the [Docker connection guide](docs/DOCKER.md).

## Production deployment

Deploy from the repository root using [Vercel Services](https://vercel.com/docs/services). The root `vercel.json` routes `/api/*` to FastAPI and serves the Next.js dashboard on the same HTTPS domain. See the [Vercel deployment guide](docs/VERCEL_DEPLOYMENT.md) for PostgreSQL, environment variables, migrations, and release checks.

## Verification

Backend unit & integration tests (isolated SQLite + Alembic migration tests):
```bash
cd backend
.venv\Scripts\python.exe -m pytest -v
```

Frontend lint & production build:
```bash
cd frontend
npm run lint
npm run build
```
