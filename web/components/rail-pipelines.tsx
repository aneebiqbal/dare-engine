"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { DAILY_ACTIVE, channelApi, errorText, forgetBatch, type DailyReport } from "@/lib/channel-api";
import { humanize, pipelinesApi, relativeTime, type ActivityItem, type MyPipelines, type PipelineRun } from "@/lib/dashboard-api";
import { LiveOutput } from "./live-output";
import { LIVE_RUN, RunControls, useStickyId, useStickyOpen } from "./run-controls";
import { useStoredBatches } from "./channel-workspace";
import { Badge, useToast } from "./ui";
import { LiveDot } from "./work";

const POLL_LIVE_MS = 5_000;
const POLL_IDLE_MS = 60_000;
/** A finished daily report or batch stays in the rail this long. */
const RECENT_MS = 3 * 3600 * 1000;

const STAGE: Record<string, string> = {
  queued: "queued",
  plan: "planning",
  retrieve: "retrieving sources",
  demand: "measuring demand",
  cluster: "clustering evidence",
  gap: "looking for gaps",
  qualify: "qualifying",
  ideate: "writing ideas",
  angle: "finding angles",
  gate: "quality gates",
  script: "writing scripts",
  validate: "checking claims",
  save: "saving",
};
const DAILY_STAGE: Record<string, string> = {
  context: "refreshing the channel context",
  await_context: "refreshing the channel context",
  interests: "auditing topics",
  research: "researching topics",
  select: "selecting the best",
  opportunities: "proposing today's opportunities",
  report: "writing the report",
};

const BTN =
  "inline-flex items-center rounded px-2 py-1 text-xs font-medium transition hover:bg-surface-2 disabled:pointer-events-none disabled:opacity-45";

type Child = { key: string; label: string; runId: string | null; status: string; reason?: string | null };

/** The rail's parent rows: daily pipelines, research batches and channel audits. */
export function usePipelines(enabled: boolean) {
  const batches = useStoredBatches();
  const [data, setData] = useState<MyPipelines | null>(null);
  const [failed, setFailed] = useState(false);
  const busy = useRef(false);
  const runIds = useMemo(
    () => [...new Set(batches.flatMap((b) => b.runs.map((r) => r.run_id).filter((x): x is string => !!x)))],
    [batches],
  );
  const key = runIds.join(",");

  const load = useCallback(async () => {
    if (busy.current) return null;
    busy.current = true;
    try {
      const next = await pipelinesApi.mine(key ? key.split(",") : []);
      setData(next);
      setFailed(false);
      return next;
    } catch {
      setFailed(true);
      return null;
    } finally {
      busy.current = false;
    }
  }, [key]);

  const [kick, setKick] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const tick = async () => {
      if (document.hidden) {
        timer = setTimeout(tick, POLL_IDLE_MS);
        return;
      }
      const next = await load();
      if (stopped) return;
      const live =
        !!next &&
        (next.daily.some((d) => DAILY_ACTIVE.has(d.state)) ||
          next.audits.length > 0 ||
          Object.values(next.runs).some((r) => LIVE_RUN.has(r.status)));
      timer = setTimeout(tick, live ? POLL_LIVE_MS : POLL_IDLE_MS);
    };
    void tick();
    const onVisible = () => {
      if (!document.hidden) {
        clearTimeout(timer);
        void tick();
      }
    };
    document.addEventListener("visibilitychange", onVisible);
    // An action anywhere on the page (Discover, Stop, Audit, Pause…): re-read
    // shortly after, once the server has recorded it.
    let ping: ReturnType<typeof setTimeout> | undefined;
    const onPing = () => {
      clearTimeout(ping);
      ping = setTimeout(() => {
        clearTimeout(timer);
        void tick();
      }, 600);
    };
    window.addEventListener("clipdesk:pipelines", onPing);
    return () => {
      stopped = true;
      clearTimeout(timer);
      clearTimeout(ping);
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("clipdesk:pipelines", onPing);
    };
  }, [enabled, load, kick]);

  return { data, failed, batches, refresh: () => setKick((k) => k + 1) };
}

