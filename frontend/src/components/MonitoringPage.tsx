import { WebsiteHistory } from "./WebsiteHistory";
import { Records, State, Summary, Trend, readings, value, when, words } from "./RecordViews";
import type { WorkspaceModel } from "./OperationsSections";

export function MonitoringPage({ services, onOpenDocker, project, id, busy, live, metrics, alerts, infraStatus, run, post, form, probe, approved }: Pick<WorkspaceModel, "onOpenDocker" | "project" | "id" | "busy" | "live" | "metrics" | "alerts" | "infraStatus" | "run" | "post" | "form" | "probe" | "approved"> & { services?: { api: string; database: string; monitoring: string } }) {
  if (!project) return null;
  return (
    <>
      {live ? (
        <>
          <WebsiteHistory key={id} projectId={id} />
          <Summary
            items={[
              [
                "Latest HTTP check",
                probe ? (probe.http_status ? "HTTP " + probe.http_status : "No response") : "—",
                probe ? when(probe.recorded_at) : "No check recorded",
              ],
              [
                "Response time",
                probe?.http_status ? value(probe.response_time_ms, " ms") : "—",
                "Latest recorded HTTP check",
              ],
              [
                "Open alerts",
                alerts.filter((a) => a.status === "open").length,
                "Across " + alerts.length + " listed alerts",
              ],
            ]}
          />
          <section className="panel">
            <div className="panel-heading">
              <div>
                <h3>Health check</h3>
                <p>{project.health_url || "Add a health URL in Projects."}</p>
                <p>
                  {approved
                    ? "Run a check to measure the current response. Refresh loads saved results."
                    : project.health_url &&
                      "The server must allow this HTTPS endpoint before a check can run."}
                </p>
              </div>
              <button
                className="refresh-button ts-button"
                disabled={busy || !approved}
                onClick={() =>
                  void run(async () => {
                    const p = await post<{
                      healthy: boolean;
                      http_status: number | null;
                      response_time_ms: number;
                    }>("monitoring/probe/" + id);
                    return (
                      (p.healthy ? "Passed" : "Failed") +
                      " · " +
                      (p.http_status
                        ? "HTTP " + p.http_status + " · " + value(p.response_time_ms, " ms")
                        : "No response")
                    );
                  })
                }
              >
                Run health check
              </button>
            </div>
          </section>
        </>
      ) : (
        <>
          <Summary
            items={[
              [
                "Docker workspace",
                infraStatus?.docker_hub_namespace || (infraStatus?.docker_engine_synced_at ? "Imported" : "No import"),
                infraStatus?.docker_engine_synced_at ? "Engine snapshot · " + when(infraStatus.docker_engine_synced_at) : "No engine snapshot",
              ],
              ["Kubernetes", infraStatus?.kubernetes_configured ? "Configured" : "Not configured"],
              ["Prometheus", infraStatus?.prometheus_configured ? "Configured" : "Not configured"],
            ]}
          />
          <section className="panel service-list"><h3>Workspace services</h3>
            {(["api", "database"] as const).map(key => <div key={key}><span>{key === "api" ? "API" : "Database"}</span>
              <span>{services ? (services[key] === "ok" ? "Available" : "Unavailable") : "No service check yet"}</span></div>)}
          </section>
          <div><button className="refresh-button" onClick={onOpenDocker}>Open Docker inventory</button></div>
          <details className="panel ops-tools">
            <summary>Record a measurement manually</summary>
            <p>
              Enter only the values you measured. Manual samples can trigger alerts and affect
              estimates.
            </p>
            <form
              className="inline-form"
              onSubmit={(e) =>
                form(e, async (f) => {
                  const inputs = Object.fromEntries(
                    Array.from(f.entries())
                      .filter(([, v]) => v !== "")
                      .map(([k, v]) => [k, Number(v)]),
                  );
                  if (!Object.keys(inputs).length) throw new Error("Enter at least one measurement.");
                  await post("monitoring/metrics", {
                    project_id: id,
                    source: "manual-telemetry",
                    ...inputs,
                  });
                  return "Manual measurement saved.";
                })
              }
            >
              <label>
                CPU (%)
                <input name="cpu_percent" type="number" min="0" max="100" step="any" />
              </label>
              <label>
                Memory (%)
                <input name="memory_percent" type="number" min="0" max="100" step="any" />
              </label>
              <label>
                Response time (ms)
                <input name="response_time_ms" type="number" min="0" step="any" />
              </label>
              <button className="refresh-button ts-button" disabled={busy}>
                Save measurement
              </button>
            </form>
          </details>
        </>
      )}
      <Trend metrics={metrics} />
      {live && (
        <Records
          title="Alerts"
          items={alerts}
          category={(a) => a.status}
          hint="Up to 50 · open alerts first"
          empty="No alerts recorded."
        >
          {(a) => (
            <>
              <div>
                <strong>{a.message}</strong>
                <small>
                  {when(a.triggered_at)} · {a.severity} · {words(a.metric_name)}
                  {a.resolved_at && " · resolved " + when(a.resolved_at)}
                </small>
              </div>
              <div className="inline-actions">
                <State status={a.status} />
                {a.status === "open" && (
                  <button
                    className="refresh-button"
                    disabled={busy}
                    onClick={() =>
                      void run(async () => {
                        await post("monitoring/alerts/" + a.id + "/resolve");
                        return "Alert resolved.";
                      })
                    }
                  >
                    Resolve alert
                  </button>
                )}
              </div>
            </>
          )}
        </Records>
      )}
      <Records
        title="Measurements"
        items={metrics}
        category={(m) => m.source}
        hint="Latest 40 · filter by data source"
        empty="No measurements yet. Run a health check in Live Monitoring or record a sample in Infrastructure."
      >
        {(m) => (
          <>
            <div>
              <strong>{readings(m)}</strong>
              <small>
                {words(m.source)}
                {m.http_status
                  ? " · HTTP " + m.http_status
                  : m.source === "http_probe" && " · no response"}
                {m.restart_count > 0 && " · " + m.restart_count + " restarts"}
              </small>
            </div>
            <time>{when(m.recorded_at)}</time>
          </>
        )}
      </Records>
    </>
  );
}
