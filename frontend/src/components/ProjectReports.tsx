import { createContext, useContext, useEffect, useState } from "react";
import { Check, ExternalLink, GitBranch, Plus, RefreshCw } from "lucide-react";
import { apiRequest } from "@/services/api";

type Repo = {
  id: number; full_name: string; description: string | null; language: string | null;
  default_branch: string; private: boolean; archived: boolean; updated_at: string;
  stargazers_count: number; forks_count: number; open_issues_count: number;
};
type Entry = { title: string; date: string; detail: string; status: string; url: string };
type Project = { name: string; id: string; accountId: string; framework: string | null; repository?: string };
type Deployment = {
  uid: string; state: string; created: number; target: string | null; url: string;
  githubCommitMessage: string | null; githubCommitRef: string | null; githubCommitSha: string | null;
};
type Connection = { account: string; gh: string; vc: string; team: string; saved: boolean };
const empty = { account: "", gh: "", vc: "", team: "", saved: false };
const connectionPath = "/api/reports/vercel/connection";
const tabs = { runs: "Actions", commits: "Commits", pulls: "Pull requests", issues: "Issues & PRs", vercel: "Vercel" };
type Tab = keyof typeof tabs;
const date = (value: string | number) => new Date(value).toLocaleString();

function useReport<T>(path: string, token: string, interval = 0) {
  const [result, setResult] = useState<{ path: string; data?: T; error?: string }>({ path: "" });
  const [version, bump] = useState(0);
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    let timer: number;
    async function load() {
      try {
        const data = await apiRequest<T>("/api/reports/" + path, {
          signal: controller.signal,
          headers: token ? { Authorization: "Bearer " + token } : {},
        });
        if (controller.signal.aborted) return;
        setResult({ path, data });
        if (interval) timer = window.setTimeout(load, interval);
      } catch (err) {
        if (!controller.signal.aborted) setResult({ path, error: err instanceof Error ? err.message : "Report unavailable" });
      }
    }
    void load();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [path, token, interval, version]);
  const current = result.path === path ? result : undefined;
  const message = current?.error || (!current?.data && path ? "Loading records…" : "");
  return {
    data: current?.data,
    status: message && <p role="status">{message}</p>,
    refresh: <button className="refresh-button" onClick={() => {setResult({path: ""}); bump(v => v + 1);}}>
      <RefreshCw size={14}/> Refresh
    </button>,
  };
}

const ProjectLinks = createContext<{
  links: Record<string, string>;
  refresh: () => Promise<void>;
} | null>(null);

function ConnectProject({ source, token, team, githubToken }: { source: string; token: string; team?: string; githubToken?: string }) {
  const context = useContext(ProjectLinks)!;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [created, setCreated] = useState("");
  const [details, setDetails] = useState<{health_url?: string; github_url?: string; github_pending?: boolean} | null>(null);
  const name = context.links[source] || created;
  async function connect() {
    setBusy(true);
    setError("");
    try {
      const path = "/api/reports/links/" + source + (team ? "?team=" + encodeURIComponent(team) + "&allow_without_github=true" : "");
      const result = await apiRequest<{name: string; health_url?: string; github_url?: string; github_pending?: boolean}>(path, {
        method: "POST", headers: { ...(token && {Authorization: "Bearer " + token}),
          ...(githubToken && {"X-GitHub-Authorization": "Bearer " + githubToken}) },
      });
      setCreated(result.name);
      setDetails(result);
      await context.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Connection failed. Please retry.");
    } finally { setBusy(false); }
  }
  return <div className="inline-actions project-connect">
    {name ? <>
      <span role="status"><Check size={16}/> Connected to {name} in Projects</span>
      <button className="refresh-button" disabled={busy} onClick={connect}>
        <RefreshCw size={14}/>{busy ? "Syncing…" : "Sync details"}
      </button>
      {details && <div className="project-details">
        {details.github_url && <a href={details.github_url} target="_blank" rel="noreferrer">{details.github_url}</a>}
        {details.github_pending && <small>Vercel linked. Check GitHub in Connections, then sync again to add the repository.</small>}
        {details.health_url ? <a href={details.health_url} target="_blank" rel="noreferrer">{details.health_url}</a> :
          <small>No published website found. Connect the deployment from Vercel if available.</small>}
      </div>}
    </> :
      <button className="refresh-button" disabled={busy} onClick={connect}>
        <Plus size={16}/>{busy ? "Importing…" : "Import project"}
      </button>}
    {error && <small role="alert">{error}</small>}
  </div>;
}