/** Ids the visible parents already show, so "Running now" does not list them twice. */
export function groupedIds(p: ReturnType<typeof usePipelines>, now: number): Set<string> {
  const ids = new Set<string>();
  const v = visiblePipelines(p, now);
  for (const d of v.daily) {
    if (d.job_id) ids.add(d.job_id);
    for (const r of d.progress?.runs ?? []) if (r.run_id) ids.add(r.run_id);
    for (const r of d.report?.runs ?? []) if (r.run_id) ids.add(r.run_id);
  }
  for (const b of v.batches) for (const r of b.runs) if (r.run_id) ids.add(r.run_id);
  for (const a of v.audits) {
    if (a.audit.job_id) ids.add(a.audit.job_id);
    if (a.audit.model_job_id) ids.add(a.audit.model_job_id);
  }
  return ids;
}

function ChildRow({
  child,
  run,
  item,
  onChanged,
}: {
  child: Child;
  run: PipelineRun | undefined;
  item: ActivityItem | undefined;
  onChanged: () => void;
}) {
  const [watch, setWatch] = useStickyOpen(`pipe:${child.key}`);
  const status = item?.status === "paused" ? "paused" : (run?.status ?? child.status);
  const live = LIVE_RUN.has(status);
  const stage = run?.stage ?? item?.stage ?? null;
  const evidence = run?.counters?.evidence ?? (item?.counters?.evidence as number | undefined);
  // Sticky across the gap between two model calls (see useStickyId).
  const watchId = useStickyId(`pipe:${child.key}`, item?.child?.id);
  const facts = [
    live && stage ? STAGE[stage] ?? humanize(stage).toLowerCase() : null,
    typeof evidence === "number" ? `${evidence} evidence` : null,
    run ? `${run.ideas} idea${run.ideas === 1 ? "" : "s"}` : null,
  ].filter(Boolean);
  return (
    <li className="flex flex-col gap-1 py-1.5 pl-3">
      <div className="flex items-center gap-1.5 text-xs">
        <span aria-hidden className="text-border">↳</span>
        {live ? <LiveDot tone="accent" label="running" /> : null}
        <span className="min-w-0 flex-1 truncate font-medium text-text">{child.label}</span>
        <span className={`shrink-0 ${status === "failed" ? "text-danger" : "text-muted"}`}>
          {status === "waiting" ? "waiting for computer" : status.replace(/_/g, " ")}
        </span>
      </div>
      {facts.length ? <p className="pl-4 text-[11px] text-muted">{facts.join(" · ")}</p> : null}
      {child.reason && !live ? <p className="pl-4 text-[11px] text-muted">{child.reason}</p> : null}
      {child.runId ? (
        <div className="pl-3">
          <RunControls runId={child.runId} status={status} label={child.label} onChanged={onChanged} />
        </div>
      ) : null}
      {watchId && live ? (
        <div className="pl-4">
          <button type="button" className="text-[11px] font-medium text-accent hover:underline" aria-expanded={watch} onClick={() => setWatch((v) => !v)}>
            {watch ? "Hide AI output" : "Watch the AI write"}
          </button>
          {watch ? <LiveOutput jobId={watchId} compact /> : null}
        </div>
      ) : null}
    </li>
  );
}

