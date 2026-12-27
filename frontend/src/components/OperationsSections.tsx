"use client";

import { useEffect, useState, type FormEvent } from "react";
import { RefreshCw } from "lucide-react";
import { apiRequest } from "@/services/api";

import type { AlertRecord, AnomalyRecord, AuditLogRecord, CostReportRecord, DeploymentRecord, IncidentRecord, MetricRecord, PaginatedProjects, Pipeline, PipelineRun, PredictionRecord, Project, RecoveryActionRecord, RecoveryPolicyRecord, SecurityScanRecord, User } from "@/types/api";
import { DeliveryTimeline } from "./DeliveryTimeline";
import { PipelinePage } from "./PipelinePage";
import { DeploymentsPage } from "./DeploymentsPage";
import { MonitoringPage } from "./MonitoringPage";
import { RecoveryPage } from "./RecoveryPage";
import { IncidentsPage } from "./IncidentsPage";
import { IntelligencePage } from "./IntelligencePage";
import { SecurityPage } from "./SecurityPage";
import { CostsPage } from "./CostsPage";
import { SettingsPage } from "./SettingsPage";

type Infra = {
  latest_probe?: Pick<MetricRecord, "recorded_at" | "response_time_ms" | "http_status"> | null;
  docker_hub_namespace: string | null;
  docker_engine_synced_at: string | null;
  kubernetes_configured: boolean;
  prometheus_configured: boolean;
  github_oauth_configured: boolean;
  projects: { id: string; probe_allowed: boolean }[];
};
type Props = {
  services?: { api: string; database: string; monitoring: string };
  section: string;
  user: User;
  onRefreshDashboard: () => Promise<void>;
  onOpenDocker: () => void;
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


async function read(section: string, id: string, signal: AbortSignal): Promise<Data> {
  const get = <T,>(path: string) => apiRequest<T>("/api/" + path + "?project_id=" + id, { signal });
  switch (section) {
    case "Timeline":
      return {};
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
      {
        const [incidents, alerts] = await Promise.all([get<IncidentRecord[]>("incidents"), get<AlertRecord[]>("monitoring/alerts")]);
        return { incidents, alerts };
      }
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
    case "Settings":
    case "Developer":
    case "Audit log": {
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
  if (["Settings", "Developer", "Audit log"].includes(props.section)) return <Workspace {...props} key={props.section} projects={[]} />;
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

function useWorkspace({
  onOpenDocker,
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
  return { onOpenDocker, section, user, selectProject, project, projects, id, updated, refreshError, busy, refresh, live, error, result, notice, pipelines, runs, deployments, metrics, alerts, policies, actions, scans, incidents, costs, anomalies, predictions, infraStatus, auditLogs, token, setToken, providerToken, setProviderToken, historyVersion, refreshHistory, selectRepo, repos, repo, answer, setAnswer, run, post, form, dispatch, latest, probe, approved, open, newest, estimate };
}
export type WorkspaceModel = ReturnType<typeof useWorkspace>;

function Workspace(props: Props & { projects: Project[]; project?: Project }) {
  const model = useWorkspace(props);
  const { section, selectProject, project, projects, id, updated, refreshError, busy, refresh, live, error, result, notice } = model;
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
      {!result && !refreshError && <p role="status" className="panel">Loading records…</p>}
      {result && (
        <>
          {section === "CI/CD Pipelines" && <PipelinePage {...model} />}
          {project && section === "Deployments" && <DeploymentsPage {...model} />}
          {section === "Timeline" && <DeliveryTimeline projectId={id} />}
          {project && live && <MonitoringPage {...model} />}
          {project && section === "Incident Management" && <MonitoringPage {...model} alertsOnly />}
          {section === "Self-Healing" && <RecoveryPage {...model} />}
          {section === "Incident Management" && <IncidentsPage {...model} />}
          {section === "AI Intelligence" && <IntelligencePage {...model} />}
          {project && section === "Security Scanner" && <SecurityPage {...model} />}
          {project && section === "Cost Optimization" && <CostsPage {...model} />}
          {["Settings", "Developer", "Audit log"].includes(section) && <SettingsPage {...model} services={props.services} />}
        </>
      )}
    </div>
  );
}
