# GitHub Webhook Setup Guide

IntelliDeploy receives GitHub repository events at:

`POST /api/webhooks/github`

## 1. Expose a public HTTPS endpoint for local development

GitHub cannot deliver webhooks directly to `http://localhost:8000`. Use an HTTPS tunnel (for example `cloudflared tunnel --url http://localhost:8000` or `ngrok http 8000`) to obtain a public HTTPS base URL.

## 2. Configure the webhook in GitHub

In your GitHub repository: **Settings -> Webhooks -> Add webhook**

- **Payload URL**: `https://<your-public-domain>/api/webhooks/github`
- **Content type**: `application/json`
- **Secret**: exact value of `GITHUB_WEBHOOK_SECRET` from your `.env` file
- **SSL verification**: Enable SSL verification
- **Events**: Select **Let me select individual events**:
  - `Pushes` (`push`)
  - `Pull requests` (`pull_request`)
  - `Workflow runs` (`workflow_run`)
  - `Deployments` (`deployment`)
  - `Deployment statuses` (`deployment_status`)
  - `Issues` (`issues`)

## 3. Verify delivery

1. Save the webhook in GitHub — GitHub immediately sends a `ping` delivery.
2. Check **Recent Deliveries** in GitHub for HTTP `200`.
3. Open **Overview** or **Projects** in IntelliDeploy to inspect the recorded event in **Recent Activity**.
4. Re-delivering the same `X-GitHub-Delivery` ID returns `{"accepted": true, "duplicate": true}` without creating duplicate rows.
