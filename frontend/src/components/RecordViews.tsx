"use client";

import { useState, type ReactNode } from "react";
import { Search } from "lucide-react";
import { LineChart, Line, Tooltip, XAxis, YAxis, CartesianGrid, ResponsiveContainer } from "recharts";
import type { MetricRecord } from "@/types/api";

export const when = (s: string) =>
  new Date(s).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
export const words = (s: string) =>
  s === "http_probe" ? "HTTP check" : s === "manual-telemetry" ? "Manual entry" : s.replaceAll("_", " ");
export const value = (n: number | null | undefined, unit = "") =>
  n == null ? "—" : n.toLocaleString(undefined, { maximumFractionDigits: 2 }) + unit;
export const money = (n?: number) =>
  n == null ? "—" : n.toLocaleString("en-US", { style: "currency", currency: "USD" });

export function State({ status }: { status: string }) {
  return <span className={"status-pill " + status}>{words(status)}</span>;
}

export function Summary({ items }: { items: [string, number | string, string?][] }) {
  return (
    <dl className="ops-summary">
      {items.map(([name, n, hint]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{n}</dd>
          {hint && <dd>{hint}</dd>}
        </div>
      ))}
    </dl>
  );
}

export function Records<T extends { id: string }>({
  title,
  items,
  category,
  empty,
  hint,
  children,
}: {
  title: string;
  items: T[];
  category?: (r: T) => string;
  empty: string;
  hint?: string;
  children: (r: T) => ReactNode;
}) {
  const [query, search] = useState("");
  const [filter, choose] = useState("");
  const [limit, show] = useState(6);
  const options = category ? [...new Set(items.map(category))] : [];
  const matches = items.filter(
    (r) =>
      (!filter || category?.(r) === filter) &&
      Object.entries(r).some(
        ([k, v]) =>
          !k.endsWith("id") &&
          v != null &&
          words(typeof v === "object" ? JSON.stringify(v) : String(v))
            .toLowerCase()
            .includes(words(query.trim()).toLowerCase()),
      ),
  );
  return (
    <section className="panel records">
      <div className="panel-heading">
        <div>
          <h3>
            {title}{" "}
            <small>
              {matches.length}
              {matches.length !== items.length && " of " + items.length}
            </small>
          </h3>
          {hint && <p>{hint}</p>}
        </div>
        {!!(items.length || filter || query) && (
          <div className="inline-actions">
            <label className="find-field">
              <Search size={15} />
              <input
                type="search"
                placeholder="Search records"
                aria-label={"Search " + title}
                value={query}
                onChange={(e) => {
                  search(e.target.value);
                  show(6);
                }}
              />
            </label>
            {category && (
              <select
                aria-label={"Filter " + title}
                value={filter}
                onChange={(e) => {
                  choose(e.target.value);
                  show(6);
                }}
              >
                <option value="">All</option>
                {filter && !options.includes(filter) && <option value={filter}>{words(filter)}</option>}
                {options.map((v) => (
                  <option key={v} value={v}>
                    {words(v)}
                  </option>
                ))}
              </select>
            )}
          </div>
        )}
      </div>
      {!items.length ? (
        <p>{empty}</p>
      ) : !matches.length ? (
        <p>
          No matching records.{" "}
          <button
            className="text-button"
            onClick={() => {
              search("");
              choose("");
            }}
          >
            Clear filters
          </button>
        </p>
      ) : (
        matches.slice(0, limit).map((row) => (
          <div key={row.id} className="list-row">
            {children(row)}
          </div>
        ))
      )}
      {matches.length > 6 && (
        <div className="pagination-row">
          Showing {Math.min(limit, matches.length)} of {matches.length}
          <button className="refresh-button" onClick={() => show(limit >= matches.length ? 6 : limit + 6)}>
            {limit >= matches.length ? "Show fewer" : "Show more"}
          </button>
        </div>
      )}
    </section>
  );
}

