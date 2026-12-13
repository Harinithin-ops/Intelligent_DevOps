"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Bell,
  Bot,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  CloudCog,
  Coins,
  FolderGit2,
  Gauge,
  GitBranch,
  HeartPulse,
  Menu,
  PlayCircle,
  RefreshCw,
  ScanSearch,
  Search,
  X,
  ServerCog,
} from "lucide-react";

import { OperationsSection } from "@/components/OperationsSections";
import { OverviewSection } from "@/components/OverviewSection";
import { ProjectsSection } from "@/components/ProjectsSection";
import { apiRequest, getApiBaseUrl, setCsrfToken } from "@/services/api";
import type { DashboardOverview, PaginatedProjects, Project, User } from "@/types/api";

const navigation = [
  { title: "Workspace", items: [["Overview", Gauge], ["Projects", FolderGit2]] },
  { title: "Delivery", items: [["CI/CD Pipelines", GitBranch], ["Deployments", PlayCircle]] },
  { title: "Operations", items: [["Infrastructure", ServerCog], ["Live Monitoring", Activity], ["Self-Healing", HeartPulse], ["Incident Management", CircleAlert]] },
  { title: "Insights", items: [["AI Intelligence", Bot], ["Security Scanner", ScanSearch], ["Cost Optimization", Coins]] },
] as const;

