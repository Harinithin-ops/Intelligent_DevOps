import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Box, GitBranch, Laptop, Triangle } from "lucide-react";
import { apiRequest } from "@/services/api";
import { ProjectSources } from "./ProjectSources";
import "./connections.css";

const providers = {
  github: { name: "GitHub", icon: GitBranch, path: "/api/connections/github", detail: "Repositories and workflow history" },
  vercel: { name: "Vercel", icon: Triangle, path: "/api/reports/vercel/connection", detail: "Deployment history and runtime logs" },
  hub: { name: "Docker Hub", icon: Box, path: "/api/docker/hub", detail: "Image repositories and published tags" },
  engine: { name: "Docker Desktop", icon: Laptop, path: "/api/docker/engine", detail: "Images and containers on your computer" },
};
const tokenLinks = {
  github: "https://github.com/settings/personal-access-tokens/new",
  vercel: "https://vercel.com/account/tokens",
  hub: "https://app.docker.com/settings/personal-access-tokens",
};
type Provider = keyof typeof providers;
type Health = { provider: Provider; status: string; account: string | null; synced_at: string | null; message: string | null };
const message = (e: unknown) => e instanceof Error ? e.message : "Could not complete the request. Try again.";

function ProviderCard({ provider }: { provider: Provider }) {
  const { name, icon: Icon, detail, path } = providers[provider];
  const [health, setHealth] = useState<Health>();
  const [editing, edit] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [uploadKey, setUploadKey] = useState("");
  const endpoint = "/api/connections/" + provider;
  const reload = useCallback(async () => setHealth(await apiRequest<Health>(endpoint)), [endpoint]);
  useEffect(() => {
    const controller = new AbortController();
    void apiRequest<Health>(endpoint, {signal: controller.signal}).then(setHealth).catch(e => {
      if (!controller.signal.aborted) setError(message(e));
    });
    return () => controller.abort();
  }, [endpoint]);
  const connected = !!health && health.status !== "not connected";
  async function perform(action: () => Promise<void>) {
    setBusy(true); setError(""); setNotice("");
    try { await action(); } catch (e) { setError(message(e)); } finally { setBusy(false); }
  }
  function connect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const field = (key: string) => String(form.get(key) || "").trim();
    void perform(async () => {
      if (provider === "engine") {
        const result = await apiRequest<{token: string}>(path + "/pair", { method: "POST" });
        setUploadKey(result.token);
      } else {
        const token = field("token");
        const team = provider === "vercel" ? "?team=" + encodeURIComponent(field("team")) : "";
        const body = provider === "hub" ? JSON.stringify({account: field("account"), namespace: field("namespace") || null,
          mode: token ? "token" : "public"}) : undefined;
        await apiRequest(path + team, {method: "PUT", body, headers: token ? {Authorization: "Bearer " + token} : {}});
      }
      edit(false); await reload();
    });
  }
  function disconnect() {
    const consequence = provider === "hub" || provider === "engine" ? " This also clears its saved inventory." : "";
    if (!window.confirm("Disconnect " + name + " from IntelliDeploy?" + consequence)) return;
    void perform(async () => {
      await apiRequest(path, {method: "DELETE"}); setUploadKey(""); edit(false); await reload();
    });
  }
  return <article className="panel provider-card" aria-label={name}>
    <header><span className="provider-icon"><Icon size={22} aria-hidden="true"/></span>
      <span className="provider-status" data-status={health?.status}>{health?.status ?? (error ? "Unavailable" : "Loading…")}</span></header>
    <h3>{name}</h3><p>{detail}</p>
    <dl><div><dt>Account</dt><dd>{health?.account || "—"}</dd></div>
      <div><dt>Last successful sync</dt><dd>{health?.synced_at ? new Date(health.synced_at).toLocaleString() : "No sync recorded"}</dd></div></dl>
    {health?.message && <p role="status">{health.message}</p>}
    {error && <p role="alert" className="error-banner">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    <div className="inline-actions">
      {health ? <button className="refresh-button" disabled={busy} aria-expanded={editing} onClick={() => edit(!editing)}>
        {editing ? "Cancel" : connected ? "Reconnect" : "Connect"}</button> :
        error && <button className="refresh-button" onClick={() => void perform(reload)}>Retry</button>}
      {connected && <><button className="refresh-button" disabled={busy} onClick={() => void perform(async () => {
        const result = await apiRequest<Health>(endpoint + "/test", {method: "POST"});
        setHealth(result); if (result.status === "connected") setNotice(provider === "engine" ? "Recent collector upload confirmed." : "Connection verified.");
      })}>Test</button><button className="refresh-button" disabled={busy} onClick={disconnect}>Disconnect</button></>}
    </div>
    {editing && <form onSubmit={connect} autoComplete="off">
      {provider === "hub" && <><label>Docker ID or public namespace<input name="account" required /></label>
        <label>Organization namespace (optional with token)<input name="namespace" /></label></>}
      {provider === "vercel" && <label>Team slug or ID (optional)<input name="team" defaultValue={health?.account === "Default workspace" ? "" : health?.account || ""}/></label>}
      {provider !== "engine" && <label>{provider === "hub" ? "Read-only token (optional for public images)" : "Access token"}
        <input type="password" autoComplete="new-password" required={provider !== "hub"} name="token"/></label>}
      {provider !== "engine" && <small><a href={tokenLinks[provider]} target="_blank" rel="noreferrer">Create a {name} token</a></small>}
      <small>{provider === "github" ? "Limit the token to the repositories you use. Choose read access for metadata, contents, Actions, pull requests and issues." :
        provider === "vercel" ? "Use a token scoped to the team you want to monitor." : provider === "engine" ?
        "Generate an upload-only key for the collector. It expires in eight hours and replaces the previous key." : "Use a read-only Docker Hub token for private images."}</small>
      <button className="refresh-button" disabled={busy}>{busy ? "Checking…" : provider === "engine" ? "Generate collector key" : "Verify and save"}</button>
    </form>}
    {uploadKey && <div className="collector-key"><a href="/intellideploy-docker.ps1" download>Download the PowerShell collector</a>
      <p>Run <code>.\intellideploy-docker.ps1</code> on the computer running Docker Desktop and paste this key at the prompt.</p>
      <label>One-time upload key<input type="password" readOnly value={uploadKey} onFocus={event => event.target.select()}/></label>
      <button className="refresh-button" onClick={() => setUploadKey("")}>Hide key</button></div>}
  </article>;
}

export function Connections({onProjectChange, onOpenProjects, projectId}: {
  onProjectChange: () => Promise<void>; onOpenProjects: () => void; projectId?: string;
}) {
  const sources = <ProjectSources initialProjectId={projectId} onProjectChange={onProjectChange}/>;
  return <div className="dashboard-content integrations">
    <section className="overview-intro">
      <div><h2>Connect once</h2><p>Use the same saved accounts for every project. Start with GitHub or Vercel. Docker is optional.</p></div>
      <button className="refresh-button ts-button" onClick={onOpenProjects}>Go to project import</button>
    </section>
    {projectId && sources}
    <section aria-labelledby="provider-heading">
      <h2 id="provider-heading">Provider connections</h2>
      <div className="provider-grid">{(Object.keys(providers) as Provider[]).map(p => <ProviderCard key={p} provider={p}/>)}</div>
    </section>
    {!projectId && sources}
  </div>;
}
