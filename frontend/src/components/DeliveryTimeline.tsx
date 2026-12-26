import { useEffect, useState } from "react";
import { apiRequest } from "@/services/api";

type Event = {
  key: string; stage: string; status: string; title: string; commit_sha: string | null;
  deployment_id: string | null; url: string | null; duration_seconds: number | null; occurred_at: string;
};
type Timeline = { synced_at: string | null; events: Event[] };
const stages = ["commit", "actions", "deployment", "health"];

export function DeliveryTimeline({ projectId }: { projectId: string }) {
  const [data, setData] = useState<Timeline | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    let pending = false;
    async function refresh() {
      if (document.hidden || pending) return;
      pending = true;
      try {
        const path = "/api/delivery/" + projectId;
        const result = await apiRequest<{ errors: string[] }>(path + "/sync", {
          method: "POST", signal: controller.signal,
        });
        const timeline = await apiRequest<Timeline>(path, { signal: controller.signal });
        if (!controller.signal.aborted) {
          setData(timeline); setError(""); setNotice(result.errors.join(" "));
        }
      } catch (e) {
        if (!controller.signal.aborted) setError(e instanceof Error ? e.message : "Timeline unavailable.");
      } finally { pending = false; }
    }
    const timer = window.setInterval(refresh, 30000);
    document.addEventListener("visibilitychange", refresh);
    void refresh();
    return () => { controller.abort(); window.clearInterval(timer); document.removeEventListener("visibilitychange", refresh); };
  }, [projectId]);
  const groups = new Map<string, Event[]>();
  for (const event of data?.events || []) {
    const key = event.commit_sha || event.deployment_id || event.key;
    groups.set(key, [...(groups.get(key) || []), event]);
  }
  return <section className="panel" aria-label="Delivery timeline">
    <h3>Delivery timeline</h3>
    <p>{data?.synced_at ? "Last provider sync · " + new Date(data.synced_at).toLocaleString() : "Waiting for provider synchronization."}</p>
    {error && <p role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {!data && !error && <p>Loading timeline…</p>}
    {data && !groups.size && <p>Connect GitHub and Vercel to load delivery records.</p>}
    {Array.from(groups.entries()).slice(0, 30).map(([key, events]) => <details key={key} open={key === groups.keys().next().value}>
      <summary>{key.length > 12 ? key.slice(0, 12) : key} · {new Date(events[0].occurred_at).toLocaleString()}</summary>
      <ol>{stages.flatMap(stage => {
        const matches = events.filter(e => e.stage === stage);
        return matches.length ? matches.map(event => <li key={event.key}>
          <strong>{stage}</strong> · {event.status} · {event.title}
          {event.duration_seconds != null && " · " + event.duration_seconds.toFixed(1) + " s"}
          {event.deployment_id && " · " + event.deployment_id}
          {event.url && <> · <a href={event.url} target="_blank" rel="noreferrer">{stage === "actions" ? "Run logs" : "Open record"}</a></>}
        </li>) : [<li key={stage}><strong>{stage}</strong> · No linked record</li>];
      })}</ol>
    </details>)}
  </section>;
}