function DailyParent({
  d,
  runs,
  items,
  now,
  onChanged,
}: {
  d: DailyReport;
  runs: Record<string, PipelineRun>;
  items: Map<string, ActivityItem>;
  now: number;
  onChanged: () => void;
}) {
  const toast = useToast();
  const [stopping, setStopping] = useState(false);
  const active = DAILY_ACTIVE.has(d.state);
  const slots = (active ? d.progress?.runs : d.report?.runs ?? d.progress?.runs) ?? [];
  const picks = d.report?.ideas?.length ?? 0;
  const href = `/channels/${d.channel_id}#research`;

  async function stop() {
    setStopping(true);
    try {
      const r = await channelApi.cancelDaily(d.channel_id, d.id);
      toast(r.report?.ok === false ? "Nothing to stop — it already finished" : "Stopping today's discovery");
      onChanged();
    } catch (e) {
      toast(errorText(e, "Could not stop it"), "danger");
    } finally {
      setStopping(false);
    }
  }

  const next = active
    ? d.stage === "research"
      ? `${slots.filter((s) => LIVE_RUN.has(runs[s.run_id ?? ""]?.status ?? s.status)).length} of ${slots.length} topics running`
      : DAILY_STAGE[d.stage ?? ""] ?? "starting"
    : d.state === "done" || d.state === "partial"
      ? picks
        ? `Review ${picks} pick${picks === 1 ? "" : "s"}${picks < 3 ? " (fewer than three qualified)" : ""}`
        : "No idea qualified — not padded"
      : d.error ?? humanize(d.state);

  return (
    <li className="flex flex-col gap-1 px-3 py-2.5">
      <div className="flex items-start gap-2">
        <span className="mt-1.5">
          <LiveDot tone={active ? "accent" : d.state === "failed" ? "danger" : "muted"} label={d.state} />
        </span>
        <div className="min-w-0 flex-1">
          <Link href={href} className="block truncate text-sm font-medium hover:underline">
            Daily discovery
          </Link>
          <span className="block truncate text-xs text-muted">
            {[d.channel_name, d.trigger === "scheduled" ? "scheduled" : "manual", relativeTime(d.created_at, now)].filter(Boolean).join(" · ")}
          </span>
        </div>
        <Badge tone={active ? "accent" : d.state === "failed" ? "danger" : d.state === "partial" ? "needs" : "muted"}>{d.state}</Badge>
      </div>
      <p className="pl-[14px] text-xs text-muted">
        <span className="text-text">Next:</span> {next}
      </p>
      {slots.length ? (
        <ul className="flex flex-col border-l border-border pl-1">
          {slots.map((s) => (
            <ChildRow
              key={`${s.interest_id}:${s.run_id ?? ""}`}
              child={{ key: s.interest_id, label: s.label, runId: s.run_id ?? null, status: s.status, reason: s.reason }}
              run={s.run_id ? runs[s.run_id] : undefined}
              item={s.run_id ? items.get(s.run_id) : undefined}
              onChanged={onChanged}
            />
          ))}
        </ul>
      ) : null}
      <div className="flex flex-wrap gap-1 pl-[10px]">
        {active ? (
          <button type="button" className={`${BTN} text-danger`} disabled={stopping || d.cancel_requested} onClick={() => void stop()}>
            {stopping || d.cancel_requested ? "Stopping…" : "Stop"}
          </button>
        ) : null}
        <Link href={href} className={`${BTN} text-accent`}>
          {active ? "Open" : "Open report"}
        </Link>
      </div>
    </li>
  );
}

/** The parents worth showing now: live ones, and those finished in the last 3 h. */
export function visiblePipelines(pipes: ReturnType<typeof usePipelines>, now: number) {
  const runs = pipes.data?.runs ?? {};
  // Every active pipeline, plus the newest one per channel when none is active
  // there and it finished in the last 3 h; older reports live on the channel.
  const seen = new Set<string>();
  const daily = (pipes.data?.daily ?? []).filter((d) => {
    if (DAILY_ACTIVE.has(d.state)) {
      seen.add(d.channel_id);
      return true;
    }
    if (seen.has(d.channel_id)) return false;
    seen.add(d.channel_id);
    return now - Date.parse(d.finished_at ?? d.created_at ?? "") < RECENT_MS;
  });
  const batches = pipes.batches.filter((b) => {
    const live = b.runs.some((r) => r.run_id && LIVE_RUN.has(runs[r.run_id]?.status ?? r.status));
    return live || now - Date.parse(b.at) < RECENT_MS;
  });
  const audits = pipes.data?.audits ?? [];
  return { runs, daily, batches, audits, count: daily.length + batches.length + audits.length };
}

/**
 * Daily pipelines, research batches and channel audits as parent rows, each
 * with its child topic runs (stage, evidence, ideas, controls). Rendered at
 * the top of the activity rail; the runs shown here are left out of the flat
 * "Running now" list below it.
 */
