"use client";

import { useEffect, useMemo, useState } from "react";
import { LiveDot } from "./work";

/**
 * Live hardware of the paired computer, from `GET /me/telemetry` (samples the
 * worker sends every ~3 s through its authenticated heartbeat channel).
 *
 * Whole-computer figures and ClipDesk's own processes are shown apart. A
 * metric the device could not measure reads "Unavailable" — never a guess —
 * and the panel shows when the last sample was taken and whether it is stale.
 * Graphs are inline SVG over the last 1, 5 or 15 minutes.
 *
 * Props:
 *  - `deviceId?`  one device; default: the caller's most recently seen one.
 *  - `compact?`   tiles only, smaller graphs (for a side rail).
 *  - `pollMs?`    refresh interval while the tab is visible (default 3000).
 *  - `defaultWindow?` 1 | 5 | 15 minutes (default 5).
 */

type Sample = {
  at: number;
  system: Record<string, number | string | null>;
  clipdesk: Record<string, unknown> & {
    models_loaded?: { name: string; size_bytes: number | null; vram_bytes: number | null }[];
    job?: { id: string | null; task: string | null; model: string | null } | null;
  };
  sources?: Record<string, string | null>;
};

type Device = {
  id: string;
  name: string | null;
  online: boolean;
  last_seen_at: string | null;
  latest: Sample | null;
  measured_at: number | null;
  age_seconds: number | null;
  stale: boolean;
  samples: Sample[];
};

type Telemetry = { now: number; window_seconds: number; stale_after_seconds: number; devices: Device[] };

const WINDOWS = [1, 5, 15] as const;

function bytes(n: unknown): string | null {
  if (typeof n !== "number" || !isFinite(n)) return null;
  const units = ["B", "KB", "MB", "GB", "TB"];
  let v = n;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i += 1;
  }
  return `${v >= 100 || i === 0 ? v.toFixed(0) : v.toFixed(1)} ${units[i]}`;
}

function rate(n: unknown): string | null {
  const b = bytes(n);
  return b ? `${b}/s` : null;
}

function pct(n: unknown): string | null {
  return typeof n === "number" && isFinite(n) ? `${n.toFixed(n < 10 ? 1 : 0)}%` : null;
}

function num(n: unknown): number | null {
  return typeof n === "number" && isFinite(n) ? n : null;
}

function ago(seconds: number | null): string {
  if (seconds == null) return "never";
  if (seconds < 2) return "just now";
  if (seconds < 90) return `${Math.round(seconds)} s ago`;
  return `${Math.round(seconds / 60)} min ago`;
}

/** A small line graph: real points only; gaps over 15 s break the line. */
function Spark({
  points,
  from,
  to,
  max,
  label,
  height = 36,
}: {
  points: [number, number][];
  from: number;
  to: number;
  max: number;
  label: string;
  height?: number;
}) {
  const w = 240;
  const h = height;
  const span = Math.max(1, to - from);
  const segs: string[] = [];
  let cur = "";
  let prevT: number | null = null;
  for (const [t, v] of points) {
    if (t < from) continue;
    const x = ((t - from) / span) * w;
    const y = h - 2 - (Math.min(v, max) / (max || 1)) * (h - 4);
    if (prevT != null && t - prevT > 15 && cur) {
      segs.push(cur);
      cur = "";
    }
    cur += `${cur ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)} `;
    prevT = t;
  }
  if (cur) segs.push(cur);
  const last = points.length ? points[points.length - 1] : null;
  return (
    <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" className="block h-9 w-full" role="img" aria-label={label}>
      <line x1="0" x2={w} y1={h - 1} y2={h - 1} stroke="var(--border)" strokeWidth="1" />
      {segs.map((d, i) => (
        <path key={i} d={d} fill="none" stroke="var(--accent)" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
      ))}
      {last && last[0] >= from ? (
        <circle
          cx={((last[0] - from) / span) * w}
          cy={h - 2 - (Math.min(last[1], max) / (max || 1)) * (h - 4)}
          r="2"
          fill="var(--accent)"
        />
      ) : null}
    </svg>
  );
}

type Metric = {
  key: string;
  label: string;
  value: string | null;
  note?: string | null;
  series?: [number, number][];
  max?: number;
  tone?: "danger" | "needs" | null;
};

function Tile({ m, from, to, compact }: { m: Metric; from: number; to: number; compact: boolean }) {
  return (
    <div className="flex min-w-0 flex-col gap-1 rounded-md bg-surface px-3 py-2 ring-surface">
      <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">{m.label}</span>
      <span
        className={`truncate text-sm font-medium tabular-nums ${
          m.value == null ? "text-muted" : m.tone === "danger" ? "text-danger" : m.tone === "needs" ? "text-needs" : "text-text"
        }`}
      >
        {m.value ?? "Unavailable"}
      </span>
      {m.note ? <span className="truncate text-[11px] text-muted">{m.note}</span> : null}
      {!compact && m.series && m.series.length > 1 ? (
        <Spark points={m.series} from={from} to={to} max={m.max ?? Math.max(1, ...m.series.map((p) => p[1]))} label={`${m.label}, last ${Math.round((to - from) / 60)} minutes`} />
      ) : null}
    </div>
  );
}

