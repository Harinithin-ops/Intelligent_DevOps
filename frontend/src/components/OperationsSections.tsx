"use client";

import { useEffect, useState, type FormEvent } from "react";
import { ExternalLink, RefreshCw } from "lucide-react";
import { apiRequest, getApiBaseUrl } from "@/services/api";
import { History, LinkedDeployments } from "./ProjectReports";
import { Records, State, Summary, Trend, money, readings, value, when, words } from "./RecordViews";
import type {
  AlertRecord,
  AnomalyRecord,
  AuditLogRecord,
  CostReportRecord,
  DeploymentRecord,
  IncidentRecord,
  MetricRecord,
  PaginatedProjects,
  Pipeline,
  PipelineRun,
  PredictionRecord,
  Project,
  RecoveryActionRecord,
  RecoveryPolicyRecord,
  SecurityScanRecord,
  User,
} from "@/types/api";

type Infra = {
  latest_probe?: Pick<MetricRecord, "recorded_at" | "response_time_ms" | "http_status"> | null;
  docker_inspection_enabled: boolean;
  docker_api_configured: boolean;
  kubernetes_configured: boolean;
  prometheus_configured: boolean;
  github_oauth_configured: boolean;
  projects: { id: string; probe_allowed: boolean }[];
};
type Props = {
  section: string;
  user: User;
  onRefreshDashboard: () => Promise<void>;
  projectId: string;
  selectProject: (id: string) => void;
};
type Data = {
  pipelines?: Pipeline[];
  runs?: PipelineRun[];
  deployments?: DeploymentRecord[];
  metrics?: MetricRecord[];
  alerts?: AlertRecord[];
  policies?: RecoveryPolicyRecord[];
  actions?: RecoveryActionRecord[];
  scans?: SecurityScanRecord[];
  incidents?: IncidentRecord[];
  costs?: CostReportRecord[];
  anomalies?: AnomalyRecord[];
  predictions?: PredictionRecord[];
  infraStatus?: Infra;
  auditLogs?: AuditLogRecord[];
};
const message = (e: unknown) => (e instanceof Error ? e.message : "Could not load records.");
const text = (data: FormData, key: string) => String(data.get(key) ?? "").trim();

async function read(section: string, id: string, signal: AbortSignal): Promise<Data> {
  const get = <T,>(path: string) => apiRequest<T>("/api/" + path + "?project_id=" + id, { signal });
  switch (section) {
    case "CI/CD Pipelines":
      return get<{ pipelines: Pipeline[]; runs: PipelineRun[] }>("pipelines");
    case "Deployments":
      return { deployments: await get<DeploymentRecord[]>("deployments") };
    case "Live Monitoring":
    case "Infrastructure": {
      const [metrics, alerts, infraStatus] = await Promise.all([
        get<MetricRecord[]>("monitoring/metrics"),
        get<AlertRecord[]>("monitoring/alerts"),
        get<Infra>("infrastructure/status"),
      ]);
      return { metrics, alerts, infraStatus };
    }
    case "Self-Healing": {
      const [policies, actions] = await Promise.all([
        get<RecoveryPolicyRecord[]>("recovery/policies"),
        get<RecoveryActionRecord[]>("recovery/actions"),
      ]);
      return { policies, actions };
    }
    case "Incident Management":
      return { incidents: await get<IncidentRecord[]>("incidents") };
    case "AI Intelligence": {
      const [anomalies, predictions, metrics] = await Promise.all([
        get<AnomalyRecord[]>("ai/anomalies"),
        get<PredictionRecord[]>("ai/predictions"),
        get<MetricRecord[]>("monitoring/metrics"),
      ]);
      return { anomalies, predictions, metrics };
    }
    case "Security Scanner":
      return { scans: await get<SecurityScanRecord[]>("security/scans") };
    case "Cost Optimization":
      return { costs: await get<CostReportRecord[]>("cost/reports") };
    case "Settings": {
      const [auditLogs, infraStatus] = await Promise.all([
        apiRequest<AuditLogRecord[]>("/api/auth/audit-logs", { signal }),
        apiRequest<Infra>("/api/infrastructure/status", { signal }),
      ]);
      return { auditLogs, infraStatus };
    }
    default:
      throw new Error("Unknown section.");
  }
}

