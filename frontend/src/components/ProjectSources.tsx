import { useEffect, useState, type FormEvent } from "react";
import { apiRequest } from "@/services/api";
import type { PaginatedProjects, Project } from "@/types/api";

type Site = { id: string; name: string; accountId: string };

export function ProjectSources({onProjectChange}: {onProjectChange: () => Promise<void>}) {
  const [items, setItems] = useState<Project[]>([]);
  const [selected, select] = useState("");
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
    }}/> : !error && <p>{ready ? "Create a project or import one from Project reports to link its sources." : "Loading projects…"}</p>}
  </section>;
}

function SourcesEditor({project, changed}: {project: Project; changed: () => Promise<void>}) {
  const [sites, setSites] = useState<Site[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  async function perform(action: () => Promise<void>, success: string) {
    setBusy(true); setMessage("");
    try { await action(); setMessage(success); }
    catch (e) { setMessage(e instanceof Error ? e.message : "Could not update project sources."); }
    finally { setBusy(false); }
  }
  function save(event: FormEvent<HTMLFormElement>, action: (form: FormData) => Promise<unknown>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void perform(async () => { await action(data); await changed(); }, "Project sources updated.");
  }
  const path = "/api/projects/" + project.id;
  return <div className="sources-editor">
    <div><h3>GitHub repositories</h3>
      {project.repositories.length ? <ul>{project.repositories.map(r => <li key={r.id}><a href={r.html_url} target="_blank" rel="noreferrer">{r.full_name}</a> · {r.verified ? "Verified" : "Verification required"}</li>)}</ul> : <p>No repository linked.</p>}
      <form onSubmit={e => save(e, form => {
        const full_name = String(form.get("repository")).trim();
        return apiRequest(path + "/repositories", {method: "POST", body: JSON.stringify({full_name, html_url: "https://github.com/" + full_name})});
      })}><label>Repository<input required name="repository" placeholder="owner/repository"/></label>
        <button className="refresh-button" disabled={busy}>Verify and link</button></form></div>
    <div><h3>Vercel project</h3><p>{project.vercel_project_id || "No Vercel project linked."}</p>
      {!project.vercel_project_id && <><button className="refresh-button" disabled={busy} onClick={() => void perform(async () => {
        const connection = await apiRequest<{team: string}>("/api/reports/vercel/connection");
        setSites(await apiRequest<Site[]>("/api/reports/vercel/projects?team=" + encodeURIComponent(connection.team)));
        setLoaded(true);
      }, "")}>Find Vercel projects</button>
      {loaded && (sites.length ? <form onSubmit={e => save(e, form => {
        const site = sites.find(s => s.id === form.get("site"))!;
        return apiRequest("/api/reports/links/vercel/" + encodeURIComponent(site.id) + "?team=" + encodeURIComponent(site.accountId) + "&target=" + project.id, {method: "POST"});
      })}><label>Deployment project<select name="site">{sites.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        <button className="refresh-button" disabled={busy}>Link Vercel project</button></form> : <p>No projects returned by Vercel.</p>)}</>}
    </div>
    <form key={JSON.stringify([project.health_url, project.docker_image])} onSubmit={e => save(e, form => apiRequest(path, {method: "PATCH",
      body: JSON.stringify({health_url: form.get("url"), docker_image: form.get("image")})}))}>
      <label>Live website URL<input type="url" name="url" defaultValue={project.health_url || ""} placeholder="https://"/></label>
      <label>Docker image reference<input name="image" maxLength={350} defaultValue={project.docker_image || ""} placeholder="namespace/image:tag"/></label>
      <button className="refresh-button" disabled={busy}>Save website and image</button>
    </form>{message && <p role="status">{message}</p>}
  </div>;
}