export function ProjectReports({ connected, onConnected, openConnections, openImport }: {
  openConnections: () => void; openImport: () => void; connected: boolean; onConnected: () => Promise<void>;
}) {
  const [links, setLinks] = useState<Record<string, string>>({});
  useEffect(() => {
    const controller = new AbortController();
    apiRequest<Record<string,string>>("/api/reports/links", {signal: controller.signal})
      .then(result => setLinks(previous => ({...result, ...previous}))).catch(() => {});
    return () => controller.abort();
  }, []);
  async function refreshLinks() {
    await Promise.all([onConnected(), apiRequest<Record<string,string>>("/api/reports/links").then(setLinks)]);
  }
  const [settings, setSettings] = useState(empty);
  const [revision, setRevision] = useState(0);
  const [editing, setEditing] = useState(false);
  const [id, select] = useState(0);
  const [tab, setTab] = useState<Tab>("runs");
  const [page, setPage] = useState(1);
  const [catalog, showCatalog] = useState(false);
  const [savedGithub, setSavedGithub] = useState(false);
  const hasGithub = savedGithub || connected || !!settings.account || !!settings.gh;
  const hasVercel = settings.saved || !!settings.vc;
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    apiRequest<{status: string}>("/api/connections/github").then(result => {
      if (active && result.status !== "not connected") { setSavedGithub(true); setEditing(false); }
    }).catch(() => {});
    apiRequest<{saved: boolean; team: string}>(connectionPath).then(result => {
      if (active && result.saved) {
        setSettings({ ...empty, saved: true, team: result.team });
        showCatalog(true);
        setEditing(false);
      }
    }).catch(() => {
      if (active) setError("Could not check your saved connection. Refresh to try again.");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);
  async function disconnect() {
    if (settings.saved && !window.confirm("Remove the saved Vercel token from IntelliDeploy? The token will remain valid at Vercel.")) return;
    setBusy(true);
    setError("");
    try {
      if (settings.saved) await apiRequest(connectionPath, {method: "DELETE"});
      setSettings(empty); setRevision(v => v + 1); setEditing(!connected);
      setPage(1); select(0); setTab("runs"); showCatalog(false);
    } catch {
      setError("Could not disconnect. Check your session and retry.");
    } finally { setBusy(false); }
  }
  if (loading) return <div className="dashboard-content"><p role="status">Checking saved connections…</p></div>;
  return <div className="dashboard-content reports">
    <section className="overview-intro">
      <div>
        <h2>GitHub and Vercel</h2>
        <p>Choose a project to see its history or connect it to IntelliDeploy.</p>
      </div>
      <div className="inline-actions">
        <button className="refresh-button ts-button" onClick={openImport}>Import projects</button>
        <button className="refresh-button" onClick={openConnections}>Manage connections</button>
        {settings.saved && <span className="status-pill success">Vercel saved</span>}
        <button disabled={busy} className="refresh-button" onClick={() => setEditing(!editing)}>{editing ? "Close" : "Report options"}</button>
        {(settings.gh || hasVercel) && <button disabled={busy} className="refresh-button" onClick={disconnect}>Disconnect tokens</button>}
      </div>
    </section>
    {error && <p className="error-banner" role="alert">{error}</p>}
    {editing && <form key={revision} className="panel connections" autoComplete="off" onSubmit={async e => {
      e.preventDefault();
      const form = new FormData(e.currentTarget);
      const field = (key: string) => String(form.get(key) || "").trim();
      const save = (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "save";
      const token = field("vc");
      setError("");
      if (save) {
        if (!token) {setError("Enter your Vercel token to save it."); return;}
        setBusy(true);
        try {
          await apiRequest(connectionPath + "?team=" + encodeURIComponent(field("team")), {
            method: "PUT", headers: { Authorization: "Bearer " + token },
          });
        } catch (err) {
          setError(err instanceof Error ? err.message : "Could not save the connection.");
          return;
        } finally {setBusy(false);}
      } else if (settings.saved && (token || field("team") !== settings.team)) {
        setError("Enter the token and select Replace saved connection to update this workspace.");
        return;
      }
      if (settings.account !== field("account") || settings.gh !== field("gh")) {
        setPage(1);
        select(0);
      }
      showCatalog(!!token || settings.saved);
      setSettings({ account: field("account"), gh: field("gh"), vc: save ? "" : token, team: field("team"), saved: save || settings.saved });
      setRevision(v => v + 1); setEditing(false);
    }}>
      <div className="two-column">
        <label>Public GitHub username<input name="account" pattern="[a-zA-Z0-9\-]{1,39}" defaultValue={settings.account} placeholder={connected ? "Your linked GitHub account" : "Username or organization"}/></label>
        <label>GitHub token · overrides username<input name="gh" type="password" defaultValue={settings.gh} placeholder="Optional for public repositories"/></label>
        <label>Vercel token<input name="vc" type="password" autoComplete="off" defaultValue={settings.vc} placeholder={settings.saved ? "Enter only to replace" : "Paste your Vercel token"}/></label>
        <label>Vercel team slug or ID<input name="team" defaultValue={settings.team} placeholder="Default workspace"/></label>
      </div>
      <p>Save your <a href="https://vercel.com/account/tokens" target="_blank" rel="noreferrer">Vercel token</a> encrypted on the server to load projects after sign-in. Only save on a personal account. Tokens entered in this form are temporary unless you select Save connection for Vercel.</p>
      <div className="inline-actions">
        <button disabled={busy} className="refresh-button" type="submit" value="once">{settings.saved ? "Use saved connection" : "Use once"}</button>
        <button disabled={busy} className="refresh-button" type="submit" value="save">{busy ? "Verifying…" : settings.saved ? "Replace saved connection" : "Save connection"}</button>
      </div>
    </form>}
    {hasVercel && <div className="inline-actions">
      <button className="refresh-button" aria-pressed={catalog} onClick={() => showCatalog(true)}>Vercel projects</button>
      {hasGithub && <button className="refresh-button" aria-pressed={!catalog} onClick={() => showCatalog(false)}>GitHub repositories</button>}
    </div>}
    <ProjectLinks.Provider value={{links, refresh: refreshLinks}}>
    {catalog && hasVercel ? <VercelCatalog key={revision} settings={settings}/> : hasGithub ?
      <Browser key={revision} settings={settings} connect={() => {setEditing(true); window.scrollTo(0,0);}}
        id={id} select={select} tab={tab} setTab={setTab} page={page} setPage={setPage}/> :
      !editing && <p className="panel">Connect GitHub or Vercel in Connections to see your project reports.</p>}
    </ProjectLinks.Provider>
  </div>;
}

function Browser({ settings, connect, id, select, page, setPage, tab, setTab }: {
  settings: Connection; connect: () => void; id: number; select: (id: number) => void;
  page: number; setPage: (page: number) => void; tab: Tab; setTab: (tab: Tab) => void;
}) {
  const [search, setSearch] = useState("");
  const list = useReport<Repo[]>(`repositories?account=${encodeURIComponent(settings.account)}&page=${page}`, settings.gh);
  const repos = (list.data || []).filter(r => r.full_name.toLowerCase().includes(search.trim().toLowerCase()));
  const repo = repos.find(r => r.id === id) || repos[0];
  return <div className="report-layout">
    <section className="panel repo-picker">
      <div className="panel-heading"><h2>Repositories</h2>{list.refresh}</div>
      <input type="search" aria-label="Filter repositories on this page" placeholder="Filter this page…" value={search} onChange={e => setSearch(e.target.value)}/>
      {list.status}
      {list.data && !repos.length && <p>No matching repositories on this page.</p>}
      <div className="repo-options">{repos.map(r => <button key={r.id} aria-pressed={repo.id === r.id} onClick={() => select(r.id)}>
        <strong>{r.full_name.split("/")[1]}</strong>
        <small>{r.full_name.split("/")[0]} · {r.private ? "Private" : "Public"}{r.archived && " · Archived"}</small>
      </button>)}</div>
      <Pager page={page} change={setPage} more={list.data?.length === 100}/>
    </section>
    {repo && <section className="panel report-detail" key={repo.id}>
      <a className="repo-title" href={"https://github.com/" + repo.full_name} target="_blank" rel="noreferrer">{repo.full_name} <ExternalLink size={16}/></a>
      <p>{repo.description}</p>
      <div className="inline-actions muted-copy"><GitBranch size={15}/>{repo.default_branch} · {repo.language || "Other"} · {repo.stargazers_count} stars · {repo.forks_count} forks · {repo.open_issues_count} open issues & PRs</div>
      <p>Updated {date(repo.updated_at)}</p>
      {tab !== "vercel" && <ConnectProject source={"github/" + repo.full_name.toLowerCase()} token={settings.gh}/>}
      <div className="inline-actions report-tabs">{(Object.keys(tabs) as Tab[]).map(k =>
        <button className="refresh-button" aria-pressed={tab === k} key={k} onClick={() => setTab(k)}>{tabs[k]}</button>)}</div>
      {tab === "vercel" ? (settings.saved || settings.vc) ? <Vercel repo={repo} settings={settings}/> :
        <button className="refresh-button" onClick={() => {select(repo.id); connect();}}>Connect Vercel to see deployments and logs</button> :
        <History key={tab} repo={repo} token={settings.gh} tab={tab}/>}
    </section>}
  </div>;
}

function Pager({ page, change, more }: { page: number; change: (n: number) => void; more: boolean }) {
  return page > 1 || more ? <div className="pagination-row">
    <button className="refresh-button" disabled={page === 1} onClick={() => change(page - 1)}>Previous</button>
    {page}<button className="refresh-button" disabled={!more} onClick={() => change(page + 1)}>Next</button>
  </div> : null;
}

export function History({ repo, token, tab }: { repo: Pick<Repo, "full_name">; token: string; tab: Tab }) {
  const [page, change] = useState(1);
  const report = useReport<Entry[]>(`github/${repo.full_name}/${tab}?page=${page}`, token);
  return <>
    <div className="panel-heading"><h2>{tabs[tab]}</h2>{report.refresh}</div>
    {report.status}
    {report.data?.length === 0 && <p>No records on this page.</p>}
    {report.data?.map(r => <div className="list-row" key={r.url}>
      <div><a href={r.url} target="_blank" rel="noreferrer">{r.title || r.detail}</a>
        <small>{r.detail} · {date(r.date)}</small></div>
      <span className={"status-pill " + r.status}>{r.status}</span>
    </div>)}
    <Pager page={page} change={change} more={report.data?.length === 20}/>
  </>;
}

function VercelCatalog({ settings }: { settings: Connection }) {
  const [search, setSearch] = useState("");
  const [id, select] = useState("");
  const list = useReport<Project[]>("vercel/projects?team=" + encodeURIComponent(settings.team), settings.vc, 60000);
  const matches = (list.data || []).filter(p =>
    [p.name, p.repository, p.framework].some(value => value?.toLowerCase().includes(search.trim().toLowerCase())));
  const project = matches.find(p => p.id === id) || matches[0];
  return <div className="report-layout">
    <section className="panel repo-picker">
      <div className="panel-heading"><h2>Projects {list.data && `(${list.data.length})`}</h2>{list.refresh}</div>
      <input type="search" aria-label="Search Vercel projects" placeholder="Project, repository or framework" value={search} onChange={e => setSearch(e.target.value)}/>
      {list.status}
      {list.data && !matches.length && <p>{list.data.length ? "No matching projects." : "No projects found. Check your token scope or team in Connections."}</p>}
      <div className="repo-options">{matches.map(p => <button key={p.id} aria-pressed={project.id === p.id} onClick={() => select(p.id)}>
        <strong>{p.name}</strong><small>{p.repository || p.framework || "Vercel project"}</small>
      </button>)}</div>
      <small>Checks for new projects every minute.</small>
    </section>
    {project && <section className="panel report-detail">
      <h2 className="repo-title">{project.name}</h2>
      <p>{project.framework || "Vercel"} {project.repository && <> · <a href={"https://github.com/" + project.repository} target="_blank" rel="noreferrer">{project.repository}</a></>}</p>
      <ConnectProject key={"link-" + project.id} source={"vercel/" + project.id} team={project.accountId} token={settings.vc} githubToken={settings.gh}/>
      <Deployments key={project.id} project={project} token={settings.vc}/>
    </section>}
  </div>;
}

function Vercel({ repo, settings }: { repo: Repo; settings: Connection }) {
  const [id, select] = useState("");
  const projects = useReport<Project[]>(`vercel/projects?repo_id=${repo.id}&team=${encodeURIComponent(settings.team)}`, settings.vc);
  const project = projects.data?.find(p => p.id === id) || projects.data?.[0];
  return <>
    {projects.status}
    {projects.data?.length === 0 && <p>No linked Vercel project found. Check the team and Git connection.</p>}
    {project && <>
      <label className="inline-select">Vercel project<select value={project.id} onChange={e => select(e.target.value)}>
        {projects.data?.map(p => <option value={p.id} key={p.id}>{p.name} · {p.framework || "Other"}</option>)}
      </select></label>
      <ConnectProject key={"link-" + project.id} source={"vercel/" + project.id} team={project.accountId} token={settings.vc} githubToken={settings.gh}/>
      <Deployments key={project.id} project={project} token={settings.vc}/>
    </>}
  </>;
}

export function LinkedDeployments({ projectId }: { projectId: string }) {
  const source = useReport<Project>("vercel/linked/" + projectId, "");
  return <section className="panel reports report-detail">
    <h3>Vercel deployments</h3>
    {source.status}
    {source.data && <Deployments project={source.data} token=""/>}
  </section>;
}

function Deployments({ project, token }: { project: Project; token: string }) {
  const [pages, setPages] = useState<number[]>([]);
  const [selected, select] = useState("");
  const query = `project=${project.id}&team=${project.accountId}`;
  const report = useReport<{items: Deployment[]; next: number | null}>(
    "vercel/deployments?" + query + (pages.length ? "&until=" + pages.at(-1) : ""), token, pages.length ? 0 : 30000);
  const data = report.data;
  const ready = data?.items.filter(d => d.state === "READY").length;
  const errors = data?.items.filter(d => d.state === "ERROR").length;
  return <>
    {data && data.items.length > 0 && <p className="deployment-summary">
      <strong>{data.items.length} deployments on this page</strong> · {ready} ready · {errors} failed
    </p>}
    <div className="panel-heading"><p>{pages.length ? "Deployment history" : "Latest deployments · refreshes every 30s"}</p>{report.refresh}</div>
    {report.status}
    {data && !data.items.length && <p>No deployments found.</p>}
    {data?.items.map(d => <article key={d.uid}>
      <div className="list-row">
        <div><strong>{d.githubCommitMessage?.split("\n")[0] || d.url}</strong>
          <small>{d.target || "preview"} · {d.githubCommitRef} {d.githubCommitSha?.slice(0,7)} · {date(d.created)}</small>
          <a href={"https://" + d.url} target="_blank" rel="noreferrer">{d.url}</a></div>
        <div className="inline-actions">
          <span className={"status-pill " + (d.state === "READY" ? "success" : d.state === "ERROR" ? "failed" : d.state === "BUILDING" ? "running" : "")}>{d.state || "unknown"}</span>
          <button className="refresh-button" aria-expanded={selected === d.uid} onClick={() => select(selected === d.uid ? "" : d.uid)}>{selected === d.uid ? "Hide logs" : "Logs"}</button>
        </div>
      </div>
      {selected === d.uid && <Logs query={query + "&deployment=" + d.uid} token={token}/>}
    </article>)}
    <Pager page={pages.length + 1} more={!!data?.next} change={n => {
      select(""); setPages(n <= pages.length ? pages.slice(0,-1) : [...pages, data!.next!]);
    }}/>
  </>;
}

function Logs({ query, token }: { query: string; token: string }) {
  const [kind, setKind] = useState("build");
  const [offset, setOffset] = useState(0);
  const report = useReport<{lines: string[]; more: boolean; source?: string}>(
    `vercel/logs?${query}&kind=${kind}&offset=${offset}`, token, kind === "runtime" ? 15000 : 0);
  return <div className="log-view">
    <div className="inline-actions">
      {["build","runtime"].map(k => <button className="refresh-button" aria-pressed={kind === k} key={k}
        onClick={() => {setKind(k); setOffset(0);}}>{k === "build" ? "Build logs" : "Live runtime"}</button>)}
      {report.refresh}
    </div>
    {report.status}
    {kind === "runtime" && report.data && <small>
      {report.data.source === "recent" ? "Latest 100 events from the past 15 minutes · newest first" : "Live stream · 8-second sample"} · refreshes every 15 seconds
    </small>}
    {report.data && <pre tabIndex={0}>{report.data.lines.map(line =>
      line.replace(/^(\d{13}) /, (_, ms) => date(Number(ms)) + "  ")
    ).join("\n") || "No events returned. Refresh to check again."}</pre>}
    <Pager page={offset/300+1} change={n => setOffset((n-1)*300)} more={!!report.data?.more}/>
  </div>;
}