export function HardwareMonitor({
  deviceId,
  compact = false,
  pollMs = 3000,
  defaultWindow = 5,
}: {
  deviceId?: string;
  compact?: boolean;
  pollMs?: number;
  defaultWindow?: 1 | 5 | 15;
}) {
  const [data, setData] = useState<Telemetry | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [windowMin, setWindowMin] = useState<number>(defaultWindow);
  const [clock, setClock] = useState(() => Date.now() / 1000);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const ctrl = new AbortController();
    const tick = async () => {
      if (stopped) return;
      if (!document.hidden) {
        try {
          const qs = new URLSearchParams({ minutes: "15" });
          if (deviceId) qs.set("device_id", deviceId);
          const res = await fetch(`/api/me/telemetry?${qs}`, { cache: "no-store", signal: ctrl.signal });
          if (!res.ok) throw new Error(res.status === 404 ? "not available on this server" : `HTTP ${res.status}`);
          const body = (await res.json()) as Telemetry;
          if (!stopped) {
            setData(body);
            setError(null);
          }
        } catch (e) {
          if (!stopped && !ctrl.signal.aborted) setError(e instanceof Error ? e.message : "request failed");
        }
      }
      timer = setTimeout(tick, pollMs);
    };
    void tick();
    const clockTimer = setInterval(() => setClock(Date.now() / 1000), 1000);
    return () => {
      stopped = true;
      ctrl.abort();
      clearTimeout(timer);
      clearInterval(clockTimer);
    };
  }, [deviceId, pollMs]);

  const device = data?.devices[0] ?? null;
  // Server time minus browser time, so "ago" does not depend on this clock.
  const skew = data ? data.now - Date.now() / 1000 : 0;
  const now = clock + skew;
  const to = now;
  const from = to - windowMin * 60;

  const metrics = useMemo(() => {
    if (!device) return { system: [] as Metric[], own: [] as Metric[] };
    const s = device.samples;
    const series = (pick: (x: Sample) => number | null): [number, number][] =>
      s.map((x) => [x.at, pick(x)] as [number, number | null]).filter((p): p is [number, number] => p[1] != null);
    const L = device.latest;
    const sys = L?.system ?? {};
    const own = L?.clipdesk ?? {};
    const memUsed = num(sys.mem_used_bytes);
    const memTotal = num(sys.mem_total_bytes);
    const swapUsed = num(sys.swap_used_bytes);
    const swapTotal = num(sys.swap_total_bytes);
    const pressure = typeof sys.mem_pressure === "string" ? sys.mem_pressure : null;
    const models = own.models_loaded ?? [];
    const tps = num(own.tokens_per_second);
    const lastTps = num(own.last_tokens_per_second);
    const job = own.job;
    const system: Metric[] = [
      { key: "cpu", label: "CPU", value: pct(sys.cpu_pct), series: series((x) => num(x.system.cpu_pct)), max: 100 },
      { key: "gpu", label: "GPU", value: pct(sys.gpu_pct), series: series((x) => num(x.system.gpu_pct)), max: 100,
        note: num(sys.gpu_mem_bytes) != null ? `${bytes(sys.gpu_mem_bytes)} GPU memory in use` : null },
      {
        key: "mem", label: "Unified memory",
        value: memUsed != null && memTotal ? `${bytes(memUsed)} of ${bytes(memTotal)}` : null,
        note: memUsed != null && memTotal ? `${Math.round((memUsed / memTotal) * 100)}% used` : null,
        series: series((x) => {
          const u = num(x.system.mem_used_bytes);
          const t = num(x.system.mem_total_bytes);
          return u != null && t ? (u / t) * 100 : null;
        }),
        max: 100,
      },
      {
        key: "pressure", label: "Memory pressure",
        value: pressure ? pressure[0].toUpperCase() + pressure.slice(1) : null,
        tone: pressure === "critical" ? "danger" : pressure === "warning" ? "needs" : null,
      },
      {
        key: "swap", label: "Swap",
        value: swapTotal != null ? `${bytes(swapUsed ?? 0)} of ${bytes(swapTotal)}` : null,
        tone: swapUsed != null && swapTotal ? (swapUsed / swapTotal > 0.8 ? "needs" : null) : null,
        series: series((x) => num(x.system.swap_used_bytes)),
        max: swapTotal ?? undefined,
      },
      { key: "disk", label: "Free disk", value: bytes(sys.disk_free_bytes),
        note: num(sys.disk_total_bytes) != null ? `of ${bytes(sys.disk_total_bytes)}` : null },
      {
        key: "temp", label: "Temperature",
        value: num(sys.temp_c) != null ? `${(sys.temp_c as number).toFixed(0)} °C` : null,
        note: num(sys.temp_c) == null
          ? (sys.thermal === "nominal" ? "No thermal warning (sensor reading needs macmon)" : sys.thermal ? `Thermal state: ${sys.thermal}` : null)
          : null,
        series: series((x) => num(x.system.temp_c)),
      },
      {
        key: "net", label: "Network",
        value: num(sys.net_rx_bps) != null ? `↓ ${rate(sys.net_rx_bps)} · ↑ ${rate(sys.net_tx_bps)}` : null,
        series: series((x) => {
          const r = num(x.system.net_rx_bps);
          const t = num(x.system.net_tx_bps);
          return r != null && t != null ? r + t : null;
        }),
      },
    ];
    const ownMetrics: Metric[] = [
      {
        key: "model", label: "Model memory", value: bytes(own.model_mem_bytes),
        note: models.length ? models.map((m) => m.name).join(", ") : own.model_mem_bytes === 0 ? "No model loaded" : null,
        series: series((x) => num(x.clipdesk.model_mem_bytes)),
        max: memTotal ?? undefined,
      },
      {
        key: "tps", label: "Inference speed",
        value: tps != null ? `${tps.toFixed(1)} tok/s` : lastTps != null ? `${lastTps.toFixed(1)} tok/s (last call)` : null,
        note: tps == null && lastTps == null ? "Shown while the model writes" : null,
        series: series((x) => num(x.clipdesk.tokens_per_second)),
      },
      {
        key: "slots", label: "Active slots",
        value: num(own.active_slots) != null ? `${own.active_slots} of ${own.slots_total ?? 1}` : null,
        note: job ? `${job.task ?? "model call"}${job.model ? ` · ${job.model}` : ""}` : "Idle",
      },
      {
        key: "ollama", label: "Model runtime (Ollama)",
        value: num(own.ollama_rss_bytes) != null ? `${bytes(own.ollama_rss_bytes)} · ${pct(own.ollama_cpu_pct) ?? "–"} CPU` : null,
        series: series((x) => num(x.clipdesk.ollama_cpu_pct)),
      },
      {
        key: "worker", label: "ClipDesk worker",
        value: num(own.worker_rss_bytes) != null ? `${bytes(own.worker_rss_bytes)} · ${pct(own.worker_cpu_pct) ?? "–"} CPU` : null,
      },
    ];
    return { system, own: ownMetrics };
  }, [device]);

  const age = device?.measured_at != null ? now - device.measured_at : null;
  const stale = !device?.latest || (age != null && age > (data?.stale_after_seconds ?? 20));

  return (
    <section className="flex flex-col gap-3" aria-label="Computer hardware">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="flex items-center gap-2 text-sm font-medium text-text">
          <LiveDot tone={device && !stale ? "accent" : device ? "muted" : "danger"} label={stale ? "stale" : "live"} />
          {device?.name ?? "Your computer"}
        </span>
        <span className={`text-xs ${stale ? "text-needs" : "text-muted"}`} role="status">
          {device
            ? `Measured ${ago(age)}${stale ? " · stale — the worker is not sending samples" : ""}`
            : error
              ? `Hardware data is not reaching this page (${error})`
              : data
                ? "No paired computer"
                : "Loading…"}
        </span>
        <div className="ml-auto flex items-center gap-1" role="group" aria-label="Graph window">
          {WINDOWS.map((m) => (
            <button
              key={m}
              type="button"
              aria-pressed={windowMin === m}
              onClick={() => setWindowMin(m)}
              className={`rounded px-2 py-0.5 font-mono text-[11px] ${windowMin === m ? "bg-accent-soft text-accent" : "text-muted hover:bg-surface-2"}`}
            >
              {m} min
            </button>
          ))}
        </div>
      </header>
      {device ? (
        <>
          <div>
            <h3 className="mb-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-muted">Whole computer</h3>
            <div className={`grid gap-2 ${compact ? "grid-cols-2" : "grid-cols-2 md:grid-cols-4"}`}>
              {metrics.system.map((m) => (
                <Tile key={m.key} m={m} from={from} to={to} compact={compact} />
              ))}
            </div>
          </div>
          <div>
            <h3 className="mb-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-muted">ClipDesk on this computer</h3>
            <div className={`grid gap-2 ${compact ? "grid-cols-2" : "grid-cols-2 md:grid-cols-5"}`}>
              {metrics.own.map((m) => (
                <Tile key={m.key} m={m} from={from} to={to} compact={compact} />
              ))}
            </div>
          </div>
        </>
      ) : null}
    </section>
  );
}
