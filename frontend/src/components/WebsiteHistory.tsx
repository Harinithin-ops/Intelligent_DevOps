import { useEffect, useState } from "react";
import { apiRequest } from "@/services/api";

type Check = {
  checked_at: string;
  http_status: number | null;
  healthy: boolean;
  response_time_ms: number;
  tls_expires_at: string | null;
  error: string | null;
};
type History = { uptime_percent: number | null; average_ms: number | null; retention_days: number; checks: Check[] };

export function WebsiteHistory({ projectId }: { projectId: string }) {
  const [days, setDays] = useState(1);
  const [history, setHistory] = useState<History | null>(null);
  const [error, setError] = useState("");
  const [checkedNow, setCheckedNow] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let pending = false;
    async function load() {
      if (document.hidden || pending) return;
      pending = true;
      try {
        const data = await apiRequest<History>("/api/monitoring/history/" + projectId + "?days=" + days,
          { signal: controller.signal });
        if (!controller.signal.aborted) { setHistory(data); setError(""); setCheckedNow(Date.now()); }
      } catch (e) {
        if (!controller.signal.aborted) setError(e instanceof Error ? e.message : "Could not load website history.");
      } finally { pending = false; }
    }
    const timer = window.setInterval(load, 20000);
    document.addEventListener("visibilitychange", load);
    void load();
    return () => { controller.abort(); window.clearInterval(timer); document.removeEventListener("visibilitychange", load); };
  }, [projectId, days]);
  const latest = history?.checks.at(-1);
  const stale = latest && checkedNow - Date.parse(latest.checked_at) > 15 * 60000;
  return <section className="panel" aria-label="Website uptime history">
    <div className="panel-heading"><h3>Website uptime history</h3>
      <div className="inline-actions">{[1, 7, 30].map(day =>
        <button key={day} className="refresh-button" aria-pressed={days === day}
          onClick={() => { setHistory(null); setDays(day); }}>{day === 1 ? "24 hours" : day + " days"}</button>)}</div>
    </div>
    {error && <p role="alert">{error}</p>}
    {!history && !error && <p>Loading history…</p>}
    {history && <>
      <p>Uptime · {history.uptime_percent == null ? "No checks" : history.uptime_percent + "%"} ·
        {" "}Average response · {history.average_ms == null ? "—" : history.average_ms + " ms"}</p>
      <p role="status">{latest ? (stale ? "Stale data · " : "Last checked · ") +
        new Date(latest.checked_at).toLocaleString() : "No checks recorded yet."}</p>
      {latest?.tls_expires_at && <p>TLS expires · {new Date(latest.tls_expires_at).toLocaleString()}</p>}
      <small>Checks are retained for {history.retention_days} days. Uptime reflects recorded checks.</small>
      {!!history.checks.length && <details><summary>Recent checks</summary>
        <ul>{history.checks.slice(-100).reverse().map((check, index) => <li key={index}>
          {new Date(check.checked_at).toLocaleString()} · {check.healthy ? "Up" : "Down"} ·
          {" "}{check.http_status ? "HTTP " + check.http_status : check.error || "No response"} · {check.response_time_ms} ms
        </li>)}</ul></details>}
    </>}
  </section>;
}
