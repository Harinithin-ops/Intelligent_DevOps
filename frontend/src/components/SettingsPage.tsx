import { getApiBaseUrl } from "@/services/api";
import { when } from "./RecordViews";

import type { WorkspaceModel } from "./OperationsSections";

type Props = Pick<WorkspaceModel,
  | "section"
  | "onOpenDocker"
  | "user"
  | "infraStatus"
  | "auditLogs"
> & { services?: { api: string; database: string } };

export function SettingsPage({
  section,
  services,
  onOpenDocker,
  user,
  infraStatus,
  auditLogs,
}: Props) {
  return (
    <>
      {section === "Settings" && <section className="panel table-panel">
        <div className="panel-heading">
          <div>
            <h2>Account & security</h2>
            <p>
              Signed in as {user.email} · {user.role}
            </p>
          </div>
          <span className="status-pill success">Session protected</span>
        </div>
        <p className="muted-copy">
          Sessions use HTTP-only signed cookies with server-side revocation and CSRF token
          verification.
        </p>
        <p className="muted-copy">
          GitHub Webhook Callback: <code>{getApiBaseUrl()}/api/webhooks/github</code>
        </p>
      </section>}
      {section === "Developer" && <section className="panel table-panel">
        <div className="panel-heading">
          <div>
            <h2>Developer configuration</h2>
            <p>Connect source control and container runtime to unlock live project signals.</p>
          </div>
        </div>
        <p>API: {services?.api ?? "Unknown"} · Database: {services?.database ?? "Unknown"}</p>
        <div className="integration-grid">
          <article className="integration-card">
            <div className="integration-card-top">
              <span className="integration-icon github-icon">GH</span>
              <span
                className={`status-pill ${user.github_connected ? "success" : "pending_approval"}`}
              >
                {user.github_connected
                  ? "Account linked"
                  : infraStatus?.github_oauth_configured
                    ? "Sign-in ready"
                    : "Not configured"}
              </span>
            </div>
            <h3>GitHub</h3>
            <p>
              {user.github_connected
                ? "This IntelliDeploy account is linked to GitHub sign-in."
                : infraStatus?.github_oauth_configured
                  ? "GitHub OAuth is configured. Use Continue with GitHub on the sign-in page to link this account."
                  : "Signing into GitHub in your browser does not link it to IntelliDeploy. Configure the OAuth App client ID, client secret, and callback URL in the backend .env, then restart the API."}{" "}
              Use Project reports to connect a repository.
            </p>
            <div className="integration-actions">
              <a
                className="refresh-button"
                href="https://github.com/settings/apps"
                target="_blank"
                rel="noreferrer"
              >
                GitHub App settings
              </a>
              <span className="integration-hint">Repository linking: Projects</span>
            </div>
          </article>
          <article className="integration-card">
            <div className="integration-card-top">
              <span className="integration-icon docker-icon">DK</span>
              <span className="muted-copy">{infraStatus?.docker_hub_namespace || "No Hub import"}</span>
            </div>
            <h3>Docker</h3>
            <p>Import Docker Hub repositories and tags, or pair Docker Desktop to track containers and local images.</p>
            <p>{infraStatus?.docker_engine_synced_at ? "Last engine snapshot · "+when(infraStatus.docker_engine_synced_at) : "No engine snapshot yet."}</p>
            <div className="integration-actions">
              <button className="refresh-button" onClick={onOpenDocker}>Open Docker</button>
            </div>
          </article>
        </div>
        <p className="integration-config-note">
          Backend configuration uses environment variables. Secret values are never shown here.
        </p>
      </section>}
      {section === "Audit log" && <section className="panel table-panel">
        <h2>
          Recent security audit logs <span className="muted-copy">({auditLogs.length})</span>
        </h2>
        <div className="stack-list">
          {auditLogs.map((log) => (
            <div className="list-row" key={log.id}>
              <div>
                <strong>{log.action}</strong>
                <small>{log.detail ?? log.resource_type}</small>
              </div>
              <small>{new Date(log.created_at).toLocaleString()}</small>
            </div>
          ))}
          {auditLogs.length === 0 && (
            <p className="empty-state-copy">
              No security events have been recorded for this account yet.
            </p>
          )}
        </div>
      </section>}
    </>
  );
}
