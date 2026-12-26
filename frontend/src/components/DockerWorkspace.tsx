"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { Container, Download, ExternalLink, RefreshCw } from "lucide-react";
import { apiRequest } from "@/services/api";
import { Records, State, Summary, value, when } from "./RecordViews";

type Source = "hub" | "engine";
type Repository = {
  id: string;
  name: string;
  visibility: string;
  pulls: number | null;
  stars: number | null;
  updated: string | null;
};
type Local = {
  id: string;
  name: string;
  kind: "container" | "image";
  short_id: string;
  state: string | null;
  image: string | null;
  size: string | null;
  health?: string | null;
  restarts?: number | null;
  cpu_percent?: number | null;
  memory_bytes?: number | null;
  memory_limit_bytes?: number | null;
  digest?: string | null;
};
type Change = {
  id: string;
  initial: boolean;
  added: number;
  updated: number;
  removed: number;
  names: string[];
};
type Feed<T> = {
  repository_count: number | null;
  account: string;
  namespace: string;
  authenticated: boolean;
  expires_at: string | null;
  synced_at: string | null;
  records: T[];
  changes: Change[];
};
type Data = { hub: Feed<Repository> | null; engine: Feed<Local> | null };
type Tag = {
  id: string;
  name: string;
  digest: string | null;
  pushed: string | null;
  bytes: number | null;
  platforms: string[];
};
type Tags = { items: Tag[]; count: number | null; next: boolean };
const path = "/api/docker";
const message = (e: unknown) => (e instanceof Error ? e.message : "Could not load Docker records.");
const date = (time: string | null) => (time ? when(time) : "—");

function DockerSignIn({
  busy,
  connect,
  cancel,
}: {
  busy: boolean;
  connect: (f: FormData, publicOnly: boolean) => void;
  cancel?: () => void;
}) {
  const [publicOnly, choose] = useState(false);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    connect(new FormData(e.currentTarget), publicOnly);
  }
  return (
    <section className="panel docker-login">
      <form onSubmit={submit} autoComplete="off">
        <h2>{publicOnly ? "Import a public namespace" : "Sign in to Docker Hub"}</h2>
        <p>
          {publicOnly
            ? "Import the public repositories of a Docker user or organization."
            : "Use a read-only personal access token. Keep your Docker password private."}
        </p>
        <div className="docker-fields" key={String(publicOnly)}>
          <label>
            {publicOnly ? "Public namespace" : "Docker ID"}
            <input
              name="account"
              maxLength={64}
              required
              placeholder={publicOnly ? "User or organization" : "Docker username"}
              autoCapitalize="none"
              spellCheck={false}
            />
          </label>
          {!publicOnly && (
            <>
              <label>
                Personal access token
                <input
                  name="token"
                  type="password"
                  placeholder="dckr_pat_…"
                  required
                  autoComplete="off"
                  maxLength={521}
                />
              </label>
              <label>
                Organization (optional)
                <input
                  name="namespace"
                  placeholder="Defaults to your Docker ID"
                  maxLength={64}
                  autoCapitalize="none"
                  spellCheck={false}
                />
              </label>
            </>
          )}
        </div>
        {cancel && <p>Connecting a different namespace replaces this Hub inventory and its history.</p>}
        <div className="inline-actions">
          <button className="refresh-button ts-button" disabled={busy}>
            {busy ? "Importing…" : publicOnly ? "Import public records" : "Sign in and import"}
          </button>
          <button disabled={busy} type="button" className="text-button" onClick={() => choose(!publicOnly)}>
            {publicOnly ? "Use a Docker ID" : "Import public records instead"}
          </button>
          {cancel && (
            <button disabled={busy} type="button" className="refresh-button" onClick={cancel}>
              Cancel
            </button>
          )}
        </div>
      </form>
      <aside>
        <Container size={25} />
        <h3>What gets imported</h3>
        <p>
          View repositories, pull counts, visibility and update dates. Select a repository to load its tags
          and image digests.
        </p>
        <p>
          {publicOnly
            ? "Public import reads the accessible repositories in this namespace."
            : "IntelliDeploy verifies the token with Docker Hub and saves it encrypted for this account."}
        </p>
        {!publicOnly && (
          <a href="https://app.docker.com/settings/personal-access-tokens" target="_blank" rel="noreferrer">
            Create a read-only token <ExternalLink size={14} />
          </a>
        )}
      </aside>
    </section>
  );
}

