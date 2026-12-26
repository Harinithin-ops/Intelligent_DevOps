import { Records, State, Summary, when } from "./RecordViews";
import type { WorkspaceModel } from "./OperationsSections";
import { formText as text } from "./formText";

type Props = Pick<WorkspaceModel,
  | "id"
  | "busy"
  | "incidents"
  | "post"
  | "form"
  | "open"
>;

export function IncidentsPage({
  id,
  busy,
  incidents,
  post,
  form,
  open,
}: Props) {
  return (
    <>
      <Records
        title="Incident history"
        items={incidents}
        category={(i) => i.status}
        hint="Up to 50 · unresolved incidents first"
        empty="No incidents have been reported."
      >
        {(i) => (
          <>
            <div>
              <strong>{i.title}</strong>
              <small>
                {when(i.detected_at)} · {i.severity} {i.root_cause && " · " + i.root_cause}
              </small>
              {i.resolved_at && (
                <small>
                  Resolved {when(i.resolved_at)} · {i.resolution_notes}
                </small>
              )}
              {i.status !== "resolved" && (
                <details>
                  <summary>Resolve incident</summary>
                  <form
                    className="inline-form"
                    onSubmit={(e) =>
                      form(e, async (f) => {
                        await post("incidents/" + i.id + "/resolve", {
                          resolution_notes: text(f, "notes"),
                        });
                        return "Incident resolved.";
                      })
                    }
                  >
                    <label>
                      Resolution notes
                      <input required name="notes" minLength={3} maxLength={500} />
                    </label>
                    <button disabled={busy} className="refresh-button">
                      Save resolution
                    </button>
                  </form>
                </details>
              )}
            </div>
            <State status={i.status} />
          </>
        )}
      </Records>
      <Summary
        items={[
          ["Unresolved", open.length, "Of " + incidents.length + " listed"],
          [
            "High or critical",
            open.filter((i) => ["high", "critical"].includes(i.severity)).length,
            "Unresolved",
          ],
          ["Resolved", incidents.length - open.length, "In this list"],
        ]}
      />
      <details className="panel ops-tools">
        <summary>Report an incident</summary>
        <form
          className="inline-form"
          onSubmit={(e) =>
            form(e, async (f) => {
              await post("incidents", {
                project_id: id,
                title: text(f, "title"),
                severity: text(f, "severity"),
                root_cause: text(f, "cause") || null,
              });
              return "Incident opened.";
            })
          }
        >
          <label>
            Title
            <input name="title" required minLength={3} maxLength={200} />
          </label>
          <label>
            Severity
            <select name="severity" defaultValue="medium">
              {["low", "medium", "high", "critical"].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
          <label>
            Cause, if known
            <input name="cause" maxLength={500} />
          </label>
          <button className="refresh-button ts-button" disabled={busy}>
            Report incident
          </button>
        </form>
      </details>

    </>
  );
}
