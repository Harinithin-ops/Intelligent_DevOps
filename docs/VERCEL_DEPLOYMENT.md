# Deploy IntelliDeploy to Vercel

## Set up the project

1. Import [Intelligent_DevOps](https://github.com/Harinithin-ops/Intelligent_DevOps) into Vercel or link the checkout with the current Vercel CLI. Leave the Root Directory at the repository root and use the service settings in [vercel.json](../vercel.json). Keep **Automatically expose System Environment Variables** enabled so the dashboard uses the deployment's own `/api` routes.
2. Connect a managed PostgreSQL database, for example [Neon through the Vercel Marketplace](https://vercel.com/marketplace/neon). Record the production dashboard domain and add these production environment variables in Vercel.

   | Variable | Production value |
   | --- | --- |
   | `APP_ENV` | `production` |
   | `DATABASE_URL` | The standard PostgreSQL connection URL injected by Neon |
   | `CORS_ORIGINS` | `https://YOUR-PROJECT.vercel.app` or the canonical custom domain. Put the canonical domain first if you list multiple origins. |
   | `SESSION_SECRET` | A random secret of at least 32 characters |
   | `COOKIE_SECURE` | `true` |
   | `AUTO_RUN_MIGRATIONS` | `true` for automatic migration on startup |

   Standard PostgreSQL URLs use psycopg with the provider's TLS parameters. Explicit asyncpg URLs also work. Keep `NEXT_PUBLIC_API_URL` unset on Vercel. Use a separate database and secret for any preview with a working API.

3. Automatic migrations acquire a PostgreSQL advisory lock during startup. For manual releases, set `AUTO_RUN_MIGRATIONS=false` and run the following from an authorized terminal with the backend dependencies installed and `DATABASE_URL` set to the direct PostgreSQL connection string before deploying schema changes.

   ```bash
   cd backend
   python -m alembic upgrade head
   ```

   For a database created before Alembic was introduced, run `python -c "import asyncio; from app.core.database import run_migrations; asyncio.run(run_migrations())"` instead so the existing schema is recognized before upgrading.

4. Deploy the revision containing `vercel.json`. Open `/api/health` on the deployed domain and confirm both `status` and `database` report `ok`. Register or sign in, create a project, reload to check that the session persists, then sign out.

## Connect integrations

- **GitHub sign-in** uses `GITHUB_APP_CLIENT_ID`, `GITHUB_APP_CLIENT_SECRET`, and `GITHUB_APP_CALLBACK_URL`. Use the same `https://YOUR-DOMAIN/api/auth/github/callback` URL in Vercel and in the GitHub app, then test the full redirect back to the dashboard.
- **GitHub events** require `GITHUB_WEBHOOK_SECRET` in Vercel and a GitHub webhook pointing to `https://YOUR-DOMAIN/api/webhooks/github`. Follow the [webhook delivery checks](GITHUB_WEBHOOK_SETUP.md).
- **Live health probes** require `HEALTH_PROBE_ALLOWED_URLS`, a comma-separated list of exact HTTPS URLs controlled by the operator. The backend sends no production probes until targets are configured and checks the response from each approved URL without following redirects.
- **Public sign-in** uses database-backed per-account lockouts. Per-IP limits are kept in memory by each API instance. Use a deployment-level rate limit on the registration and login routes if you need a shared limit across instances.

Pipeline dispatch, cloud rollbacks, and Docker, Kubernetes, Prometheus, and Loki connectivity are separate integration work. The hosted dashboard can record and display operational data and ingest GitHub events once the webhook is configured.
