# Docker in IntelliDeploy

Open [Docker in the local dashboard](http://localhost:3000/?connect=docker) and sign in to your local IntelliDeploy account. The local database is separate from your Vercel account. On a fresh installation, use **Create an account**. The shared demo account cannot save connections.

You can also open **Operations → Docker** or **Settings → Connections → Docker**. The Docker page covers your workspace. It does not associate a container with a project based on its name.

## Docker Hub

1. Enter your Docker ID and a [read-only personal access token](https://docs.docker.com/security/access-tokens/). For an organization, also enter its namespace.
2. Choose **Sign in and import**. IntelliDeploy verifies access with Docker Hub before it replaces a saved connection. The server stores the token encrypted with a server-side key. Enter tokens only in this form.
3. Search the repository list and choose **View tags** for digests, image sizes, platforms and push dates.

**Import public records instead** works without a token. It reads the first page of up to 100 repositories in alphabetical order. The page shows when the result is partial. Authenticated imports support up to 1,000 repositories per namespace. A failed import leaves the previous inventory intact.

The visible Hub tab refreshes repository metadata every five minutes. **Sync now** checks immediately. Tag details load on demand. Changing namespace replaces the previous Hub inventory. Disconnecting removes the saved connection, its inventory and its history from IntelliDeploy. You can also revoke a token in Docker Hub.

## Docker Desktop on Windows

Start Docker Desktop, then check your Docker context. In PowerShell at the repository root, preview the inventory locally.

```powershell
docker context show
.\frontend\public\intellideploy-docker.ps1 -Preview
```

Choose **Local engine → Generate collector key**. Copy the key and run the collector from the repository root. Paste the key only at the masked prompt.

```powershell
.\frontend\public\intellideploy-docker.ps1
```

The default destination is `http://localhost:8000`. The key permits snapshot uploads only. It expires after eight hours. Replacing it invalidates the previous key. Only one collector can be paired per account. Keep the PowerShell window open for updates every minute, press Ctrl+C to stop, or add `-Once` to send one snapshot. The local engine tab checks for new uploads every 15 seconds.

Each snapshot contains the Docker version, container IDs, names, states, image references, local image IDs, tags and sizes. The collector reads the current Docker context without mounting a socket, opening a Docker TCP port or sending container logs, environment variables, volumes or command lines. Each source retains its latest inventory and up to 50 change summaries. Changes between snapshots may be missed. An old snapshot does not establish current container health.

## Restart this local installation

Keep the generated `.env.docker-local` private and backed up. It holds the local database password, session secret and Docker connection encryption key. It is excluded from Git. The PostgreSQL data lives in a Docker volume.

```powershell
docker desktop start
docker compose --env-file .env.docker-local -p intellideploy-local up -d --build --wait
Set-Location frontend
$env:NEXT_PUBLIC_API_URL = "http://localhost:8000"
node node_modules/next/dist/bin/next build
node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3000
```

For a new checkout, install the frontend dependencies with `npm ci` in `frontend`. Supply a private local environment file with the required settings from `.env.example`. Set `DOCKER_CONNECTION_KEY` to a server-only Fernet key. If omitted, the backend can use the existing `VERCEL_CONNECTION_KEY` with a provider-specific credential binding. Never put either key in frontend variables.

Docker Hub uses the documented [token exchange](https://docs.docker.com/reference/api/hub/latest/operations/AuthCreateAccessToken/) and [repository and tag APIs](https://docs.docker.com/reference/api/hub/latest/).