export default function Home() {
  const [dashboard, setDashboard] = useState<DashboardOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [active, setActive] = useState("Overview");
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [user, setUser] = useState<User | null>(null);
  const [filter, setFilter] = useState("");
  const groups = navigation.map(group => ({
    title: group.title,
    items: group.items.filter(([name]) => name.toLowerCase().includes(filter.trim().toLowerCase())),
  })).filter(group => group.items.length);

  useEffect(() => {
    function shortcuts(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setMobileOpen(false);
        setFilter("");
      }
      if (user && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setCollapsed(false);
        setMobileOpen(window.matchMedia("(max-width: 760px)").matches);
        requestAnimationFrame(() => document.getElementById("section-search")?.focus());
      }
    }
    window.addEventListener("keydown", shortcuts);
    return () => window.removeEventListener("keydown", shortcuts);
  }, [user]);
  const [refreshing, setRefreshing] = useState(false);
  const [checkingSession, setCheckingSession] = useState(true);
  const [submittingAuth, setSubmittingAuth] = useState(false);
  const [authError, setAuthError] = useState("");
  const [githubSignInConfigured, setGithubSignInConfigured] = useState(false);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [projects, setProjects] = useState<Project[]>([]);
  const [totalProjects, setTotalProjects] = useState(0);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [pageOffset, setPageOffset] = useState(0);
  const pageLimit = 10;

  useEffect(() => {
    void apiRequest<{ configured: boolean }>("/api/auth/github/status")
      .then((status) => setGithubSignInConfigured(status.configured))
      .catch(() => setGithubSignInConfigured(false));
    const params = new URLSearchParams(window.location.search);
    const code = params.get("auth_error");
    if (!code) return;
    const messages: Record<string, string> = {
      github_not_configured: "GitHub sign-in needs GITHUB_APP_CLIENT_ID, GITHUB_APP_CLIENT_SECRET, and the exact callback URL in the backend .env.",
      github_cancelled: "GitHub sign-in was cancelled.",
      github_state_invalid: "GitHub sign-in expired or failed its security check. Please try again.",
      github_token_failed: "GitHub did not issue an access token. Check the OAuth App credentials and callback URL.",
      github_exchange_failed: "IntelliDeploy could not verify your GitHub account. Check the App credentials and try again.",
      github_email_unavailable: "GitHub did not return a verified email address. Add and verify an email in GitHub, then try again.",
      github_account_conflict: "This email is already linked to a different GitHub account. Sign in with the linked account or use a different email.",
      github_account_disabled: "This IntelliDeploy account is disabled. Contact your administrator.",
    };
    const timer = window.setTimeout(() => setAuthError(messages[code] ?? "GitHub sign-in failed. Please try again."), 0);
    window.history.replaceState({}, "", window.location.pathname);
    return () => window.clearTimeout(timer);
  }, []);

  const loadProjects = useCallback(async (offset = pageOffset) => {
    setProjectError(null);
    try {
      const data = await apiRequest<PaginatedProjects>(`/api/projects?limit=${pageLimit}&offset=${offset}`);
      setProjects(data.items);
      setTotalProjects(data.total);
    } catch (e) {
      setProjectError(e instanceof Error ? e.message : "Could not load projects for this IntelliDeploy account.");
    }
  }, [pageOffset]);

  const loadDashboard = useCallback(async () => {
    setRefreshing(true);
    setError(null);
    try {
      const data = await apiRequest<DashboardOverview>("/api/dashboard/overview");
      setDashboard(data);
    } catch {
      setError("Dashboard data is unavailable. Confirm that the API is running, then retry.");
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const account = await apiRequest<User>("/api/auth/me");
        if (cancelled) return;
        setCsrfToken(account.csrf_token);
        setUser(account);
        setCheckingSession(false);
        try {
        const [overviewResult, projectResult] = await Promise.allSettled([
          apiRequest<DashboardOverview>("/api/dashboard/overview"),
          apiRequest<PaginatedProjects>(`/api/projects?limit=${pageLimit}&offset=0`),
        ]);
        if (!cancelled && overviewResult.status === "fulfilled") setDashboard(overviewResult.value);
        if (!cancelled && projectResult.status === "fulfilled") {
          setProjects(projectResult.value.items);
          setTotalProjects(projectResult.value.total);
        } else if (!cancelled && projectResult.status === "rejected") {
          setProjectError(projectResult.reason instanceof Error ? projectResult.reason.message : "Could not load projects.");
        }
        if (!cancelled && overviewResult.status === "rejected") setError("Dashboard data is unavailable. Confirm that the API is running, then retry.");
        } catch {
          if (!cancelled) setError("You are signed in, but workspace data could not be loaded. Check the API and retry.");
        }
      } catch {
        // Not signed in yet
      } finally {
        if (!cancelled) setCheckingSession(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const submitAuth = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setAuthError("");
    setError(null);
    setSubmittingAuth(true);
    const form = new FormData(event.currentTarget);
    try {
      const account = await apiRequest<User>(`/api/auth/${authMode === "login" ? "login" : "register"}`, {
        method: "POST",
        body: JSON.stringify({
          email: form.get("email"),
          password: form.get("password"),
        }),
      });
      setCsrfToken(account.csrf_token);
      setUser(account);
      setCheckingSession(false);
      try {
        await Promise.all([loadDashboard(), loadProjects(0)]);
      } catch {
        setError("You are signed in, but dashboard data could not be loaded. Check the API and retry.");
      }
    } catch (e) {
      setAuthError(e instanceof Error ? e.message : "Sign-in failed");
    } finally {
      setSubmittingAuth(false);
    }
  };

  const enterDemo = async () => {
    setAuthError("");
    setError(null);
    setSubmittingAuth(true);
    try {
      const account = await apiRequest<User>("/api/auth/demo", { method: "POST" });
      setCsrfToken(account.csrf_token);
      setUser(account);
      setCheckingSession(false);
      try {
        await Promise.all([loadDashboard(), loadProjects(0)]);
      } catch {
        setError("The demo session is active, but dashboard data could not be loaded. Check that the API is running.");
      }
    } catch (e) {
      setAuthError(e instanceof Error ? e.message : "Could not open the demo workspace");
    } finally {
      setSubmittingAuth(false);
    }
  };

  const signOut = async () => {
    try {
      await apiRequest<void>("/api/auth/logout", { method: "POST" });
    } catch {
      window.alert("Sign out failed. Please check your connection and try again.");
      return;
    }
    setUser(null);
    setDashboard(null);
    setProjects([]);
    setTotalProjects(0);
    setProjectError(null);
    setPageOffset(0);
    setActive("Overview");
    setFilter("");
    setMobileOpen(false);
  };

  const chooseSection = (name: string) => {
    setFilter("");
    window.scrollTo(0, 0);
    setActive(name);
    setMobileOpen(false);
  };

  if (checkingSession) {
    return <main className="auth-screen"><p className="auth-copy" role="status">Checking your session…</p></main>;
  }

  if (!user) {
    return (
      <main className="auth-screen">
        <form className="auth-card" onSubmit={submitAuth}>
          <div className="brand-mark">ID</div>
          <p className="section-kicker">IntelliDeploy</p>
          <h1>{authMode === "login" ? "Sign in" : "Create your account"}</h1>
          {githubSignInConfigured && (
          <div className="auth-integrations" aria-label="Available integrations">
            <a className="auth-provider" href={`${getApiBaseUrl()}/api/auth/github`}>
              <GitBranch size={17} /> Continue with GitHub
            </a>
          </div>
          )}
          {process.env.NODE_ENV === "development" && (
            <div className="demo-access">
              <button className="refresh-button auth-submit" type="button" onClick={() => void enterDemo()} disabled={submittingAuth}>
                {submittingAuth ? "Opening workspace…" : "Open demo workspace"}
              </button>
              <small>Local development demo account: demo@intellideploy.local</small>
            </div>
          )}
          <label>
            Email
            <input name="email" type="email" autoComplete="email" required />
          </label>
          <label>
            Password
            <input
              name="password"
              type="password"
              minLength={12}
              autoComplete={authMode === "login" ? "current-password" : "new-password"}
              required
            />
            <small>Use at least 12 characters.</small>
          </label>
          {authError && <p className="form-error">{authError}</p>}
          <button className="refresh-button auth-submit" type="submit" disabled={submittingAuth}>
            {submittingAuth ? "Signing in…" : authMode === "login" ? "Sign in" : "Create account"}
          </button>
          <button
            type="button"
            className="text-button"
            onClick={() => {
              setAuthMode(authMode === "login" ? "register" : "login");
              setAuthError("");
            }}
          >
            {authMode === "login" ? "Create an account" : "Back to sign in"}
          </button>
        </form>
      </main>
    );
  }

  return (
    <div className={`app-shell ${collapsed && !mobileOpen ? "sidebar-collapsed" : ""}`}>
      <aside className={`sidebar ${mobileOpen ? "mobile-open" : ""}`} aria-label="Primary navigation">
        <div className="brand-row">
          <div className="brand-mark">ID</div>
          <span className="brand-name">IntelliDeploy</span>
          <button
            className="icon-button collapse-button"
            onClick={() => { setFilter(""); setCollapsed(!collapsed); }}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? <ChevronRight size={18} /> : <ChevronLeft size={18} />}
          </button>
          <button className="icon-button menu-button" aria-label="Close menu" onClick={() => setMobileOpen(false)}><X size={18} /></button>
        </div>
        <label className="section-search">
          <Search size={16} />
          <input id="section-search" type="search" placeholder="Find a section" aria-label="Find a section"
            value={filter} onChange={event => setFilter(event.target.value)}
            onKeyDown={event => {
              if (event.key === "Enter" && groups.length) chooseSection(groups[0].items[0][0]);
            }} />
          {!filter && <kbd>Ctrl K</kbd>}
        </label>
        <nav className="nav-list">
          {!groups.length && <p role="status">No matching sections</p>}
          {groups.map((group) => (
            <div className="nav-group" key={group.title}>
              <p className="nav-group-title">{group.title}</p>
              {group.items.map(([name, Icon]) => (
                <button
                  key={name}
                  className={`nav-item ${active === name ? "active" : ""}`}
                  onClick={() => chooseSection(name)}
                  title={name}
                  aria-current={active === name ? "page" : undefined}
                >
                  <Icon size={18} strokeWidth={1.7} />
                  <span>{name}</span>
                </button>
              ))}
            </div>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <button
            className={`nav-item ${active === "Settings" ? "active" : ""}`}
            onClick={() => chooseSection("Settings")}
            title="Settings"
          >
            <CloudCog size={18} strokeWidth={1.7} />
            <span>Settings</span>
          </button>
          <div className="environment-card">
            <span className={`status-pip ${!error && dashboard?.services.database === "ok" ? "good" : ""}`} />
            <div>
              <strong>{dashboard?.environment ?? "Workspace"}</strong>
              <small>{user.email}</small>
            </div>
          </div>
        </div>
      </aside>

      {mobileOpen && (
        <button className="sidebar-scrim" aria-label="Close navigation" onClick={() => setMobileOpen(false)} />
      )}

      <main className="workspace">
        <header className="workspace-header">
          <div className="title-group">
            <button className="icon-button menu-button" onClick={() => setMobileOpen(true)} aria-label="Open navigation">
              <Menu size={20} />
            </button>
            <div>
              <h1>{active}</h1>
            </div>
          </div>
          <div className="header-actions">
            <button className="refresh-button" onClick={() => void signOut()}>
              Sign out
            </button>
            <button className="icon-button" aria-label="Notifications" onClick={() => chooseSection("Incident Management")}>
              <Bell size={18} strokeWidth={1.7} />
            </button>
            {active === "Overview" && <button className="refresh-button" aria-label="Refresh overview" onClick={() => void loadDashboard()} disabled={refreshing}>
              <RefreshCw size={15} className={refreshing ? "spin" : ""} />
              <span>{refreshing ? "Refreshing" : "Refresh"}</span>
            </button>}
          </div>
        </header>

        {active === "Overview" ? (
          <OverviewSection
            dashboard={dashboard}
            error={error}
            onRetry={() => void loadDashboard()}
            onNavigate={chooseSection}
          />
        ) : active === "Projects" ? (
          <ProjectsSection
            projects={projects}
            error={projectError}
            totalProjects={totalProjects}
            pageOffset={pageOffset}
            pageLimit={pageLimit}
            onChangePage={(offset) => {
              setPageOffset(offset);
              void loadProjects(offset);
            }}
            onRefreshProjects={() => loadProjects(pageOffset)}
            onRefreshDashboard={loadDashboard}
          />
        ) : (
          <OperationsSection
            key={active}
            section={active}
            projects={projects}
            user={user}
            onRefreshDashboard={loadDashboard}
          />
        )}
      </main>
    </div>
  );
}