const fields = [
  ["response_time_ms", "Response time", " ms"],
  ["cpu_percent", "CPU", "%"],
  ["memory_percent", "Memory", "%"],
  ["network_kbps", "Network", " kbps"],
  ["disk_percent", "Disk", "%"],
  ["error_rate", "Error rate", "%"],
] as const;

export function readings(m: MetricRecord) {
  return (
    fields
      .filter(([k]) => m[k] != null)
      .map(([k, label, unit]) => label + " " + value(m[k], unit))
      .join(" · ") || "No readings"
  );
}

export function Trend({ metrics }: { metrics: MetricRecord[] }) {
  const [field, change] = useState("");
  const [source, choose] = useState("");
  const sources = [
    ...new Set(metrics.filter((m) => fields.some(([key]) => m[key] != null)).map((m) => m.source)),
  ];
  const current = sources.includes(source) ? source : sources[0];
  const samples = metrics.filter((m) => m.source === current);
  const available = fields.filter(([k]) => samples.some((m) => m[k] != null));
  const selected = available.find(([k]) => k === field) ?? available[0];
  if (!selected) return null;
  const [key, name, unit] = selected;
  const ordered = samples.map(m => ({ time: Date.parse(m.recorded_at), measurement: m[key] ?? null }))
    .filter(p => Number.isFinite(p.time)).sort((a, b) => a.time - b.time);
  const points = ordered.flatMap((point, index) => {
    const previous = ordered[index - 1];
    if (current === "http_probe" && previous && point.time - previous.time > 15 * 60000) {
      return [{ time: previous.time + 5 * 60000, measurement: null }, point];
    }
    return [point];
  });
  const values = ordered.flatMap(p => p.measurement == null ? [] : [p.measurement]);
  if (!values.length) return null;
  return (
    <section className="panel trend">
      <div className="panel-heading">
        <div>
          <h3>
            {name} trend ({unit.trim()})
          </h3>
          <p>{values.length} readings &middot; {words(current)}</p>
        </div>
        <div className="inline-actions">
          <select aria-label="Data source" value={current} onChange={(e) => choose(e.target.value)}>
            {sources.map((s) => (
              <option key={s} value={s}>
                {words(s)}
              </option>
            ))}
          </select>
          <select aria-label="Measurement" value={key} onChange={(e) => change(e.target.value)}>
            {available.map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </select>
        </div>
      </div>
      <div className="chart-canvas">
        <ResponsiveContainer width="100%" height={178}>
          <LineChart data={points} margin={{ left: 0, right: 24, top: 12 }}>
            <CartesianGrid stroke="#e0e6e2" vertical={false} />
            <XAxis
              type="number" scale="time" domain={["dataMin", "dataMax"]}
              dataKey="time"
              axisLine={false}
              tickLine={false}
              minTickGap={32}
              tick={{ fill: "#52645e", fontSize: 11 }}
              tickFormatter={(time) =>
                new Date(time).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
              }
            />
            <YAxis
              unit={unit.trim()} domain={[0, "auto"]}
              axisLine={false}
              tickLine={false}
              tick={{ fill: "#52645e", fontSize: 11 }}
            />
            <Tooltip
              isAnimationActive={false}
              contentStyle={{
                background: "#fff",
                color: "#192c29",
                border: "1px solid #cbd6d0",
                borderRadius: 7,
              }}
              labelFormatter={(s) => new Date(Number(s)).toLocaleString()}
              formatter={(n) => [value(Number(n), unit), name]}
            />
            <Line
              isAnimationActive={false}
              type="linear"
              dataKey="measurement"
              dot={{ r: 2 }}
              stroke="#107562"
              strokeWidth={2}
              connectNulls={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className="trend-values">
        <span>Low {value(Math.min(...values), unit)}</span>
        <span>Peak {value(Math.max(...values), unit)}</span>
        <strong>Latest {value(ordered.at(-1)?.measurement, unit)}</strong>
      </div>
    </section>
  );
}
