"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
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
import { Badge, Button, Progress, Skeleton, useToast } from "./ui";
import { Icon } from "./icons";
import { LiveDot } from "./work";
import { RunControls } from "./run-controls";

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
    <section className={`card flex min-w-0 flex-col gap-3 p-4 sm:p-5 ${className}`}>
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
  if (
    status === "waiting"
    || status === "budget_exhausted"
    || status === "paused"
    || status === "partially_completed"
  ) {
    return "needs";
  }
  if (status === "failed") return "danger";
  if (status === "done" || status === "completed") return "success";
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

const RESEARCH_STAGES = ["plan", "retrieve", "demand", "cluster", "gap", "qualify", "ideate", "angle", "gate", "script", "validate", "save"];
const DAILY_STAGES = ["context", "await_context", "interests", "research", "select", "opportunities", "report"];

const RESEARCH_STAGE_LABEL: Record<string, string> = {
  plan: "Planning the research",
  retrieve: "Retrieving sources",
  demand: "Measuring demand",
  cluster: "Clustering evidence",
  gap: "Looking for gaps",
  qualify: "Qualifying opportunities",
  ideate: "Generating ideas",
  angle: "Finding angles",
  gate: "Applying editorial gates",
  script: "Writing scripts",
  validate: "Checking claims",
  save: "Saving ideas",
};

const DAILY_STAGE_LABEL: Record<string, string> = {
  context: "Refreshing the channel context",
  await_context: "Refreshing the channel context",
  interests: "Auditing the channel's topics",
  research: "Researching topics",
  select: "Selecting the best opportunities",
  opportunities: "Proposing today's opportunities",
  report: "Writing the report",
};

function stagePct(stage: string | null | undefined, order: readonly string[]): number | null {
  if (!stage) return null;
  const i = order.indexOf(stage);
  if (i < 0) return null;
  return Math.round(((i + 1) / order.length) * 100);
}

function effortLabel(raw: string | null | undefined): string | null {
  const v = (raw || "").trim().toLowerCase();
  if (!v) return null;
  if (v === "low" || v === "easy") return "Easy to record";
  if (v === "medium" || v === "moderate") return "Moderate effort";
  if (v === "high" || v === "hard" || v === "heavy") return "Heavy lift";
  return v.charAt(0).toUpperCase() + v.slice(1).replace(/_/g, " ");
}

function stageLine(status: string, stage: string | null, detail: string | null, labels: Record<string, string>): string | null {
  if (status === "paused") return "Paused";
  if (status === "waiting") return detail && detail !== stage ? detail : "Waiting for your computer";
  if (status === "queued") return detail && detail !== stage ? detail : "Queued";
  if (detail && detail !== stage) return detail;
  if (stage && labels[stage]) return labels[stage];
  if (stage) return stage.replace(/_/g, " ");
  if (status === "running") return "Running";
  return null;
}

type WorkItem = {
  key: string;
  title: string;
  stage: string | null;
  progress: number | null;
  runId?: string;
  status?: string;
  pauseRequested?: boolean;
  /** Set when the daily pipeline is live and has no research run to pause yet. */
  dailyId?: string;
};

function runWork(r: WorkspaceRun): WorkItem {
  return {
    key: r.id,
    title: r.label,
    stage: stageLine(r.status, r.stage, r.detail, RESEARCH_STAGE_LABEL),
    progress: stagePct(r.stage, RESEARCH_STAGES),
    runId: r.id,
    status: r.status,
    pauseRequested: !!r.pause_requested,
  };
}

