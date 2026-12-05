"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { errorMessage } from "@/lib/research-api";
import { Button, Skeleton, useToast } from "./ui";
import { LiveDot, Section } from "./work";
import { Rows } from "./dashboard-sections";

type GoldenTime = {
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
  last_recovery?: { at: number; released: string | null; recovered: boolean;
                    available_gb_before?: number | null;
                    available_gb_after?: number | null } | null;
};

const MODE_HINT: Record<string, string> = {
  interactive: "Only the request you make right now runs.",
  balanced: "Research and light generation in spare capacity.",
  maximum: "Substantial background work, inside resource limits.",
  overnight: "Everything, including evaluation sweeps.",
  paused: "Nothing new starts; active work finishes and checkpoints.",
};

function value(text: string | number | null): string {
  return text === null || text === undefined || text === "" ? "—" : String(text);
}

/**
 * The Autonomous controls: the operating mode, the machine's real resources,
 * what the mode admits, and what is queued. Every number is measured; a probe
 * that could not be taken shows an em dash rather than a guess.
 */
export function AutonomousControls({ compact = false }: { compact?: boolean }) {
  const toast = useToast();
  const [state, setState] = useState<GoldenTime | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setState(await api.goldenTime());
      setError(null);
    } catch (exc) {
      setError(errorMessage(exc, "Could not load autonomous controls."));
    }
  }, []);

  useEffect(() => {
    void load();
    const id = setInterval(() => void load(), 30000);
    return () => clearInterval(id);
  }, [load]);

  const choose = async (mode: string) => {
    setBusy(mode);
    try {
      await api.setGoldenTimeMode(mode);
      await load();
      toast(`Autonomous mode: ${mode}`, "success");
    } catch (exc) {
      toast(errorMessage(exc, "Could not change the mode."), "danger");
    } finally {
      setBusy(null);
    }
  };

  const recover = async () => {
    setBusy("recover");
    try {
      const out = await api.recoverGoldenTime();
      await load();
      toast(out.recovered
        ? `Recovered: ${out.available_gb_after} GB free`
        : "No owned resources to release; still blocked.", out.recovered ? "success" : "info");
    } catch (exc) {
      toast(errorMessage(exc, "Recovery failed."), "danger");
    } finally {
      setBusy(null);
    }
  };

  if (error) {
    return (
      <Section title="Autonomous">
        <p className="rounded-md bg-danger-soft px-4 py-3 text-sm text-danger ring-1 ring-danger/20">{error}</p>
      </Section>
    );
  }
  if (!state) {
    return (
      <Section title="Autonomous">
        <Skeleton className="h-24" />
      </Section>
    );
  }

  const r = state.resources;
  const queuedTotal = state.queued.reduce((n, row) => n + row.queued, 0);
  const activeTotal = state.active.reduce((n, row) => n + row.active, 0);
  const paused = state.mode === "paused";

  if (compact) {
    // The Activity panel hosts the same controls in the rail's density: a
    // compact header, the mode row and the same live body.
    return (
      <section className="flex flex-col gap-2">
        <div className="flex items-center justify-between gap-2">
          <h3 className="flex items-center gap-2 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
            <span aria-hidden className="h-2 w-2 shrink-0 rounded-full bg-hi ring-1 ring-text" />
            Autonomous
          </h3>
          <span className="font-mono text-[10px] text-muted">
            {activeTotal} active · {queuedTotal} queued
          </span>
        </div>
        <div className="flex flex-col gap-2.5 rounded-md border border-border bg-surface px-3 py-2.5">
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Operating mode">
            {state.modes.map((mode) => {
              const current = mode === state.mode;
              return (
                <button
                  key={mode}
                  type="button"
                  disabled={busy !== null}
                  onClick={() => void choose(mode)}
                  aria-pressed={current}
                  className={
                    current
                      ? "rounded-full border-[1.5px] border-text bg-hi px-2.5 py-1 text-[11px] font-[560] text-hi-ink transition duration-1 ease-out active:scale-[0.97]"
                      : "rounded-full border-[1.5px] border-text bg-transparent px-2.5 py-1 text-[11px] font-[560] text-text transition duration-1 ease-out hover:bg-text hover:text-bg active:scale-[0.97]"
                  }
                >
                  {mode}
                </button>
              );
            })}
          </div>
          <p className="text-[11px] text-muted">{MODE_HINT[state.mode]}</p>
          <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-[11px]">
            <div className="flex flex-col">
              <dt className="font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted">Free memory</dt>
              <dd className="font-mono">{value(r.available_gb === null ? null : `${r.available_gb} GB`)}</dd>
            </div>
            <div className="flex flex-col">
              <dt className="font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted">Swap</dt>
              <dd className="font-mono">{value(r.swap_used_gb === null ? null : `${r.swap_used_gb} GB`)}</dd>
            </div>
            <div className="flex flex-col">
              <dt className="font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted">Load</dt>
              <dd className="font-mono">{value(r.load)}</dd>
            </div>
            <div className="flex flex-col">
              <dt className="font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted">Resident</dt>
              <dd className="truncate font-mono" title={r.resident_models.join(", ") || "none"}>
                {r.resident_models.length ? r.resident_models[0] : "none"}
              </dd>
            </div>
            {r.model_memory.length > 0 && (
              <div className="col-span-2 flex flex-col">
                <dt className="font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted">Model memory</dt>
                <dd className="font-mono">
                  {r.model_memory
                    .map((m) => `${m.name} ${m.size_gb ?? "—"} GB @ ${m.context ?? "—"}`)
                    .join(" · ")}
                </dd>
              </div>
            )}
          </dl>
          {state.blockers.length > 0 && (
            <div className="flex flex-col gap-1 rounded-md bg-danger-soft px-2.5 py-1.5 text-[11px] text-danger">
              {state.blockers.map((b) => (
                <span key={b}>{b}</span>
              ))}
            </div>
          )}
          {state.last_defer ? (
            <p className="text-[11px] text-muted">Last deferred: {state.last_defer.reason}</p>
          ) : null}
          <p className="text-[11px] text-muted">
            Admits {state.admitted.length ? state.admitted.map((a) => a.label).join(" · ") : "nothing"}
          </p>
        </div>
      </section>
    );
  }

  return (
    <Section
      title="Autonomous"
      action={
        <span className="font-mono text-xs text-muted">
          {paused ? "paused" : "live"} · {activeTotal} active · {queuedTotal} queued
        </span>
      }
    >
      <div className="flex flex-col gap-3 rounded-md bg-surface p-4 ring-surface">
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Operating mode">
          {state.modes.map((mode) => {
            const current = mode === state.mode;
            return (
              <button
                key={mode}
                type="button"
                disabled={busy !== null}
                onClick={() => void choose(mode)}
                aria-pressed={current}
                className={
                  current
                    ? "rounded-full border-[1.5px] border-text bg-text px-3 py-1.5 text-xs font-[560] text-bg transition duration-1 ease-out active:scale-[0.97]"
                    : "rounded-full border-[1.5px] border-text bg-surface px-3 py-1.5 text-xs font-[560] text-text transition duration-1 ease-out hover:bg-surface-2 active:scale-[0.97]"
                }
              >
                {mode}
              </button>
            );
          })}
        </div>

        <p className="text-xs text-muted">{MODE_HINT[state.mode]}</p>

        <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-xs sm:grid-cols-3">
          <div className="flex flex-col">
            <dt className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">Free memory</dt>
            <dd className="font-mono text-sm">{value(r.available_gb === null ? null : `${r.available_gb} GB`)}</dd>
          </div>
          <div className="flex flex-col">
            <dt className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">Swap in use</dt>
            <dd className="font-mono text-sm">{value(r.swap_used_gb === null ? null : `${r.swap_used_gb} GB`)}</dd>
          </div>
          <div className="flex flex-col">
            <dt className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">Load</dt>
            <dd className="font-mono text-sm">{value(r.load)}</dd>
          </div>
          <div className="flex flex-col">
            <dt className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">Power</dt>
            <dd className="font-mono text-sm">{value(r.power === "ac" ? "AC" : r.power === "battery" ? "Battery" : null)}</dd>
          </div>
          <div className="flex flex-col">
            <dt className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">Idle</dt>
            <dd className="font-mono text-sm">{value(r.idle_seconds === null ? null : `${Math.round(r.idle_seconds)} s`)}</dd>
          </div>
          <div className="flex flex-col">
            <dt className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">Resident</dt>
            <dd className="truncate font-mono text-sm" title={r.resident_models.join(", ") || "none"}>
              {r.resident_models.length ? r.resident_models[0] : "none"}
            </dd>
          </div>
          {r.model_memory.length > 0 && (
            <div className="flex flex-col sm:col-span-2">
              <dt className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">Model memory</dt>
              <dd className="font-mono text-sm">
                {r.model_memory
                  .map((m) => `${m.name} ${m.size_gb ?? "—"} GB @ ${m.context ?? "—"}`)
                  .join(" · ")}
              </dd>
            </div>
          )}
        </dl>

        {state.blockers.length > 0 && (
          <div className="flex flex-col gap-1 rounded-md bg-surface px-3 py-2 text-xs text-danger ring-1 ring-danger">
            {state.blockers.map((b) => (
              <span key={b}>{b}</span>
            ))}
          </div>
        )}

        {queuedTotal > 0 && (
          <Rows>
            {state.queued
              .filter((row) => row.queued > 0)
              .map((row) => (
                <li key={row.class} className="flex items-center gap-3 px-4 py-2.5">
                  <LiveDot tone="muted" label="queued" />
                  <span className="min-w-0 flex-1 truncate text-sm">{row.label}</span>
                  <span className="shrink-0 font-mono text-xs text-muted">{row.queued}</span>
                </li>
              ))}
          </Rows>
        )}

        {state.last_defer && (
          <p className="text-xs text-muted">
            Last deferred: {state.last_defer.reason}
          </p>
        )}

        {state.last_recovery && (
          <p className="text-xs text-muted">
            {state.last_recovery.recovered
              ? `Recovered: ${state.last_recovery.available_gb_before ?? "—"} → ${state.last_recovery.available_gb_after ?? "—"} GB free`
              : `Last recovery released nothing${state.last_recovery.released ? ` (${state.last_recovery.released})` : ""}; still blocked`}
          </p>
        )}

        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
            Admits
          </span>
          <span className="text-xs text-muted">
            {state.admitted.length ? state.admitted.map((a) => a.label).join(" · ") : "nothing"}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" onClick={() => void load()} disabled={busy !== null}>
            Refresh
          </Button>
          <Button size="sm" variant="outline" onClick={() => void recover()} disabled={busy !== null}>
            Recover resources
          </Button>
        </div>
      </div>
    </Section>
  );
}
