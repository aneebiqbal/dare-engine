"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { dashboardRequest, humanize, relativeTime } from "@/lib/dashboard-api";
import type { ActionItem, ActivityItem, RuntimeStatus } from "@/lib/dashboard-api";
import { Icon } from "@/components/icons";
import { LiveDot } from "@/components/work";
import { Dialog, useToast } from "@/components/ui";
import { ActionRow, BigNumber, Empty, Eyebrow, KeyValue } from "./remote-ui";
import { MeterBar } from "./remote-gauges";
import { capabilityOf } from "./remote-model";

const CAP_DOT: Record<string, string> = {
  accent: "bg-hi",
  success: "bg-success",
  danger: "bg-danger",
  muted: "bg-muted",
};

/* ------------------------------------------------------------- golden time */

export type GoldenTimeState = {
  mode: string;
  modes: string[];
  resources: {
    available_gb: number | null;
    swap_used_gb: number | null;
    load: number | null;
    power: string | null;
    idle_seconds: number | null;
    resident_models: string[];
    model_memory: { name: string; context: number | null; size_gb: number | null }[];
    taken_at: number;
  };
  blockers: string[];
  admitted: { class: number; label: string }[];
  queued: { class: number; label: string; queued: number }[];
  active: { class: number; label: string; active: number }[];
  last_defer: { at: number; reason: string } | null;
  last_recovery: {
    at: number;
    released: string | null;
    recovered: boolean;
    available_gb_before?: number | null;
    available_gb_after?: number | null;
  } | null;
};

/** The mode that first admits a priority class (mirror of the server's gate). */
const CLASS_MODE: Record<number, string> = {
  0: "interactive",
  1: "balanced",
  2: "balanced",
  3: "balanced",
  4: "maximum",
  5: "maximum",
  6: "maximum",
  7: "overnight",
};

export function nextModeForClass(cls: number): string {
  return CLASS_MODE[cls] ?? "overnight";
}

/** What each mode allows, in one line. */
const MODE_HINT: Record<string, string> = {
  interactive: "Only the request you make right now runs.",
  balanced: "Research and light generation in spare capacity.",
  maximum: "Substantial background work, inside resource limits.",
  overnight: "Everything, including evaluation sweeps.",
  paused: "Nothing new starts; active work finishes and checkpoints.",
};

/* -------------------------------------------------------------- mode dial */

function polar(angleDeg: number, radius: number): { x: number; y: number } {
  const rad = (angleDeg * Math.PI) / 180;
  return { x: 80 + radius * Math.cos(rad), y: 84 - radius * Math.sin(rad) };
}

/** A compact dial: the arc is how many priority classes the mode admits. */
export function ModeDial({
  modes,
  mode,
  admitted,
  disabled,
  onChoose,
}: {
  modes: string[];
  mode: string;
  admitted: number;
  disabled?: boolean;
  onChoose: (mode: string) => void;
}) {
  const total = 8;
  const frac = Math.max(0, Math.min(1, admitted / total));
  const arc = 201.06; // length of the r=64 semicircle
  const idx = Math.max(0, modes.indexOf(mode));
  const needle = 180 - (idx / Math.max(1, modes.length - 1)) * 180;
  const tip = polar(needle, 56);
  return (
    <div className="flex flex-col items-center gap-1">
      <svg viewBox="0 0 160 92" className="w-full max-w-[190px]" role="img" aria-label={`Operating mode ${humanize(mode)}, admits ${admitted} of ${total} work classes`}>
        <path d="M16 84 A64 64 0 0 1 144 84" fill="none" stroke="var(--surface-3)" strokeWidth="3" strokeLinecap="round" />
        <path
          d="M16 84 A64 64 0 0 1 144 84"
          fill="none"
          stroke="var(--hi)"
          strokeWidth="3"
          strokeLinecap="round"
          strokeDasharray={`${(arc * frac).toFixed(1)} ${arc.toFixed(1)}`}
        />
        <line x1="80" y1="84" x2={tip.x} y2={tip.y} stroke="var(--text)" strokeWidth="1.5" strokeLinecap="round" />
        <circle cx="80" cy="84" r="3" fill="var(--text)" />
        {modes.map((m, i) => {
          const a = 180 - (i / Math.max(1, modes.length - 1)) * 180;
          const p = polar(a, 64);
          return <circle key={m} cx={p.x} cy={p.y} r={m === mode ? 3.4 : 2} fill={m === mode ? "var(--hi)" : "var(--muted)"} />;
        })}
      </svg>
      <div className="grid grid-cols-5 gap-1" role="group" aria-label="Operating mode">
        {modes.map((m) => {
          const current = m === mode;
          return (
            <button
              key={m}
              type="button"
              disabled={disabled}
              aria-pressed={current}
              title={humanize(m)}
              onClick={() => onChoose(m)}
              className={`min-w-0 truncate rounded-full border-[1.5px] px-1 py-1.5 text-[9.5px] font-[560] transition duration-1 ease-out active:scale-[0.97] ${
                current
                  ? "border-text bg-hi text-hi-ink"
                  : "border-border bg-surface text-muted hover:border-text hover:text-text"
              }`}
            >
              {m === "interactive" ? "Live" : m === "maximum" ? "Max" : m === "overnight" ? "Night" : humanize(m)}
            </button>
          );
        })}
      </div>
    </div>
  );
}

