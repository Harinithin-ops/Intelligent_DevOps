"use client";

import {
  Activity,
  Box,
  CircleAlert,
  FolderGit2,
  GitBranch,
  HeartPulse,
  PlayCircle,
  Radar,
  ScanSearch,
  ShieldCheck,
} from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import type { DashboardOverview, MetricPoint } from "@/types/api";

const metricCards = [
  ["Projects", "projects", FolderGit2, "Registered projects"],
  ["Running apps", "running_applications", Box, "Healthy probed or deployed apps"],
  ["Successful deploys", "successful_deployments", ShieldCheck, "Recorded deployments"],
  ["Failed deploys", "failed_deployments", CircleAlert, "Recorded deployments"],
] as const;

function MetricCard({
  label,
  value,
  detail,
  Icon,
}: {
  label: string;
  value: number;
  detail: string;
  Icon: typeof FolderGit2;
}) {
  return (
    <article className="metric-card">
      <div className="metric-label">
        <span>{label}</span>
        <Icon size={17} strokeWidth={1.7} />
      </div>
      <strong>{value}</strong>
      <small>{detail}</small>
    </article>
  );
}

function EmptyChart({ title, source }: { title: string; source: string }) {
  return (
    <section className="panel chart-panel">
      <div className="panel-heading">
        <div>
          <h2>{title}</h2>
          <p>{source}</p>
        </div>
        <span className="data-badge">No telemetry</span>
      </div>
      <div className="empty-chart">
        <Activity size={22} strokeWidth={1.25} />
        <p>Run a health probe or ingest telemetry to plot this chart.</p>
      </div>
    </section>
  );
}

function LiveChart({
  title,
  subtitle,
  data,
  gradientId,
  color = "#67c99a",
}: {
  title: string;
  subtitle: string;
  data: MetricPoint[];
  gradientId: string;
  color?: string;
}) {
  return (
    <section className="panel chart-panel">
      <div className="panel-heading">
        <div>
          <h2>{title}</h2>
          <p>{subtitle}</p>
        </div>
        <span className="live-badge">Recorded</span>
      </div>
      <div className="chart-canvas">
        <ResponsiveContainer width="100%" height={222}>
          <AreaChart data={data} margin={{ top: 8, right: 4, left: -16, bottom: 0 }}>
            <defs>
              <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={color} stopOpacity={0.32} />
                <stop offset="100%" stopColor={color} stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid stroke="#28323d" strokeDasharray="3 6" vertical={false} />
            <XAxis dataKey="timestamp" tickLine={false} axisLine={false} tick={{ fill: "#7f8b97", fontSize: 10 }} />
            <YAxis tickLine={false} axisLine={false} tick={{ fill: "#7f8b97", fontSize: 10 }} />
            <Tooltip
              contentStyle={{ background: "#141b22", border: "1px solid #2d3844", borderRadius: 10 }}
              labelStyle={{ color: "#aeb8c1" }}
            />
            <Area type="monotone" dataKey="value" stroke={color} strokeWidth={2} fill={`url(#${gradientId})`} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </section>
  );
}