function TagList({ repo }: { repo: string }) {
  const [page, move] = useState(1);
  const [version, retry] = useState(0);
  const [data, set] = useState<Tags>();
  const [error, fail] = useState("");
  useEffect(() => {
    const ctrl = new AbortController();
    apiRequest<Tags>(path + "/hub/" + encodeURIComponent(repo) + "/tags?page=" + page, {
      signal: ctrl.signal,
    })
      .then((r) => {
        if (!ctrl.signal.aborted) set(r);
      })
      .catch((e) => {
        if (!ctrl.signal.aborted) fail(message(e));
      });
    return () => ctrl.abort();
  }, [page, repo, version]);
  function navigate(next: number) {
    set(undefined);
    fail("");
    move(next);
    retry((v) => v + 1);
  }
  return (
    <section className="panel">
      <div className="panel-heading">
        <h3>Image tags · {repo}</h3>
        <button className="refresh-button" onClick={() => navigate(page)}>
          Refresh tags
        </button>
      </div>
      {error ? (
        <p role="alert">{error}</p>
      ) : !data ? (
        <p role="status">Loading tags…</p>
      ) : !data.items.length ? (
        <p>No tags in this repository.</p>
      ) : (
        data.items.map((t) => (
          <div className="list-row" key={t.id}>
            <div>
              <strong>{t.name}</strong>
              <small>
                Last push · {date(t.pushed)} · {t.platforms.join(", ") || "Platform unavailable"}
              </small>
              {t.digest && <code>{t.digest}</code>}
            </div>
            <span>{t.bytes == null ? "—" : value(t.bytes / 1048576, " MiB")}</span>
          </div>
        ))
      )}
      <div className="pagination-row">
        <button className="refresh-button" disabled={page === 1} onClick={() => navigate(page - 1)}>
          Previous
        </button>
        <span>
          Page {page}
          {data?.count != null && " · " + data.count + " tags"}
        </span>
        <button className="refresh-button" disabled={!data?.next} onClick={() => navigate(page + 1)}>
          Next
        </button>
      </div>
    </section>
  );
}

function HubInventory({ hub }: { hub: Feed<Repository> }) {
  const [selected, select] = useState("");
  const repos = hub.records;
  return (
    <>
      {hub.repository_count != null && hub.repository_count > repos.length && (
        <div className="notice-banner" role="status">
          Showing the first {repos.length} of {hub.repository_count} repositories by name. Sign in to Docker
          Hub for later pages. Pull counts and changes cover the imported selection.
        </div>
      )}
      <Summary
        items={[
          ["Repositories", repos.length, hub.namespace],
          [
            "Private",
            repos.filter((r) => r.visibility === "private").length,
            hub.authenticated ? "Visible to this token" : "Public import only",
          ],
          [
            "Total pulls",
            repos.every((r) => r.pulls != null)
              ? value(repos.reduce((sum, r) => sum + (r.pulls ?? 0), 0))
              : "—",
            "Across imported repositories",
          ],
        ]}
      />
      <Records
        title="Docker Hub repositories"
        items={repos}
        category={(r) => r.visibility}
        empty="Docker Hub returned no visible repositories for this namespace."
      >
        {(r) => (
          <>
            <div>
              <strong>
                <a
                  href={"https://hub.docker.com/r/" + hub.namespace + "/" + r.name}
                  target="_blank"
                  rel="noreferrer"
                >
                  {hub.namespace}/{r.name} <ExternalLink size={13} />
                </a>
              </strong>
              <small>
                {r.visibility} · {value(r.pulls)} pulls · {value(r.stars)} stars · Updated {date(r.updated)}
              </small>
            </div>
            <button
              className="refresh-button"
              aria-expanded={selected === r.name}
              onClick={() => select(r.name === selected ? "" : r.name)}
            >
              {selected === r.name ? "Hide tags" : "View tags"}
            </button>
            {selected === r.name && <TagList key={r.name} repo={r.name} />}
          </>
        )}
      </Records>
    </>
  );
}

