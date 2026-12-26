import { Records, State, Summary, when } from "./RecordViews";
import type { WorkspaceModel } from "./OperationsSections";
import { formText as text } from "./formText";

type Props = Pick<WorkspaceModel,
  | "project"
  | "id"
  | "busy"
  | "scans"
  | "run"
  | "post"
  | "form"
  | "newest"
>;

export function SecurityPage({
  project,
  id,
  busy,
  scans,
  run,
  post,
  form,
  newest,
}: Props) {
  if (!project) return null;
  return (
    <>
      {newest && (
        <section className="panel">
          <h3>Latest check · {newest.target}</h3>
          <p>
            {newest.scanner} · {when(newest.scanned_at)} · {newest.summary}
          </p>
          <Summary
            items={[
              ["Critical", newest.critical_count],
              ["High", newest.high_count],
              ["Medium", newest.medium_count],
              ["Low", newest.low_count],
            ]}
          />
        </section>
      )}
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h3>Health URL security</h3>
            <p>{project.health_url || "Add a health URL in Projects."}</p>
            <p>
              Checks whether the URL uses HTTPS. Import a Trivy report for package vulnerabilities.
            </p>
          </div>
          <button
            className="refresh-button"
            disabled={busy || !project.health_url}
            onClick={() =>
              void run(async () => {
                await post("security/scans", {
                  project_id: id,
                  target: project.health_url,
                  scanner: "config-hygiene",
                });
                return "Health URL scheme checked.";
              })
            }
          >
            Check URL
          </button>
        </div>
        <details className="ops-tools">
          <summary>Import a Trivy report</summary>
          <form
            className="inline-form"
            onSubmit={(e) =>
              form(e, async (f) => {
                const file = f.get("report");
                const raw = file instanceof File && file.size ? await file.text() : text(f, "json");
                if (!raw) throw new Error("Choose a Trivy JSON file or paste its contents.");
                let report;
                try {
                  report = JSON.parse(raw);
                } catch {
                  throw new Error("The report must contain valid JSON.");
                }
                await post("security/scans", {
                  project_id: id,
                  target: text(f, "target"),
                  scanner: "trivy",
                  trivy_report: report,
                });
                return "Trivy report imported.";
              })
            }
          >
            <label>
              Image or target
              <input name="target" required maxLength={250} />
            </label>
            <label>
              Trivy JSON file
              <input type="file" name="report" accept=".json,application/json" />
            </label>
            <label>
              Or paste JSON
              <textarea name="json" rows={2} />
            </label>
            <button disabled={busy} className="refresh-button ts-button">
              Import report
            </button>
          </form>
        </details>
      </section>
      <Records
        title="Security history"
        items={scans}
        category={(s) => s.scanner}
        hint="Latest 25 · only critical findings block the policy"
        empty="No checks or reports yet."
      >
        {(s) => (
          <>
            <div>
              <strong>{s.target}</strong>
              <small>
                {s.scanner} · {when(s.scanned_at)} · {s.summary}
              </small>
              {s.vulnerabilities.length > 0 && (
                <details>
                  <summary>{s.vulnerabilities.length} findings</summary>
                  {s.vulnerabilities.map((v) => (
                    <div className="finding" key={v.id}>
                      <State status={v.severity} /> {v.cve_id} · {v.title}
                      <small>
                        {v.package_name} {v.installed_version} ·{" "}
                        {v.fixed_version ? "Fixed in " + v.fixed_version : "No fix listed"}
                      </small>
                    </div>
                  ))}
                </details>
              )}
            </div>
            <State status={s.policy_passed ? "policy_passed" : "critical"} />
          </>
        )}
      </Records>
    </>
  );
}