/* --------------------------------------------------------------- computer */

type Sample = { at: number; system: Record<string, number | string | null>; clipdesk: Record<string, unknown> };
type TelemetryDevice = {
  id: string;
  name: string | null;
  online: boolean;
  last_seen_at: string | null;
  latest: Sample | null;
  measured_at: number | null;
  age_seconds: number | null;
};
type Telemetry = { now: number; stale_after_seconds: number; devices: TelemetryDevice[] };

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

/* ------------------------------------------------------------- cutaway */

type CutModule = { key: string; label: string; active: boolean };

/**
 * The computer as a cutaway instrument, in the launch page's flat-diagram
 * language. Every bar and block is driven by a measured value; an unmeasured
 * sensor renders as an em dash, never a guess.
 */
function DeviceCutaway({
  name,
  online,
  stale,
  cpu,
  gpu,
  memPct,
  memUsedGB,
  memTotalGB,
  swapGB,
  diskFreeGB,
  tempC,
  thermal,
  tps,
  slots,
  slotsTotal,
  activeModel,
  modelMemGB,
  modules,
}: {
  name: string;
  online: boolean;
  stale: boolean;
  cpu: number | null;
  gpu: number | null;
  memPct: number | null;
  memUsedGB: number | null;
  memTotalGB: number | null;
  swapGB: number | null;
  diskFreeGB: number | null;
  tempC: number | null;
  thermal: string | null;
  tps: number | null;
  slots: number | null;
  slotsTotal: number | null;
  activeModel: string | null;
  modelMemGB: number | null;
  modules: CutModule[];
}) {
  const frac = (v: number | null) => (v == null ? 0 : Math.max(0, Math.min(1, v / 100)));
  return (
    <svg viewBox="0 0 280 196" className="block h-auto w-full" role="img" aria-label={`Cutaway of ${name}: CPU ${cpu ?? "unknown"} percent, GPU ${gpu ?? "unknown"} percent, memory ${memPct ?? "unknown"} percent.`}>
      {/* stand */}
      <path d="M44 136h148l12 20H32z" fill="var(--surface-3)" />
      {/* screen */}
      <rect x="12" y="22" width="196" height="116" rx="10" fill="var(--surface-2)" stroke="var(--text)" strokeWidth="1.5" />
      <rect x="12" y="22" width="196" height="18" rx="10" fill="var(--surface-3)" />
      <circle cx="24" cy="31" r="2" fill="var(--danger)" />
      <circle cx="32" cy="31" r="2" fill="var(--needs)" />
      <circle cx="40" cy="31" r="2" fill="var(--success)" />
      <text x="52" y="34" fill="var(--muted)" fontSize="8" fontFamily="var(--font-geist-mono), monospace" letterSpacing="0.08em">
        {name}
      </text>
      <text x="200" y="34" textAnchor="end" fill={online ? "var(--success)" : "var(--danger)"} fontSize="8" fontFamily="var(--font-geist-mono), monospace" letterSpacing="0.08em">
        {online ? (stale ? "STALE" : "ONLINE") : "OFFLINE"}
      </text>

      {/* capability modules */}
      {modules.map((m, i) => {
        const x = 24 + i * 47;
        return (
          <g key={m.key}>
            <rect x={x} y="50" width="40" height="42" rx="4" fill="var(--surface)" stroke={m.active ? "var(--hi)" : "var(--border)"} strokeWidth={m.active ? 2 : 1} />
            <text x={x + 20} y="66" textAnchor="middle" fill={m.active ? "var(--text)" : "var(--muted)"} fontSize="9" fontWeight="600" fontFamily="var(--font-bricolage), sans-serif">
              {m.label}
            </text>
            {[0, 1, 2].map((b) => (
              <rect
                key={b}
                x={x + 8 + b * 11}
                y="82"
                width="7"
                height={m.active ? 3 + ((i + b) % 3) * 2 : 2}
                rx="1"
                fill={m.active ? "var(--hi)" : "var(--surface-3)"}
                className={m.active ? "animate-live" : ""}
                style={{ animationDelay: `${(i * 3 + b) * 130}ms` }}
              />
            ))}
          </g>
        );
      })}

      {/* memory track */}
      <text x="24" y="106" fill="var(--muted)" fontSize="7.5" fontFamily="var(--font-geist-mono), monospace" letterSpacing="0.1em">
        MEMORY
      </text>
      <rect x="24" y="110" width="172" height="6" rx="3" fill="var(--surface-3)" />
      <rect
        x="24"
        y="110"
        width={172 * frac(memPct)}
        height="6"
        rx="3"
        fill={memPct != null && memPct > 90 ? "var(--danger)" : "var(--hi)"}
        style={{ transition: "width var(--dur-3) var(--ease-out)" }}
      />
      {[25, 50, 75].map((t) => (
        <line key={t} x1={24 + 1.72 * t} y1="109" x2={24 + 1.72 * t} y2="117" stroke="var(--surface)" strokeWidth="1" />
      ))}
      <text x="196" y="117" textAnchor="end" fill="var(--muted)" fontSize="7.5" fontFamily="var(--font-geist-mono), monospace">
        {memPct != null ? `${Math.round(memPct)}%` : "—"}
      </text>

      {/* meters */}
      <g fontFamily="var(--font-geist-mono), monospace">
        {(
          [
            ["GPU", gpu],
            ["CPU", cpu],
            ["SWAP", swapGB != null ? Math.min(100, (swapGB / 32) * 100) : null],
          ] as [string, number | null][]
        ).map(([label, v], i) => {
          const y = 52 + i * 26;
          return (
            <g key={label}>
              <text x="216" y={y} fill="var(--muted)" fontSize="7.5" letterSpacing="0.1em">
                {label}
              </text>
              <rect x="216" y={y + 4} width="54" height="5" rx="2.5" fill="var(--surface-3)" />
              <rect x="216" y={y + 4} width={54 * frac(v)} height="5" rx="2.5" fill="var(--text)" style={{ transition: "width var(--dur-3) var(--ease-out)" }} />
              <text x="268" y={y + 9} textAnchor="end" fill="var(--text)" fontSize="7.5">
                {v != null ? `${Math.round(v)}%` : "—"}
              </text>
            </g>
          );
        })}
      </g>

      {/* readout strip */}
      <text x="24" y="164" fill="var(--muted)" fontSize="7.5" fontFamily="var(--font-geist-mono), monospace" letterSpacing="0.1em">
        ACTIVE MODEL
      </text>
      <text x="24" y="178" fill="var(--text)" fontSize="10" fontFamily="var(--font-geist-mono), monospace">
        {activeModel ?? "none"}
      </text>
      <text x="24" y="190" fill="var(--muted)" fontSize="7.5" fontFamily="var(--font-geist-mono), monospace">
        {tps != null ? `${tps.toFixed(1)} tok/s` : "idle"} · mem {modelMemGB != null ? `${modelMemGB.toFixed(1)} GB` : "—"}
      </text>
      <g>
        {Array.from({ length: Math.max(1, slotsTotal ?? 1) }).map((_, i) => (
          <circle key={i} cx={268 - i * 10} cy="178" r="3" fill={slots != null && i < slots ? "var(--hi)" : "var(--surface-3)"} />
        ))}
        <text x="268" y="192" textAnchor="end" fill="var(--muted)" fontSize="7.5" fontFamily="var(--font-geist-mono), monospace">
          {slots != null ? `${slots}/${slotsTotal ?? 1} slots` : "slots —"}
        </text>
      </g>
    </svg>
  );
}