function EngineInventory({ engine }: { engine: Feed<Local> }) {
  const containers = engine.records.filter((r) => r.kind === "container");
  const images = engine.records.filter((r) => r.kind === "image");
  return (
    <>
      <Summary
        items={[
          ["Containers", containers.length],
          ["Running", containers.filter((r) => r.state === "running").length, "At last snapshot"],
          ["Local image tags", images.length],
        ]}
      />
      <Records
        title="Containers"
        items={containers}
        category={(r) => r.state || "unknown"}
        empty="The last engine snapshot had no containers."
      >
        {(r) => (
          <>
            <div>
              <strong>{r.name}</strong>
              <small>
                {r.image} · {r.short_id}
              </small>
              <small>
                Health · {r.health || "Not reported"} · Restarts · {r.restarts ?? "—"}
              </small>
              <small>
                CPU · {r.cpu_percent == null ? "—" : r.cpu_percent.toFixed(1) + "%"} · Memory · {r.memory_bytes == null ? "—" : (r.memory_bytes / 1048576).toFixed(1) + " MiB"}
                {r.memory_limit_bytes != null && " / " + (r.memory_limit_bytes / 1048576).toFixed(0) + " MiB"}
              </small>
            </div>
            <State status={r.state || "unknown"} />
          </>
        )}
      </Records>
      <Records title="Local images" items={images} empty="The last engine snapshot had no images.">
        {(r) => (
          <>
            <div>
              <strong>{r.name}</strong>
              <small>{r.short_id}</small>
              {r.digest && <small className="image-digest">{r.digest}</small>}
            </div>
            <span>{r.size || "—"}</span>
          </>
        )}
      </Records>
    </>
  );
}

function EngineSetup({
  engine,
  busy,
  pair,
  keyValue,
}: {
  engine: Data["engine"];
  busy: boolean;
  pair: () => void;
  keyValue: string;
}) {
  const [reveal, show] = useState(false);
  return (
    <section className="panel docker-pair">
      <div className="panel-heading">
        <h2>Pair Docker Desktop</h2>
        <a className="refresh-button" download href="/intellideploy-docker.ps1">
          <Download size={15} /> Download PowerShell collector
        </a>
      </div>
      <p>
        On the Windows computer running Docker, review the script and run it from its download folder in
        PowerShell. The current Docker context supplies container and image IDs, names, states, tags, sizes
        and engine version.
      </p>
      <ol>
        <li>
          Check the local inventory first. <code>.\intellideploy-docker.ps1 -Preview</code>
        </li>
        <li>Generate an upload-only key. It expires after eight hours and replaces any previous key.</li>
        <li>
          Run <code>.\intellideploy-docker.ps1</code> and paste the key at its prompt. The collector sends a
          snapshot every minute until you press Ctrl+C. Use <code>-Once</code> for a single upload.
        </li>
      </ol>
      <p>
        Default destination · http://localhost:8000. No Docker socket, environment variables or container logs
        are shared.
      </p>
      <div className="inline-actions">
        <button className="refresh-button ts-button" disabled={busy} onClick={pair}>
          {engine ? "Replace collector key" : "Generate collector key"}
        </button>
        {engine?.expires_at && <small>Key expiry · {date(engine.expires_at)}</small>}
      </div>
      {keyValue && (
        <label className="inline-select">
          Copy your key now. It only appears once.
          <input
            type={reveal ? "text" : "password"}
            readOnly
            value={keyValue}
            autoComplete="off"
            onFocus={(e) => e.target.select()}
            aria-label="Collector key"
          />
          <small>Reveal the key, select it and press Ctrl+C. Keep it private.</small>
        </label>
      )}
      {keyValue && (
        <button type="button" className="text-button" onClick={() => show(!reveal)}>
          {reveal ? "Hide key" : "Reveal key"}
        </button>
      )}
    </section>
  );
}

