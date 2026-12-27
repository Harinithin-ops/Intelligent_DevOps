"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Bell,
  ChevronLeft,
  ChevronRight,
  GitBranch,
  Menu,
  RefreshCw,
  Search,
  X,
} from "lucide-react";

import { Connections } from "@/components/Connections";
import { DockerWorkspace } from "@/components/DockerWorkspace";
import { OperationsSection } from "@/components/OperationsSections";
import { OverviewSection } from "@/components/OverviewSection";
import { ProjectsSection } from "@/components/ProjectsSection";
import { ProjectImport } from "@/components/ProjectImport";
import { ProjectReports } from "@/components/ProjectReports";
import { PublicLinks } from "@/components/PublicPage";
import { apiRequest, getApiBaseUrl, setCsrfToken } from "@/services/api";
import type { DashboardOverview, PaginatedProjects, Project, User } from "@/types/api";

import { destinationFor, destinationFromUrl, destinations, pages } from "./workspace-navigation";

export default function Home() {
  const [dashboard, setDashboard] = useState<DashboardOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [active, setActive] = useState("Overview");
  const [sourceProjectId, setSourceProjectId] = useState<string>();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [user, setUser] = useState<User | null>(null);
  const [projectId, selectProject] = useState("");
  const [searchRequest, requestSearch] = useState(0);
  const [filter, setFilter] = useState("");
  const current = destinationFor(active);
  const page = current.page;
  const query = filter.trim().toLowerCase();
  const searchResults = query ? destinations.filter(({ page, tab }) =>
    [page.label, tab.label, tab.section, ...(tab.aliases ?? [])]
      .some(label => label.toLowerCase().includes(query)),
  ) : [];
  useEffect(() => {
    function restore() {
      setActive(destinationFromUrl(new URL(window.location.href)).tab.section);
      setSourceProjectId(undefined);
      setFilter("");
      setMobileOpen(false);
    }
    window.addEventListener("popstate", restore);
    return () => window.removeEventListener("popstate", restore);
  }, []);


  useEffect(() => {
    if (!searchRequest) return;
    const frame = requestAnimationFrame(() => document.getElementById("section-search")?.focus());
    return () => cancelAnimationFrame(frame);
  }, [searchRequest]);

  useEffect(() => {
    function shortcuts(event: KeyboardEvent) {
      if (event.key === "Escape") {
        if (mobileOpen) document.getElementById("open-navigation")?.focus();
        setMobileOpen(false);
        setFilter("");
      }
      if (user && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setCollapsed(false);
        setMobileOpen(window.matchMedia("(max-width: 760px)").matches);
        requestSearch(previous => previous + 1);
      }
    }
    window.addEventListener("keydown", shortcuts);
    return () => window.removeEventListener("keydown", shortcuts);
  }, [user, mobileOpen]);
  const [refreshing, setRefreshing] = useState(false);
  const [checkingSession, setCheckingSession] = useState(true);
  const [submittingAuth, setSubmittingAuth] = useState(false);
  const [authError, setAuthError] = useState("");
  const [githubSignInConfigured, setGithubSignInConfigured] = useState(false);
  const [confirmGithub, setConfirmGithub] = useState(false);
  const [localDemo, setLocalDemo] = useState(false);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [projects, setProjects] = useState<Project[]>([]);
  const [totalProjects, setTotalProjects] = useState(0);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [pageOffset, setPageOffset] = useState(0);
  const pageLimit = 10;

  useEffect(() => {
    void apiRequest<{ configured: boolean; local_demo: boolean }>("/api/auth/github/status")
      .then((status) => { setGithubSignInConfigured(status.configured); setLocalDemo(status.local_demo); })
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
      github_password_required: "To link GitHub, sign in with your existing IntelliDeploy email and password within five minutes.",
      github_account_disabled: "This IntelliDeploy account is disabled. Contact your administrator.",
    };
    const timer = window.setTimeout(() => {
      setConfirmGithub(code === "github_password_required");
      setAuthError(messages[code] ?? "GitHub sign-in failed. Please try again.");
    }, 0);
    window.history.replaceState({}, "", window.location.pathname + (params.get("tab") ? "?tab=" + encodeURIComponent(params.get("tab")!) : ""));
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

  // The Docker deep link also survives the GitHub sign-in redirect.
  const openRequestedWorkspace = () => {
    if (sessionStorage.getItem("intellideploy.approveDocker") === "yes") {
      sessionStorage.removeItem("intellideploy.approveDocker");
      window.history.replaceState(null, "", "/settings?tab=connections&device=docker");
    } else if (sessionStorage.getItem("intellideploy.openDocker") === "yes") {
      sessionStorage.removeItem("intellideploy.openDocker");
      window.history.replaceState(null, "", destinationFor("Docker").href);
    }
    setActive(destinationFromUrl(new URL(window.location.href)).tab.section);
  };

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
    const url = new URL(window.location.href);
    if (url.searchParams.get("device") === "docker") sessionStorage.setItem("intellideploy.approveDocker", "yes");
    if (url.searchParams.get("connect") === "docker") {
      sessionStorage.setItem("intellideploy.openDocker", "yes");
      url.searchParams.delete("connect");
      window.history.replaceState(null, "", url);
    }
    void (async () => {
      try {
        const account = await apiRequest<User>("/api/auth/me");
        if (cancelled) return;
        setCsrfToken(account.csrf_token);
        setUser(account);
        openRequestedWorkspace();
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
      const account = await apiRequest<User>(`/api/auth/${authMode === "login" ? (confirmGithub ? "login?confirm_github=true" : "login") : "register"}`, {
        method: "POST",
        body: JSON.stringify({
          email: form.get("email"),
          password: form.get("password"),
        }),
      });
      setCsrfToken(account.csrf_token);
      setUser(account);
      setConfirmGithub(false);
      openRequestedWorkspace();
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
    selectProject("");
    setDashboard(null);
    setProjects([]);
    setTotalProjects(0);
    setProjectError(null);
    setPageOffset(0);
    window.history.replaceState(null, "", "/");
    setActive("Overview");
    setFilter("");
    setMobileOpen(false);
  };

  const chooseSection = (name: string, sourceProject?: string) => {
    setFilter("");
    window.scrollTo(0, 0);
    const destination = destinationFor(name);
    if (window.location.pathname + window.location.search !== destination.href) {
      window.history.pushState(null, "", destination.href);
    }
    setActive(destination.tab.section);
    setSourceProjectId(sourceProject);
    requestAnimationFrame(() => document.getElementById("workspace-title")?.focus({ preventScroll: true }));
    setMobileOpen(false);
  };

  if (checkingSession) {
    return <main className="auth-screen"><p className="auth-copy" role="status">Checking your session…</p></main>;
  }

  if (!user) {
    return (
      <main className="auth-screen">
        <div className="welcome">
          <aside className="landscape" aria-hidden="true">
            <svg viewBox="0 0 480 600" preserveAspectRatio="xMidYMid slice" fill="none">
              <defs>
                <linearGradient id="sky" x2="0" y2="1">
                  <stop stopColor="#30275f"/><stop offset=".45" stopColor="#9476de"/>
                  <stop offset=".69" stopColor="#ffac91"/><stop offset="1" stopColor="#ffdb98"/>
                </linearGradient>
                <pattern id="stars" width="137" height="127" patternUnits="userSpaceOnUse">
                  <path d="M12 36h2m55 48h1m44-72h1m-11 94h2" stroke="#fff" strokeOpacity=".65" strokeLinecap="round"/>
                </pattern>
              </defs>
              <path fill="url(#sky)" d="M0 0h480v600H0z"/>
              <path fill="url(#stars)" d="M0 0h480v360H0z"/>
              <g className="sunrise" fill="#ffe4b5">
                <circle cx="312" cy="345" r="104" opacity=".13"/>
                <circle cx="312" cy="345" r="86" opacity=".22"/>
                <circle cx="312" cy="345" r="68"/>
              </g>
              <path fill="#936da7" d="M0 370l88-39 64 26 64-19 112 41 152-72v293H0z"/>
              <path fill="#584688" d="M0 295l78 55 50 8 137 70 215-84v256H0z"/>
              <path fill="#393268" d="M0 448l137-40 78 21 160-65 49-4 56-38v278H0z"/>
              <path fill="#211f46" d="M0 379q160 38 274 109l206-72v184H0z"/>
              <path fill="#15152e" d="M0 563Q282 490 480 398v202H0z"/>
              <g stroke="#ffcfaa" strokeWidth="2">
                <path d="M-5 540H96c60 0 60-76 120-76h90c60 0 60 76 120 76h65" opacity=".5"/>
                <path className="branch-line" pathLength="1" d="M-5 540H96c60 0 60-76 120-76h90c60 0 60 76 120 76h65"/>
                <path d="M96 540h330" opacity=".55"/>
                <g fill="#201c40"><circle cx="96" cy="540" r="6"/><circle cx="260" cy="464" r="6"/><circle cx="426" cy="540" r="6"/></g>
              </g>
            </svg>
            <p>From commit<br/>to production.</p>
          </aside>
        <form className="auth-card" onSubmit={submitAuth}>
          <div className="wordmark"><span className="brand-mark"><GitBranch size={18}/></span> IntelliDeploy</div>
          <h1>{authMode === "login" ? "Sign in" : "Create your account"}</h1>
          {githubSignInConfigured && (
          <div className="auth-integrations" aria-label="Available integrations">
            <a className="auth-provider" href={`${getApiBaseUrl()}/api/auth/github`}>
              <GitBranch size={17} /> Continue with GitHub
            </a>
          </div>
          )}
          {localDemo && (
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
            {submittingAuth ? "Signing in…" : authMode === "login" ? (confirmGithub ? "Verify password and link GitHub" : "Sign in") : "Create account"}
          </button>
          <button
            type="button"
            className="text-button"
            onClick={() => {
              setConfirmGithub(false);
              setAuthMode(authMode === "login" ? "register" : "login");
              setAuthError("");
            }}
          >
            {authMode === "login" ? "Create an account" : "Back to sign in"}
          </button>
          <PublicLinks />
        </form>
        </div>
      </main>
    );
  }

  return (
    <div className={`app-shell ${collapsed && !mobileOpen ? "sidebar-collapsed" : ""}`}>
      <aside className={`sidebar ${mobileOpen ? "mobile-open" : ""}`} aria-label="Primary navigation">
        <div className="brand-row">
          <div className="brand-mark"><GitBranch size={18}/></div>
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
          <input id="section-search" type="search" placeholder="Find a page or tab" aria-label="Find a section"
            value={filter} onChange={event => setFilter(event.target.value)}
            onKeyDown={event => {
              if (event.key === "Enter" && searchResults.length) chooseSection(searchResults[0].tab.section);
            }} />
          {!filter && <kbd>Ctrl K</kbd>}
        </label>
        <nav className="nav-list" aria-label={query ? "Search results" : "Workspace pages"}>
          {query ? searchResults.length ? searchResults.map(({ page, tab }) => (
            <button className="nav-item" key={tab.section} onClick={() => chooseSection(tab.section)}>
              <page.icon size={18} /><span>{page.label}{tab.id && " / " + tab.label}</span>
            </button>
          )) : <p role="status">No matching pages or tabs</p> : pages.filter(item => item.path !== "settings").map(item => (
            <button className={`nav-item ${page.path === item.path ? "active" : ""}`} key={item.path}
              title={item.label} aria-current={page.path === item.path ? "page" : undefined}
              onClick={() => chooseSection(item.tabs[0].section)}>
              <item.icon size={18} strokeWidth={1.7} /><span>{item.label}</span>
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          {pages.filter(item => item.path === "settings").map(item => (
            <button className={`nav-item ${page.path === item.path ? "active" : ""}`} key={item.path}
              title={item.label} aria-current={page.path === item.path ? "page" : undefined}
              onClick={() => chooseSection(item.tabs[0].section)}>
              <item.icon size={18} strokeWidth={1.7} /><span>{item.label}</span>
            </button>
          ))}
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
            <button id="open-navigation" className="icon-button menu-button" aria-expanded={mobileOpen} onClick={() => setMobileOpen(true)} aria-label="Open navigation">
              <Menu size={20} />
            </button>
            <div>
              <h1 tabIndex={-1} id="workspace-title" className="ts-title">{page.label}</h1>
            </div>
          </div>
          <div className="header-actions">
            <button className="refresh-button" onClick={() => void signOut()}>
              Sign out
            </button>
            <button className="icon-button incident-link" title="Open incident management" aria-label="Open incident management" onClick={() => chooseSection("Incident Management")}>
              <Bell size={18} strokeWidth={1.7} />
              {!!dashboard?.metrics.active_incidents && <span>{dashboard.metrics.active_incidents}</span>}
            </button>
            {active === "Overview" && <button className="refresh-button" aria-label="Refresh overview" onClick={() => void loadDashboard()} disabled={refreshing}>
              <RefreshCw size={15} className={refreshing ? "spin" : ""} />
              <span>{refreshing ? "Refreshing" : "Refresh"}</span>
            </button>}
          </div>
        </header>

        {page.path && <nav className="workspace-tabs" aria-label={page.label + " tabs"}>
          {destinations.filter(entry => entry.page.path === page.path).map(({tab, href}) => (
            <a key={tab.id} href={href} aria-current={tab.id === current.tab.id ? "page" : undefined}
              onClick={event => {
                if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
                event.preventDefault();
                chooseSection(tab.section);
              }}>{tab.label}</a>
          ))}
        </nav>}
        {active === "Overview" ? (
          <OverviewSection
            dashboard={dashboard}
            error={error}
            onRetry={() => void loadDashboard()}
            onNavigate={chooseSection}
            projectId={projectId}
            selectProject={selectProject}
          />
        ) : active === "Connections" ? (
          <Connections projectId={sourceProjectId} onOpenProjects={() => chooseSection("Project reports")}
            onProjectChange={async () => { await Promise.all([loadProjects(), loadDashboard()]); }} />
        ) : active === "Docker" ? (
          <DockerWorkspace onOpenConnections={() => chooseSection("Connections")} />
        ) : active === "Project reports" ? (
          <>
          <div className="dashboard-content"><ProjectImport onOpenConnections={() => chooseSection("Connections")} onImported={async () => {
            setPageOffset(0);
            await Promise.all([loadProjects(0), loadDashboard()]);
          }} /></div>
          <ProjectReports openConnections={() => chooseSection("Connections")} openImport={() => document.getElementById("project-import-title")?.scrollIntoView()}
            connected={!!user.github_connected} onConnected={async () => {
            setPageOffset(0);
            await Promise.all([loadProjects(0), loadDashboard()]);
          }}/>
          </>
        ) : active === "Projects" ? (
          <ProjectsSection
            onEditSources={(id) => chooseSection("Connections", id)}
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
          <OperationsSection services={dashboard?.services}
            section={active}
            onOpenDocker={() => chooseSection("Docker")}
            projectId={projectId}
            selectProject={selectProject}
            user={user}
            onRefreshDashboard={loadDashboard}
          />
        )}
      </main>
    </div>
  );
}
