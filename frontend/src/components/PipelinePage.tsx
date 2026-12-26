import { ExternalLink } from "lucide-react";
import { History } from "./ProjectReports";
import { Records, State, value, when } from "./RecordViews";

import type { WorkspaceModel } from "./OperationsSections";
import { formText as text } from "./formText";

type Props = Pick<WorkspaceModel,
  | "id"
  | "busy"
  | "pipelines"
  | "runs"
  | "token"
  | "setToken"
  | "providerToken"
  | "setProviderToken"
  | "historyVersion"
  | "refreshHistory"
  | "selectRepo"
  | "repos"
  | "repo"
  | "post"
  | "form"
  | "dispatch"
>;

export function PipelinePage({
  id,
  busy,
  pipelines,
  runs,
  token,
  setToken,
  providerToken,
  setProviderToken,
  historyVersion,
  refreshHistory,
  selectRepo,
  repos,
  repo,
  post,
  form,
  dispatch,
}: Props) {
  return (
    <>
      <Records
        title="Recorded runs"
        items={runs}
        category={(r) => r.status}
        hint="Latest 25 · status from GitHub webhooks"
        empty="No pipeline runs recorded here."
      >
        {(r) => (
          <>
            <div>
              <strong>
                {pipelines.find((p) => p.id === r.pipeline_id)?.name || "Pipeline"} · {r.branch}
              </strong>
              <small>
                {when(r.started_at)} · {r.trigger_source} · {r.commit_sha?.slice(0, 7)}{" "}
                {value(r.duration_seconds, " s")}
              </small>
              {r.logs && (
                <details>
                  <summary>Run details</summary>
                  <pre>{r.logs}</pre>
                </details>
              )}
            </div>
            <div className="inline-actions">
              <State status={r.status} />
              {r.github_url && (
                <a href={r.github_url} target="_blank" rel="noreferrer">
                  GitHub <ExternalLink size={13} />
                </a>
              )}
              {["failed", "cancelled"].includes(r.status) && (
                <button
                  disabled={busy || !token.trim()}
                  className="refresh-button"
                  onClick={() => dispatch("pipelines/runs/" + r.id + "/retry")}
                >
                  Retry
                </button>
              )}
            </div>
          </>
        )}
      </Records>
      <section className="panel">
        {repo ? (
          <>
            <div className="inline-actions">
              <label className="inline-select">
                GitHub repository
                <select value={repo.id} onChange={(e) => selectRepo(e.target.value)}>
                  {repos.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.full_name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="inline-select">
                GitHub token for runs or private history
                <input
                  type="password"
                  autoComplete="off"
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  placeholder="Session only"
                />
              </label>
              <button
                className="refresh-button"
                disabled={!token.trim()}
                onClick={() => {
                  setProviderToken(token.trim());
                  refreshHistory((n) => n + 1);
                }}
              >
                Load private history
              </button>
              {(token || providerToken) && (
                <button
                  className="text-button"
                  onClick={() => {
                    setToken("");
                    setProviderToken("");
                  }}
                >
                  Clear token
                </button>
              )}
            </div>
            <details className="ops-tools">
              <summary>Register a workflow</summary>
              <form
                className="inline-form"
                key={repo.id}
                onSubmit={(e) =>
                  form(e, async (f) => {
                    await post("pipelines", {
                      project_id: id,
                      repository_id: repo.id,
                      name: text(f, "name"),
                      workflow_file: text(f, "workflow"),
                      branch: text(f, "branch"),
                    });
                    return "Workflow registered for " + repo.full_name + ".";
                  })
                }
              >
                <label>
                  Name
                  <input name="name" required maxLength={120} />
                </label>
                <label>
                  Workflow file
                  <input name="workflow" required defaultValue="ci-cd.yml" />
                </label>
                <label>
                  Branch
                  <input name="branch" required defaultValue={repo.default_branch} />
                </label>
                <button disabled={busy} className="refresh-button ts-button">
                  Register workflow
                </button>
              </form>
            </details>
          </>
        ) : (
          <p>Connect a repository in Projects to run a GitHub workflow.</p>
        )}
      </section>
      <Records
        title="Registered workflows"
        items={pipelines}
        category={(p) => p.status}
        hint="Latest 25 for this project. Running a workflow triggers GitHub Actions."
        empty="No workflows registered."
      >
        {(p) => (
          <>
            <div>
              <strong>{p.name}</strong>
              <small>
                {repos.find((r) => r.id === p.repository_id)?.full_name ?? "Unlinked"} · {p.branch} ·{" "}
                {p.workflow_file}
              </small>
            </div>
            <div className="inline-actions">
              <State status={p.status} />
              <button
                className="refresh-button"
                disabled={busy || !token.trim() || !p.repository_id}
                onClick={() => dispatch("pipelines/" + p.id + "/runs")}
              >
                Run workflow
              </button>
            </div>
          </>
        )}
      </Records>

      {repo && (
        <section className="panel reports report-detail">
          <h3>GitHub · {repo.full_name}</h3>
          <History
            key={repo.id + historyVersion + Boolean(providerToken)}
            repo={repo}
            token={providerToken}
            tab="runs"
          />
        </section>
      )}
    </>
  );
}
