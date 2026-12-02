# IntelliDeploy

AI-assisted DevOps automation and cloud reliability platform. Module 01 establishes the local Next.js, FastAPI, and PostgreSQL foundation; no production systems are connected.

## Prerequisites

- Node.js 20.9 or newer and npm
- Docker Desktop with Docker Compose

## Local setup

1. Copy `.env.example` to `.env` and change the local database password if needed.
2. Start PostgreSQL and the API: `docker compose up --build -d`.
3. In a separate terminal: `cd frontend`, `npm install`, then `npm run dev`.
4. Open <http://localhost:3000>. API health: <http://localhost:8000/api/health>; interactive API docs: <http://localhost:8000/docs>.

The health endpoint reports API status and a PostgreSQL connectivity check. Compose waits for PostgreSQL readiness before starting the API. The database is stored in a named Docker volume and exposed on port 5432 for local development.
