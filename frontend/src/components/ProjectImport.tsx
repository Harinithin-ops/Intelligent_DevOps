import { useEffect, useRef, useState } from "react";
import { GitBranch, Plus, RefreshCw, Triangle } from "lucide-react";

import { apiRequest } from "@/services/api";
import { discoverRepositories, discoverSites } from "@/services/project-discovery";
import "./project-import.css";

type Link = { name: string; github_linked: boolean };
type Health = { provider: string; status: string };
type Candidate = { key: string; title: string; repository?: string; team?: string };
type Catalog = {
  candidates: Candidate[];
  links: Record<string, Link>;
  linksLoaded: boolean;
  github: boolean;
  vercel: boolean;
  errors: string[];
};

async function loadCatalog(signal: AbortSignal): Promise<Catalog> {
  const health = await apiRequest<Health[]>("/api/connections", { signal });
  const has = (provider: string) => health.some(item => item.provider === provider && item.status !== "not connected");
  const github = has("github");
  const vercel = has("vercel");
  const [sitesResult, reposResult, linksResult] = await Promise.allSettled([
    vercel ? discoverSites(signal) : [],
    github ? discoverRepositories(signal) : [],
    apiRequest<Record<string, Link>>("/api/reports/links?status=true", { signal }),
  ]);
  const sites = sitesResult.status === "fulfilled" ? sitesResult.value : [];
  const repos = reposResult.status === "fulfilled" ? reposResult.value : [];
  const siteRepos = new Set(sites.map(site => site.repository?.toLowerCase()).filter(Boolean));
  const candidates: Candidate[] = [
    ...sites.map(site => ({ key: "vercel/" + site.id, title: site.name, repository: site.repository, team: site.accountId })),
    ...repos.filter(repo => !siteRepos.has(repo.full_name.toLowerCase()))
      .map(repo => ({ key: "github/" + repo.full_name.toLowerCase(), title: repo.full_name })),
  ];
  return {
    candidates: candidates.sort((a, b) => a.title.localeCompare(b.title)),
    links: linksResult.status === "fulfilled" ? linksResult.value : {},
    linksLoaded: linksResult.status === "fulfilled",
    github,
    vercel,
    errors: [
      sitesResult.status === "rejected" && "Vercel projects could not load. Check Vercel in Connections or refresh the list.",
      reposResult.status === "rejected" && "GitHub repositories could not load. Check GitHub in Connections or refresh the list.",
      linksResult.status === "rejected" && "Existing project links could not load. Refresh before importing.",
    ].filter((error): error is string => !!error),
  };
}

