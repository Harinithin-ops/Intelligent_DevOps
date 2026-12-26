"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { CircleAlert, GitBranch, Pencil, RefreshCw, Trash2, Webhook } from "lucide-react";

import { apiRequest, getApiBaseUrl } from "@/services/api";
import type { PaginatedWebhookEvents, Project, WebhookEvent } from "@/types/api";
import { ProjectImport } from "./ProjectImport";

export function ProjectsSection({
  projects,
  error: loadError,
  totalProjects,
  pageOffset,
  pageLimit,
  onChangePage,
  onRefreshProjects,
  onRefreshDashboard,
  onOpenConnections,
  onEditSources,
  onImported,
}: {
  projects: Project[];
  error: string | null;
  totalProjects: number;
  pageOffset: number;
  pageLimit: number;
  onChangePage: (offset: number) => void;
  onRefreshProjects: () => Promise<void>;
  onRefreshDashboard: () => Promise<void>;
  onOpenConnections: () => void;
  onEditSources: (id: string) => void;
  onImported: () => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [healthUrl, setHealthUrl] = useState("");
  const [environment, setEnvironment] = useState("staging");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editForm, setEditForm] = useState({ name: "", description: "", health_url: "", environment: "staging" });
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [events, setEvents] = useState<WebhookEvent[]>([]);
  const checked = useRef(new Set<string>());
  useEffect(() => {
    const incomplete = projects.filter(p => (p.vercel_project_id || p.repositories.length === 1) && !checked.current.has(p.id) &&
      (!p.health_url || (p.vercel_repository && !p.repositories.some(r => r.full_name === p.vercel_repository))));
    if (!incomplete.length) return;
    incomplete.forEach(p => checked.current.add(p.id));
    void (async () => {
      let changed = false;
      for (const project of incomplete) {
        try {
          const result = await apiRequest<{updated: boolean}>(`/api/reports/links/repair/${project.id}`, {method: "POST"});
          changed ||= result.updated;
        } catch {
          // Explicit source changes show their own errors in Connections.
        }
      }
      if (changed) await Promise.all([onRefreshProjects(), onRefreshDashboard()]);
    })();
  }, [projects, onRefreshProjects, onRefreshDashboard]);
  const [confirmTarget, setConfirmTarget] = useState<
    | { kind: "project"; id: string; label: string }
    | { kind: "repo"; projectId: string; repoId: string; label: string }
    | null
  >(null);

  const loadEvents = useCallback(async () => {
    try {
      const data = await apiRequest<PaginatedWebhookEvents>("/api/webhooks/events?limit=15&offset=0");
      setEvents(data.items);
    } catch {
      // Keep projects view functional even if webhook list fails
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const data = await apiRequest<PaginatedWebhookEvents>("/api/webhooks/events?limit=15&offset=0");
        if (!cancelled) {
          setEvents(data.items);
        }
      } catch {
        // Keep projects view functional even if webhook list fails
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const createProject = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await apiRequest<Project>("/api/projects", {
        method: "POST",
        body: JSON.stringify({
          name,
          description: description || null,
          health_url: healthUrl || null,
          environment,
        }),
      });
      setName("");
      setDescription("");
      setHealthUrl("");
      setNotice("Project created.");
      await Promise.all([onRefreshProjects(), onRefreshDashboard()]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not create project");
    } finally {
      setBusy(false);
    }
  };

  const saveEdit = async (projectId: string) => {
    setError("");
    setNotice("");
    try {
      await apiRequest<Project>(`/api/projects/${projectId}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: editForm.name,
          description: editForm.description,
          health_url: editForm.health_url,
          environment: editForm.environment,
        }),
      });
      setEditingId(null);
      setNotice("Project updated.");
      await Promise.all([onRefreshProjects(), onRefreshDashboard()]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not update project");
    }
  };

  const confirmDelete = async () => {
    if (!confirmTarget) return;
    setError("");
    setNotice("");
    try {
      if (confirmTarget.kind === "project") {
        await apiRequest<void>(`/api/projects/${confirmTarget.id}`, { method: "DELETE" });
        setNotice(`Deleted project "${confirmTarget.label}".`);
      } else {
        await apiRequest<void>(`/api/projects/${confirmTarget.projectId}/repositories/${confirmTarget.repoId}`, {
          method: "DELETE",
        });
        setNotice(`Detached repository "${confirmTarget.label}".`);
      }
      setConfirmTarget(null);
      await Promise.all([onRefreshProjects(), onRefreshDashboard(), loadEvents()]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Delete failed");
      setConfirmTarget(null);
    }
  };

  const reprocessEvent = async (eventId: string) => {
    setError("");
    try {
      await apiRequest(`/api/webhooks/events/${eventId}/reprocess`, { method: "POST" });
      await Promise.all([loadEvents(), onRefreshDashboard()]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not reprocess event");
    }
  };

  const totalPages = Math.max(1, Math.ceil(totalProjects / pageLimit));
  const currentPage = Math.floor(pageOffset / pageLimit) + 1;

  return (
    <div className="dashboard-content">
      <section className="overview-intro">
        <div>
          <h2>{totalProjects} connected {totalProjects===1?"project":"projects"}</h2>
          <p>Track your repositories, deployments, and websites together.</p>
        </div>
        <div className="inline-actions">
        <button className="refresh-button" onClick={() => void Promise.all([onRefreshProjects(), loadEvents()])}>
          <RefreshCw size={14} />
          Refresh list
        </button>
        </div>
      </section>

      {error && (
        <section className="error-banner">
          <CircleAlert size={18} />
          <p>{error}</p>
        </section>
      )}
      {loadError && (
        <section className="error-banner" role="alert">
          <CircleAlert size={18} />
          <p>Could not load projects for this signed-in account: {loadError}</p>
          <button onClick={() => void onRefreshProjects()}>Retry</button>
        </section>
      )}
      {notice && <section className="notice-banner">{notice}</section>}

      <ProjectImport onOpenConnections={onOpenConnections} onImported={onImported} />

      <details className="panel project-create">
        <summary>Create a project manually</summary>
        <form onSubmit={createProject}>
        <div className="project-fields-extended">
          <label>
            Project name
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Hotel Ordering System" required maxLength={120} />
          </label>
          <label>
            Description
            <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Staging / external health target" maxLength={500} />
          </label>
          <label>
            Health URL (optional)
            <input type="url" value={healthUrl} onChange={(e) => setHealthUrl(e.target.value)} placeholder="https://example.com/health" maxLength={500} />
          </label>
          <label>
            Environment
            <select value={environment} onChange={(e) => setEnvironment(e.target.value)}>
              <option value="staging">staging</option>
              <option value="development">development</option>
              <option value="production-monitor">production-monitor</option>
            </select>
          </label>
          <button className="refresh-button" disabled={busy}>
            {busy ? "Saving..." : "Create project"}
          </button>
        </div>
        </form>
      </details>

      {projects.length > 0 && (
        <div className="projects-list">
          {projects.map((p) => (
            <article className="panel project-item" key={p.id}>
              {editingId === p.id ? (
                <div className="project-edit-grid">
                  <input value={editForm.name} onChange={(e) => setEditForm({ ...editForm, name: e.target.value })} aria-label="Edit project name" />
                  <input value={editForm.description} onChange={(e) => setEditForm({ ...editForm, description: e.target.value })} placeholder="Description" aria-label="Edit description" />
                  <input value={editForm.health_url} onChange={(e) => setEditForm({ ...editForm, health_url: e.target.value })} placeholder="https://..." aria-label="Edit health URL" />
                  <div className="inline-actions">
                    <button type="button" className="refresh-button" onClick={() => void saveEdit(p.id)}>Save</button>
                    <button type="button" className="refresh-button" onClick={() => setEditingId(null)}>Cancel</button>
                  </div>
                </div>
              ) : (
                <div className="panel-heading">
                  <div>
                    <h2>{p.name}</h2>
                    {p.vercel_project_id && <p className="mono-sub">Vercel connected</p>}
                    <p>{p.environment}{p.description && " · "+p.description}</p>
                    {p.health_url && <p className="mono-sub">Website · <a href={p.health_url} target="_blank" rel="noreferrer">{p.health_url}</a></p>}
                  </div>
                  <div className="inline-actions">
                    <span className="data-badge">{p.repositories.length} {p.repositories.length===1?"repository":"repositories"}</span>
                    <button
                      type="button"
                      className="icon-button"
                      aria-label={`Edit ${p.name}`}
                      onClick={() => {
                        setEditingId(p.id);
                        setEditForm({
                          name: p.name,
                          description: p.description ?? "",
                          health_url: p.health_url ?? "",
                          environment: p.environment,
                        });
                      }}
                    >
                      <Pencil size={15} />
                    </button>
                    <button
                      type="button"
                      className="icon-button danger-icon"
                      aria-label={`Delete ${p.name}`}
                      onClick={() => setConfirmTarget({ kind: "project", id: p.id, label: p.name })}
                    >
                      <Trash2 size={15} />
                    </button>
                  </div>
                </div>
              )}

              <div className="repo-list">
                {p.repositories.map((repo) => (
                  <div key={repo.id} className="repo-row">
                    <a href={repo.html_url} target="_blank" rel="noreferrer">
                      <GitBranch size={15} />
                      {repo.html_url} · {repo.default_branch}
                    </a>
                    {!repo.verified && <small>Verify access in project sources.</small>}
                    <button
                      type="button"
                      className="icon-button danger-icon"
                      aria-label={`Detach ${repo.full_name}`}
                      onClick={() => setConfirmTarget({ kind: "repo", projectId: p.id, repoId: repo.id, label: repo.full_name })}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                ))}
              </div>

              <div className="inline-actions">
                <button className="refresh-button" onClick={() => onEditSources(p.id)}>Edit project sources</button>
              </div>
            </article>
          ))}
        </div>
      )}

      {totalProjects > pageLimit && (
        <div className="pagination-row">
          <button
            className="refresh-button"
            disabled={pageOffset === 0}
            onClick={() => onChangePage(Math.max(0, pageOffset - pageLimit))}
          >
            Previous
          </button>
          <span>
            Page {currentPage} of {totalPages} ({totalProjects} projects)
          </span>
          <button
            className="refresh-button"
            disabled={pageOffset + pageLimit >= totalProjects}
            onClick={() => onChangePage(pageOffset + pageLimit)}
          >
            Next
          </button>
        </div>
      )}

      <section className="panel webhook-panel">
        <div className="panel-heading">
          <div>
            <h2>
              <Webhook size={16} style={{ display: "inline", marginRight: 8 }} />
              GitHub Webhook Endpoint & Deliveries
            </h2>
            <p>
              Configure GitHub webhooks to POST JSON payloads to <code>{getApiBaseUrl()}/api/webhooks/github</code> (requires public HTTPS tunnel in local dev) with your <code>GITHUB_WEBHOOK_SECRET</code>.
            </p>
          </div>
          <span className="data-badge">{events.length} deliveries</span>
        </div>

        {events.length === 0 ? (
          <p className="muted-copy">No webhook deliveries recorded for your connected repositories yet.</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Event</th>
                  <th>Repository</th>
                  <th>Summary</th>
                  <th>Status</th>
                  <th>Received</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {events.map((ev) => (
                  <tr key={ev.id}>
                    <td>{ev.event_type}</td>
                    <td>{ev.repository ?? "—"}</td>
                    <td>
                      {ev.summary ?? "—"}
                      {ev.error_message && <small className="error-text"> ({ev.error_message})</small>}
                    </td>
                    <td>
                      <span className={`status-pill ${ev.status}`}>{ev.status}</span>
                    </td>
                    <td>{new Date(ev.received_at).toLocaleString()}</td>
                    <td>
                      {ev.status === "failed" && (
                        <button className="refresh-button" onClick={() => void reprocessEvent(ev.id)}>
                          Reprocess
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {confirmTarget && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card">
            <h3>Confirm removal</h3>
            <p>
              Are you sure you want to remove <strong>{confirmTarget.label}</strong>? This action updates the database immediately.
            </p>
            <div className="inline-actions">
              <button className="refresh-button" onClick={() => setConfirmTarget(null)}>
                Cancel
              </button>
              <button className="refresh-button danger-button" onClick={() => void confirmDelete()}>
                Confirm delete
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