export function DockerWorkspace() {
  const [source, choose] = useState<Source>("hub");
  const [data, setData] = useState<Data>();
  const [busy, setBusy] = useState(false);
  const [error, fail] = useState("");
  const [editing, edit] = useState(false);
  const [keyValue, showKey] = useState("");
  const [version, reload] = useState(0);
  const [checked, check] = useState(0);
  const lock = useRef(false);
  const serial = useRef(0);
  const feed = data?.[source];

  useEffect(() => {
    const ctrl = new AbortController();
    const load = async () => {
      if (lock.current) return;
      const startedAt = serial.current;
      try {
        const next = await apiRequest<Data>(path, { signal: ctrl.signal });
        if (!ctrl.signal.aborted && !lock.current && startedAt === serial.current) {
          setData(next);
          check(Date.now());
          fail("");
        }
      } catch (e) {
        if (!ctrl.signal.aborted) fail(message(e));
      }
    };
    void load();
    const timer =
      source === "engine"
        ? window.setInterval(() => {
            if (!document.hidden) void load();
          }, 15000)
        : undefined;
    return () => {
      ctrl.abort();
      window.clearInterval(timer);
    };
  }, [source, version]);

  async function action(fn: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    serial.current++;
    setBusy(true);
    fail("");
    try {
      await fn();
      check(Date.now());
    } catch (e) {
      fail(message(e));
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  useEffect(() => {
    if (!data?.hub || source !== "hub" || editing || busy || error) return;
    const ctrl = new AbortController();
    const last = data.hub.synced_at;
    const delay = last ? Math.max(500, 300000 - (Date.now() - Date.parse(last))) : 300000;
    const resume = () => {
      if (!document.hidden) check(Date.now());
    };
    document.addEventListener("visibilitychange", resume);
    const timer = window.setTimeout(async () => {
      if (document.hidden) return;
      if (lock.current) return;
      try {
        const hub = await apiRequest<Feed<Repository>>(path + "/hub/sync", {
          method: "POST",
          signal: ctrl.signal,
        });
        if (!ctrl.signal.aborted && !lock.current) {
          setData((prev) => prev && { ...prev, hub });
          check(Date.now());
        }
      } catch (e) {
        if (!ctrl.signal.aborted) fail(message(e));
      }
    }, delay);
    return () => {
      ctrl.abort();
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", resume);
    };
  }, [data?.hub, source, editing, busy, error, checked]);

  function connect(f: FormData, publicOnly: boolean) {
    const field = (k: string) => String(f.get(k) || "").trim();
    const account = field("account").toLowerCase(),
      namespace = field("namespace").toLowerCase();
    if (
      !/^[a-z0-9][a-z0-9_-]{0,63}$/.test(account) ||
      (namespace && !/^[a-z0-9][a-z0-9_-]{0,63}$/.test(namespace))
    ) {
      fail("Use a Docker ID or organization name without a URL or email address.");
      return;
    }
    void action(async () => {
      const hub = await apiRequest<Feed<Repository>>(path + "/hub", {
        method: "PUT",
        headers: publicOnly ? {} : { Authorization: "Bearer " + field("token") },
        body: JSON.stringify({
          account,
          namespace: namespace || null,
          mode: publicOnly ? "public" : "token",
        }),
      });
      setData((prev) => prev && { ...prev, hub });
      edit(false);
    });
  }
  function pair() {
    if (
      data?.engine &&
      !window.confirm("Replace the upload key and stop the previous collector from sending data?")
    )
      return;
    void action(async () => {
      const r = await apiRequest<{ engine: Feed<Local>; token: string }>(path + "/engine/pair", {
        method: "POST",
      });
      showKey(r.token);
      setData((prev) => prev && { ...prev, engine: r.engine });
    });
  }
  function disconnect() {
    if (
      !window.confirm(
        "Remove this connection, its saved inventory and its history from IntelliDeploy? This leaves Docker resources unchanged.",
      )
    )
      return;
    void action(async () => {
      await apiRequest(path + "/" + source, { method: "DELETE" });
      setData((prev) => prev && { ...prev, [source]: null });
      showKey("");
      edit(false);
    });
  }
  function refresh() {
    if (source === "hub" && feed) {
      void action(async () => {
        const hub = await apiRequest<Feed<Repository>>(path + "/hub/sync", { method: "POST" });
        setData((prev) => prev && { ...prev, hub });
      });
    } else reload((n) => n + 1);
  }
  const engine = data?.engine;
  const expired = engine?.expires_at && Date.parse(engine.expires_at) <= checked;
  const stale = engine?.synced_at && checked - Date.parse(engine.synced_at) >= 180000;
  return (
    <div className="dashboard-content ops docker-page">
      <section className="overview-intro">
        <div className="inline-actions">
          {(["hub", "engine"] as const).map((s) => (
            <button
              key={s}
              aria-pressed={s === source}
              className="refresh-button"
              disabled={busy}
              onClick={() => {
                if (s !== source) {
                  choose(s);
                  edit(false);
                  showKey("");
                  fail("");
                }
              }}
            >
              {s === "hub" ? "Docker Hub" : "Local engine"}
            </button>
          ))}
        </div>
        {(feed || error) && (
          <div className="inline-actions">
            <button disabled={busy} className="refresh-button" onClick={refresh}>
              <RefreshCw size={15} />
              {busy ? "Working…" : source === "hub" && feed ? "Sync now" : "Refresh"}
            </button>
            {feed && (
              <button className="text-button" onClick={disconnect} disabled={busy}>
                Disconnect
              </button>
            )}
          </div>
        )}
      </section>
      {error && (
        <div role="alert" className="error-banner">
          {error}
          {feed?.synced_at && " Showing the last successful import."}
        </div>
      )}
      {!data && !error && <div role="status">Checking Docker connections…</div>}
      {data && source === "hub" && (
        <>
          {(!data.hub || editing) && (
            <DockerSignIn
              busy={busy}
              connect={connect}
              cancel={
                data.hub
                  ? () => {
                      edit(false);
                      fail("");
                    }
                  : undefined
              }
            />
          )}
          {data.hub && (
            <>
              <section className="panel">
                <div className="panel-heading">
                  <div>
                    <h2>
                      {data.hub.authenticated ? "Docker ID · " : "Public namespace · "}
                      {data.hub.account}
                    </h2>
                    <p>
                      Last import · {date(data.hub.synced_at)} · Refreshes every five minutes while this view
                      is open.
                    </p>
                  </div>
                  {!editing && (
                    <button className="refresh-button" disabled={busy} onClick={() => edit(true)}>
                      Change connection
                    </button>
                  )}
                </div>
              </section>
              <HubInventory
                key={data.hub.account + "/" + data.hub.namespace + data.hub.authenticated}
                hub={data.hub}
              />
            </>
          )}
        </>
      )}
      {data && source === "engine" && (
        <>
          {engine && (
            <section className="panel">
              <h2>{engine.account}</h2>
              <p role="status">
                {expired
                  ? "Collector key expired"
                  : !engine.synced_at
                    ? "Waiting for the first upload"
                    : stale
                      ? "Offline · three uploads missed"
                      : "Online · recent snapshot received"}{" "}
                ·{" "}
                {engine.synced_at
                  ? "Last snapshot " + date(engine.synced_at)
                  : "Run the collector to import records."}
              </p>
              <p>
                Checks for uploads every 15 seconds while this view is open. Counts reflect the last snapshot.
              </p>
            </section>
          )}
          {engine?.synced_at && <EngineInventory engine={engine} />}
          <EngineSetup engine={engine ?? null} keyValue={keyValue} pair={pair} busy={busy} />
        </>
      )}
      {!!feed?.changes.length && (
        <Records
          key={source}
          title="Inventory changes"
          items={feed.changes}
          hint="Latest 50 changes observed at import. Identical snapshots only update the sync time."
          empty="No changes recorded."
        >
          {(c) => (
            <>
              <div>
                <strong>
                  {c.initial
                    ? "Initial import · " + c.added + " records"
                    : c.added + " added · " + c.updated + " updated · " + c.removed + " removed"}
                </strong>
                <small>{c.names.join(", ")}</small>
              </div>
              <time>{when(c.id)}</time>
            </>
          )}
        </Records>
      )}
    </div>
  );
}
