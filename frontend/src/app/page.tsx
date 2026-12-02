"use client";

import { useEffect, useMemo, useState } from "react";
import {
  Activity, Bell, Bot, Box, Cable, ChevronLeft, ChevronRight, CircleAlert,
  CloudCog, Coins, FolderGit2, Gauge, GitBranch, HeartPulse, Menu,
  PlayCircle, Radar, RefreshCw, ScanSearch, ServerCog, ShieldCheck,
} from "lucide-react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

type Dashboard = {
  environment: string;
  services: { api: string; database: string; monitoring: string };
  metrics: Record<string, number>;
  series: Record<string, Array<{ timestamp: string; value: number }>>;
};

const navigation = [
  ["Overview", Gauge], ["Projects", FolderGit2], ["CI/CD Pipelines", GitBranch],
  ["Deployments", PlayCircle], ["Infrastructure", ServerCog], ["Live Monitoring", Activity],
  ["AI Intelligence", Bot], ["Self-Healing", HeartPulse], ["Security Scanner", ScanSearch],
  ["Incident Management", CircleAlert], ["Cost Optimization", Coins],
] as const;

const metricCards = [
  ["Projects", "projects", FolderGit2, "Registered projects"],
  ["Running apps", "running_applications", Box, "Connected runtimes"],
  ["Successful deploys", "successful_deployments", ShieldCheck, "Recorded deployments"],
  ["Failed deploys", "failed_deployments", CircleAlert, "Recorded deployments"],
] as const;

function MetricCard({ label, value, detail, Icon }: { label: string; value: number; detail: string; Icon: typeof FolderGit2 }) {
  return <article className="metric-card"><div className="metric-label"><span>{label}</span><Icon size={17} strokeWidth={1.7} /></div><strong>{value}</strong><small>{detail}</small></article>;
}

function EmptyChart({ title, source }: { title: string; source: string }) {
  return <section className="panel chart-panel"><div className="panel-heading"><div><h2>{title}</h2><p>{source}</p></div><span className="data-badge">No telemetry</span></div><div className="empty-chart"><Activity size={22} strokeWidth={1.25} /><p>Connect monitoring to plot this chart.</p></div></section>;
}

function LiveChart({ title, data }: { title: string; data: Array<{ timestamp: string; value: number }> }) {
  return <section className="panel chart-panel"><div className="panel-heading"><div><h2>{title}</h2><p>Live monitoring data</p></div><span className="live-badge">Live</span></div><div className="chart-canvas"><ResponsiveContainer width="100%" height={222}><AreaChart data={data} margin={{ top: 8, right: 4, left: -22, bottom: 0 }}><defs><linearGradient id="chart-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#67c99a" stopOpacity={0.32} /><stop offset="100%" stopColor="#67c99a" stopOpacity={0} /></linearGradient></defs><CartesianGrid stroke="#28323d" strokeDasharray="3 6" vertical={false} /><XAxis dataKey="timestamp" tickLine={false} axisLine={false} tick={{ fill: "#7f8b97", fontSize: 10 }} /><YAxis tickLine={false} axisLine={false} tick={{ fill: "#7f8b97", fontSize: 10 }} /><Tooltip contentStyle={{ background: "#141b22", border: "1px solid #2d3844", borderRadius: 10 }} labelStyle={{ color: "#aeb8c1" }} /><Area type="monotone" dataKey="value" stroke="#67c99a" strokeWidth={2} fill="url(#chart-fill)" /></AreaChart></ResponsiveContainer></div></section>;
}

