"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useId, useMemo, useState, type ReactNode } from "react";
import {
  dashboardApi,
  effectiveStatus,
  elapsed,
  humanize,
  relativeTime,
  type ActionItem,
  type ActivityItem,
  type RecentItem,
  type RuntimeDevice,
  type RuntimeModel,
} from "@/lib/dashboard-api";
import { useActivityFeed, useActivityControl, type ActivitySnapshot } from "@/components/activity-provider";
import { AgentDots } from "@/components/agent-dots";
import { Icon } from "@/components/icons";
import { LiveDot } from "@/components/work";
import { useToast } from "@/components/ui";
import { useChromeStats } from "./state";
import { RailPageContext } from "@/components/right-rail";
import { AutonomousControls } from "@/components/autonomous-controls";

/**
 * The Activity remote — one panel that answers, in order:
 *   what is happening now · who is doing it (agents) · what is waiting ·
 *   what you should do · what happened.
 *
 * Rebuilt from scratch on the live dashboard feed plus the runtime status:
 * every number is something the server reported, nothing is decorative.
 */

const BTN =
  "inline-flex items-center justify-center rounded-full px-3 py-2 text-xs font-medium transition duration-1 ease-out disabled:pointer-events-none disabled:opacity-45";

function Section({
  title,
  count,
  children,
  action,
}: {
  title: string;
  count?: number;
  children: ReactNode;
  action?: ReactNode;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2">
        <h2
          id={id}
          className="flex items-center gap-2 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted"
        >
          <span aria-hidden className="h-2 w-2 shrink-0 rounded-full bg-hi ring-1 ring-text" />
          {title}
          {count != null && count > 0 ? (
            <span className="rounded-full bg-surface-2 px-1.5 py-0.5 text-[10px] leading-none text-muted">
              {count}
            </span>
          ) : null}
        </h2>
        {action}
      </div>
      {children}
    </section>
  );
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="rounded-md bg-surface-2/60 px-3 py-2 text-xs leading-relaxed text-muted">{children}</p>;
}

/* ------------------------------------------------------------------ agents */

function Meter({ value, tone = "bg-hi" }: { value: number | null; tone?: string }) {
  if (value == null) return null;
  const pct = Math.max(0, Math.min(100, Math.round(value)));
  return (
    <span className="h-1 w-full overflow-hidden rounded-full bg-surface-3">
      <span className={`block h-full rounded-full ${tone}`} style={{ width: `${pct}%` }} />
    </span>
  );
}