/** Daily discovery first, then this channel's live and paused runs. */
function workItems(data: Workspace): WorkItem[] {
  const daily = data.running.daily;
  const dailyLive = daily && ["queued", "running", "waiting"].includes(daily.state) ? daily : null;
  const dailyIds = new Set(dailyLive?.run_ids ?? []);
  const runs = data.running.runs;
  const items: WorkItem[] = [];
  if (dailyLive) {
    const children = runs.filter((r) => dailyIds.has(r.id));
    const only = children.length === 1 ? children[0] : null;
    items.push({
      key: `daily:${dailyLive.id}`,
      title: "Daily discovery",
      stage: only
        ? stageLine(only.status, only.stage, only.detail, RESEARCH_STAGE_LABEL)
        : stageLine(dailyLive.state, dailyLive.stage, null, DAILY_STAGE_LABEL),
      progress: stagePct(dailyLive.stage, DAILY_STAGES) ?? (only ? stagePct(only.stage, RESEARCH_STAGES) : null),
      runId: only?.id,
      status: only?.status,
      dailyId: only ? undefined : dailyLive.id,
    });
    for (const r of children) {
      if (only && r.id === only.id) continue;
      items.push(runWork(r));
    }
  }
  for (const r of runs) {
    if (dailyIds.has(r.id)) continue;
    items.push(runWork(r));
  }
  const seen = new Set(items.map((i) => i.runId).filter(Boolean));
  for (const g of data.investigations) {
    for (const t of g.topics) {
      if (t.status !== "paused" || seen.has(t.run_id)) continue;
      seen.add(t.run_id);
      items.push({
        key: t.run_id,
        title: t.label,
        stage: "Paused",
        progress: stagePct(t.stage, RESEARCH_STAGES),
        runId: t.run_id,
        status: "paused",
      });
    }
  }
  return items;
}

function workCounts(data: Workspace): { active: number; queued: number } {
  const runs = data.running.runs;
  let active = runs.filter((r) => r.status === "running" || r.status === "waiting").length;
  let queued = runs.filter((r) => r.status === "queued").length;
  const daily = data.running.daily;
  const ids = new Set(daily?.run_ids ?? []);
  const covered = runs.some((r) => ids.has(r.id));
  if (daily && !covered) {
    if (daily.state === "queued") queued += 1;
    else if (daily.state === "running" || daily.state === "waiting") active += 1;
  }
  return { active, queued };
}

const STOP_BTN =
  "inline-flex h-8 w-8 items-center justify-center rounded-full text-muted ring-1 ring-border transition hover:bg-surface-2 hover:text-text disabled:pointer-events-none disabled:opacity-40";