export function ComputerView({ active }: { active: ActivityItem[] }) {
  const toast = useToast();
  const [runtime, setRuntime] = useState<RuntimeStatus | null>(null);
  const [tele, setTele] = useState<Telemetry | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let live = true;
    const load = () => {
      if (document.hidden) return;
      dashboardRequest<RuntimeStatus>("GET", "/dashboard/runtime")
        .then((r) => live && (setRuntime(r), setError(null)))
        .catch(() => live && setError("Runtime is not reaching this page."));
    };
    load();
    const t = setInterval(load, 15_000);
    return () => {
      live = false;
      clearInterval(t);
    };
  }, []);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const ctrl = new AbortController();
    const tick = async () => {
      if (!stopped && !document.hidden) {
        try {
          const res = await fetch("/api/me/telemetry?minutes=5", { cache: "no-store", signal: ctrl.signal });
          if (res.ok) setTele((await res.json()) as Telemetry);
        } catch {
          /* the runtime view still works without telemetry */
        }
      }
      if (!stopped) timer = setTimeout(tick, 5000);
    };
    void tick();
    return () => {
      stopped = true;
      ctrl.abort();
      clearTimeout(timer);
    };
  }, []);

  const device = tele?.devices[0] ?? null;
  const rtDevice = runtime?.devices[0] ?? null;

  /** One tiny real inference on the creator's own worker. */
  const testInference = async () => {
    const model =
      runtime?.models.find((m) => m.state === "RUNNING" || m.state === "LOADED_IDLE")?.name ??
      runtime?.models.find((m) => m.name)?.name;
    if (!model) {
      toast("Pair a computer to test inference.", "info");
      return;
    }
    try {
      await dashboardRequest<{ job_id?: string }>("POST", "/dashboard/runtime/test", { model });
      toast(`Test inference queued for ${model}.`, "success");
    } catch (e) {
      toast(e instanceof Error && e.message ? e.message : "Could not queue a test inference.", "danger");
    }
  };
  const name = device?.name ?? rtDevice?.name ?? "Your computer";
  const sys = device?.latest?.system ?? {};
  const own = (device?.latest?.clipdesk ?? {}) as Record<string, unknown>;
  const memUsed = num(sys.mem_used_bytes);
  const memTotal = num(sys.mem_total_bytes);
  const memPct = memUsed != null && memTotal ? Math.round((memUsed / memTotal) * 100) : null;
  const pressure = typeof sys.mem_pressure === "string" ? sys.mem_pressure : null;
  const slots = num(own.active_slots);
  const slotsTotal = num(own.slots_total);
  const tps = num(own.tokens_per_second) ?? num(own.last_tokens_per_second);
  const models = (own.models_loaded as { name?: string }[] | undefined) ?? [];
  const activeModel =
    (own.job as { model?: string } | null)?.model ?? models[0]?.name ?? runtime?.models.find((m) => m.state === "RUNNING")?.name ?? "No model loaded";
  const age = device?.age_seconds ?? null;
  const stale = !device?.latest || (age != null && age > (tele?.stale_after_seconds ?? 20));
  const online = device?.online ?? runtime?.setup?.connected ?? false;

  const activeCaps = new Set(active.map(capabilityOf));
  const modules: CutModule[] = [
    { key: "research", label: "Research", active: activeCaps.has("Research") },
    { key: "script", label: "Script", active: activeCaps.has("Scripts") },
    { key: "learn", label: "Learn", active: activeCaps.has("Intelligence") },
    { key: "media", label: "Media", active: activeCaps.has("Media") || activeCaps.has("Production") },
  ];
  const memUsedGB = memUsed != null ? memUsed / 1e9 : null;
  const memTotalGB = memTotal != null ? memTotal / 1e9 : null;
  const swapGB = num(sys.swap_used_bytes) != null ? (num(sys.swap_used_bytes) as number) / 1e9 : null;
  const diskFreeGB = num(sys.disk_free_bytes) != null ? (num(sys.disk_free_bytes) as number) / 1e9 : null;
  const tempC = num(sys.temp_c);
  const thermal = typeof sys.thermal === "string" ? sys.thermal : null;
  const netRx = num(sys.net_rx_bps);
  const netTx = num(sys.net_tx_bps);
  const modelMemGB = num(own.model_mem_bytes) != null ? (num(own.model_mem_bytes) as number) / 1e9 : null;

  return (
    <div className="flex flex-col gap-7">
      <section className="flex flex-col gap-3">
        <div className="flex items-center justify-between gap-2">
          <Eyebrow>Your computer</Eyebrow>
          <span className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.1em] text-muted">
            <LiveDot tone={online && !stale ? "success" : online ? "muted" : "danger"} label={online ? "online" : "offline"} />
            {online ? (stale ? "Stale" : "Online") : "Offline"}
          </span>
        </div>
        <h2 className="font-display text-[1.6rem] font-semibold leading-[0.95] tracking-[-0.03em]">{name}</h2>
        <p className="font-mono text-[10px] text-muted">
          {error ?? (device ? `Measured ${age != null ? `${Math.round(age)}s ago` : "just now"}` : runtime ? "No paired computer" : "Checking…")}
        </p>

        <DeviceCutaway
          name={name}
          online={online}
          stale={stale}
          cpu={num(sys.cpu_pct)}
          gpu={num(sys.gpu_pct)}
          memPct={memPct}
          memUsedGB={memUsedGB}
          memTotalGB={memTotalGB}
          swapGB={swapGB}
          diskFreeGB={diskFreeGB}
          tempC={tempC}
          thermal={thermal}
          tps={tps}
          slots={slots}
          slotsTotal={slotsTotal}
          activeModel={activeModel}
          modelMemGB={modelMemGB}
          modules={modules}
        />

        <div className="grid grid-cols-3 gap-3 border-y border-border py-3">
          <BigNumber value={pressure ? humanize(pressure) : memPct != null ? `${memPct}%` : "—"} label="Memory" tone={pressure === "critical" || (memPct != null && memPct > 90) ? "danger" : "default"} />
          <BigNumber value={tps != null ? tps.toFixed(1) : "idle"} label="Tok / s" />
          <BigNumber value={slots != null ? `${slots}/${slotsTotal ?? 1}` : "—"} label="Slots" />
        </div>
      </section>

      {runtime && runtime.models.length > 0 ? (
        <section className="flex flex-col gap-2">
          <div className="flex items-center gap-2">
            <Eyebrow>Models</Eyebrow>
            <span className="flex-1 border-t border-border" />
            <span className="font-mono text-[10px] text-muted">{runtime.models.length}</span>
          </div>
          <ul className="flex flex-wrap gap-x-3 gap-y-1">
            {runtime.models.slice(0, 6).map((m) => {
              const tone =
                m.state === "RUNNING"
                  ? "accent"
                  : m.state === "FAILED" || m.state === "OFFLINE"
                    ? "danger"
                    : m.state === "LOADED_IDLE"
                      ? "success"
                      : "muted";
              return (
                <li
                  key={`${m.device_id}:${m.name}`}
                  className="flex max-w-full items-center gap-1.5 border-b border-border pb-1"
                  title={`${m.name}${m.size_gb ? ` · ${m.size_gb} GB` : ""}${m.last_error ? `\n${m.last_error}` : ""}`}
                >
                  <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${CAP_DOT[tone]}`} />
                  <span className="truncate font-mono text-[10.5px]">{m.name}</span>
                  <span className="shrink-0 font-mono text-[9px] uppercase tracking-[0.08em] text-muted">{humanize(m.state.toLowerCase())}</span>
                </li>
              );
            })}
          </ul>
        </section>
      ) : null}

      <details className="group">
        <summary className="flex cursor-pointer list-none items-center gap-2 [&::-webkit-details-marker]:hidden">
          <Eyebrow>Diagnostics</Eyebrow>
          <span className="flex-1 border-t border-border" />
          <Icon name="arrow" size={12} className="rotate-90 transition-transform duration-2 ease-out group-open:-rotate-90" />
        </summary>
        <div className="flex flex-col gap-2.5 pt-3">
          <MeterBar label="CPU" frac={(num(sys.cpu_pct) ?? 0) / 100} value={num(sys.cpu_pct) != null ? `${Math.round(num(sys.cpu_pct)!)}%` : "—"} />
          <MeterBar label="GPU" frac={(num(sys.gpu_pct) ?? 0) / 100} value={num(sys.gpu_pct) != null ? `${Math.round(num(sys.gpu_pct)!)}%` : "—"} />
          <MeterBar
            label="Unified memory"
            frac={memPct != null ? memPct / 100 : null}
            value={memUsedGB != null && memTotalGB ? `${memUsedGB.toFixed(1)} of ${memTotalGB.toFixed(1)} GB` : "—"}
            tone={memPct != null && memPct > 90 ? "danger" : "hi"}
          />
          <MeterBar
            label="Swap"
            frac={swapGB != null ? Math.min(1, swapGB / 32) : null}
            value={swapGB != null ? `${swapGB.toFixed(1)} GB` : "—"}
            tone={swapGB != null && swapGB > 24 ? "needs" : "hi"}
          />
          <div className="grid grid-cols-2 gap-x-3 pt-1">
            <KeyValue label="Free disk" value={diskFreeGB != null ? `${diskFreeGB.toFixed(0)} GB` : "—"} />
            <KeyValue
              label="Temp"
              value={tempC != null ? `${Math.round(tempC)} °C` : thermal ? humanize(thermal) : "—"}
              tone={tempC != null && tempC > 85 ? "needs" : undefined}
            />
            <KeyValue label="Network" value={netRx != null ? `↓ ${(netRx / 1e6).toFixed(1)} MB/s` : "—"} />
            <KeyValue label="Upload" value={netTx != null ? `↑ ${(netTx / 1e6).toFixed(1)} MB/s` : "—"} />
            <KeyValue label="Worker" value={num(own.worker_rss_bytes) != null ? `${Math.round((num(own.worker_rss_bytes) as number) / 1e6)} MB` : "—"} />
            <KeyValue label="Resident" value={modelMemGB != null ? `${modelMemGB.toFixed(1)} GB` : "—"} />
          </div>
          {runtime?.setup.steps?.length ? (
            <p className="text-[10px] text-muted">
              Setup {runtime.setup.steps.filter(Boolean).length} of {runtime.setup.steps.length} steps complete
            </p>
          ) : null}
        </div>
      </details>

      <ActionRow label="Test inference on this computer" hint="One tiny real call to your worker" onClick={() => void testInference()} />
    </div>
  );
}

/* ---------------------------------------------------------------- control */

export function ControlView({
  golden,
  busy,
  onChooseMode,
  onRecover,
  onRefresh,
  onReconnect,
}: {
  golden: GoldenTimeState | null;
  busy: boolean;
  onChooseMode: (mode: string) => void;
  onRecover: () => void;
  onRefresh: () => void;
  onReconnect: () => void;
}) {
  const paused = golden?.mode === "paused";
  const queuedTotal = golden?.queued.reduce((n, r) => n + r.queued, 0) ?? 0;
  const activeTotal = golden?.active.reduce((n, r) => n + r.active, 0) ?? 0;

  return (
    <div className="flex flex-col gap-7">
      {!golden ? (
        <Empty>Operating controls are loading.</Empty>
      ) : (
        <>
          <section className="flex flex-col gap-3 border-y border-border py-4">
            <div className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.14em] text-text">
                <LiveDot tone={paused ? "danger" : "success"} label={paused ? "paused" : "live"} />
                {humanize(golden.mode)}
              </span>
              <span className="font-mono text-[10px] text-muted">autonomy {paused ? "off" : "on"}</span>
            </div>
            <p className="text-xs leading-relaxed text-muted">{MODE_HINT[golden.mode]}</p>
            <ModeDial
              modes={golden.modes}
              mode={golden.mode}
              admitted={golden.admitted.length}
              disabled={busy}
              onChoose={onChooseMode}
            />
            <p className="text-xs leading-relaxed text-muted">
              Admits {golden.admitted.length ? golden.admitted.map((a) => a.label).join(" · ") : "nothing new"}.
            </p>
          </section>

          <section className="flex flex-col gap-2.5 border-y border-border py-3">
            <MeterBar
              label="Free memory"
              frac={golden.resources.available_gb != null ? Math.max(0, Math.min(1, golden.resources.available_gb / 32)) : null}
              value={golden.resources.available_gb != null ? `${golden.resources.available_gb} GB` : "—"}
            />
            <MeterBar
              label="Swap in use"
              frac={golden.resources.swap_used_gb != null ? Math.max(0, Math.min(1, golden.resources.swap_used_gb / 32)) : null}
              value={golden.resources.swap_used_gb != null ? `${golden.resources.swap_used_gb} GB` : "—"}
              tone={golden.resources.swap_used_gb != null && golden.resources.swap_used_gb > 24 ? "needs" : "hi"}
            />
            <MeterBar
              label="Load"
              frac={golden.resources.load != null ? Math.max(0, Math.min(1, golden.resources.load / 24)) : null}
              value={golden.resources.load != null ? golden.resources.load.toFixed(1) : "—"}
              tone={paused ? "needs" : "hi"}
            />
          </section>

          {golden.blockers.length > 0 ? (
            <section className="flex flex-col gap-1 border-l-2 border-needs pl-3">
              {golden.blockers.map((b) => (
                <p key={b} className="text-xs leading-relaxed text-needs">
                  {b}
                </p>
              ))}
            </section>
          ) : (
            <p className="flex items-center gap-2 text-xs text-success">
              <LiveDot tone="success" label="protected" /> Resource protection clear
            </p>
          )}

          {golden.last_defer ? (
            <p className="font-mono text-[10px] leading-relaxed text-muted">
              Last deferred: {golden.last_defer.reason} · {relativeTime(new Date(golden.last_defer.at * 1000).toISOString())}
            </p>
          ) : null}
          {golden.last_recovery ? (
            <p className="font-mono text-[10px] leading-relaxed text-muted">
              {golden.last_recovery.recovered
                ? `Recovered ${golden.last_recovery.available_gb_before ?? "—"} → ${golden.last_recovery.available_gb_after ?? "—"} GB free`
                : "Last recovery released nothing; still blocked"}
            </p>
          ) : null}

          <section className="flex flex-col">
            <div className="flex items-center gap-2 pb-1">
              <Eyebrow>Controls</Eyebrow>
              <span className="flex-1 border-t border-border" />
              <span className="font-mono text-[10px] text-muted">
                {activeTotal} active · {queuedTotal} queued
              </span>
            </div>
            <ActionRow label="Refresh connection" onClick={onRefresh} />
            <ActionRow label="Recover resources" onClick={onRecover} />
            <ActionRow label="Reconnect computer" onClick={onReconnect} />
          </section>
        </>
      )}
    </div>
  );
}

/* ------------------------------------------------------------- attention */

/**
 * Only real issues: the server already drops anything that resolved. What the
 * Brain tried and what remains possible come from the recorded cause/fix.
 */
export function AttentionCenter({
  actions,
  onRetry,
  busy,
  collapsible = false,
}: {
  actions: ActionItem[];
  onRetry: (runIds: string[]) => void;
  busy: boolean;
  /** Rail mode: one compact notice row, expanded on demand. Clear means absent. */
  collapsible?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const issues = actions.filter((a) => a.severity === "blocker" || a.severity === "warning");
  if (issues.length === 0) {
    if (collapsible) return null;
    return (
      <section className="flex flex-col gap-2">
        <Eyebrow>Attention</Eyebrow>
        <p className="flex items-center gap-2 text-xs text-success">
          <LiveDot tone="success" label="clear" /> Nothing needs you. Routine failures recover themselves.
        </p>
      </section>
    );
  }

  const header = collapsible ? (
    <button
      type="button"
      aria-expanded={open}
      onClick={() => setOpen((v) => !v)}
      className="flex items-center gap-2 text-left"
    >
      <span aria-hidden className="h-2 w-2 shrink-0 rounded-full bg-danger" />
      <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">Attention</span>
      <span className="flex-1 border-t border-border" />
      <span className="font-mono text-[10px] text-danger">{issues.length}</span>
      <Icon name="arrow" size={12} className={`text-muted transition-transform duration-2 ease-out ${open ? "-rotate-90" : ""}`} />
    </button>
  ) : (
    <div className="flex items-center gap-2 pb-1">
      <Eyebrow>Attention</Eyebrow>
      <span className="flex-1 border-t border-border" />
      <span className="font-mono text-[10px] text-danger">{issues.length}</span>
    </div>
  );

  return (
    <section className={`flex flex-col gap-1 ${collapsible ? "border-y border-border py-3" : ""}`}>
      {header}
      {(!collapsible || open) ? (
      <ul>
        {issues.map((a) => {
          const runIds = a.fix?.run_ids ?? [];
          const actionable = Boolean(a.fix?.href || runIds.length);
          return (
            <li key={a.id} className="flex flex-col gap-1 border-b border-border py-3 last:border-0">
              <p className="text-sm font-medium leading-snug">{a.title}</p>
              {a.detail ? <p className="text-xs leading-relaxed text-muted">{a.detail}</p> : null}
              <p className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted">
                {a.count && a.count > 1 ? `${a.count} runs affected` : "1 run affected"} ·{" "}
                {actionable ? "automatic recovery possible" : "needs your decision"}
              </p>
              <div className="mt-1 flex flex-wrap items-center gap-4">
                {runIds.length > 0 ? (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onRetry(runIds)}
                    className="text-xs font-medium text-accent underline decoration-border underline-offset-4 disabled:opacity-50"
                  >
                    {a.fix?.label ?? "Retry"} {runIds.length > 1 ? `(${runIds.length})` : ""}
                  </button>
                ) : a.fix?.href ? (
                  <Link href={a.fix.href} className="text-xs font-medium text-accent underline decoration-border underline-offset-4">
                    {a.fix.label}
                  </Link>
                ) : a.href ? (
                  <Link href={a.href} className="text-xs font-medium text-accent underline decoration-border underline-offset-4">
                    Review →
                  </Link>
                ) : null}
              </div>
            </li>
          );
        })}
      </ul>
      ) : null}
    </section>
  );
}

/** Confirmation for broad or destructive remote actions. */
export function ConfirmDialog({
  open,
  title,
  body,
  confirmLabel,
  onConfirm,
  onClose,
}: {
  open: boolean;
  title: string;
  body: string;
  confirmLabel: string;
  onConfirm: () => void;
  onClose: () => void;
}) {
  return (
    <Dialog open={open} onClose={onClose} title={title}>
      <div className="flex flex-col gap-5">
        <p className="text-sm leading-relaxed text-muted">{body}</p>
        <div className="flex flex-wrap justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-full border border-border px-4 py-2 text-xs font-medium text-muted transition hover:bg-surface-2 hover:text-text"
          >
            Keep it
          </button>
          <button
            type="button"
            onClick={onConfirm}
            className="rounded-full bg-hi px-4 py-2 text-xs font-semibold text-hi-ink transition hover:shadow-[3px_3px_0_0_var(--text)]"
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </Dialog>
  );
}