function AgentSpace({ devices, models }: { devices: RuntimeDevice[]; models: RuntimeModel[] }) {
  if (devices.length === 0 && models.length === 0) {
    return <Empty>No devices reported yet. Pair your computer to run work locally.</Empty>;
  }
  return (
    <div className="flex flex-col gap-2">
      {devices.map((d) => {
        const mem =
          d.memory && d.memory.total_gb ? (d.memory.used_gb ?? 0) / Math.max(1, d.memory.total_gb) : null;
        return (
          <div key={d.id} className="flex flex-col gap-1.5 rounded-md border border-border bg-surface px-3 py-2.5">
            <span className="flex items-center gap-2 text-sm">
              <LiveDot
                tone={d.status === "online" ? "success" : d.status === "offline" ? "danger" : "muted"}
                label={d.status}
              />
              <span className="min-w-0 flex-1 truncate font-medium">{d.name}</span>
              <span className="shrink-0 font-mono text-[10px] uppercase tracking-[0.1em] text-muted">
                {d.status}
              </span>
            </span>
            <Meter value={mem == null ? null : mem * 100} />
            <span className="flex items-center justify-between text-[11px] text-muted">
              <span>
                {d.memory?.total_gb ? `${d.memory.used_gb ?? 0} / ${d.memory.total_gb} GB` : "Memory unknown"}
              </span>
              {d.running_job ? (
                <span className="truncate pl-2 font-medium text-hi">▸ {d.running_job.kind ?? "job"}</span>
              ) : (
                <span>idle</span>
              )}
            </span>
          </div>
        );
      })}
      {models.length > 0 ? (
        <ul className="flex flex-wrap gap-1.5">
          {models.slice(0, 8).map((m) => (
            <li
              key={m.name}
              className="max-w-full truncate rounded-full bg-surface px-2.5 py-1 font-mono text-[10px] text-muted ring-surface"
              title={`${m.name}${m.device_name ? ` · ${m.device_name}` : ""}${m.size_gb ? ` · ${m.size_gb} GB` : ""}`}
            >
              <span className={m.state === "RUNNING" || m.state === "LOADING" ? "text-hi" : ""}>
                {m.state === "RUNNING" ? "▸ " : m.state === "LOADING" ? "◌ " : ""}
              </span>
              {m.name}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

/* ----------------------------------------------------------------- working */

function WorkingRow({
  a,
  now,
  onCancel,
  onPause,
  busy,
}: {
  a: ActivityItem;
  now: number;
  onCancel: (a: ActivityItem) => void;
  onPause: (a: ActivityItem) => void;
  busy: boolean;
}) {
  const status = effectiveStatus(a);
  return (
    <li className="flex flex-col gap-1.5 px-3 py-2.5">
      <span className="flex items-center gap-2">
        <LiveDot tone={status === "running" ? "accent" : "muted"} label={humanize(status)} />
        <span className="min-w-0 flex-1 truncate text-sm font-medium">{a.label}</span>
        <span className="shrink-0 font-mono text-[10px] text-muted">{elapsed(a.started_at, now)}</span>
      </span>
      {a.stage ? <span className="pl-3.5 font-mono text-[10px] uppercase tracking-[0.1em] text-muted">{a.stage}</span> : null}
      {a.progress && a.progress.total > 0 ? (
        <span className="flex items-center gap-2 pl-3.5">
          <Meter value={(a.progress.done / Math.max(1, a.progress.total)) * 100} />
          <span className="shrink-0 font-mono text-[10px] text-muted">
            {a.progress.done}/{a.progress.total}
          </span>
        </span>
      ) : null}
      <span className="flex flex-wrap gap-1.5 pl-3.5">
        {a.pause ? (
          <button type="button" className={`${BTN} text-muted hover:bg-surface-2 hover:text-text`} disabled={busy} onClick={() => onPause(a)}>
            Pause
          </button>
        ) : null}
        {a.cancel ? (
          <button type="button" className={`${BTN} text-danger hover:bg-danger-soft`} disabled={busy} onClick={() => onCancel(a)}>
            Stop
          </button>
        ) : null}
      </span>
    </li>
  );
}

/* ---------------------------------------------------------------- pending */

function Pending({
  queued,
  readyIdeas,
  needs,
  onHandle,
}: {
  queued: ActivityItem[];
  readyIdeas: number;
  needs: ActionItem[];
  onHandle?: () => void;
}) {
  if (queued.length === 0 && readyIdeas === 0 && needs.length === 0) {
    return <Empty>Nothing waiting. Start research and it will queue here.</Empty>;
  }
  return (
    <ul className="flex flex-col gap-1.5">
      {queued.map((a) => (
        <li key={`q:${a.id}`} className="flex items-center gap-2 rounded-md border border-border bg-surface px-3 py-2 text-sm">
          <span aria-hidden className="h-1.5 w-1.5 shrink-0 rounded-full border border-text" />
          <span className="min-w-0 flex-1 truncate">{a.label}</span>
          <span className="shrink-0 font-mono text-[10px] text-muted">
            {a.queue_ahead != null ? `${a.queue_ahead} ahead` : "queued"}
          </span>
        </li>
      ))}
      {readyIdeas > 0 ? (
        <li>
          <Link
            href="/research"
            className="flex items-center gap-2 rounded-md border border-border bg-surface px-3 py-2 text-sm hover:bg-surface-2"
          >
            <span aria-hidden className="h-1.5 w-1.5 shrink-0 rounded-full bg-hi ring-1 ring-text" />
            <span className="min-w-0 flex-1 truncate">{readyIdeas} idea{readyIdeas === 1 ? "" : "s"} ready to review</span>
            <span className="shrink-0 text-xs font-medium text-accent">Review →</span>
          </Link>
        </li>
      ) : null}
      {needs.map((a) => (
        <li key={`n:${a.id}`} className="flex flex-col gap-1 rounded-md border border-border bg-surface px-3 py-2">
          <span className="flex items-center gap-2 text-sm">
            <span aria-hidden className={`h-1.5 w-1.5 shrink-0 rounded-full ${a.severity === "blocker" ? "bg-danger" : "bg-hi"}`} />
            <span className="min-w-0 flex-1 truncate font-medium">{a.title}</span>
            {a.count ? <span className="shrink-0 font-mono text-[10px] text-muted">×{a.count}</span> : null}
          </span>
          {a.detail ? <span className="pl-3.5 text-[11px] text-muted">{a.detail}</span> : null}
          {a.href ? (
            <Link href={a.href} onClick={onHandle} className="pl-3.5 text-[11px] font-medium text-accent hover:underline">
              Handle it →
            </Link>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

/* -------------------------------------------------------------- what to do */

/** What Clipdesk actually produced — ideas and finished runs you can open. */
function Accomplished({ snap }: { snap: ActivitySnapshot }) {
  const ideas = (snap.ideas ?? []).slice(0, 4);
  const runs = (snap.recent ?? []).filter((r) => r.href).slice(0, 4);
  if (ideas.length === 0 && runs.length === 0) {
    return <Empty>Nothing produced yet. Research writes the first idea here.</Empty>;
  }
  return (
    <ul className="flex flex-col gap-1.5">
      {runs.map((r) => (
        <li key={`r:${r.id}`}>
          <Link
            href={r.href!}
            className="flex items-center gap-2 rounded-md bg-surface px-3 py-2 text-xs ring-surface transition hover:bg-surface-2"
          >
            <span aria-hidden className="shrink-0 text-success">
              <Icon name="check" size={11} />
            </span>
            <span className="min-w-0 flex-1 truncate font-medium">{r.title ?? r.kind ?? "Research"}</span>
            <span className="shrink-0 font-mono text-[10px] text-muted">{r.status ?? "done"}</span>
          </Link>
        </li>
      ))}
      {ideas.map((i) => (
        <li key={`i:${i.id}`}>
          <Link
            href={`/research/ideas/${i.id}`}
            className="flex items-center gap-2 rounded-md bg-surface px-3 py-2 text-xs ring-surface transition hover:bg-surface-2"
            title={i.channel_name ?? undefined}
          >
            <span aria-hidden className="shrink-0 text-hi">
              <Icon name="spark" size={12} />
            </span>
            <span className="min-w-0 flex-1 truncate font-medium">{i.title}</span>
            {i.has_script ? (
              <span className="shrink-0 rounded-full bg-surface-2 px-2 py-0.5 font-mono text-[10px] text-muted">
                {i.script_state ?? "script"}
              </span>
            ) : null}
          </Link>
        </li>
      ))}
    </ul>
  );
}

function NextAction({ stats }: { stats: ReturnType<typeof useChromeStats> }) {
  const n = stats.next;
  return (
    <Link
      href={n.href}
      className={`flex items-center gap-3 rounded-md border-[1.5px] px-3 py-2.5 transition duration-200 ease-out ${
        n.tone === "needs"
          ? "border-text bg-text text-bg hover:shadow-[3px_3px_0_0_var(--hi)]"
          : "border-text text-text hover:bg-text hover:text-bg"
      }`}
    >
      <span aria-hidden className="text-base leading-none">→</span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-semibold">{n.label}</span>
        <span className={`block text-[11px] ${n.tone === "needs" ? "text-bg/70" : "text-muted"}`}>
          {n.tone === "needs" ? "Needs you now" : "The next useful thing"}
        </span>
      </span>
    </Link>
  );
}

/* ------------------------------------------------------------------ panel */

function ActivityBody({ onNavigate }: { onNavigate?: () => void }) {
  const where = usePathname();
  const onDashboard = where === "/" || where === "/admin/overview";
  const feed = useActivityFeed();
  const control = useActivityControl();
  const stats = useChromeStats();
  const toast = useToast();
  const snap = feed?.snap ?? null;
  const [busy, setBusy] = useState<string | null>(null);
  const [runtime, setRuntime] = useState<{ devices: RuntimeDevice[]; models: RuntimeModel[] } | null>(null);

  const refresh = useCallback(() => control?.refresh({ full: true }), [control]);

  useEffect(() => {
    let live = true;
    dashboardApi
      .runtime()
      .then((r) => {
        if (live) setRuntime({ devices: r.devices ?? [], models: r.models ?? [] });
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [feed?.snap?.active.length]);

  const active = snap?.active ?? [];
  const working = active.filter((a) => effectiveStatus(a) === "running");
  const queued = active.filter((a) => effectiveStatus(a) !== "running");
  const now = Date.now();
  const needs = (snap?.actions ?? []).filter((a) => a.severity === "blocker" || a.severity === "warning");
  const stopped = (snap?.recent ?? []).slice(0, 5);

  const runAction = async (a: ActivityItem, kind: "cancel" | "pause" | "resume") => {
    const action = kind === "cancel" ? a.cancel : kind === "pause" ? a.pause : a.resume;
    if (!action) return;
    setBusy(a.id);
    try {
      if (kind === "cancel") await dashboardApi.cancel(action);
      else if (kind === "pause") await dashboardApi.pause(action);
      else await dashboardApi.resume(action);
      toast(kind === "cancel" ? `Stopping ${a.label}.` : kind === "pause" ? "Pausing at the next checkpoint." : "Resuming.");
      refresh();
    } catch (e) {
      toast(e instanceof Error ? e.message : "That did not work.", "danger");
    } finally {
      setBusy(null);
    }
  };

  const resumeRecent = async (r: RecentItem) => {
    if (!r.resume) return;
    setBusy(r.id);
    try {
      await dashboardApi.resume(r.resume);
      toast("Resuming from the last checkpoint.");
      refresh();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not resume.", "danger");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex min-h-[61px] items-center gap-2 border-b border-border px-4 py-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          Activity
          <AgentDots working={stats.working} label="Agent status" />
        </h2>
        <span className="ml-auto truncate text-[11px] text-muted">
          {feed?.stale ? "Reconnecting…" : snap ? `Updated ${relativeTime(new Date().toISOString(), now)}` : "Loading…"}
        </span>
      </div>
      <p className="sr-only" aria-live="polite" aria-atomic="true">
        {stats.working
          ? `${stats.running} running, ${stats.queued} queued`
          : stats.needsYou
            ? `${stats.needsYou} ${stats.needsYou === 1 ? "thing needs" : "things need"} you`
            : "Idle"}
      </p>

      <div className="flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto px-4 py-4">
        {/* Now: the whole state in one line. The two dashboards already open
            on this, so the panel does not repeat it there. */}
        {onDashboard ? null : (
        <Section title="Now">
          <div className="flex flex-col gap-1.5 rounded-md border-[1.5px] border-text bg-surface px-3 py-2.5">
            <span className="flex items-center gap-2">
              <LiveDot tone={stats.working ? "accent" : "muted"} label={stats.working ? "Working" : "Idle"} />
              <span className="min-w-0 flex-1 truncate text-sm font-semibold">
                {stats.working
                  ? `${stats.running} running${stats.queued ? ` · ${stats.queued} queued` : ""}`
                  : "Idle"}
              </span>
            </span>
            <div className="flex flex-wrap gap-1.5">
              {stats.readyIdeas > 0 ? (
                <span className="rounded-full bg-hi px-2 py-0.5 font-mono text-[10px] leading-none text-hi-ink">
                  {stats.readyIdeas} ideas ready
                </span>
              ) : null}
              {stats.needsYou > 0 ? (
                <span className="rounded-full bg-danger-soft px-2 py-0.5 font-mono text-[10px] leading-none text-danger">
                  {stats.needsYou} to handle
                </span>
              ) : null}
              {stats.activeTotal === 0 && stats.needsYou === 0 ? (
                <span className="text-[11px] text-muted">Nothing waiting on you.</span>
              ) : null}
            </div>
          </div>
        </Section>
        )}

        <Section title="Agent space">
          <AgentSpace devices={runtime?.devices ?? []} models={runtime?.models ?? []} />
        </Section>

        {onDashboard ? null : (
        <Section title="Working" count={active.length}>
          {active.length === 0 ? (
            <Empty>Nothing is running.</Empty>
          ) : (
            <ul className="divide-y divide-border overflow-hidden rounded-md bg-surface ring-surface">
              {working.map((a) => (
                <WorkingRow key={`w:${a.id}`} a={a} now={now} busy={busy === a.id} onCancel={(x) => void runAction(x, "cancel")} onPause={(x) => void runAction(x, "pause")} />
              ))}
            </ul>
          )}
        </Section>
        )}

        <Section title="Pending" count={queued.length + stats.readyIdeas + needs.length}>
          <Pending queued={queued} readyIdeas={stats.readyIdeas} needs={needs} onHandle={onNavigate} />
        </Section>

        <Section title="Accomplished" count={(snap?.ideas.length ?? 0) + (snap?.recent.filter((r) => r.href).length ?? 0)}>
          {snap ? <Accomplished snap={snap} /> : <Empty>Loading…</Empty>}
        </Section>

        <Section title="What to do">
          <NextAction stats={stats} />
        </Section>

        {/* The operating mode and the machine's real resources: the controls
            the panel exists to expose. */}
        <AutonomousControls compact />

        {/* Page context (hardware, models, page actions) from right-rail. */}
        <RailPageContext />

        <Section title="History" count={stopped.length}>
          {stopped.length === 0 ? (
            <Empty>Nothing finished yet.</Empty>
          ) : (
            <ul className="flex flex-col gap-1.5">
              {stopped.map((r) => (
                <li key={r.id} className="flex items-center gap-2 rounded-md bg-surface px-3 py-2 text-xs ring-surface">
                  <span aria-hidden className="text-success">
                    <Icon name="check" size={11} />
                  </span>
                  <span className="min-w-0 flex-1 truncate">{r.title ?? r.kind}</span>
                  {r.resume ? (
                    <button
                      type="button"
                      disabled={busy === r.id}
                      onClick={() => void resumeRecent(r)}
                      className="shrink-0 font-medium text-accent hover:underline"
                    >
                      Resume
                    </button>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------ rail + sheet */

export function ContextRail() {
  const [pref, setPref] = useState<"auto" | "open" | "closed">("auto");
  const bodyId = useId();
  const titleId = useId();
  useEffect(() => {
    try {
      const v = localStorage.getItem("clipdesk.rail");
      setPref(v === "open" || v === "closed" ? v : "auto");
    } catch {
      /* storage unavailable */
    }
  }, []);
  const set = (v: "auto" | "open" | "closed") => {
    setPref(v);
    try {
      localStorage.setItem("clipdesk.rail", v);
    } catch {
      /* ignore */
    }
  };
  const collapse = (
    <button
      type="button"
      onClick={() => set("closed")}
      aria-expanded
      aria-controls={bodyId}
      aria-label="Collapse activity panel"
      className="shrink-0 rounded-md p-1.5 text-muted transition hover:bg-surface-2 hover:text-text"
    >
      <span aria-hidden>»</span>
    </button>
  );
  const width = pref === "open" ? "w-[320px]" : pref === "closed" ? "w-[52px]" : "w-[52px] xl:w-[320px]";
  const showBody = pref === "open" ? "flex" : pref === "closed" ? "hidden" : "hidden xl:flex";
  const showStrip = pref === "open" ? "hidden" : pref === "closed" ? "flex" : "flex xl:hidden";
  return (
    <aside
      aria-labelledby={titleId}
      className={`sticky top-0 hidden h-[100dvh] shrink-0 self-start border-l border-border bg-bg motion-safe:transition-[width] motion-safe:duration-2 motion-safe:ease-out lg:block ${width}`}
    >
      <div id={bodyId} className={`${showBody} h-full min-h-0 flex-col`}>
        {pref !== "closed" ? <ActivityBody /> : null}
      </div>
      <div className={`${showStrip} h-full`}>
        <button
          type="button"
          onClick={() => set("open")}
          aria-label="Show activity panel"
          className="flex h-full w-full flex-col items-center gap-4 py-4 text-muted transition hover:bg-surface-2 hover:text-text"
        >
          <span aria-hidden className="text-sm">«</span>
          <AgentDots working={false} label="Activity" />
          <span aria-hidden className="font-mono text-[0.72rem] uppercase tracking-[0.14em] [writing-mode:vertical-rl]">
            Activity
          </span>
        </button>
      </div>
    </aside>
  );
}

/** Small screens: the same panel as a sheet, opened from the topbar. */
export function ActivityButton() {
  const [open, setOpen] = useState(false);
  const stats = useChromeStats();
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label={`Activity. ${stats.working ? `${stats.running} running` : "Idle"}`}
        className="inline-flex items-center gap-2 rounded-full bg-surface px-3 py-1.5 text-xs ring-surface transition hover:bg-surface-2"
      >
        <LiveDot tone={stats.working ? "accent" : "muted"} label={stats.working ? "Working" : "Idle"} />
        <span className="text-muted">Activity</span>
        <AgentDots working={stats.working} label="Agent status" />
      </button>
      {open ? (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Activity">
          <div className="absolute inset-0 bg-black/50" onClick={() => setOpen(false)} />
          <div className="absolute right-0 top-0 flex h-full w-full max-w-sm flex-col bg-bg">
            <div className="flex items-center justify-between border-b border-border px-4 py-3">
              <span className="text-sm font-semibold">Activity</span>
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close activity"
                className="rounded-full border border-border p-2 text-muted hover:text-text"
              >
                <span aria-hidden>✕</span>
              </button>
            </div>
            <div className="min-h-0 flex-1">
              <ActivityBody onNavigate={() => setOpen(false)} />
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}