function StopDaily({ channelId, reportId, onChanged }: { channelId: string; reportId: string; onChanged: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  async function stop() {
    setBusy(true);
    try {
      await channelApi.cancelDaily(channelId, reportId);
      toast("Stopping discovery. Ideas already saved are kept.");
      onChanged();
    } catch (e) {
      toast(errorText(e, "Could not stop discovery"), "danger");
    } finally {
      setBusy(false);
    }
  }
  return (
    <button type="button" className={STOP_BTN} disabled={busy} title={busy ? "Stopping…" : "Cancel"} aria-label="Cancel daily discovery" onClick={() => void stop()}>
      <svg viewBox="0 0 24 24" width={14} height={14} fill="currentColor" aria-hidden>
        <rect x="8" y="8" width="8" height="8" rx="1" />
      </svg>
    </button>
  );
}

function WorkCard({ item, channelId, onChanged }: { item: WorkItem; channelId: string; onChanged: () => void }) {
  return (
    <li className="flex flex-col gap-2 rounded-md bg-surface-2 px-4 py-3 ring-surface">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold">{item.title}</p>
          {item.stage ? <p className="mt-0.5 text-xs text-muted">{item.stage}</p> : null}
        </div>
        {item.runId && item.status ? (
          <RunControls appearance="icons" runId={item.runId} status={item.status} label={item.title} onChanged={onChanged} pauseRequested={item.pauseRequested} />
        ) : item.dailyId ? (
          <StopDaily channelId={channelId} reportId={item.dailyId} onChanged={onChanged} />
        ) : null}
      </div>
      {item.progress != null ? (
        <Progress value={item.progress} className="!bg-surface-3" label={`${item.title} progress`} />
      ) : null}
    </li>
  );
}

function Chevron({ up = false }: { up?: boolean }) {
  return (
    <svg viewBox="0 0 24 24" width={16} height={16} fill="none" stroke="currentColor" strokeWidth={1.5} aria-hidden className={up ? "rotate-180" : ""}>
      <path d="M6 9l6 6 6-6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/**
 * The channel's first screen: today's opportunities, what is running, and
 * recent completions (collapsed). Incidents stay on the page when something
 * actually needs a fix. Every line is a stored row.
 */
export function ChannelOverview({
  channelId,
  data,
  error,
  reload,
  onTab,
}: {
  channelId: string;
  data: Workspace | null;
  error: string | null;
  reload: (fresh?: boolean) => Promise<void>;
  onTab: (tab: string) => void;
}) {
  const toast = useToast();
  const fixes = useFixes(channelId, () => void reload(true), onTab);
  const [showDone, setShowDone] = useState(false);
  const [openWork, setOpenWork] = useState(false);
  const [archiving, setArchiving] = useState<string | null>(null);
  if (!data) {
    return error ? (
      <p role="alert" className="rounded-md bg-danger-soft px-4 py-3 text-sm text-danger">
        {error}{" "}
        <button type="button" className="underline" onClick={() => void reload(true)}>
          Retry
        </button>
      </p>
    ) : (
      <div role="status" aria-busy="true" aria-label="Loading the channel overview">
        <Skeleton className="h-80" />
      </div>
    );
  }
  const name = data.channel_name || "Channel";
  const opportunities = [...data.ideas.recommended, ...data.ideas.candidates].slice(0, 3);
  const opportunityTotal = data.ideas.counts.recommended + data.ideas.counts.candidates;
  const items = workItems(data);
  const counts = workCounts(data);
  const shown = openWork ? items : items.slice(0, 1);
  const hidden = items.length - shown.length;

  async function archive(idea: WorkspaceIdea) {
    if (!window.confirm(`Archive “${idea.title}”? It leaves today's list. Open Archived on the Ideas tab to see it.`)) return;
    setArchiving(idea.id);
    try {
      await api.updateIdea(idea.id, { status: "archived" });
      toast(`Archived “${idea.title}”`, "success");
      await reload(true);
    } catch (e) {
      toast(errorText(e, "Could not archive"), "danger");
    } finally {
      setArchiving(null);
    }
  }

  return (
    <div className="flex flex-col gap-6 rounded-md bg-surface px-4 py-5 ring-surface sm:px-6 sm:py-6">
      <header className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0">
          <p className="text-xs text-muted">
            {name}
            <span className="px-1.5 text-border" aria-hidden>
              /
            </span>
            Today
          </p>
          <h2 className="title-page mt-1">Your next great video.</h2>
        </div>
        <Button size="sm" className="shrink-0 self-start sm:self-auto" disabled={!!fixes.busy} onClick={() => void fixes.runDaily("discover")}>
          {fixes.busy === "discover" ? "Discovering…" : "Discover ideas"}
        </Button>
      </header>

      <section className="flex flex-col gap-3" aria-labelledby="opportunities-title">
        <div className="flex items-baseline justify-between gap-3">
          <h2 id="opportunities-title" className="text-[15px] font-semibold">
            Today&apos;s opportunities
          </h2>
          {opportunityTotal > 0 ? (
            <button type="button" className="text-sm text-accent hover:underline" onClick={() => onTab("ideas")}>
              View all {opportunityTotal}
            </button>
          ) : null}
        </div>
        {opportunities.length === 0 ? (
          <Quiet>No opportunity is ready yet. Discover ideas to research today&apos;s topics.</Quiet>
        ) : (
          <ol className="flex flex-col gap-2">
            {opportunities.map((idea, n) => {
              const effort = effortLabel(idea.production_effort);
              return (
                <li key={idea.id} className="flex flex-col gap-2 rounded-md bg-surface-2 px-4 py-3.5 ring-surface">
                  <div className="flex items-start justify-between gap-3">
                    <span className="font-mono text-[11px] uppercase tracking-[0.16em] text-accent">
                      Opportunity {String(n + 1).padStart(2, "0")}
                    </span>
                    <button
                      type="button"
                      className="inline-flex h-7 w-7 items-center justify-center rounded text-muted transition hover:bg-surface hover:text-text disabled:opacity-40"
                      disabled={archiving === idea.id}
                      title="Archive"
                      aria-label={`Archive ${idea.title}`}
                      onClick={() => void archive(idea)}
                    >
                      <Icon name="archive" size={15} />
                    </button>
                  </div>
                  <h3 className="text-[15px] font-semibold leading-snug tracking-[-0.01em]">{idea.title}</h3>
                  {idea.premise ? <p className="text-sm leading-relaxed text-muted">{idea.premise}</p> : null}
                  <div className="mt-1 flex items-end justify-between gap-3">
                    {effort ? <span className="text-xs text-success">{effort}</span> : <span />}
                    <Link href={`/research/ideas/${idea.id}`} className="text-sm font-medium text-accent hover:underline">
                      Explore idea
                    </Link>
                  </div>
                </li>
              );
            })}
          </ol>
        )}
      </section>

      <section className="flex flex-col gap-3 border-t border-border pt-6" aria-labelledby="working-title">
        <div className="flex items-baseline justify-between gap-3">
          <h2 id="working-title" className="text-[15px] font-semibold">
            Working now
          </h2>
          <Facts parts={[`${counts.active} active`, `${counts.queued} queued`]} />
        </div>
        {items.length === 0 ? (
          <Quiet>Nothing is running for this channel.</Quiet>
        ) : (
          <>
            <ul className="flex flex-col gap-2">
              {shown.map((item) => (
                <WorkCard key={item.key} item={item} channelId={channelId} onChanged={() => void reload(true)} />
              ))}
            </ul>
            {items.length > 1 ? (
              <div className="relative">
                {!openWork && items[1] ? (
                  <div className="pointer-events-none max-h-12 overflow-hidden rounded-md bg-surface-2 px-4 py-3 opacity-80 ring-surface" aria-hidden>
                    <p className="truncate text-sm font-semibold">{items[1].title}</p>
                  </div>
                ) : null}
                <div className={openWork ? "flex justify-center" : "absolute inset-x-0 top-1 flex justify-center"}>
                  <button
                    type="button"
                    className="inline-flex h-8 w-8 items-center justify-center rounded-full bg-surface text-muted ring-1 ring-border hover:text-text"
                    aria-expanded={openWork}
                    onClick={() => setOpenWork((v) => !v)}
                  >
                    <Chevron up={openWork} />
                    <span className="sr-only">{openWork ? "Show less" : `Show ${hidden} more`}</span>
                  </button>
                </div>
              </div>
            ) : null}
          </>
        )}
      </section>

      {data.incidents.length ? (
        <section className="flex flex-col gap-2 border-t border-border pt-6" aria-labelledby="needs-title">
          <h2 id="needs-title" className="text-[15px] font-semibold">
            Needs you
          </h2>
          <IncidentList incidents={data.incidents} fixes={fixes} />
        </section>
      ) : null}

      <section className="flex flex-col gap-2 border-t border-border pt-6" aria-labelledby="done-title">
        <div className="flex items-baseline justify-between gap-3">
          <h2 id="done-title" className="text-[15px] font-semibold">
            Completed
          </h2>
          <button type="button" className="text-xs text-muted hover:text-text" aria-expanded={showDone} onClick={() => setShowDone((v) => !v)}>
            {showDone ? "Hide" : "Show"}
            {data.completed.length ? <span className="sr-only"> {data.completed.length} finished recently</span> : null}
          </button>
        </div>
        {showDone ? (
          <CompletedList items={data.completed} />
        ) : (
          <Quiet>
            {data.completed.length
              ? `${data.completed.length} finished recently.`
              : "Nothing finished in the last three days."}
          </Quiet>
        )}
      </section>
    </div>
  );
}

/** Live runs count for the tab bar. */
export function liveRunCount(data: Workspace | null): number {
  return (data?.running.runs ?? []).filter((r) => LIVE_STATES.has(r.status)).length;
}
