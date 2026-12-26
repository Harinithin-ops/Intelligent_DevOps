import { useEffect, useState, type FormEvent } from "react";
import { apiRequest } from "@/services/api";
import { discoverRepositories, discoverSites, type ImportRepository, type ImportSite } from "@/services/project-discovery";
import type { PaginatedProjects, Project } from "@/types/api";

type DockerInventory = {
  hub: {namespace: string; records: {name: string}[]} | null;
  engine: {records: {kind: string; name: string; image?: string}[]} | null;
};

async function discoverImages() {
  const { hub, engine } = await apiRequest<DockerInventory>("/api/docker");
  const images = [
    ...(hub?.records.map(record => hub.namespace + "/" + record.name) ?? []),
    ...(engine?.records.map(record => record.kind === "image" ? record.name : record.image || "") ?? []),
  ];
  return [...new Set(images.filter(image => /^[A-Za-z0-9_./:@-]{1,350}$/.test(image)))].sort();
}

export function ProjectSources({initialProjectId, onProjectChange}: {
  initialProjectId?: string; onProjectChange: () => Promise<void>;
}) {
  const [items, setItems] = useState<Project[]>([]);
  const [selected, select] = useState(initialProjectId || "");
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");
  const [revision, reload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      const projects: Project[] = [];
      for (;;) {
        const page = await apiRequest<PaginatedProjects>("/api/projects?limit=100&offset=" + projects.length, {signal: controller.signal});
        projects.push(...page.items);
        if (!page.items.length || projects.length >= page.total) break;
      }
      if (!controller.signal.aborted) { setItems(projects); setReady(true); setError(""); }
    }
    void load().catch(e => { if (!controller.signal.aborted) setError(e.message); });
    return () => controller.abort();
  }, [revision]);
  const project = items.find(p => p.id === selected) || items[0];
  return <section className="panel project-sources"><div className="panel-heading"><h2>Project sources</h2>
    {project && <label>Project <select value={project.id} onChange={e => select(e.target.value)}>
      {items.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>}</div>
    {error && <p role="alert">{error} <button className="refresh-button" onClick={() => reload(n => n + 1)}>Retry</button></p>}
    {project ? <SourcesEditor key={project.id} project={project} changed={async () => {
      reload(n => n + 1); await onProjectChange();
    }}/> : !error && <p>{ready ? "Import or create a project in Projects to link its sources." : "Loading projects…"}</p>}
  </section>;
}

function SourcesEditor({project, changed}: {project: Project; changed: () => Promise<void>}) {
  const [sites, setSites] = useState<ImportSite[]>();
  const [repositories, setRepositories] = useState<ImportRepository[]>();
  const [images, setImages] = useState<string[]>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  async function perform(action: () => Promise<string | void>, success: string) {
    setBusy(true); setMessage("");
    try { setMessage((await action()) ?? success); }
    catch (e) { setMessage(e instanceof Error ? e.message : "Could not update project sources."); }
    finally { setBusy(false); }
  }
  function save(event: FormEvent<HTMLFormElement>, action: (form: FormData) => Promise<unknown>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void perform(async () => {
      const result = await action(data);
      await changed();
      if (typeof result === "string") return result;
    }, "Project sources updated.");
  }
  const path = "/api/projects/" + project.id;
  const eligibleRepositories = repositories?.filter(repo =>
    !project.repositories.some(link => link.verified && link.full_name.toLowerCase() === repo.full_name.toLowerCase()));
  function linkRepository(form: FormData) {
    const repo = eligibleRepositories?.find(item => item.full_name === form.get("repository"));
    if (!repo) return Promise.reject(new Error("Choose a repository to link."));
    return apiRequest(path + "/repositories", {
      method: "POST",
      body: JSON.stringify({full_name: repo.full_name, html_url: "https://github.com/" + repo.full_name, default_branch: repo.default_branch}),
    });
  }
  return <div className="sources-editor">
    <div><h3>GitHub repositories</h3>
      {project.repositories.length ? <ul>{project.repositories.map(r => <li key={r.id}><a href={r.html_url} target="_blank" rel="noreferrer">{r.full_name}</a> · {r.verified ? "Verified" : "Verification required"}</li>)}</ul> : <p>No repository linked.</p>}
      <button className="refresh-button" disabled={busy} onClick={() => void perform(async () => {
        setRepositories(await discoverRepositories());
      }, "")}>Find GitHub repositories</button>
      {eligibleRepositories && (eligibleRepositories.length ? <form onSubmit={e => save(e, linkRepository)}>
        <label>Repository<select required name="repository" defaultValue="">
          <option value="">Choose a repository</option>
          {eligibleRepositories.map(repo => <option key={repo.id} value={repo.full_name}>{repo.full_name}</option>)}
        </select></label>
        <button className="refresh-button" disabled={busy}>Verify and link</button></form> : <p>No other repositories available.</p>)}
    </div>
    <div><h3>Vercel project</h3><p>{project.vercel_project_id || "No Vercel project linked."}</p>
      {!project.vercel_project_id && <><button className="refresh-button" disabled={busy} onClick={() => void perform(async () => {
        setSites(await discoverSites());
      }, "")}>Find Vercel projects</button>
      {sites && (sites.length ? <form onSubmit={e => save(e, async form => {
        const site = sites.find(s => s.id === form.get("site"));
        if (!site) throw new Error("Choose a Vercel project to link.");
        const query = new URLSearchParams({team: site.accountId, target: project.id, allow_without_github: "true"});
        const result = await apiRequest<{github_pending: boolean}>(
          "/api/reports/links/vercel/" + encodeURIComponent(site.id) + "?" + query, {method: "POST"},
        );
        return result.github_pending ? "Vercel linked. Verify GitHub access to add the repository." : "Vercel linked.";
      })}><label>Deployment project<select name="site" required defaultValue="">
        <option value="">Choose a Vercel project</option>{sites.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        <button className="refresh-button" disabled={busy}>Link Vercel project</button></form> : <p>No projects found. Check the Vercel account above.</p>)}</>}
    </div>
    <div><h3>Docker image</h3><p>{project.docker_image || "No image linked."}</p>
      <button className="refresh-button" disabled={busy} onClick={() => void perform(async () => {
        setImages(await discoverImages());
      }, "")}>Find Docker images</button>
      {images && (images.length ? <form onSubmit={e => save(e, form => apiRequest(path, {
        method: "PATCH", body: JSON.stringify({docker_image: form.get("image")}),
      }))}><label>Available images<select name="image" required defaultValue="">
        <option value="">Choose an image</option>{images.map(image => <option key={image}>{image}</option>)}
      </select></label><button className="refresh-button" disabled={busy}>Link image</button></form> :
        <p>No images found. Connect Docker Hub or run the Docker Desktop collector.</p>)}
    </div>
    <div><h3>Live website</h3><p>{project.health_url || "No website linked."}</p></div>
    <details className="source-overrides">
      <summary>Edit website or image manually</summary>
      <form key={JSON.stringify([project.health_url, project.docker_image])} onSubmit={e => save(e, form => apiRequest(path, {method: "PATCH",
        body: JSON.stringify({health_url: form.get("url"), docker_image: form.get("image")})}))}>
        <label>Live website URL<input type="url" name="url" defaultValue={project.health_url || ""} placeholder="https://"/></label>
        <label>Docker image reference<input name="image" maxLength={350} defaultValue={project.docker_image || ""} placeholder="namespace/image:tag"/></label>
        <button className="refresh-button" disabled={busy}>Save website and image</button>
      </form>
    </details>
    {message && <p role="status">{message}</p>}
  </div>;
}
