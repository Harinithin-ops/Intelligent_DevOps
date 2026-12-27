import { Activity, CloudCog, FolderGit2, Gauge, GitBranch, ScanSearch, type LucideIcon } from "lucide-react";

type Tab = { id: string; label: string; section: string; aliases?: readonly string[] };
type Page = { path: string; label: string; icon: LucideIcon; tabs: readonly Tab[] };

export const pages: readonly Page[] = [
  { path: "", label: "Overview", icon: Gauge, tabs: [{ id: "", label: "Overview", section: "Overview" }] },
  { path: "projects", label: "Projects", icon: FolderGit2, tabs: [
    { id: "connected", label: "Connected", section: "Projects" },
    { id: "import", label: "Import", section: "Project reports" },
  ] },
  { path: "delivery", label: "Delivery", icon: GitBranch, tabs: [
    { id: "timeline", label: "Timeline", section: "Timeline" },
    { id: "workflows", label: "Workflows", section: "CI/CD Pipelines" },
    { id: "deployments", label: "Deployments", section: "Deployments" },
  ] },
  { path: "monitoring", label: "Monitoring", icon: Activity, tabs: [
    { id: "websites", label: "Websites", section: "Live Monitoring", aliases: ["Infrastructure"] },
    { id: "containers", label: "Containers", section: "Docker" },
    { id: "alerts", label: "Alerts and incidents", section: "Incident Management" },
    { id: "recovery", label: "Recovery", section: "Self-Healing" },
  ] },
  { path: "insights", label: "Insights", icon: ScanSearch, tabs: [
    { id: "ai", label: "AI", section: "AI Intelligence" },
    { id: "security", label: "Security", section: "Security Scanner" },
    { id: "cost", label: "Cost", section: "Cost Optimization" },
  ] },
  { path: "settings", label: "Settings", icon: CloudCog, tabs: [
    { id: "connections", label: "Connections", section: "Connections" },
    { id: "account", label: "Account", section: "Settings" },
    { id: "developer", label: "Developer", section: "Developer" },
    { id: "audit-log", label: "Audit log", section: "Audit log" },
  ] },
];

export const destinations = pages.flatMap(page =>
  page.tabs.map(tab => ({ page, tab, href: "/" + page.path + (tab.id ? "?tab=" + tab.id : "") })),
);

export function destinationFor(section: string) {
  return destinations.find(({tab}) => tab.section === section || tab.aliases?.includes(section))
    ?? destinations[0];
}

export function destinationFromUrl(url: URL) {
  const path = url.pathname.replace(/^\/|\/$/g, "");
  const tab = url.searchParams.get("tab");
  return destinations.find(entry => entry.page.path === path && entry.tab.id === tab)
    ?? destinations.find(entry => entry.page.path === path)
    ?? destinations[0];
}