export function RailPipelines({
  pipes,
  active,
  now,
  onChanged,
}: {
  pipes: ReturnType<typeof usePipelines>;
  active: ActivityItem[];
  now: number;
  onChanged: () => void;
}) {
  const toast = useToast();
  const [stopping, setStopping] = useState<string | null>(null);
  const [watching, setWatching] = useState<string | null>(null);
  const items = useMemo(() => new Map(active.map((a) => [a.id, a])), [active]);
  const { runs, daily, batches, audits, count } = visiblePipelines(pipes, now);
  if (!count) return null;

  const refresh = () => {
    pipes.refresh();
    onChanged();
  };

  async function stopAudit(channelId: string) {
    setStopping(channelId);
    try {
      const r = await channelApi.cancelContext(channelId);
      toast(r.audit.ok === false ? "Nothing to stop — the audit already ended" : "Audit stopped; the previous context is kept");
      refresh();
    } catch (e) {
      toast(errorText(e, "Could not stop the audit"), "danger");
    } finally {
      setStopping(null);
    }
  }

  return (
    <ul className="divide-y divide-border rounded-md bg-surface ring-surface">
      {daily.map((d) => (
        <DailyParent key={d.id} d={d} runs={runs} items={items} now={now} onChanged={refresh} />
      ))}
      {batches.map((b) => {
        const live = b.runs.filter((r) => r.run_id && LIVE_RUN.has(runs[r.run_id]?.status ?? r.status)).length;
        const done = b.runs.filter((r) => r.run_id && ["done", "partially_completed", "completed"].includes(runs[r.run_id]?.status ?? "")).length;
        const ideas = b.runs.reduce((n, r) => n + (r.run_id ? runs[r.run_id]?.ideas ?? 0 : 0), 0);
        return (
          <li key={b.id} className="flex flex-col gap-1 px-3 py-2.5">
            <div className="flex items-start gap-2">
              <span className="mt-1.5">
                <LiveDot tone={live ? "accent" : "muted"} label={live ? "running" : "finished"} />
              </span>
              <div className="min-w-0 flex-1">
                <Link href={`/channels/${b.channel_id}#research`} className="block truncate text-sm font-medium hover:underline">
                  {b.again ? "Research again" : b.scope === "all" ? "Research all" : "Research selected"}
                </Link>
                <span className="block truncate text-xs text-muted">
                  {[b.channel_name, `${b.runs.length} topic${b.runs.length === 1 ? "" : "s"}`, relativeTime(b.at, now)].filter(Boolean).join(" · ")}
                </span>
              </div>
              {!live ? (
                <button type="button" className={`${BTN} text-muted`} onClick={() => forgetBatch(b.id)}>
                  Dismiss
                </button>
              ) : null}
            </div>
            <p className="pl-[14px] text-xs text-muted">
              <span className="text-text">Next:</span>{" "}
              {live
                ? `${live} running, ${done} done`
                : ideas
                  ? `Review ${ideas} new idea${ideas === 1 ? "" : "s"}`
                  : `${done} done — no new idea saved`}
            </p>
            <ul className="flex flex-col border-l border-border pl-1">
              {b.runs.map((r) => (
                <ChildRow
                  key={`${r.interest_id}:${r.run_id ?? ""}`}
                  child={{
                    key: r.interest_id,
                    label: r.label,
                    runId: r.run_id,
                    status: r.run_id ? r.status : "not_started",
                    reason: r.reason ?? (r.duplicate ? "already researching or researched today" : null),
                  }}
                  run={r.run_id ? runs[r.run_id] : undefined}
                  item={r.run_id ? items.get(r.run_id) : undefined}
                  onChanged={refresh}
                />
              ))}
            </ul>
          </li>
        );
      })}
      {audits.map((a) => (
        <li key={`audit:${a.channel_id}`} className="flex flex-col gap-1.5 px-3 py-2.5">
          <div className="flex items-start gap-2">
            <span className="mt-1.5">
              <LiveDot tone="accent" label="running" />
            </span>
            <div className="min-w-0 flex-1">
              <Link href={`/channels/${a.channel_id}#strategy`} className="block truncate text-sm font-medium hover:underline">
                Channel audit
              </Link>
              <span className="block truncate text-xs text-muted">
                {[a.channel_name, a.audit.state, a.audit.stage].filter(Boolean).join(" · ")}
              </span>
            </div>
          </div>
          <div className="flex flex-wrap gap-1 pl-[10px]">
            <button
              type="button"
              className={`${BTN} text-danger`}
              disabled={stopping === a.channel_id || !!a.audit.cancel_requested}
              onClick={() => void stopAudit(a.channel_id)}
            >
              {stopping === a.channel_id || a.audit.cancel_requested ? "Stopping…" : "Cancel"}
            </button>
            {a.audit.model_job_id ? (
              <button
                type="button"
                className={`${BTN} text-accent`}
                aria-expanded={watching === a.channel_id}
                onClick={() => setWatching((w) => (w === a.channel_id ? null : a.channel_id))}
              >
                {watching === a.channel_id ? "Hide AI output" : "Watch the AI write"}
              </button>
            ) : (
              <span className="px-2 py-1 text-[11px] text-muted">model call not started yet</span>
            )}
          </div>
          {watching === a.channel_id && a.audit.model_job_id ? <LiveOutput jobId={a.audit.model_job_id} compact /> : null}
        </li>
      ))}
    </ul>
  );
}
