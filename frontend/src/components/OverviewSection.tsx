"use client";

import { useEffect, useRef, useState } from "react";
import { apiRequest } from "@/services/api";
import { Trend } from "./RecordViews";
import {
  Activity,
  Check,
  ChevronRight,
  CircleAlert,
  CircleDashed,
  ExternalLink,
  FolderGit2,
  GitBranch,
  Search,
  Webhook,
} from "lucide-react";
import type { DashboardOverview, ReadinessItem, MetricRecord } from "@/types/api";

const when = (time: string) =>
  new Date(time).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
function health(item: ReadinessItem) {
  const probe = item.checks.find((c) => c.label === "Latest HTTP probe");
  if (probe?.status === "failed") return "Failed";
  if (probe?.status === "ready") return "Passing";
  return item.health_url ? "Unchecked" : "No endpoint";
}

function ProjectInspector({ item, navigate }: { item: ReadinessItem; navigate: (page: string) => void }) {
  return (
    <aside className="project-inspector">
      <div>
        <p>{item.environment}</p>
        <h3>{item.name}</h3>
        {item.health_url && (
          <a href={item.health_url} target="_blank" rel="noreferrer">
            {item.health_url.replace(/^https?:\/\//, "")} <ExternalLink size={13} />
          </a>
        )}
      </div>
      <ul>
        {item.checks.map((c) => {
          const Icon = c.status === "ready" ? Check : c.status === "failed" ? CircleAlert : CircleDashed;
          return (
            <li key={c.label} data-status={c.status}>
              <Icon size={17} />
              <div>
                <strong>{c.label}</strong>
                <small>
                  {c.label === "Health endpoint" && item.health_url ? "Configured" : c.detail}
                  {c.label === "Latest HTTP probe" && item.last_probe && " · " + when(item.last_probe)}
                </small>
              </div>
            </li>
          );
        })}
      </ul>
      <div className="inline-actions">
        <button
          className="refresh-button ts-button"
          onClick={() => navigate(item.health_url ? "Live Monitoring" : "Projects")}
        >
          {item.health_url ? "Open monitoring" : "Edit projects"}
        </button>
        <button className="refresh-button" onClick={() => navigate("Deployments")}>
          Deployments
        </button>
      </div>
    </aside>
  );
}

function ProjectTrend({ projectId }: { projectId: string }) {
  const [samples, setSamples] = useState<MetricRecord[]>();
  const [error, fail] = useState("");
  useEffect(() => {
    const ctrl = new AbortController();
    apiRequest<MetricRecord[]>("/api/monitoring/metrics?project_id=" + projectId, { signal: ctrl.signal })
      .then((rows) => {
        if (!ctrl.signal.aborted) setSamples(rows);
      })
      .catch(() => {
        if (!ctrl.signal.aborted) fail("Could not load measurements. Open Live Monitoring to retry.");
      });
    return () => ctrl.abort();
  }, [projectId]);
  if (error || !samples?.length)
    return (
      <p role="status">{error || (samples ? "No measurements recorded yet." : "Loading measurements…")}</p>
    );
  return <Trend metrics={samples} />;
}

type Props = {
  dashboard: DashboardOverview | null;
  error: string | null;
  onRetry: () => void;
  onNavigate: (section: string) => void;
  projectId: string;
  selectProject: (id: string) => void;
};
export function OverviewSection({ dashboard, error, onRetry, onNavigate, projectId, selectProject }: Props) {
  const [query, search] = useState("");
  const [status, filter] = useState("");
  const [expanded, expand] = useState(false);
  const [trendOpen, toggleTrend] = useState(false);
  const rows = dashboard?.readiness ?? [];
  const matches = rows.filter(
    (p) =>
      (!status || health(p) === status) &&
      [p.name, p.environment, p.health_url].some((v) =>
        v?.toLowerCase().includes(query.trim().toLowerCase()),
      ),
  );
  const selected = matches.find((p) => p.project_id === projectId) ?? matches[0];
  const directory = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const list = directory.current;
    const row = list?.querySelector<HTMLButtonElement>('[aria-pressed="true"]');
    if (!list || !row) return;
    const offset = row.getBoundingClientRect().top - list.getBoundingClientRect().top;
    if (offset < 0 || offset + row.clientHeight > list.clientHeight) list.scrollTop += offset;
  }, [selected?.project_id, query, status]);
  const counts = (s: string) => rows.filter((p) => health(p) === s).length;
  const m = dashboard?.metrics;
  const stats = [
    ["Projects", rows.length, "Connected to IntelliDeploy", "Projects"],
    [
      "Passing checks",
      counts("Passing"),
      counts("Failed") + " failed · " + (counts("Unchecked") + counts("No endpoint")) + " unchecked",
      "Live Monitoring",
    ],
    [
      "Successful deploys",
      m?.successful_deployments ?? 0,
      (m?.failed_deployments ?? 0) + " failed · local records",
      "Deployments",
    ],
    [
      "Open incidents",
      m?.active_incidents ?? 0,
      (m?.open_alerts ?? 0) + " open monitoring alerts",
      "Incident Management",
    ],
  ] as const;
  return (
    <div className="dashboard-content overview">
      {error && (
        <section className="error-banner" role="alert">
          {error}
          <button onClick={onRetry}>Retry</button>
        </section>
      )}
      {!dashboard && !error && (
        <div role="status" aria-label="Loading overview">
          <div className="skeleton metric-skeleton" />
          <div className="skeleton chart-skeleton" />
        </div>
      )}
      {dashboard && (
        <>
          <section className="portfolio-stats" aria-label="All connected projects">
            {stats.map(([title, n, detail, page]) => (
              <button key={title} onClick={() => { if (selected) selectProject(selected.project_id); onNavigate(page); }}>
                <span>
                  {title}
                  <ChevronRight size={15} />
                </span>
                <strong>{n}</strong>
                <small>{detail}</small>
              </button>
            ))}
          </section>
          <section className="panel project-health">
            <div className="panel-heading">
              <div>
                <h2>Project health</h2>
                <p>
                  Latest HTTP check per project · {matches.length} of {rows.length} projects
                </p>
              </div>
              {rows.length > 0 && (
                <div className="inline-actions">
                  <label className="find-field">
                    <Search size={16} />
                    <input
                      type="search"
                      aria-label="Find a project"
                      placeholder="Find a project"
                      value={query}
                      onChange={(e) => search(e.target.value)}
                    />
                  </label>
                  <select aria-label="Health status" value={status} onChange={(e) => filter(e.target.value)}>
                    <option value="">All checks</option>
                    {["Passing", "Failed", "Unchecked", "No endpoint"].map((s) => (
                      <option key={s} value={s}>
                        {s} ({counts(s)})
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>
            {selected ? (
              <div className="health-worktop">
                <div className="health-directory">
                  <div className="health-line health-head">
                    <span>Project</span>
                    <span>HTTP check</span>
                    <span>Response</span>
                    <span />
                  </div>
                  <div className="health-results" ref={directory}>
                    {matches.map((item) => (
                      <button
                        key={item.project_id}
                        className="health-line"
                        aria-pressed={selected.project_id === item.project_id}
                        title={item.name}
                        onClick={() => selectProject(item.project_id)}
                      >
                        <span className="project-label">
                          <FolderGit2 size={17} />
                          <span>
                            <strong>{item.name}</strong>
                            <small>{item.environment}</small>
                          </span>
                        </span>
                        <span className="health-state" data-state={health(item)}>
                          {health(item)}
                        </span>
                        <span className="latency">
                          {item.latency_ms == null ? "—" : Math.round(item.latency_ms) + " ms"}
                        </span>
                        <ChevronRight size={16} />
                      </button>
                    ))}
                  </div>
                </div>
                <ProjectInspector
                  key={selected.project_id}
                  item={selected}
                  navigate={(page) => {
                    selectProject(selected.project_id);
                    onNavigate(page);
                  }}
                />
              </div>
            ) : (
              <div className="blank-slate">
                <FolderGit2 size={30} />
                <h3>{rows.length ? "No projects match" : "Connect your first project"}</h3>
                <p>
                  {rows.length
                    ? "Try another project name or check status."
                    : "Choose a GitHub repository or Vercel project to import its details."}
                </p>
                {rows.length ? (
                  <button
                    className="refresh-button"
                    onClick={() => {
                      search("");
                      filter("");
                    }}
                  >
                    Clear filters
                  </button>
                ) : (
                  <button className="refresh-button ts-button" onClick={() => onNavigate("Project reports")}>
                    Browse project reports
                  </button>
                )}
              </div>
            )}
            {selected && (
              <details
                className="overview-trend"
                open={trendOpen}
                onToggle={(e) => toggleTrend(e.currentTarget.open)}
              >
                <summary>Measurement trends · {selected.name}</summary>
                {trendOpen && <ProjectTrend key={selected.project_id} projectId={selected.project_id} />}
              </details>
            )}
          </section>
          <div className="overview-bottom">
            <section className="panel feed">
              <div className="panel-heading">
                <h2>Recent activity</h2>
                {dashboard.recent_activity.length > 4 && (
                  <button className="text-button" aria-expanded={expanded} onClick={() => expand(!expanded)}>
                    {expanded ? "Show fewer" : "Show all " + dashboard.recent_activity.length}
                  </button>
                )}
              </div>
              {dashboard.recent_activity.length ? (
                <ul>
                  {dashboard.recent_activity.slice(0, expanded ? 12 : 4).map((event) => (
                    <li key={event.id}>
                      {event.kind === "pipeline" ? <GitBranch size={17} /> : <Webhook size={17} />}
                      <div>
                        <strong>{event.title}</strong>
                        <small>{event.detail}</small>
                      </div>
                      <span className={"status-pill " + event.status}>{event.status}</span>
                      <time dateTime={event.timestamp}>{when(event.timestamp)}</time>
                    </li>
                  ))}
                </ul>
              ) : (
                <p>New pipeline runs and GitHub webhook deliveries will appear here.</p>
              )}
            </section>
            <section className="panel service-list">
              <h2>Workspace services</h2>
              {(["api", "database"] as const).map((k) => (
                <div key={k}>
                  <span>{k === "api" ? "API" : "Database"}</span>
                  <span
                    className={"health-state"}
                    data-state={dashboard.services[k] === "ok" ? "Passing" : "Failed"}
                  >
                    {dashboard.services[k] === "ok" ? "Available" : "Unavailable"}
                  </span>
                </div>
              ))}
              <div>
                <span>Telemetry</span>
                <span>
                  {dashboard.demo_data
                    ? "Includes samples"
                    : dashboard.services.monitoring === "active"
                      ? "Data recorded"
                      : "No data"}
                </span>
              </div>
              <button className="text-button" onClick={() => onNavigate("Infrastructure")}>
                <Activity size={16} /> View infrastructure
              </button>
            </section>
          </div>
        </>
      )}
    </div>
  );
}