export default function Home() {
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [active, setActive] = useState("Overview");
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const loadDashboard = async () => {
    setRefreshing(true); setError(null);
    try {
      const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
      const response = await fetch(`${apiUrl}/api/dashboard/overview`, { cache: "no-store" });
      if (!response.ok) throw new Error();
      setDashboard((await response.json()) as Dashboard);
    } catch { setError("Dashboard data is unavailable. Confirm that the API is running, then retry."); }
    finally { setRefreshing(false); }
  };

  useEffect(() => {
    const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
    void fetch(`${apiUrl}/api/dashboard/overview`, { cache: "no-store" })
      .then((response) => {
        if (!response.ok) throw new Error();
        return response.json() as Promise<Dashboard>;
      })
      .then(setDashboard)
      .catch(() => setError("Dashboard data is unavailable. Confirm that the API is running, then retry."));
  }, []);
  const cpuData = useMemo(() => dashboard?.series.cpu ?? [], [dashboard]);
  const chooseSection = (name: string) => { setActive(name); setMobileOpen(false); };

  return <div className={`app-shell ${collapsed ? "sidebar-collapsed" : ""}`}>
    <aside className={`sidebar ${mobileOpen ? "mobile-open" : ""}`} aria-label="Primary navigation">
      <div className="brand-row"><div className="brand-mark">ID</div><span className="brand-name">IntelliDeploy</span><button className="icon-button collapse-button" onClick={() => setCollapsed(!collapsed)} aria-label="Collapse sidebar">{collapsed ? <ChevronRight size={18} /> : <ChevronLeft size={18} />}</button></div>
      <nav className="nav-list">{navigation.map(([name, Icon]) => <button key={name} className={`nav-item ${active === name ? "active" : ""}`} onClick={() => chooseSection(name)} title={name}><Icon size={18} strokeWidth={1.7} /><span>{name}</span></button>)}</nav>
      <div className="sidebar-bottom"><button className="nav-item" onClick={() => chooseSection("Settings")} title="Settings"><CloudCog size={18} strokeWidth={1.7} /><span>Settings</span></button><div className="environment-card"><span className="status-pip good" /><div><strong>Local environment</strong><small>Development only</small></div></div></div>
    </aside>
    {mobileOpen && <button className="sidebar-scrim" aria-label="Close navigation" onClick={() => setMobileOpen(false)} />}
    <main className="workspace">
      <header className="workspace-header"><div className="title-group"><button className="icon-button menu-button" onClick={() => setMobileOpen(true)} aria-label="Open navigation"><Menu size={20} /></button><div><p className="section-kicker">Control plane</p><h1>{active}</h1></div></div><div className="header-actions"><button className="icon-button" aria-label="Notifications"><Bell size={18} strokeWidth={1.7} /></button><button className="refresh-button" onClick={() => void loadDashboard()} disabled={refreshing}><RefreshCw size={15} className={refreshing ? "spin" : ""} />{refreshing ? "Refreshing" : "Refresh"}</button><div className="operator">HN</div></div></header>
      {active !== "Overview" ? <section className="module-placeholder"><div className="placeholder-icon"><Cable size={24} strokeWidth={1.4} /></div><h2>{active} is prepared for its next module.</h2><p>The navigation works today. This section will connect to real records when its backend integration is implemented.</p><button className="refresh-button" onClick={() => chooseSection("Overview")}>Back to overview</button></section> : <div className="dashboard-content">
        {error && <section className="error-banner"><CircleAlert size={18} /><div><strong>Could not load the overview</strong><p>{error}</p></div><button onClick={() => void loadDashboard()}>Retry</button></section>}
        {!dashboard && !error ? <div className="skeleton-layout" aria-label="Loading dashboard"><div className="skeleton title-skeleton" /><div className="metric-grid">{Array.from({ length: 4 }).map((_, index) => <div className="skeleton metric-skeleton" key={index} />)}</div><div className="skeleton chart-skeleton" /></div> : dashboard && <>
          <section className="overview-intro"><div><p className="section-kicker">{dashboard.environment}</p><h2>System posture at a glance.</h2><p>Counts below are current platform records. Telemetry stays empty until a monitoring source is connected.</p></div><div className="service-summary"><span className={`status-pip ${dashboard.services.api === "ok" ? "good" : "bad"}`} /><span>API {dashboard.services.api}</span><span className="separator">/</span><span className={`status-pip ${dashboard.services.database === "ok" ? "good" : "bad"}`} /><span>Database {dashboard.services.database}</span></div></section>
          <section className="metric-grid">{metricCards.map(([label, key, Icon, detail]) => <MetricCard key={key} label={label} value={dashboard.metrics[key]} detail={detail} Icon={Icon} />)}</section>
          <section className="health-strip"><div><HeartPulse size={19} strokeWidth={1.65} /><div><span>Infrastructure health</span><strong>{dashboard.services.monitoring === "not_configured" ? "Monitoring not configured" : "Collecting telemetry"}</strong></div></div><div><Radar size={19} strokeWidth={1.65} /><div><span>AI failure predictions</span><strong>{dashboard.metrics.failure_predictions} open predictions</strong></div></div><div><ScanSearch size={19} strokeWidth={1.65} /><div><span>Security vulnerabilities</span><strong>{dashboard.metrics.security_vulnerabilities} detected</strong></div></div><div><CircleAlert size={19} strokeWidth={1.65} /><div><span>Active incidents</span><strong>{dashboard.metrics.active_incidents} active</strong></div></div></section>
          {cpuData.length ? <LiveChart title="CPU utilization" data={cpuData} /> : <EmptyChart title="CPU utilization" source="Prometheus integration not configured" />}
          <section className="analytics-grid"><EmptyChart title="Memory utilization" source="Prometheus integration not configured" /><EmptyChart title="Network traffic" source="Prometheus integration not configured" /><EmptyChart title="Deployment frequency" source="No pipeline runs recorded" /><EmptyChart title="Deployment success rate" source="No pipeline runs recorded" /><EmptyChart title="Application response time" source="Application telemetry not configured" /><EmptyChart title="Incident history" source="No incidents recorded" /></section>
          <section className="two-column"><section className="panel activity-panel"><div className="panel-heading"><div><h2>Recent activity</h2><p>Platform events from connected modules</p></div></div><div className="empty-activity"><GitBranch size={22} strokeWidth={1.25} /><strong>No activity yet</strong><p>Register a project and connect a repository to start recording events.</p></div></section><section className="panel activity-panel"><div className="panel-heading"><div><h2>Deployment readiness</h2><p>Current delivery posture</p></div></div><div className="empty-activity"><PlayCircle size={22} strokeWidth={1.25} /><strong>No application connected</strong><p>Connect a repository in the Projects module to track pipelines and deployments here.</p></div></section></section>
        </>}
      </div>}
    </main>
  </div>;
}