export function OverviewSection({
  dashboard,
  error,
  onRetry,
  onNavigate,
}: {
  dashboard: DashboardOverview | null;
  error: string | null;
  onRetry: () => void;
  onNavigate: (section: string) => void;
}) {
  const cpuData = dashboard?.series.cpu ?? [];
  const memData = dashboard?.series.memory ?? [];
  const netData = dashboard?.series.network ?? [];
  const rtData = dashboard?.series.response_time ?? [];

  return (
    <div className="dashboard-content">
      {error && (
        <section className="error-banner">
          <CircleAlert size={18} />
          <div>
            <strong>Could not load the overview</strong>
            <p>{error}</p>
          </div>
          <button onClick={onRetry}>Retry</button>
        </section>
      )}
      {!dashboard && !error ? (
        <div className="skeleton-layout" aria-label="Loading dashboard">
          <div className="skeleton title-skeleton" />
          <div className="metric-grid">
            {Array.from({ length: 4 }).map((_, index) => (
              <div className="skeleton metric-skeleton" key={index} />
            ))}
          </div>
          <div className="skeleton chart-skeleton" />
        </div>
      ) : (
        dashboard && (
          <>
            <section className="overview-intro">
              <div>
                <p className="section-kicker">{dashboard.environment}</p>
                <h2>System posture at a glance.</h2>
                <p>
                  Counts and activity below come from recorded database events, GitHub webhooks, and health probes.
                </p>
              </div>
              <div className="service-summary">
                <span className={`status-pip ${dashboard.services.api === "ok" ? "good" : "bad"}`} />
                <span>API {dashboard.services.api}</span>
                <span className="separator">/</span>
                <span className={`status-pip ${dashboard.services.database === "ok" ? "good" : "bad"}`} />
                <span>Database {dashboard.services.database}</span>
              </div>
            </section>

            <section className="metric-grid">
              {metricCards.map(([label, key, Icon, detail]) => (
                <MetricCard
                  key={key}
                  label={label}
                  value={dashboard.metrics[key] ?? 0}
                  detail={detail}
                  Icon={Icon}
                />
              ))}
            </section>

            <section className="health-strip">
              <div>
                <HeartPulse size={19} strokeWidth={1.65} />
                <div>
                  <span>Telemetry status</span>
                  <strong>
                    {dashboard.services.monitoring === "not_configured"
                      ? "Monitoring not configured"
                      : "Collecting probe & agent metrics"}
                  </strong>
                </div>
              </div>
              <div>
                <Radar size={19} strokeWidth={1.65} />
                <div>
                  <span>AI failure predictions</span>
                  <strong>{dashboard.metrics.failure_predictions ?? 0} recorded predictions</strong>
                </div>
              </div>
              <div>
                <ScanSearch size={19} strokeWidth={1.65} />
                <div>
                  <span>Security vulnerabilities</span>
                  <strong>{dashboard.metrics.security_vulnerabilities ?? 0} detected</strong>
                </div>
              </div>
              <div>
                <CircleAlert size={19} strokeWidth={1.65} />
                <div>
                  <span>Active incidents / alerts</span>
                  <strong>
                    {dashboard.metrics.active_incidents ?? 0} incidents · {dashboard.metrics.open_alerts ?? 0} alerts
                  </strong>
                </div>
              </div>
            </section>

            {cpuData.length ? (
              <LiveChart title="CPU utilization (%)" subtitle={dashboard.demo_data ? "Demo sample values (connect live host telemetry)" : "Recorded host/agent telemetry"} data={cpuData} gradientId="cpu-fill" />
            ) : (
              <EmptyChart title="CPU utilization" source="No CPU telemetry ingested yet" />
            )}

            <section className="analytics-grid">
              {memData.length ? (
                <LiveChart title="Memory utilization (%)" subtitle={dashboard.demo_data ? "Demo sample values (connect live host telemetry)" : "Recorded host/agent telemetry"} data={memData} gradientId="mem-fill" color="#60a5fa" />
              ) : (
                <EmptyChart title="Memory utilization" source="No memory telemetry ingested yet" />
              )}
              {netData.length ? (
                <LiveChart title="Network traffic (KB/s)" subtitle={dashboard.demo_data ? "Demo sample values (connect live host telemetry)" : "Recorded host/agent telemetry"} data={netData} gradientId="net-fill" color="#67c99a" />
              ) : (
                <EmptyChart title="Network traffic" source="No network telemetry ingested yet" />
              )}
              {rtData.length ? (
                <LiveChart title="Application response time (ms)" subtitle="Live HTTP probe latency" data={rtData} gradientId="rt-fill" color="#60a5fa" />
              ) : (
                <EmptyChart title="Application response time" source="Configure a project health URL and run a probe" />
              )}
              <EmptyChart title="Deployment frequency & incidents" source="See CI/CD Pipelines and Incident Management for records" />
            </section>

            <section className="two-column">
              <section className="panel activity-panel">
                <div className="panel-heading">
                  <div>
                    <h2>Recent activity</h2>
                    <p>GitHub webhook deliveries and pipeline runs</p>
                  </div>
                  <span className="data-badge">{dashboard.recent_activity.length} events</span>
                </div>
                {dashboard.recent_activity.length === 0 ? (
                  <div className="empty-activity">
                    <GitBranch size={22} strokeWidth={1.25} />
                    <strong>No activity yet</strong>
                    <p>Register a project, attach a repository, and send a GitHub webhook delivery to view activity here.</p>
                  </div>
                ) : (
                  <ul className="activity-list">
                    {dashboard.recent_activity.map((item) => (
                      <li key={item.id} className="activity-item">
                        <div className="activity-top">
                          <strong>{item.title}</strong>
                          <span className={`status-pill ${item.status}`}>{item.status}</span>
                        </div>
                        <p>{item.detail}</p>
                        <small>
                          {item.actor ? `@${item.actor} · ` : ""}
                          {item.branch ? `${item.branch} · ` : ""}
                          {new Date(item.timestamp).toLocaleString()}
                        </small>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="panel activity-panel">
                <div className="panel-heading">
                  <div>
                    <h2>Deployment readiness</h2>
                    <p>Registered projects and health endpoints</p>
                  </div>
                  <button className="refresh-button" onClick={() => onNavigate("Projects")}>
                    Manage projects
                  </button>
                </div>
                {dashboard.readiness.length === 0 ? (
                  <div className="empty-activity">
                    <PlayCircle size={22} strokeWidth={1.25} />
                    <strong>No application connected</strong>
                    <p>Create a project in the Projects module to attach repositories and health endpoints.</p>
                  </div>
                ) : (
                  <ul className="activity-list">
                    {dashboard.readiness.map((item) => (
                      <li key={item.project_id} className="activity-item">
                        <div className="activity-top">
                          <strong>{item.name}</strong>
                          <span className={`status-pill ${item.ready ? "processed" : "pending"}`}>
                            {item.ready ? "ready" : "setup required"}
                          </span>
                        </div>
                        <p>
                          {item.repositories} repository(ies) attached ·{" "}
                          {item.health_url ? `Health URL: ${item.health_url}` : "No health URL configured"}
                        </p>
                        <div className="readiness-checks">
                          {item.checks.map((check) => (
                            <div className="readiness-check" key={check.label}>
                              <div className="activity-top">
                                <strong>{check.label}</strong>
                                <span className={`status-pill ${check.status}`}>{check.status}</span>
                              </div>
                              <small>{check.detail}</small>
                            </div>
                          ))}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </section>
          </>
        )
      )}
    </div>
  );
}