export function ProjectImport({ onOpenConnections, onImported }: {
  onOpenConnections: () => void;
  onImported: () => Promise<void>;
}) {
  const [catalog, setCatalog] = useState<Catalog>();
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [progress, setProgress] = useState("");
  const [notice, setNotice] = useState("");
  const [failures, setFailures] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const lifetime = useRef<AbortController>(null);

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    void loadCatalog(controller.signal).then(data => {
      if (!controller.signal.aborted) setCatalog(data);
    }).catch(err => {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "Could not load projects.");
    });
    return () => controller.abort();
  }, [revision]);

  const needle = search.trim().toLowerCase();
  const matches = catalog?.candidates.filter(candidate =>
    [candidate.title, candidate.repository].some(label => label?.toLowerCase().includes(needle))) ?? [];
  function canImport(candidate: Candidate) {
    if (!catalog?.linksLoaded) return false;
    const link = catalog.links[candidate.key];
    return !link || Boolean(catalog.github && candidate.team && candidate.repository && !link.github_linked);
  }
  const visibleChoices = matches.filter(canImport);
  const queue = catalog?.candidates.filter(candidate => selected.includes(candidate.key) && canImport(candidate)) ?? [];
  const allVisible = visibleChoices.length > 0 && visibleChoices.every(candidate => selected.includes(candidate.key));

  async function importSelected() {
    const signal = lifetime.current?.signal;
    if (!catalog || !queue.length || progress || !signal) return;
    setNotice("");
    setFailures([]);
    const links = { ...catalog.links };
    const imported = new Set<string>();
    const errors: string[] = [];
    const pending: string[] = [];
    let added = 0;
    let updated = 0;
    for (const [index, candidate] of queue.entries()) {
      if (signal.aborted) return;
      setProgress(`Importing ${index + 1} of ${queue.length}…`);
      const existing = links[candidate.key];
      const query = new URLSearchParams();
      if (candidate.team) {
        query.set("team", candidate.team);
        if (!existing) query.set("allow_without_github", "true");
      }
      try {
        const path = "/api/reports/links/" + candidate.key + (query.size ? "?" + query : "");
        const result = await apiRequest<{name: string; github_url: string | null; github_pending?: boolean}>(path, {
          method: "POST", signal,
        });
        links[candidate.key] = { name: result.name, github_linked: Boolean(result.github_url) };
        if (result.github_pending) pending.push(candidate.title);
        if (existing) updated++;
        else added++;
        imported.add(candidate.key);
      } catch (err) {
        errors.push(`${candidate.title} · ${err instanceof Error ? err.message : "Import failed. Try again."}`);
      }
    }
    if (signal.aborted) return;
    setCatalog({ ...catalog, links });
    setSelected(previous => previous.filter(key => !imported.has(key)));
    const results = [];
    if (added) results.push(`Imported ${added} ${added === 1 ? "project" : "projects"}.`);
    if (updated) results.push(`Linked GitHub for ${updated} ${updated === 1 ? "project" : "projects"}.`);
    if (errors.length) results.push(`${errors.length} ${errors.length === 1 ? "project needs" : "projects need"} attention.`);
    if (pending.length) results.push(`GitHub still needs access for ${pending.join(", ")}. Connect or check GitHub, then select those projects again.`);
    setNotice(results.join(" "));
    setFailures(errors);
    try {
      if (imported.size) await onImported();
    } catch {
      if (!signal.aborted) setFailures(values => [...values, "Could not refresh the saved projects. Use Refresh list to reload them."]);
    } finally {
      if (!signal.aborted) setProgress("");
    }
  }

  function refresh() {
    setCatalog(undefined);
    setError("");
    setSelected([]);
    setNotice("");
    setFailures([]);
    setRevision(value => value + 1);
  }

  return (
    <section className="panel project-import" aria-labelledby="project-import-title">
      <div className="panel-heading">
        <div>
          <h2 id="project-import-title">Import projects</h2>
          <p>Connect GitHub or Vercel once, then choose the projects to track.</p>
        </div>
        <div className="inline-actions">
          <button className="refresh-button" disabled={Boolean(progress)} onClick={onOpenConnections}>
            {catalog && (catalog.github || catalog.vercel) ? "Manage accounts" : "Connect an account"}
          </button>
          {(catalog || error) && <button className="refresh-button" disabled={Boolean(progress)} onClick={refresh}>
            <RefreshCw size={14} aria-hidden="true" /> Refresh projects
          </button>}
        </div>
      </div>
      {!catalog && !error && <p role="status">Finding projects from your saved accounts…</p>}
      {error && <p role="alert">{error}</p>}
      {catalog?.errors.map(message => <p role="alert" key={message}>{message}</p>)}
      {catalog && !catalog.github && !catalog.vercel && <p>Connect GitHub for repositories or Vercel for deployments. Docker can be connected separately.</p>}
      {catalog && (catalog.github || catalog.vercel) && !catalog.candidates.length && !catalog.errors.length &&
        <p>No projects available from your connected accounts. Check the account or token access in Connections.</p>}
      {!!catalog?.candidates.length && <>
        <div className="project-import-controls">
          <input type="search" aria-label="Search available projects" placeholder="Search projects" value={search}
            onChange={event => setSearch(event.target.value)} />
          <label>
            <input type="checkbox" checked={allVisible} disabled={!!progress || !visibleChoices.length} onChange={() => {
              const keys = visibleChoices.map(candidate => candidate.key);
              setSelected(previous => allVisible ? previous.filter(key => !keys.includes(key)) : [...new Set([...previous, ...keys])]);
            }}/>
            Select all {needle ? "matches" : "available"}
          </label>
        </div>
        {!matches.length && <p>No projects match your search.</p>}
        <ul className="project-import-list" aria-label="Available projects">
          {matches.map(candidate => {
            const linked = catalog.links[candidate.key];
            const available = canImport(candidate);
            const Icon = candidate.team ? Triangle : GitBranch;
            return <li key={candidate.key}>
              <label>
                {available && <input type="checkbox" checked={selected.includes(candidate.key)} disabled={!!progress}
                  onChange={event => {
                    const checked = event.target.checked;
                    setSelected(previous => checked ? [...previous, candidate.key] : previous.filter(key => key !== candidate.key));
                  }}/>}
                <Icon size={16} aria-hidden="true"/>
                <span><strong>{candidate.title}</strong><small>
                  {candidate.team ? "Vercel" : "GitHub"}{candidate.repository && ` · ${candidate.repository}`}
                  {linked && (available ? " · Add GitHub" : " · Imported")}
                </small></span>
              </label>
            </li>;
          })}
        </ul>
        <div className="project-import-footer">
          <button className="refresh-button ts-button" disabled={!!progress || !queue.length} onClick={() => void importSelected()}>
            <Plus size={16} aria-hidden="true"/> Import selected{queue.length > 0 && ` (${queue.length})`}
          </button>
          <small>Vercel imports include the live URL when available and link GitHub when access is verified.</small>
        </div>
      </>}
      <div role="status">{progress || notice}</div>
      {failures.length > 0 && <ul className="project-import-errors" aria-label="Import errors">
        {failures.map(failure => <li key={failure}>{failure}</li>)}
      </ul>}
    </section>
  );
}
