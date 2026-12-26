# Delivery timeline

Open Deployments and select a project. The timeline groups records by commit SHA and associates health checks with the Vercel deployment ID. GitHub Actions workflow webhooks update runs after signature verification. Provider polling fills gaps and records Vercel deployments and deployment URL health checks.

Save GitHub and Vercel connections in Connections and link the project sources. The timeline refreshes while visible. The scheduled workflow also calls the delivery synchronization endpoint using the same scheduler secret and API URL described in [Website uptime](WEBSITE_UPTIME.md).

Polling fetches the most recent 20 commits, Actions runs and Vercel deployments per project. GitHub records require current repository verification. A health check runs against the provider's deployment URL after a successful deployment is observed.

Rollback and recovery requests create local records. They remain recorded until a provider confirms execution. Provider execution of rollback requests is outside this timeline's current implementation.
