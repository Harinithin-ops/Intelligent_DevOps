"use client";

import { useEffect, useRef, useState } from "react";
import {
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
import type { DashboardOverview, ReadinessItem } from "@/types/api";

const when = (time: string) =>
  new Date(time).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
function health(item: ReadinessItem, now: number) {
  const probe = item.checks.find((c) => c.label === "Latest HTTP probe");
  if (item.last_probe && now - Date.parse(item.last_probe) > 900000) return "Last check stale";
  if (probe?.status === "failed") return "Down";
  if (probe?.status === "ready") return "Up";
  return item.health_url ? "No check yet" : "No endpoint";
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
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 20000);
    return () => window.clearInterval(timer);
  }, []);
  const rows = dashboard?.readiness ?? [];
  const matches = rows.filter(
    (p) =>
      (!status || health(p, now) === status) &&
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
  const counts = (s: string) => rows.filter((p) => health(p, now) === s).length;
  const failures = rows.filter(item => health(item, now) === "Down");
  return (
    <div className="dashboard-content overview">
      {error && (
        <section className="error-banner" role="alert">
          {error}
          <button onClick={onRetry}>Retry</button>
        </section>
      )}
      {!dashboard && !error && (
        <div role="status"><p>Loading project health…</p>
          <div className="skeleton metric-skeleton" />
          <div className="skeleton chart-skeleton" />
        </div>
      )}
      {dashboard && (
        <>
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
                    {["Up", "Down", "Last check stale", "No check yet", "No endpoint"].map((s) => (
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
                            <small>{item.last_probe ? when(item.last_probe) : item.environment}</small>
                          </span>
                        </span>
                        <span className="health-state" data-state={health(item, now)}>
                          {health(item, now)}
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
          </section>
          <section className="panel">
            <div className="panel-heading"><h2>Failures needing attention</h2></div>
            {failures.map(item => <button className="refresh-button" key={item.project_id} onClick={() => {
              selectProject(item.project_id); onNavigate("Live Monitoring");
            }}>{item.name} · Down · Open monitoring</button>)}
            {!!dashboard.attention?.length && <ul>{dashboard.attention.map((issue, index) => <li key={index}>
              <button className="text-button" onClick={() => { selectProject(issue.project_id);
                onNavigate(issue.kind === "incident" ? "Incident Management" : "Live Monitoring"); }}>
                {issue.severity} &middot; {rows.find(p => p.project_id === issue.project_id)?.name} &middot; {issue.title}
              </button> <time dateTime={issue.time}>{when(issue.time)}</time>
            </li>)}</ul>}
            {!failures.length && !dashboard.metrics.active_incidents && !dashboard.metrics.open_alerts && <p>No current failures reported.</p>}
          </section>
            <section className="panel feed">
              <div className="panel-heading">
                <h2>Recent changes</h2>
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
                        <button className="text-button" onClick={() => { if (event.project_id) selectProject(event.project_id); onNavigate(event.kind === "pipeline" ? "CI/CD Pipelines" : "Projects"); }}>{event.title}</button>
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
        </>
      )}
    </div>
  );
}
