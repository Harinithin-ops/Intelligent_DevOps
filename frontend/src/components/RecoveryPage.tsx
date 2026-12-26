import { Records, State, when, words } from "./RecordViews";
import type { WorkspaceModel } from "./OperationsSections";
import { formText as text } from "./formText";

type Props = Pick<WorkspaceModel,
  | "project"
  | "id"
  | "busy"
  | "policies"
  | "actions"
  | "run"
  | "post"
  | "form"
>;

export function RecoveryPage({
  project,
  id,
  busy,
  policies,
  actions,
  run,
  post,
  form,
}: Props) {
  return (
    <>
      <Records
        title="Recovery actions"
        items={actions}
        category={(a) => a.status}
        hint="Up to 25 · pending approvals first"
        empty="No actions recorded."
      >
        {(a) => (
          <>
            <div>
              <strong>{words(a.action_type)}</strong>
              <small>
                {when(a.created_at)} · {a.reason}
              </small>
              <small>{a.result_message}</small>
            </div>
            <div className="inline-actions">
              <State status={a.status} />
              {a.status === "pending_approval" && (
                <button
                  disabled={busy}
                  className="refresh-button"
                  onClick={() => {
                    if (window.confirm("Approve this local action for " + project?.name + "?"))
                      void run(async () => {
                        const r = await post<{ result_message: string }>(
                          "recovery/actions/" + a.id + "/approve",
                        );
                        return r.result_message;
                      });
                  }}
                >
                  Approve action
                </button>
              )}
            </div>
          </>
        )}
      </Records>
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h3>Health check failure</h3>
            <p>
              Evaluate a reported failure against the active policy. Recovery affects IntelliDeploy
              records only.
            </p>
          </div>
          <button
            className="refresh-button"
            disabled={
              busy ||
              !policies.some((p) => p.enabled && p.trigger_condition === "health_check_failed")
            }
            onClick={() =>
              void run(async () => {
                const r = await post<{ decision: string }>("recovery/evaluate", {
                  project_id: id,
                  trigger_condition: "health_check_failed",
                  reason: "Operator reported a failed health check",
                });
                return "Policy result · " + words(r.decision);
              })
            }
          >
            Evaluate failure
          </button>
        </div>
        <details className="ops-tools">
          <summary>Add a policy</summary>
          <form
            className="inline-form"
            onSubmit={(e) =>
              form(e, async (f) => {
                await post("recovery/policies", {
                  project_id: id,
                  name: text(f, "name"),
                  action_type: text(f, "action"),
                  trigger_condition: "health_check_failed",
                  requires_approval: true,
                });
                return "Policy created. Actions require approval.";
              })
            }
          >
            <label>
              Name
              <input name="name" required maxLength={120} />
            </label>
            <label>
              Action
              <select name="action">
                <option value="create_incident">Create incident</option>
                <option value="restart_container">Record restart request</option>
                <option value="scale_replicas">Record scaling request</option>
                <option value="rollback_deployment">Record rollback</option>
              </select>
            </label>
            <button className="refresh-button ts-button" disabled={busy}>
              Save policy
            </button>
          </form>
        </details>
      </section>

      <Records
        title="Recovery policies"
        items={policies}
        category={(p) => p.action_type}
        empty="Add a policy to define how to handle a failed check."
      >
        {(p) => (
          <>
            <div>
              <strong>{p.name}</strong>
              <small>
                {words(p.trigger_condition)} · {words(p.action_type)} · {p.cooldown_seconds}s cooldown
                · {p.max_retries} retries · {p.requires_approval ? "Approval required" : "Automatic"}
              </small>
            </div>
            <State status={p.enabled ? "enabled" : "disabled"} />
          </>
        )}
      </Records>
    </>
  );
}
