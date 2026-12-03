"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ago, channelApi, errorText } from "@/lib/channel-api";
import {
  LIVE_STATES,
  workspaceApi,
  type Completion,
  type Incident,
  type NextStep,
  type Workspace,
  type WorkspaceIdea,
  type WorkspaceRun,
} from "@/lib/workspace-api";
import { Badge, Button, Skeleton, useToast } from "./ui";
import { Icon } from "./icons";
import { LiveDot } from "./work";
import { TodaysOpportunitiesSlot } from "./integration-slots";

const POLL_LIVE_MS = 4_000;
const POLL_IDLE_MS = 30_000;

/* ------------------------------------------------------------- data hook */

/**
 * The channel workspace read (`GET /me/ui/channels/{id}/workspace`): one
 * request for every tab, polled every 4 s while something runs and every 30 s
 * otherwise, paused while the tab is hidden. `reload(true)` skips the server's
 * few-second cache after a write.
 */
export function useWorkspace(channelId: string, bump: number) {
  const [data, setData] = useState<Workspace | null>(null);
  const [error, setError] = useState<string | null>(null);
  const busy = useRef(false);
  const dataRef = useRef<Workspace | null>(null);

  const reload = useCallback(
    async (fresh = false) => {
      if (busy.current) return;
      busy.current = true;
      try {
        const next = await workspaceApi.load(channelId, fresh);
        dataRef.current = next;
        setData(next);
        setError(null);
      } catch (e) {
        setError(errorText(e, "Could not load this channel's work"));
      } finally {
        busy.current = false;
      }
    },
    [channelId],
  );

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const live = () => {
      const d = dataRef.current;
      return !!d && (d.running.runs.length > 0 || !!d.running.daily || d.scripts.counts.writing > 0);
    };
    const tick = async () => {
      await reload(false);
      if (!stopped && !document.hidden) timer = setTimeout(tick, live() ? POLL_LIVE_MS : POLL_IDLE_MS);
    };
    const onVisibility = () => {
      clearTimeout(timer);
      if (!document.hidden) void tick();
    };
    document.addEventListener("visibilitychange", onVisibility);
    void tick();
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [reload]);

  // A write elsewhere on the page (research started, script retried): re-read now.
  useEffect(() => {
    if (bump > 0) void reload(true);
  }, [bump, reload]);

  return { data, error, reload };
}

/* ------------------------------------------------------------ primitives */

