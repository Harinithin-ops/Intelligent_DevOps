"use client";

import { useCallback, useEffect, useState } from "react";
import { CircleAlert, RefreshCw } from "lucide-react";

import { apiRequest, getApiBaseUrl } from "@/services/api";
import type {
  AlertRecord,
  AnomalyRecord,
  AuditLogRecord,
  CostReportRecord,
  DeploymentRecord,
  IncidentRecord,
  MetricRecord,
  Pipeline,
  PipelineRun,
  PredictionRecord,
  Project,
  RecoveryActionRecord,
  RecoveryPolicyRecord,
  SecurityScanRecord,
  User,
} from "@/types/api";

export function OperationsSection({
  section,
  projects,
  user,
  onRefreshDashboard,
}: {
  section: string;
  projects: Project[];
  user: User;
  onRefreshDashboard: () => Promise<void>;
}) {
  const [selectedProjectId, setSelectedProjectId] = useState(projects[0]?.id ?? "");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [pipelines, setPipelines] = useState<Pipeline[]>([]);
  const [runs, setRuns] = useState<PipelineRun[]>([]);
  const [pipelineName, setPipelineName] = useState("");

  const [deployments, setDeployments] = useState<DeploymentRecord[]>([]);
  const [deployVersion, setDeployVersion] = useState("");
  const [deployStrategy, setDeployStrategy] = useState("rolling");

  const [metrics, setMetrics] = useState<MetricRecord[]>([]);
  const [alerts, setAlerts] = useState<AlertRecord[]>([]);
  const [infraStatus, setInfraStatus] = useState<{
    docker_inspection_enabled: boolean;
    docker_api_configured?: boolean;
    github_oauth_configured?: boolean;
    github_app_configured?: boolean;
    kubernetes_configured: boolean;
    prometheus_configured: boolean;
  } | null>(null);
  const [cpuInput, setCpuInput] = useState("42");
  const [memInput, setMemInput] = useState("55");
  const [latInput, setLatInput] = useState("180");

  const [anomalies, setAnomalies] = useState<AnomalyRecord[]>([]);
  const [predictions, setPredictions] = useState<PredictionRecord[]>([]);
  const [question, setQuestion] = useState("");
  const [assistantAnswer, setAssistantAnswer] = useState("");

  const [policies, setPolicies] = useState<RecoveryPolicyRecord[]>([]);
  const [actions, setActions] = useState<RecoveryActionRecord[]>([]);
  const [policyName, setPolicyName] = useState("Health Check Auto-Triage");
  const [policyActionType, setPolicyActionType] = useState("restart_container");

  const [scans, setScans] = useState<SecurityScanRecord[]>([]);
  const [scanTarget, setScanTarget] = useState("backend:latest");
  const [trivyJson, setTrivyJson] = useState("");

  const [incidents, setIncidents] = useState<IncidentRecord[]>([]);
  const [incidentTitle, setIncidentTitle] = useState("");
  const [incidentSeverity, setIncidentSeverity] = useState("medium");

  const [costReports, setCostReports] = useState<CostReportRecord[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogRecord[]>([]);

  const [confirmDialog, setConfirmDialog] = useState<{
    title: string;
    body: string;
    onConfirm: () => Promise<void>;
  } | null>(null);

  const activeProjectId = selectedProjectId || projects[0]?.id || "";

  const repositories = projects.find(p => p.id === activeProjectId)?.repositories ?? [];
  const [repoId, setRepoId] = useState("");
  const repository = repositories.find(r => r.id === repoId) ?? repositories[0];
  const [workflow, setWorkflow] = useState("ci-cd.yml");
  const [branch, setBranch] = useState("");
  const [token, setToken] = useState("");
  const [dispatching, setDispatching] = useState(false);

  const fetchSectionData = useCallback(async () => {
    if (section === "CI/CD Pipelines") {
      if (!activeProjectId) return;
      const res = await apiRequest<{ pipelines: Pipeline[]; runs: PipelineRun[] }>(`/api/pipelines?project_id=${activeProjectId}`);
      setPipelines(res.pipelines);
      setRuns(res.runs);
    } else if (section === "Deployments") {
      setDeployments(await apiRequest<DeploymentRecord[]>("/api/deployments"));
    } else if (section === "Infrastructure" || section === "Live Monitoring") {
      const [m, a, st] = await Promise.all([
        apiRequest<MetricRecord[]>("/api/monitoring/metrics"),
        apiRequest<AlertRecord[]>("/api/monitoring/alerts"),
        apiRequest<{
          docker_inspection_enabled: boolean;
          kubernetes_configured: boolean;
          prometheus_configured: boolean;
        }>("/api/infrastructure/status"),
      ]);
      setMetrics(m);
      setAlerts(a);
      setInfraStatus(st);
    } else if (section === "AI Intelligence") {
      const [an, pr] = await Promise.all([
        apiRequest<AnomalyRecord[]>("/api/ai/anomalies"),
        apiRequest<PredictionRecord[]>("/api/ai/predictions"),
      ]);
      setAnomalies(an);
      setPredictions(pr);
    } else if (section === "Self-Healing") {
      const [pol, act] = await Promise.all([
        apiRequest<RecoveryPolicyRecord[]>("/api/recovery/policies"),
        apiRequest<RecoveryActionRecord[]>("/api/recovery/actions"),
      ]);
      setPolicies(pol);
      setActions(act);
    } else if (section === "Security Scanner") {
      setScans(await apiRequest<SecurityScanRecord[]>("/api/security/scans"));
    } else if (section === "Incident Management") {
      setIncidents(await apiRequest<IncidentRecord[]>("/api/incidents"));
    } else if (section === "Cost Optimization") {
      setCostReports(await apiRequest<CostReportRecord[]>("/api/cost/reports"));
    } else if (section === "Settings") {
      const [logs, status] = await Promise.all([
        apiRequest<AuditLogRecord[]>("/api/auth/audit-logs"),
        apiRequest<{
          docker_inspection_enabled: boolean;
          docker_api_configured?: boolean;
          github_oauth_configured?: boolean;
          github_app_configured?: boolean;
          kubernetes_configured: boolean;
          prometheus_configured: boolean;
        }>("/api/infrastructure/status"),
      ]);
      setAuditLogs(logs);
      setInfraStatus(status);
    }
  }, [section, activeProjectId]);

  const loadSectionData = useCallback(async () => {
    setError("");
    try {
      await fetchSectionData();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load section data");
    }
  }, [fetchSectionData]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        await fetchSectionData();
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : "Could not load section data");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [fetchSectionData]);

  const pending = runs.some(r => r.github_url && ["queued", "running"].includes(r.status));
  useEffect(() => {
    if (!pending) return;
    const timer = window.setInterval(() => void fetchSectionData().catch(() => setError("Run refresh failed")), 10000);
    return () => window.clearInterval(timer);
  }, [pending, fetchSectionData]);

  const projectPicker = (
    <label className="inline-select">
      Project
      <select value={activeProjectId} disabled={dispatching} onChange={(e) => { setSelectedProjectId(e.target.value); setBranch(""); setToken(""); setRuns([]); setPipelines([]); }}>
        {projects.length === 0 ? (
          <option value="">No projects registered</option>
        ) : (
          projects.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name} ({p.environment})
            </option>
          ))
        )}
      </select>
    </label>
  );

  const runAction = async (fn: () => Promise<void>) => {
    setError("");
    setNotice("");
    try {
      await fn();
      await Promise.all([loadSectionData(), onRefreshDashboard()]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Operation failed");
    }
  };

  const dispatch = async (path: string) => {
    setDispatching(true);
    await runAction(async () => {
      await apiRequest(path, {
        method: "POST", headers: { Authorization: "Bearer " + token.trim() },
        body: JSON.stringify({}),
      });
      setNotice("GitHub accepted the run. Status updates arrive via workflow_run webhooks.");
    });
    setDispatching(false);
  };

  return (
    <div className="dashboard-content">
      <section className="overview-intro">
        <div>
          <p className="section-kicker">Operations</p>
          <h2>{section}</h2>
          <p>Connected directly to IntelliDeploy backend APIs and PostgreSQL records.</p>
        </div>
        <div className="inline-actions">
          {projectPicker}
          <button className="refresh-button" onClick={() => void loadSectionData()}>
            <RefreshCw size={14} /> Refresh
          </button>
        </div>
      </section>

      {error && (
        <section className="error-banner">
          <CircleAlert size={18} />
          <p>{error}</p>
        </section>
      )}
      {notice && <section className="notice-banner">{notice}</section>}

      {section === "CI/CD Pipelines" && (
        <>
          <form
            className="panel inline-form"
            onSubmit={(e) => {
              e.preventDefault();
              if (!activeProjectId) return;
              void runAction(async () => {
                await apiRequest("/api/pipelines", {
                  method: "POST",
                  body: JSON.stringify({ project_id: activeProjectId, name: pipelineName, repository_id: repository.id, workflow_file: workflow.trim(), branch: branch.trim() || repository.default_branch }),
                });
                setPipelineName("");
                setNotice("Pipeline registered.");
              });
            }}
          >
            <select aria-label="Repository" value={repository?.id ?? ""} onChange={e => {setRepoId(e.target.value); setBranch("");}}>
              {!repository && <option value="">Link a repository in Projects first</option>}
              {repositories.map(repo => <option key={repo.id} value={repo.id}>{repo.full_name}</option>)}
            </select>
            <input required aria-label="Workflow filename" value={workflow} onChange={e => setWorkflow(e.target.value)} placeholder="ci-cd.yml" />
            <input aria-label="Branch" value={branch} onChange={e => setBranch(e.target.value)} placeholder={repository?.default_branch || "main"} />
            <input
              placeholder="Pipeline name (e.g. Build & Test)"
              value={pipelineName}
              onChange={(e) => setPipelineName(e.target.value)}
              required
            />
            <button className="refresh-button" disabled={!repository}>
              Add pipeline
            </button>
          </form>

          <section className="panel table-panel">
            <h3>GitHub Actions</h3>
            <p>Use a <a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noreferrer">fine-grained token</a> limited to your repository with Actions read and write. Sent through IntelliDeploy for dispatch only. Leaving this section clears it.</p>
            <div className="inline-form">
              <input aria-label="GitHub token" placeholder="GitHub token" type="password" autoComplete="off" value={token} onChange={e => setToken(e.target.value)} />
              <button className="refresh-button" onClick={() => setToken("")}>Clear token</button>
            </div>
            <h3>Registered pipelines ({pipelines.length})</h3>
            <div className="stack-list">
              {pipelines.filter(p => p.project_id === activeProjectId).map((p) => (
                <div className="list-row" key={p.id}>
                  <div>
                    <strong>{p.name}</strong>
                    <small>{repositories.find(repo => repo.id === p.repository_id)?.full_name ?? "Register again with a repository"} · {p.workflow_file} · branch {p.branch}</small>
                  </div>
                  <div className="inline-actions">
                    <span className={`status-pill ${p.status}`}>{p.status}</span>
                    <button
                      className="refresh-button"
                      disabled={dispatching || !token.trim() || !p.repository_id}
                      onClick={() => void dispatch("/api/pipelines/" + p.id + "/runs")}
                    >
                      Trigger run
                    </button>
                  </div>
                </div>
              ))}
              {pipelines.length === 0 && <p className="empty-state-copy">No pipelines yet. Add one above to start tracking builds.</p>}
            </div>
          </section>

          <section className="panel table-panel">
            <h3>Pipeline runs ({runs.length})</h3>
            <div className="stack-list">
              {runs.filter(r => r.project_id === activeProjectId).map((r) => (
                <div className="list-row" key={r.id}>
                  <div>
                    <strong>Branch {r.branch} · {r.trigger_source}</strong>
                    <small>{r.github_url ? <a target="_blank" rel="noreferrer" href={r.github_url}>{r.logs || "Open GitHub Actions"}</a> : r.logs}</small>
                  </div>
                  <div className="inline-actions">
                    <span className={`status-pill ${r.status}`}>{r.status}</span>
                    <button
                      className="refresh-button"
                      disabled={dispatching || !token.trim() || !r.github_url}
                      onClick={() => void dispatch("/api/pipelines/runs/" + r.id + "/retry")}
                    >
                      Run latest on {r.branch}
                    </button>
                  </div>
                </div>
              ))}
              {runs.length === 0 && <p className="empty-state-copy">No runs recorded. Trigger a pipeline to see build activity here.</p>}
            </div>
          </section>
        </>
      )}

      {section === "Deployments" && (
        <>
          <form
            className="panel inline-form"
            onSubmit={(e) => {
              e.preventDefault();
              if (!activeProjectId) return;
              void runAction(async () => {
                await apiRequest("/api/deployments", {
                  method: "POST",
                  body: JSON.stringify({
                    project_id: activeProjectId,
                    version: deployVersion,
                    strategy: deployStrategy,
                  }),
                });
                setDeployVersion("");
                setNotice("Deployment recorded.");
              });
            }}
          >
            <input
              placeholder="Version tag (e.g. v1.2.0)"
              value={deployVersion}
              onChange={(e) => setDeployVersion(e.target.value)}
              required
            />
            <select value={deployStrategy} onChange={(e) => setDeployStrategy(e.target.value)}>
              <option value="rolling">rolling</option>
              <option value="blue-green">blue-green</option>
              <option value="canary">canary</option>
            </select>
            <button className="refresh-button" disabled={!activeProjectId}>
              Record deployment
            </button>
          </form>

          <section className="panel table-panel">
            <h3>Deployment history ({deployments.length})</h3>
            <div className="stack-list">
              {deployments.map((d) => (
                <div className="list-row" key={d.id}>
                  <div>
                    <strong>{d.version} ({d.strategy} · {d.traffic_percent}%)</strong>
                    <small>Health: {d.health_status} · by {d.deployed_by ?? "system"} · {new Date(d.created_at).toLocaleString()}</small>
                  </div>
                  <div className="inline-actions">
                    <span className={`status-pill ${d.status}`}>{d.status}</span>
                    {d.status === "succeeded" && (
                      <button
                        className="refresh-button"
                        onClick={() =>
                          setConfirmDialog({
                            title: "Confirm deployment rollback",
                            body: `Roll back version ${d.version} to the previous successful deployment?`,
                            onConfirm: async () => {
                              await runAction(async () => {
                                await apiRequest(`/api/deployments/${d.id}/rollback`, { method: "POST" });
                                setNotice(`Rolled back ${d.version}.`);
                              });
                            },
                          })
                        }
                      >
                        Rollback
                      </button>
                    )}
                  </div>
                </div>
              ))}
              {deployments.length === 0 && <p className="empty-state-copy">No deployments recorded for your projects yet.</p>}
            </div>
          </section>
        </>
      )}

      {(section === "Infrastructure" || section === "Live Monitoring") && (
        <>
          <section className="panel table-panel">
            <h3>Connector status & live HTTP probe</h3>
            <p className="muted-copy">
              Docker inspection: {infraStatus?.docker_inspection_enabled ? "enabled" : "disabled (safe default)"} · Kubernetes:{" "}
              {infraStatus?.kubernetes_configured ? "configured" : "not configured"} · Prometheus:{" "}
              {infraStatus?.prometheus_configured ? "configured" : "not configured"}
            </p>
            <div className="inline-actions">
              <button
                className="refresh-button"
                disabled={!activeProjectId}
                onClick={() =>
                  void runAction(async () => {
                    const res = await apiRequest<{ healthy: boolean; http_status: number | null; response_time_ms: number }>(
                      `/api/monitoring/probe/${activeProjectId}`,
                      { method: "POST" }
                    );
                    setNotice(
                      `HTTP probe ${res.healthy ? "succeeded" : "failed"} (status ${res.http_status ?? "none"}, ${res.response_time_ms} ms).`
                    );
                  })
                }
              >
                Run live HTTP health probe
              </button>
            </div>
          </section>

          <form
            className="panel inline-form"
            onSubmit={(e) => {
              e.preventDefault();
              if (!activeProjectId) return;
              void runAction(async () => {
                await apiRequest("/api/monitoring/metrics", {
                  method: "POST",
                  body: JSON.stringify({
                    project_id: activeProjectId,
                    source: "manual-telemetry",
                    cpu_percent: Number(cpuInput),
                    memory_percent: Number(memInput),
                    response_time_ms: Number(latInput),
                  }),
                });
                setNotice("Telemetry sample recorded and alert rules evaluated.");
              });
            }}
          >
            <input type="number" step="0.1" min="0" max="100" value={cpuInput} onChange={(e) => setCpuInput(e.target.value)} aria-label="CPU %" />
            <input type="number" step="0.1" min="0" max="100" value={memInput} onChange={(e) => setMemInput(e.target.value)} aria-label="Memory %" />
            <input type="number" step="1" min="0" value={latInput} onChange={(e) => setLatInput(e.target.value)} aria-label="Latency ms" />
            <button className="refresh-button" disabled={!activeProjectId}>
              Ingest metric sample
            </button>
          </form>

          <section className="panel table-panel">
            <h3>Open & recent alerts ({alerts.length})</h3>
            <div className="stack-list">
              {alerts.map((a) => (
                <div className="list-row" key={a.id}>
                  <div>
                    <strong>[{a.severity}] {a.message}</strong>
                    <small>Threshold: {a.threshold} · Observed: {a.observed_value}</small>
                  </div>
                  <div className="inline-actions">
                    <span className={`status-pill ${a.status}`}>{a.status}</span>
                    {a.status === "open" && (
                      <button
                        className="refresh-button"
                        onClick={() =>
                          void runAction(async () => {
                            await apiRequest(`/api/monitoring/alerts/${a.id}/resolve`, { method: "POST" });
                            setNotice("Alert resolved.");
                          })
                        }
                      >
                        Resolve
                      </button>
                    )}
                  </div>
                </div>
              ))}
              {alerts.length === 0 && <p className="empty-state-copy">No alerts yet. Run a health probe or ingest telemetry to evaluate thresholds.</p>}
            </div>
          </section>

          <section className="panel table-panel">
            <h3>Recorded metrics ({metrics.length})</h3>
            <div className="stack-list">
              {metrics.slice(0, 12).map((m) => (
                <div className="list-row" key={m.id}>
                  <div>
                    <strong>{m.source}</strong>
                    <small>
                      CPU: {m.cpu_percent ?? "—"}% · Mem: {m.memory_percent ?? "—"}% · Latency: {m.response_time_ms ?? "—"} ms · HTTP:{" "}
                      {m.http_status ?? "—"}
                    </small>
                  </div>
                  <small>{new Date(m.recorded_at).toLocaleString()}</small>
                </div>
              ))}
              {metrics.length === 0 && <p className="empty-state-copy">No telemetry recorded yet. Submit a sample above to populate monitoring.</p>}
            </div>
          </section>
        </>
      )}

      {section === "AI Intelligence" && (
        <>
          <section className="panel table-panel">
            <h3>ML anomaly detection & predictive failure analysis</h3>
            <div className="inline-actions">
              <button
                className="refresh-button"
                disabled={!activeProjectId}
                onClick={() =>
                  void runAction(async () => {
                    const res = await apiRequest<AnomalyRecord>("/api/ai/analyze", {
                      method: "POST",
                      body: JSON.stringify({
                        project_id: activeProjectId,
                        cpu_percent: Number(cpuInput),
                        memory_percent: Number(memInput),
                        response_time_ms: Number(latInput),
                      }),
                    });
                    setNotice(`IsolationForest result: ${res.status} (score ${res.anomaly_score}).`);
                  })
                }
              >
                Run IsolationForest check
              </button>
              <button
                className="refresh-button"
                disabled={!activeProjectId}
                onClick={() =>
                  void runAction(async () => {
                    const res = await apiRequest<{ generated: number }>(`/api/ai/predict/${activeProjectId}`, {
                      method: "POST",
                    });
                    setNotice(`Generated ${res.generated} trend prediction(s) from historical metrics.`);
                  })
                }
              >
                Run failure trend prediction
              </button>
            </div>
          </section>

          <form
            className="panel inline-form"
            onSubmit={(e) => {
              e.preventDefault();
              void runAction(async () => {
                const res = await apiRequest<{ answer: string }>("/api/ai/assistant", {
                  method: "POST",
                  body: JSON.stringify({ project_id: activeProjectId || null, question }),
                });
                setAssistantAnswer(res.answer);
              });
            }}
          >
            <input
              placeholder="Ask the grounded DevOps assistant (e.g. Why did the latest deployment fail?)"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              required
            />
            <button className="refresh-button">Ask assistant</button>
          </form>
          {assistantAnswer && (
            <section className="panel table-panel">
              <h3>Assistant response (grounded in recorded telemetry)</h3>
              <pre className="assistant-pre">{assistantAnswer}</pre>
            </section>
          )}

          <section className="panel table-panel">
            <h3>Anomaly detections ({anomalies.length}) & predictions ({predictions.length})</h3>
            <div className="stack-list">
              {anomalies.map((a) => (
                <div className="list-row" key={a.id}>
                  <div>
                    <strong>{a.explanation}</strong>
                    <small>Score: {a.anomaly_score} · {new Date(a.detected_at).toLocaleString()}</small>
                  </div>
                  <span className={`status-pill ${a.status}`}>{a.status}</span>
                </div>
              ))}
              {predictions.map((p) => (
                <div className="list-row" key={p.id}>
                  <div>
                    <strong>{p.prediction_summary}</strong>
                    <small>Window: {p.forecast_window} · Action: {p.recommended_action}</small>
                  </div>
                  <span className={`status-pill ${p.risk_level}`}>{p.risk_level}</span>
                </div>
              ))}
              {anomalies.length === 0 && predictions.length === 0 && <p className="empty-state-copy">No analysis is available yet. Generate telemetry for this project, then refresh.</p>}
            </div>
          </section>
        </>
      )}

      {section === "Self-Healing" && (
        <>
          <form
            className="panel inline-form"
            onSubmit={(e) => {
              e.preventDefault();
              if (!activeProjectId) return;
              void runAction(async () => {
                await apiRequest("/api/recovery/policies", {
                  method: "POST",
                  body: JSON.stringify({
                    project_id: activeProjectId,
                    name: policyName,
                    trigger_condition: "health_check_failed",
                    action_type: policyActionType,
                    requires_approval: true,
                  }),
                });
                setNotice("Recovery policy saved with approval gate enabled.");
              });
            }}
          >
            <input value={policyName} onChange={(e) => setPolicyName(e.target.value)} required />
            <select value={policyActionType} onChange={(e) => setPolicyActionType(e.target.value)}>
              <option value="restart_container">restart_container</option>
              <option value="rollback_deployment">rollback_deployment</option>
              <option value="scale_replicas">scale_replicas</option>
              <option value="create_incident">create_incident</option>
            </select>
            <button className="refresh-button" disabled={!activeProjectId}>
              Create policy
            </button>
            <button
              type="button"
              className="refresh-button"
              disabled={!activeProjectId}
              onClick={() =>
                void runAction(async () => {
                  const res = await apiRequest<{ decision: string }>("/api/recovery/evaluate", {
                    method: "POST",
                    body: JSON.stringify({
                      project_id: activeProjectId,
                      trigger_condition: "health_check_failed",
                      reason: "Operator-triggered health check evaluation",
                    }),
                  });
                  setNotice(`Recovery decision: ${res.decision}`);
                })
              }
            >
              Evaluate health trigger
            </button>
          </form>

          <section className="panel table-panel">
            <h3>Policies ({policies.length}) & recovery actions ({actions.length})</h3>
            <div className="stack-list">
              {policies.map((policy) => (
                <div className="list-row" key={policy.id}>
                  <div>
                    <strong>{policy.name} · {policy.action_type.replaceAll("_", " ")}</strong>
                    <small>{policy.trigger_condition} · cooldown {policy.cooldown_seconds}s · max retries {policy.max_retries}</small>
                  </div>
                  <span className={`status-pill ${policy.enabled ? "processed" : "pending_approval"}`}>
                    {policy.enabled ? (policy.requires_approval ? "approval required" : "enabled") : "disabled"}
                  </span>
                </div>
              ))}
              {actions.map((a) => (
                <div className="list-row" key={a.id}>
                  <div>
                    <strong>{a.action_type} — {a.reason}</strong>
                    <small>{a.result_message ?? ""}</small>
                  </div>
                  <div className="inline-actions">
                    <span className={`status-pill ${a.status}`}>{a.status}</span>
                    {a.status === "pending_approval" && (
                      <button
                        className="refresh-button"
                        onClick={() =>
                          setConfirmDialog({
                            title: "Approve recovery action",
                            body: `Approve execution of ${a.action_type}?`,
                            onConfirm: async () => {
                              await runAction(async () => {
                                await apiRequest(`/api/recovery/actions/${a.id}/approve`, { method: "POST" });
                                setNotice("Recovery action approved and recorded.");
                              });
                            },
                          })
                        }
                      >
                        Approve
                      </button>
                    )}
                  </div>
                </div>
              ))}
              {policies.length === 0 && actions.length === 0 && <p className="empty-state-copy">No recovery policies or actions yet. Create an approval gated policy above.</p>}
              {policies.length > 0 && actions.length === 0 && <p className="empty-state-copy">No recovery actions have been evaluated yet.</p>}
            </div>
          </section>
        </>
      )}

      {section === "Security Scanner" && (
        <>
          <form
            className="panel project-create"
            onSubmit={(e) => {
              e.preventDefault();
              if (!activeProjectId) return;
              void runAction(async () => {
                const parsedReport = trivyJson.trim() ? JSON.parse(trivyJson) : null;
                await apiRequest("/api/security/scans", {
                  method: "POST",
                  body: JSON.stringify({
                    project_id: activeProjectId,
                    scanner: parsedReport ? "trivy" : "config-hygiene",
                    target: scanTarget,
                    trivy_report: parsedReport,
                  }),
                });
                setTrivyJson("");
                setNotice("Security scan recorded.");
              });
            }}
          >
            <h3>Run hygiene scan or import Trivy JSON</h3>
            <div className="inline-form">
              <input value={scanTarget} onChange={(e) => setScanTarget(e.target.value)} required />
              <input
                placeholder="Optional Trivy JSON report..."
                value={trivyJson}
                onChange={(e) => setTrivyJson(e.target.value)}
              />
              <button className="refresh-button" disabled={!activeProjectId}>
                Run / record scan
              </button>
            </div>
          </form>

          <section className="panel table-panel">
            <h3>Security scans ({scans.length})</h3>
            <div className="stack-list">
              {scans.map((s) => (
                <div className="list-row" key={s.id}>
                  <div>
                    <strong>{s.scanner} · {s.target}</strong>
                    <small>
                      Critical: {s.critical_count} · High: {s.high_count} · Medium: {s.medium_count} · Low: {s.low_count} — {s.summary}
                    </small>
                  </div>
                  <span className={`status-pill ${s.policy_passed ? "processed" : "failed"}`}>
                    {s.policy_passed ? "policy passed" : "policy blocked"}
                  </span>
                </div>
              ))}
              {scans.length === 0 && <p className="empty-state-copy">No scan results yet. Run a hygiene check or import a Trivy JSON report.</p>}
            </div>
          </section>
        </>
      )}

      {section === "Incident Management" && (
        <>
          <form
            className="panel inline-form"
            onSubmit={(e) => {
              e.preventDefault();
              if (!activeProjectId) return;
              void runAction(async () => {
                await apiRequest("/api/incidents", {
                  method: "POST",
                  body: JSON.stringify({
                    project_id: activeProjectId,
                    title: incidentTitle,
                    severity: incidentSeverity,
                  }),
                });
                setIncidentTitle("");
                setNotice("Incident created.");
              });
            }}
          >
            <input placeholder="Incident title" value={incidentTitle} onChange={(e) => setIncidentTitle(e.target.value)} required />
            <select value={incidentSeverity} onChange={(e) => setIncidentSeverity(e.target.value)}>
              <option value="low">low</option>
              <option value="medium">medium</option>
              <option value="high">high</option>
              <option value="critical">critical</option>
            </select>
            <button className="refresh-button" disabled={!activeProjectId}>
              Open incident
            </button>
          </form>

          <section className="panel table-panel">
            <h3>Incidents ({incidents.length})</h3>
            <div className="stack-list">
              {incidents.map((inc) => (
                <div className="list-row" key={inc.id}>
                  <div>
                    <strong>[{inc.severity}] {inc.title}</strong>
                    <small>{inc.resolution_notes ?? inc.root_cause ?? "Open investigation"}</small>
                  </div>
                  <div className="inline-actions">
                    <span className={`status-pill ${inc.status}`}>{inc.status}</span>
                    {inc.status !== "resolved" && (
                      <button
                        className="refresh-button"
                        onClick={() =>
                          void runAction(async () => {
                            await apiRequest(`/api/incidents/${inc.id}/resolve`, {
                              method: "POST",
                              body: JSON.stringify({ resolution_notes: "Resolved by operator via IntelliDeploy" }),
                            });
                            setNotice("Incident resolved.");
                          })
                        }
                      >
                        Resolve
                      </button>
                    )}
                  </div>
                </div>
              ))}
              {incidents.length === 0 && <p className="empty-state-copy">No incidents. New incidents will appear here for triage.</p>}
            </div>
          </section>
        </>
      )}

      {section === "Cost Optimization" && (
        <>
          <section className="panel table-panel">
            <h3>Resource sizing & estimated monthly cost</h3>
            <p className="muted-copy">
              All values below are clearly labeled estimates computed from recorded utilization metrics, not live AWS Cost Explorer billing.
            </p>
            <button
              className="refresh-button"
              disabled={!activeProjectId}
              onClick={() =>
                void runAction(async () => {
                  await apiRequest("/api/cost/estimate", {
                    method: "POST",
                    body: JSON.stringify({ project_id: activeProjectId, allocated_vcpu: 2, allocated_memory_gb: 4 }),
                  });
                  setNotice("Cost estimate generated.");
                })
              }
            >
              Generate cost estimate
            </button>
            <div className="stack-list" style={{ marginTop: 16 }}>
              {costReports.map((c) => (
                <div className="list-row" key={c.id}>
                  <div>
                    <strong>
                      {c.is_estimate ? "ESTIMATE" : "ACTUAL"} · ${c.estimated_monthly_usd}/mo (potential savings ${c.potential_savings_usd}/mo)
                    </strong>
                    <small>{c.recommendations.join(" ")}</small>
                  </div>
                  <span className="data-badge">{c.environment}</span>
                </div>
              ))}
              {costReports.length === 0 && <p className="empty-state-copy">No estimates yet. Generate one after recording utilization metrics.</p>}
            </div>
          </section>
        </>
      )}

      {section === "Settings" && (
        <>
          <section className="panel table-panel">
            <div className="panel-heading">
              <div>
                <h2>Account & security</h2>
                <p>Signed in as {user.email} · {user.role}</p>
              </div>
              <span className="status-pill success">Session protected</span>
            </div>
            <p className="muted-copy">
              Sessions use HTTP-only signed cookies with server-side revocation and CSRF token verification.
            </p>
            <p className="muted-copy">
              GitHub Webhook Callback: <code>{getApiBaseUrl()}/api/webhooks/github</code>
            </p>
          </section>
          <section className="panel table-panel">
            <div className="panel-heading">
              <div>
                <h2>Connections</h2>
                <p>Connect source control and container runtime to unlock live project signals.</p>
              </div>
            </div>
            <div className="integration-grid">
              <article className="integration-card">
                <div className="integration-card-top">
                  <span className="integration-icon github-icon">GH</span>
                  <span className={`status-pill ${user.github_connected ? "success" : "pending_approval"}`}>
                    {user.github_connected ? "Account linked" : infraStatus?.github_oauth_configured ? "Sign-in ready" : "Not configured"}
                  </span>
                </div>
                <h3>GitHub</h3>
                <p>
                  {user.github_connected
                    ? "This IntelliDeploy account is linked to GitHub sign-in. Repository listing and import still require a GitHub App installation flow."
                    : infraStatus?.github_oauth_configured
                      ? "GitHub OAuth is configured. Use Continue with GitHub on the sign-in page to link this account. Repository listing requires a GitHub App installation flow."
                      : "Signing into GitHub in your browser does not link it to IntelliDeploy. Configure the OAuth App client ID, client secret, and callback URL in the backend .env, then restart the API."} Add repositories manually in Projects for now.
                </p>
                <div className="integration-actions">
                  <a className="refresh-button" href="https://github.com/settings/apps" target="_blank" rel="noreferrer">GitHub App settings</a>
                  <span className="integration-hint">Repository linking: Projects</span>
                </div>
              </article>
              <article className="integration-card">
                <div className="integration-card-top">
                  <span className="integration-icon docker-icon">DK</span>
                  <span className={`status-pill ${infraStatus?.docker_inspection_enabled && infraStatus?.docker_api_configured ? "success" : "pending_approval"}`}>
                    {infraStatus?.docker_inspection_enabled && infraStatus?.docker_api_configured ? "Configured" : "Setup required"}
                  </span>
                </div>
                <h3>Docker</h3>
                <p>Container inspection requires a configured Docker API endpoint or restricted proxy, plus a live inspection client. The Docker socket is not mounted into this API.</p>
                <div className="integration-actions">
                  <a className="refresh-button" href="https://docs.docker.com/engine/security/protect-access/" target="_blank" rel="noreferrer">Secure access guide</a>
                  <span className="integration-hint">Inspection: {infraStatus?.docker_inspection_enabled ? "enabled" : "disabled"}</span>
                </div>
              </article>
            </div>
            <p className="integration-config-note">Backend configuration uses environment variables. Secret values are never shown here. GitHub sign-in uses the OAuth callback; repository import still requires installing the GitHub App with repository access.</p>
          </section>
          <section className="panel table-panel">
            <h2>Recent security audit logs <span className="muted-copy">({auditLogs.length})</span></h2>
            <div className="stack-list">
              {auditLogs.map((log) => (
                <div className="list-row" key={log.id}>
                  <div>
                    <strong>{log.action}</strong>
                    <small>{log.detail ?? log.resource_type}</small>
                  </div>
                  <small>{new Date(log.created_at).toLocaleString()}</small>
                </div>
              ))}
              {auditLogs.length === 0 && <p className="empty-state-copy">No security events have been recorded for this account yet.</p>}
            </div>
          </section>
        </>
      )}

      {confirmDialog && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card">
            <h3>{confirmDialog.title}</h3>
            <p>{confirmDialog.body}</p>
            <div className="inline-actions">
              <button className="refresh-button" onClick={() => setConfirmDialog(null)}>
                Cancel
              </button>
              <button
                className="refresh-button danger-button"
                onClick={() => {
                  const fn = confirmDialog.onConfirm;
                  setConfirmDialog(null);
                  void fn();
                }}
              >
                Confirm
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