export function OperationsSection(props: Props) {
  const [projects, setProjects] = useState<Project[]>();
  const [failure, fail] = useState("");
  const [reload, retry] = useState(0);
  useEffect(() => {
    const ctrl = new AbortController();
    void (async () => {
      const all: Project[] = [];
      for (;;) {
        const page = await apiRequest<PaginatedProjects>("/api/projects?limit=100&offset=" + all.length, {
          signal: ctrl.signal,
        });
        all.push(...page.items);
        if (all.length >= page.total || !page.items.length || ctrl.signal.aborted) break;
      }
      if (!ctrl.signal.aborted) setProjects(all);
    })().catch((e) => {
      if (!ctrl.signal.aborted) fail(message(e));
    });
    return () => ctrl.abort();
  }, [reload]);
  if (props.section === "Settings") return <Workspace {...props} key="account" projects={[]} />;
  if (failure)
    return (
      <div className="dashboard-content">
        <div role="alert" className="error-banner">
          {failure}
          <button
            onClick={() => {
              fail("");
              retry((n) => n + 1);
            }}
          >
            Retry
          </button>
        </div>
      </div>
    );
  if (!projects)
    return (
      <div role="status" className="dashboard-content">
        Loading projects…
      </div>
    );
  const project = projects.find((p) => p.id === props.projectId) ?? projects[0];
  if (!project)
    return (
      <div className="dashboard-content">
        <section className="panel blank-slate">
          <h3>Connect a project first</h3>
          <p>In Project reports, choose a repository or Vercel project and select Connect to Projects.</p>
        </section>
      </div>
    );
  return <Workspace {...props} key={props.section + project.id} projects={projects} project={project} />;
}