/** A titled panel of the workspace: one question, one answer. */
export function Panel({
  title,
  eyebrow,
  count,
  live,
  action,
  children,
  className = "",
}: {
  title: string;
  eyebrow?: string;
  count?: number;
  live?: boolean;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`flex min-w-0 flex-col gap-3 rounded-md bg-surface p-4 ring-surface sm:p-5 ${className}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex min-w-0 flex-col gap-0.5">
          {eyebrow ? <span className="folio">{eyebrow}</span> : null}
          <h2 className="flex items-center gap-2 text-[15px] font-semibold leading-snug tracking-[-0.01em]">
            {live ? <LiveDot tone="accent" label="Live" /> : null}
            {title}
            {count != null ? <span className="font-mono text-xs font-normal text-muted">{count}</span> : null}
          </h2>
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

export function Quiet({ children }: { children: ReactNode }) {
  return <p className="text-sm text-muted">{children}</p>;
}

export function Facts({ parts, className = "" }: { parts: (ReactNode | null | false | undefined)[]; className?: string }) {
  const shown = parts.filter((p) => p !== null && p !== false && p !== undefined && p !== "");
  if (!shown.length) return null;
  return (
    <span className={`flex flex-wrap items-center gap-x-1.5 font-mono text-[11px] text-muted ${className}`}>
      {shown.map((p, i) => (
        <span key={i} className="flex items-center gap-1.5">
          {i > 0 ? <span aria-hidden className="text-border">·</span> : null}
          {p}
        </span>
      ))}
    </span>
  );
}

const RUN_LABEL: Record<string, string> = {
  waiting: "waiting for your computer",
  queued: "queued",
  running: "running",
  failed: "failed",
  partially_completed: "partly done",
  budget_exhausted: "out of budget",
  done: "done",
  completed: "done",
  cancelled: "cancelled",
  interrupted: "interrupted",
  paused: "paused",
};

export function runLabel(status: string): string {
  return RUN_LABEL[status] ?? status.replace(/_/g, " ");
}

export function runTone(status: string): "accent" | "needs" | "danger" | "success" | "muted" {
  if (status === "running" || status === "queued") return "accent";
  if (status === "waiting" || status === "budget_exhausted" || status === "paused") return "needs";
  if (status === "failed") return "danger";
  if (["done", "completed", "partially_completed"].includes(status)) return "success";
  return "muted";
}

/* --------------------------------------------------------------- actions */

/**
 * Carries out an incident's or a next step's fix: resume every run it covers,
 * rewrite every failed script, start the daily discovery, or follow a link.
 */
export function useFixes(channelId: string, onDone: () => void, onTab: (tab: string) => void) {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);

  const retryRuns = async (key: string, ids: string[]) => {
    setBusy(key);
    let ok = 0;
    let last = "";
    for (const id of ids) {
      try {
        await workspaceApi.resumeRun(id);
        ok += 1;
      } catch (e) {
        last = errorText(e, "Could not retry");
      }
    }
    setBusy(null);
    toast(
      ok ? `Retrying ${ok} run${ok === 1 ? "" : "s"} from the last checkpoint` : `Nothing was retried: ${last}`,
      ok ? "success" : "danger",
    );
    onDone();
  };

  const retryScripts = async (key: string, ids: string[]) => {
    setBusy(key);
    let ok = 0;
    let last = "";
    for (const id of ids) {
      try {
        await workspaceApi.regenerate(id);
        ok += 1;
      } catch (e) {
        last = errorText(e, "Could not write the script");
      }
    }
    setBusy(null);
    toast(
      ok ? `Writing ${ok} script${ok === 1 ? "" : "s"} on your computer — a few minutes each` : `Nothing started: ${last}`,
      ok ? "success" : "danger",
    );
    onDone();
  };

  const runDaily = async (key: string) => {
    setBusy(key);
    try {
      const res = await channelApi.runDaily(channelId);
      toast(
        res.report?.already_running
          ? "Today's discovery is already running"
          : res.waiting_for_worker
            ? "Discovery queued — waiting for your computer"
            : "Discovering today's best ideas",
        "success",
      );
    } catch (e) {
      toast(errorText(e, "Could not start the discovery"), "danger");
    } finally {
      setBusy(null);
      onDone();
    }
  };

  return { busy, retryRuns, retryScripts, runDaily, onTab };
}

type Fixes = ReturnType<typeof useFixes>;

function FixButton({ incident, fixes }: { incident: Incident; fixes: Fixes }) {
  const fix = incident.fix;
  if (!fix) return null;
  const busy = fixes.busy === incident.id;
  const cls = "shrink-0 !px-3 !py-1.5 !text-xs";
  if (fix.idea_ids?.length) {
    return (
      <Button size="sm" className={cls} disabled={!!fixes.busy} onClick={() => void fixes.retryScripts(incident.id, fix.idea_ids!)}>
        {busy ? "Starting…" : fix.label}
      </Button>
    );
  }
  if (fix.daily) {
    return (
      <Button size="sm" className={cls} disabled={!!fixes.busy} onClick={() => void fixes.runDaily(incident.id)}>
        {busy ? "Starting…" : fix.label}
      </Button>
    );
  }
  if (fix.href) {
    const tab = fix.href.match(/#(\w+)$/)?.[1];
    if (tab && typeof window !== "undefined" && fix.href.split("#")[0] === window.location.pathname) {
      return (
        <Button size="sm" variant="outline" className={cls} onClick={() => fixes.onTab(tab)}>
          {fix.label}
        </Button>
      );
    }
    return (
      <Link
        href={fix.href}
        className="inline-flex shrink-0 items-center justify-center rounded-md bg-surface px-3 py-1.5 text-xs font-medium ring-surface transition hover:bg-surface-2"
      >
        {fix.label}
      </Link>
    );
  }
  if (fix.run_ids?.length) {
    return (
      <Button size="sm" className={cls} disabled={!!fixes.busy} onClick={() => void fixes.retryRuns(incident.id, fix.run_ids!)}>
        {busy ? "Retrying…" : fix.run_ids.length > 1 ? `${fix.label} (${fix.run_ids.length})` : fix.label}
      </Button>
    );
  }
  return null;
}

/* ------------------------------------------------------------- incidents */

export function IncidentList({ incidents, fixes }: { incidents: Incident[]; fixes: Fixes }) {
  if (incidents.length === 0) {
    return (
      <p className="flex items-center gap-2 text-sm text-muted">
        <LiveDot tone="success" label="Nothing needs you" /> Nothing needs you. Failures that were retried successfully are
        not shown.
      </p>
    );
  }
  return (
    <ul className="flex flex-col divide-y divide-border">
      {incidents.map((i) => {
        // A failure with a link fix also gets a plain Retry on its runs.
        const alsoRetry = i.fix?.href && i.fix.run_ids?.length ? i.fix.run_ids : null;
        return (
          <li key={i.id} className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-start">
            <div className="flex min-w-0 flex-1 flex-col gap-1">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={i.severity === "blocker" ? "danger" : "needs"}>
                  {i.severity === "blocker" ? "Blocked" : "Needs you"}
                </Badge>
                <span className="text-sm font-medium">{i.title}</span>
              </div>
              {i.detail ? <p className="text-xs leading-relaxed text-muted">{i.detail}</p> : null}
            </div>
            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <FixButton incident={i} fixes={fixes} />
              {alsoRetry ? (
                <Button
                  size="sm"
                  variant="ghost"
                  className="!px-3 !py-1.5 !text-xs"
                  disabled={!!fixes.busy}
                  onClick={() => void fixes.retryRuns(`${i.id}:retry`, alsoRetry)}
                >
                  {fixes.busy === `${i.id}:retry` ? "Retrying…" : alsoRetry.length > 1 ? `Retry ${alsoRetry.length}` : "Retry"}
                </Button>
              ) : null}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

/* ---------------------------------------------------------- what's running */

export function RunningList({ runs, daily, onTab }: { runs: WorkspaceRun[]; daily: Workspace["running"]["daily"]; onTab: (t: string) => void }) {
  if (runs.length === 0 && !daily) return <Quiet>Nothing is running for this channel.</Quiet>;
  return (
    <ul className="flex flex-col divide-y divide-border">
      {daily ? (
        <li className="flex items-center gap-2 py-2 first:pt-0 text-sm">
          <LiveDot tone="accent" label="Running" />
          <span className="min-w-0 flex-1 truncate font-medium">Daily discovery</span>
          <Facts parts={[daily.stage, runLabel(daily.state)]} />
        </li>
      ) : null}
      {runs.slice(0, 5).map((r) => (
        <li key={r.id} className="flex flex-col gap-0.5 py-2 first:pt-0 last:pb-0">
          <div className="flex items-center gap-2 text-sm">
            {r.status === "running" ? <LiveDot tone="accent" label="Running" /> : null}
            <span className="min-w-0 flex-1 truncate font-medium">{r.label}</span>
            <Badge tone={runTone(r.status)}>{runLabel(r.status)}</Badge>
          </div>
          <Facts parts={[r.stage, r.evidence != null ? `${r.evidence} evidence` : null, ago(r.created_at)]} />
        </li>
      ))}
      {runs.length > 5 ? (
        <li className="pt-2">
          <button type="button" className="text-xs text-accent hover:underline" onClick={() => onTab("research")}>
            {runs.length - 5} more in Research
          </button>
        </li>
      ) : null}
    </ul>
  );
}

/* -------------------------------------------------------------- completed */

export function CompletedList({ items }: { items: Completion[] }) {
  if (items.length === 0) return <Quiet>Nothing finished in the last three days.</Quiet>;
  return (
    <ul className="flex flex-col divide-y divide-border">
      {items.slice(0, 6).map((c) => {
        const href = c.kind === "script" ? `/research/ideas/${c.ref}` : null;
        const title = <span className="block truncate text-sm">{c.title}</span>;
        return (
          <li key={c.id} className="flex items-start gap-2.5 py-2 first:pt-0 last:pb-0">
            <span aria-hidden className="mt-0.5 text-success">
              <Icon name="check" size={13} />
            </span>
            <div className="flex min-w-0 flex-1 flex-col gap-0.5">
              {href ? (
                <Link href={href} className="min-w-0 hover:text-accent">
                  {title}
                </Link>
              ) : (
                title
              )}
              <Facts parts={[c.detail, ago(c.at)]} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}

/* ------------------------------------------------------------- next steps */

export function NextSteps({ steps, fixes }: { steps: NextStep[]; fixes: Fixes }) {
  if (steps.length === 0) return <Quiet>You are up to date.</Quiet>;
  return (
    <ol className="flex flex-col gap-2">
      {steps.map((s, n) => (
        <li key={s.id} className="flex items-start gap-3 rounded-md bg-surface-2/60 px-3 py-2.5">
          <span className="mt-0.5 font-mono text-[11px] text-accent">{String(n + 1).padStart(2, "0")}</span>
          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
            <span className="text-sm font-medium">{s.title}</span>
            {s.detail ? <span className="truncate text-xs text-muted">{s.detail}</span> : null}
          </div>
          {s.href ? (
            <Link href={s.href} className="shrink-0 text-xs font-medium text-accent hover:underline">
              {s.label}
            </Link>
          ) : s.tab ? (
            <button type="button" className="shrink-0 text-xs font-medium text-accent hover:underline" onClick={() => fixes.onTab(s.tab!)}>
              {s.label}
            </button>
          ) : s.daily ? (
            <button
              type="button"
              disabled={!!fixes.busy}
              className="shrink-0 text-xs font-medium text-accent hover:underline disabled:opacity-50"
              onClick={() => void fixes.runDaily(s.id)}
            >
              {fixes.busy === s.id ? "Starting…" : s.label}
            </button>
          ) : null}
        </li>
      ))}
    </ol>
  );
}

/* -------------------------------------------------------- recommendations */

export function TopRecommendations({ ideas, total, onTab }: { ideas: WorkspaceIdea[]; total: number; onTab: (t: string) => void }) {
  if (ideas.length === 0) {
    return <Quiet>No complete recommendation yet. A recommendation has passed every check and has a finished script.</Quiet>;
  }
  return (
    <div className="flex flex-col gap-2">
      <ol className="flex flex-col divide-y divide-border">
        {ideas.slice(0, 3).map((i, n) => (
          <li key={i.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2 first:pt-0">
            <span className="font-mono text-[11px] text-muted">{n + 1}</span>
            <Link href={`/research/ideas/${i.id}`} className="min-w-0 flex-1 basis-48 truncate text-sm font-medium hover:text-accent">
              {i.title}
            </Link>
            <Facts className="shrink-0 pl-5 sm:pl-0" parts={[i.score != null ? `score ${Math.round(i.score * 10) / 10}` : null, `${i.evidence_count} evidence`]} />
          </li>
        ))}
      </ol>
      {total > 3 ? (
        <button type="button" className="self-start text-xs text-accent hover:underline" onClick={() => onTab("ideas")}>
          All {total} complete recommendations
        </button>
      ) : null}
    </div>
  );
}

/* --------------------------------------------------------------- overview */

/**
 * The channel's first screen, five questions in reading order: what to create
 * today, what is running, what needs attention, what has completed, and what
 * to do next. Every line comes from the workspace read; nothing is estimated.
 */
export function ChannelOverview({
  channelId,
  data,
  error,
  reload,
  onTab,
  daily,
}: {
  channelId: string;
  data: Workspace | null;
  error: string | null;
  reload: (fresh?: boolean) => Promise<void>;
  onTab: (tab: string) => void;
  /** The existing daily-discovery card, shown while today's opportunities are pending integration. */
  daily: ReactNode;
}) {
  const fixes = useFixes(channelId, () => void reload(true), onTab);
  const [showDone, setShowDone] = useState(false);
  if (!data) {
    return error ? (
      <p role="alert" className="rounded-md bg-danger-soft px-4 py-3 text-sm text-danger">
        {error}{" "}
        <button type="button" className="underline" onClick={() => void reload(true)}>
          Retry
        </button>
      </p>
    ) : (
      <div className="flex flex-col gap-4" role="status" aria-busy="true" aria-label="Loading the channel overview">
        <Skeleton className="h-40" />
        <div className="grid gap-4 lg:grid-cols-2">
          <Skeleton className="h-32" />
          <Skeleton className="h-32" />
        </div>
      </div>
    );
  }
  const live = data.running.runs.length > 0 || !!data.running.daily;
  const recs = data.ideas.recommended;
  return (
    <div className="flex flex-col gap-4">
      <Panel
        eyebrow="Create"
        title="What to create today"
        count={data.ideas.counts.recommended || undefined}
        action={
          recs.length ? (
            <button type="button" className="text-xs text-muted hover:text-text" onClick={() => onTab("ideas")}>
              All ideas
            </button>
          ) : null
        }
      >
        <TodaysOpportunitiesSlot
          channelId={channelId}
          fallback={
            <div className="flex flex-col gap-4">
              <TopRecommendations ideas={recs} total={data.ideas.counts.recommended} onTab={onTab} />
              {daily}
            </div>
          }
        />
      </Panel>

      <div className="grid gap-4 xl:grid-cols-2">
        <Panel eyebrow="Running" title="What is running" live={live} count={data.running.runs.length || undefined}>
          {/* This channel only; the rail's Execution Center lists everything running. */}
          <RunningList runs={data.running.runs} daily={data.running.daily} onTab={onTab} />
        </Panel>
        <Panel eyebrow="Attention" title="What needs you" count={data.incidents.length || undefined}>
          <IncidentList incidents={data.incidents} fixes={fixes} />
        </Panel>
        <Panel
          eyebrow="Done"
          title="What has completed"
          count={data.completed.length || undefined}
          action={
            data.completed.length ? (
              <button type="button" className="text-xs text-muted hover:text-text" onClick={() => setShowDone((v) => !v)}>
                {showDone ? "Hide" : "Show"}
              </button>
            ) : null
          }
        >
          {showDone ? (
            <CompletedList items={data.completed} />
          ) : (
            <Quiet>
              {data.completed.length
                ? `${data.completed.length} finished recently — open when you want history.`
                : "Nothing finished in the last three days."}
            </Quiet>
          )}
        </Panel>
        <Panel eyebrow="Next" title="What to do next">
          <NextSteps steps={data.next} fixes={fixes} />
        </Panel>
      </div>
    </div>
  );
}

/** Live runs count for the tab bar. */
export function liveRunCount(data: Workspace | null): number {
  return (data?.running.runs ?? []).filter((r) => LIVE_STATES.has(r.status)).length;
}
