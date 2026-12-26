import { LinkedDeployments } from "./ProjectReports";
import { DeliveryTimeline } from "./DeliveryTimeline";
import { Records, State, when } from "./RecordViews";

import type { WorkspaceModel } from "./OperationsSections";
import { formText as text } from "./formText";

type Props = Pick<WorkspaceModel,
  | "project"
  | "id"
  | "busy"
  | "deployments"
  | "run"
  | "post"
  | "form"
>;

export function DeploymentsPage({
  project,
  id,
  busy,
  deployments,
  run,
  post,
  form,
}: Props) {
  if (!project) return null;
  return (
    <>
      <DeliveryTimeline key={id} projectId={id} />
      {project.vercel_project_id ? (
        <details className="panel ops-tools"><summary>Vercel deployment history and logs</summary>
          <LinkedDeployments projectId={id} />
        </details>
      ) : (
        <section className="panel">
          <h3>Vercel history</h3>
          <p>
            Connect this project from Vercel in Project reports to see provider deployments and logs.
          </p>
        </section>
      )}
      <details className="panel ops-tools">
        <summary>Record a successful deployment</summary>
        <p>
          These entries update IntelliDeploy records only. They do not deploy code or change Vercel
          traffic.
        </p>
        <form
          className="inline-form"
          onSubmit={(e) =>
            form(e, async (f) => {
              await post("deployments", {
                project_id: id,
                version: text(f, "version"),
                strategy: text(f, "strategy"),
              });
              return "Deployment recorded in IntelliDeploy.";
            })
          }
        >
          <label>
            Version
            <input name="version" required maxLength={80} />
          </label>
          <label>
            Strategy
            <select name="strategy">
              <option value="rolling">Rolling</option>
              <option value="canary">Canary</option>
              <option value="blue-green">Blue-green</option>
            </select>
          </label>
          <button disabled={busy} className="refresh-button ts-button">
            Save record
          </button>
        </form>
      </details>
      <details className="panel ops-tools"><summary>Local deployment records</summary>
      <Records
        title="Deployment records"
        items={deployments}
        category={(d) => d.status}
        empty="No local deployment records."
        hint="Latest 25 · local records and webhook events"
      >
        {(d) => (
          <>
            <div>
              <strong>{d.version}</strong>
              <small>
                {when(d.created_at)} · {d.strategy} · {d.deployed_by || "Unknown actor"}{" "}
                {d.commit_sha?.slice(0, 7)}
              </small>
            </div>
            <div className="inline-actions">
              <State status={d.status} />
              {d.status === "succeeded" && (
                <button
                  disabled={busy}
                  className="refresh-button"
                  onClick={() => {
                    if (
                      window.confirm(
                        "Record a rollback of " +
                          d.version +
                          " in IntelliDeploy? This does not change Vercel.",
                      )
                    )
                      void run(async () => {
                        await post("deployments/" + d.id + "/rollback");
                        return "Rollback recorded locally. Vercel is unchanged.";
                      });
                  }}
                >
                  Record rollback
                </button>
              )}
            </div>
          </>
        )}
      </Records>
      </details>
    </>
  );
}
