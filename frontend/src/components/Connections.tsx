import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Box, GitBranch, Laptop, Triangle } from "lucide-react";
import { apiRequest } from "@/services/api";
import { CollectorSteps } from "./CollectorSteps";
import { DeviceApproval } from "./DeviceApproval";
import { ProjectSources } from "./ProjectSources";
import "./connections.css";

const providers = {
  github: { name: "GitHub", icon: GitBranch, path: "/api/connections/github", detail: "Repositories and workflow history" },
  vercel: { name: "Vercel", icon: Triangle, path: "/api/reports/vercel/connection", detail: "Deployment history and runtime logs" },
  hub: { name: "Docker Hub", icon: Box, path: "/api/docker/hub", detail: "Image repositories and published tags" },
  engine: { name: "Docker Desktop", icon: Laptop, path: "/api/docker/engine", detail: "Images and containers on your computer" },
};
const tokenLinks = {
  github: "https://github.com/settings/personal-access-tokens/new?name=IntelliDeploy&description=Read+project+reports&contents=read&actions=read&pull_requests=read&issues=read",
  vercel: "https://vercel.com/account/tokens",
  hub: "https://app.docker.com/settings/personal-access-tokens",
};
type Provider = keyof typeof providers;
type Health = {
  provider: Provider; status: string; account: string | null; synced_at: string | null; message: string | null;
  browser_available?: boolean; install_url?: string;
};
const message = (e: unknown) => e instanceof Error ? e.message : "Could not complete the request. Try again.";