function Workspace({
  section,
  user,
  onRefreshDashboard,
  selectProject,
  project,
  projects,
}: Props & { projects: Project[]; project?: Project }) {
  const id = project?.id ?? "";
  const [result, setResult] = useState<Data>();
  const [updated, setUpdated] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [version, bump] = useState(0);
  const [token, setToken] = useState("");
  const [providerToken, setProviderToken] = useState("");
  const [historyVersion, refreshHistory] = useState(0);
  const [repoId, selectRepo] = useState("");
  const [answer, setAnswer] = useState("");
  const [refreshError, fail] = useState("");
  const repos = project?.repositories ?? [];
  const repo = repos.find((r) => r.id === repoId) ?? repos[0];
  const {
    pipelines = [],
    runs = [],
    deployments = [],
    metrics = [],
    alerts = [],
    policies = [],
    actions = [],
    scans = [],
    incidents = [],
    costs = [],
    anomalies = [],
    predictions = [],
    infraStatus,
    auditLogs = [],
  } = result ?? {};
  useEffect(() => {
    const ctrl = new AbortController();
    let timer: number;
    async function load() {
      try {
        const next = await read(section, id, ctrl.signal);
        if (ctrl.signal.aborted) return;
        setResult(next);
        setUpdated(new Date().toLocaleTimeString());
        fail("");
        const pending = next.runs?.some((r) => r.github_url && ["queued", "running"].includes(r.status));
        if (section === "Live Monitoring" || pending)
          timer = window.setTimeout(load, pending ? 10000 : 30000);
      } catch (e) {
        if (!ctrl.signal.aborted) fail(message(e));
      }
    }
    void load();
    return () => {
      ctrl.abort();
      window.clearTimeout(timer);
    };
  }, [section, id, version]);
  const refresh = () => bump((n) => n + 1);
  async function run(fn: () => Promise<string>) {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      setNotice(await fn());
      refresh();
      await onRefreshDashboard();
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  const post = <T,>(path: string, body?: object, secret?: string) =>
    apiRequest<T>("/api/" + path, {
      method: "POST",
      headers: secret ? { Authorization: "Bearer " + secret.trim() } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
  function form(e: FormEvent<HTMLFormElement>, fn: (data: FormData) => Promise<string>) {
    e.preventDefault();
    const target = e.currentTarget;
    const data = new FormData(target);
    void run(async () => {
      const response = await fn(data);
      target.reset();
      return response;
    });
  }
  function dispatch(path: string) {
    void run(async () => {
      await post(path, {}, token);
      return "GitHub accepted the run. Workflow webhooks update the local status.";
    });
  }
  const latest = metrics[0];
  const probe = infraStatus?.latest_probe;
  const approved = infraStatus?.projects?.find((p) => p.id === id)?.probe_allowed;
  const open = incidents.filter((i) => i.status !== "resolved");
  const newest = scans[0];
  const estimate = costs[0];
  const live = section === "Live Monitoring";
  return (
    <div className="dashboard-content ops">
      <section className="overview-intro">
        <div>
          {project && (
            <label className="project-scope" title={project.name}>
              Project
              <select disabled={busy} value={id} onChange={(e) => selectProject(e.target.value)}>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.environment})
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
        <div className="inline-actions">
          <p>
            {updated ? "Checked at " + updated : refreshError ? "Records unavailable" : "Loading records…"}
            {live && !refreshError && " · refreshes every 30s"}
          </p>
          <button className="refresh-button" onClick={refresh} disabled={busy}>
            <RefreshCw size={15} /> Refresh
          </button>
        </div>
      </section>
      {(error || refreshError) && (
        <div role="alert" className="error-banner">
          {error || refreshError}
          {refreshError && result && " · Showing the last successful update."}
        </div>
      )}
      {notice && (
        <div role="status" className="notice-banner">
          {notice}
        </div>
      )}
      {!result && !refreshError && <div className="skeleton chart-skeleton" />}
      {result && (
        <>
          {section === "CI/CD Pipelines" && (
            <>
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
          )}
          {project && section === "Deployments" && (
            <>
              {project.vercel_project_id ? (
                <LinkedDeployments projectId={id} />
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
            </>
          )}
          {project && (live || section === "Infrastructure") && (
            <>
              {live ? (
                <>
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
                        "Docker",
                        infraStatus?.docker_inspection_enabled && infraStatus?.docker_api_configured
                          ? "Configured"
                          : "Not configured",
                      ],
                      ["Kubernetes", infraStatus?.kubernetes_configured ? "Configured" : "Not configured"],
                      ["Prometheus", infraStatus?.prometheus_configured ? "Configured" : "Not configured"],
                    ]}
                  />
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
          )}
          {section === "Self-Healing" && (
            <>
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
          )}
          {section === "Incident Management" && (
            <>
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
            </>
          )}
          {section === "AI Intelligence" && (
            <>
              <section className="panel">
                <div className="panel-heading">
                  <div>
                    <h3>Latest measurement</h3>
                    <p>
                      {latest
                        ? readings(latest)
                        : "Record a measurement in Infrastructure or Live Monitoring first."}
                    </p>
                    {latest && (
                      <p>
                        {words(latest.source)} · {when(latest.recorded_at)}
                      </p>
                    )}
                  </div>
                  <div className="inline-actions">
                    <button
                      className="refresh-button ts-button"
                      disabled={busy || !latest}
                      onClick={() =>
                        void run(async () => {
                          const r = await post<{ explanation: string }>("ai/analyze/latest/" + id);
                          return r.explanation;
                        })
                      }
                    >
                      Check for anomalies
                    </button>
                    <button
                      className="refresh-button"
                      disabled={busy || !latest}
                      onClick={() =>
                        void run(async () => {
                          const r = await post<{ generated: number }>("ai/predict/" + id);
                          return r.generated
                            ? "New forecasts · " + r.generated
                            : "No new forecast. Trends need at least four readings of a metric and a rising risk.";
                        })
                      }
                    >
                      Check trends
                    </button>
                  </div>
                </div>
                <p>
                  Anomaly checks use a synthetic baseline until 12 comparable samples are available. Forecasts
                  measure change per sample.
                </p>
              </section>
              <Records
                title="Anomaly checks"
                items={anomalies}
                category={(a) => a.status}
                hint="Latest 25"
                empty="No analysis recorded."
              >
                {(a) => (
                  <>
                    <div>
                      <strong>{a.explanation}</strong>
                      <small>
                        {when(a.detected_at)} · {String(a.metrics_snapshot?.source ?? "Unverified input")} ·
                        score {value(a.anomaly_score)}
                      </small>
                    </div>
                    <State status={a.status} />
                  </>
                )}
              </Records>
              <Records
                title="Risk forecasts"
                items={predictions}
                category={(p) => p.risk_level}
                hint="Latest 25 · historical estimates"
                empty="No forecasts recorded."
              >
                {(p) => (
                  <>
                    <div>
                      <strong>{p.prediction_summary}</strong>
                      <small>
                        {when(p.created_at)} · {words(p.metric_name)} · {p.forecast_window}
                      </small>
                      <small>{p.recommended_action}</small>
                    </div>
                    <State status={p.risk_level} />
                  </>
                )}
              </Records>
              <section className="panel">
                <form
                  className="inline-form"
                  onSubmit={(e) =>
                    form(e, async (f) => {
                      const r = await post<{ answer: string }>("ai/assistant", {
                        project_id: id,
                        question: text(f, "question"),
                      });
                      setAnswer(r.answer);
                      return "Project records checked.";
                    })
                  }
                >
                  <label>
                    Ask about this project
                    <input
                      required
                      name="question"
                      minLength={3}
                      maxLength={1000}
                      placeholder="Which alerts are open?"
                    />
                  </label>
                  <button disabled={busy} className="refresh-button">
                    Ask assistant
                  </button>
                </form>
                {answer && <pre className="assistant-pre">{answer}</pre>}
              </section>
            </>
          )}
          {project && section === "Security Scanner" && (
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
          )}
          {project && section === "Cost Optimization" && (
            <>
              {estimate && (
                <Summary
                  items={[
                    ["Monthly estimate", money(estimate.estimated_monthly_usd), when(estimate.generated_at)],
                    [
                      "Possible savings",
                      estimate.cpu_avg_percent == null || estimate.memory_avg_percent == null
                        ? "—"
                        : money(estimate.potential_savings_usd),
                      "Per month",
                    ],
                    [
                      "Average usage",
                      value(estimate.cpu_avg_percent, "%") + " / " + value(estimate.memory_avg_percent, "%"),
                      "CPU / memory",
                    ],
                  ]}
                />
              )}
              <section className="panel">
                <h3>Estimate monthly cost</h3>
                <p>
                  Reference rates are $24 per vCPU and $3.50 per GB of memory per month. Vercel billing is
                  separate.
                </p>
                <form
                  className="inline-form"
                  onSubmit={(e) =>
                    form(e, async (f) => {
                      await post("cost/estimate", {
                        project_id: id,
                        environment: project.environment,
                        allocated_vcpu: Number(f.get("vcpu")),
                        allocated_memory_gb: Number(f.get("ram")),
                      });
                      return "Estimate saved for " + project.environment + ".";
                    })
                  }
                >
                  <label>
                    Allocated vCPU
                    <input type="number" name="vcpu" required min="0.001" step="any" max="128" />
                  </label>
                  <label>
                    Allocated memory (GB)
                    <input type="number" name="ram" required min="0.001" step="any" max="512" />
                  </label>
                  <button className="refresh-button ts-button" disabled={busy}>
                    Create estimate
                  </button>
                </form>
              </section>
              <Records
                title="Cost estimates"
                items={costs}
                category={(c) => c.environment}
                hint="Latest 25 · usage averages include measurements from up to 100 recent samples"
                empty="Enter your allocated capacity to create an estimate."
              >
                {(c) => (
                  <>
                    <div>
                      <strong>
                        {money(c.estimated_monthly_usd)} per month · {c.environment}
                      </strong>
                      {c.recommendations.map((r, i) => (
                        <small key={i}>{r}</small>
                      ))}
                    </div>
                    <time>{when(c.generated_at)}</time>
                  </>
                )}
              </Records>
            </>
          )}
          {section === "Settings" && (
            <>
              <section className="panel table-panel">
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
              </section>
              <section className="panel table-panel">
                <div className="panel-heading">
                  <div>
                    <h2>Connections</h2>
                    <p>Connect source control and container runtime to unlock live project signals.</p>
                  </div>
                </div>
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
                      <span
                        className={`status-pill ${infraStatus?.docker_inspection_enabled && infraStatus?.docker_api_configured ? "success" : "pending_approval"}`}
                      >
                        {infraStatus?.docker_inspection_enabled && infraStatus?.docker_api_configured
                          ? "Configured"
                          : "Setup required"}
                      </span>
                    </div>
                    <h3>Docker</h3>
                    <p>
                      Container inspection requires a configured Docker API endpoint or restricted proxy, plus
                      a live inspection client. The Docker socket is not mounted into this API.
                    </p>
                    <div className="integration-actions">
                      <a
                        className="refresh-button"
                        href="https://docs.docker.com/engine/security/protect-access/"
                        target="_blank"
                        rel="noreferrer"
                      >
                        Secure access guide
                      </a>
                      <span className="integration-hint">
                        Inspection: {infraStatus?.docker_inspection_enabled ? "enabled" : "disabled"}
                      </span>
                    </div>
                  </article>
                </div>
                <p className="integration-config-note">
                  Backend configuration uses environment variables. Secret values are never shown here.
                </p>
              </section>
              <section className="panel table-panel">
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
              </section>
            </>
          )}
        </>
      )}
    </div>
  );
}