function ProviderCard({ provider, onContinue }: { provider: Provider; onContinue: () => void }) {
  const { name, icon: Icon, detail, path } = providers[provider];
  const [health, setHealth] = useState<Health>();
  const [editing, edit] = useState(() => provider === "engine" && new URLSearchParams(window.location.search).get("device") === "docker");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [privateHub, setPrivateHub] = useState(false);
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
  const browserProvider = provider === "github" || provider === "vercel";
  const params = new URLSearchParams(window.location.search);
  const outcome = params.get("provider") === provider ? params.get("result") : null;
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
        if (provider === "github" && (token.includes("/") || token.endsWith(".git"))) {
          throw new Error("That looks like a repository address. Choose Create a GitHub token, then paste the generated token here. You can choose projects after connecting.");
        }
        const team = provider === "vercel" ? "?team=" + encodeURIComponent(field("team")) : "";
        const body = provider === "hub" ? JSON.stringify({account: field("account"), namespace: field("namespace") || null,
          mode: token ? "token" : "public"}) : undefined;
        await apiRequest(path + team, {method: "PUT", body, headers: token ? {Authorization: "Bearer " + token} : {}});
      }
      edit(false);
      await reload();
      setNotice(provider === "engine" ? "Your pairing key is ready." : name + " is ready for your projects.");
    });
  }
  function disconnect() {
    const consequence = provider === "hub" || provider === "engine" ? " This also clears its saved inventory." : "";
    if (!window.confirm("Disconnect " + name + " from IntelliDeploy?" + consequence)) return;
    void perform(async () => {
      await apiRequest(path, {method: "DELETE"}); setUploadKey(""); edit(false); await reload();
    });
  }
  const credentialFields = provider !== "engine" ? <>
    {(provider !== "hub" || privateHub) && <>
      <p><a href={tokenLinks[provider]} target="_blank" rel="noreferrer">Create a {name} token</a>. {provider === "hub"
        ? "Choose Read Only." : "Use a token scoped to the resources you want to track."}</p>
      <label>Paste your {name} token<input type="password" autoComplete="new-password" required name="token" /></label>
    </>}
    {provider === "hub" && privateHub && <details><summary>Images belong to an organization?</summary>
      <label>Organization namespace<input name="namespace" /></label></details>}
    {provider === "vercel" && <details><summary>Choose a different Vercel team</summary>
      <label>Team slug or ID<input name="team" defaultValue={health?.account === "Default workspace" ? "" : health?.account || ""}/></label></details>}
  </> : <p>Creating a manual key replaces the previous one.</p>;
  return <article className="panel provider-card" aria-label={name}>
    <header><span className="provider-icon"><Icon size={22} aria-hidden="true"/></span>
      <span className="provider-status" data-status={health?.status}>
        {health?.status === "connected" ? "Connected" : health?.status === "not connected" ? "Not connected" :
          health ? "Action needed" : error ? "Unavailable" : "Loading…"}
      </span></header>
    <h3>{name}</h3><p>{detail}</p>
    {connected && <dl><div><dt>Account</dt><dd>{health?.account || "—"}</dd></div>
      <div><dt>Last successful sync</dt><dd>{health?.synced_at ? new Date(health.synced_at).toLocaleString() : "No sync recorded"}</dd></div></dl>}
    {health?.message && <p role="status">{health.message}</p>}
    {error && <p role="alert" className="error-banner">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {outcome === "connected" && !!health && connected && <p role="status">{name} approval complete.</p>}
    {outcome === "cancelled" && <p role="status">Approval was cancelled. You can connect again.</p>}
    {outcome === "failed" && <p role="alert">Approval could not be verified. Check your provider account and try again.</p>}
    {outcome === "install-required" && <p role="alert">Install the GitHub App and select your repositories, then return and choose Connect GitHub again.</p>}
    {outcome === "authorize-install" && <p role="status">Choose Connect GitHub to confirm the installation for this workspace.</p>}
    <div className="inline-actions">
      {health ? <button className="refresh-button" disabled={busy} aria-expanded={browserProvider ? undefined : editing}
        onClick={() => {
          if (browserProvider && health.browser_available) {
            void perform(async () => {
              const { url } = await apiRequest<{url: string}>(endpoint + "/authorize", {method: "POST"});
              window.location.assign(url);
            });
          } else {
            setPrivateHub(connected);
            edit(!editing);
          }
        }}>
        {!browserProvider && editing ? "Close setup" : connected ? "Reconnect" : "Connect " + name}</button> :
        error && <button className="refresh-button" onClick={() => void perform(reload)}>Retry</button>}
      {connected && <><button className="refresh-button" disabled={busy} onClick={() => void perform(async () => {
        const result = await apiRequest<Health>(endpoint + "/test", {method: "POST"});
        setHealth(result); if (result.status === "connected") setNotice(provider === "engine" ? "Recent collector upload confirmed." : "Connection verified.");
      })}>Test</button><button className="refresh-button" disabled={busy} onClick={disconnect}>Disconnect</button></>}
    </div>
    {health?.install_url && !connected && <p><a href={health.install_url} target="_blank" rel="noreferrer">Install the GitHub App and choose repositories</a></p>}
    {provider === "engine" && editing && <DeviceApproval onApproved={reload}/>}
    {provider === "hub" && editing && <form onSubmit={connect} autoComplete="off">
        <ol className="hub-steps"><li>Enter your Docker Hub username.</li>
          <li>Choose public or private images. For private images, <a href={tokenLinks.hub} target="_blank" rel="noreferrer">create a read-only token</a>.</li>
          <li>Save to import the inventory.</li>
        </ol>
        <label>Docker Hub username<input name="account" required defaultValue={health?.account || ""} placeholder="Your Docker ID"/></label>
        <label>Images to import<select value={privateHub ? "private" : "public"} onChange={e => setPrivateHub(e.target.value === "private")}>
          <option value="public">Public images · username only</option>
          <option value="private">Public and private images</option>
        </select></label>
        {credentialFields}
        <button className="refresh-button" disabled={busy}>{busy ? "Connecting…" : "Save connection"}</button>
    </form>}
    {health && provider !== "hub" && <details open={browserProvider && editing ? true : undefined}>
      <summary>Advanced · {provider === "engine" ? "manual pairing key" : "manual access token"}</summary>
      {browserProvider && !health.browser_available && <p>Browser approval needs server configuration. You can still use an access token.</p>}
      <form onSubmit={connect} autoComplete="off">{credentialFields}
        <button className="refresh-button" disabled={busy}>{provider === "engine" ? "Create pairing key" : "Save connection"}</button>
      </form>
    </details>}
    {connected && !editing && (provider === "github" || provider === "vercel") &&
      <button className="refresh-button" onClick={onContinue}>Choose projects to import</button>}
    {uploadKey && <><CollectorSteps token={uploadKey}/>
      <button className="refresh-button" onClick={() => setUploadKey("")}>Hide pairing instructions</button></>}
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
      <div className="provider-grid">{(Object.keys(providers) as Provider[]).map(p => <ProviderCard key={p} provider={p} onContinue={onOpenProjects}/>)}</div>
    </section>
    {!projectId && <details><summary>Edit sources for an individual project</summary>{sources}</details>}
  </div>;
}
