"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  DAILY_ACTIVE,
  ago,
  channelApi,
  errorText,
  type ChannelRun,
  type DailyReport,
  type DailySettings,
  type DailyStatus,
  type DailyVerdict,
} from "@/lib/channel-api";
import { Badge, Button, Notice, Select, Skeleton, useToast } from "./ui";
import { LiveDot, Section } from "./work";
import { RunControls, LIVE_RUN } from "./run-controls";

const POLL_MS = 4_000;

const STEPS: { id: string; label: string; stages: string[] }[] = [
  { id: "context", label: "Channel context", stages: ["context", "await_context"] },
  { id: "interests", label: "Audit topics", stages: ["interests"] },
  { id: "research", label: "Research", stages: ["research"] },
  { id: "select", label: "Select", stages: ["select", "opportunities"] },
  { id: "report", label: "Report", stages: ["report", "finished"] },
];

const STATE_TONE: Record<string, "accent" | "success" | "needs" | "danger" | "muted"> = {
  queued: "muted",
  running: "accent",
  waiting: "needs",
  done: "success",
  partial: "needs",
  failed: "danger",
  cancelled: "muted",
};
const STATE_LABEL: Record<string, string> = {
  queued: "queued",
  running: "running",
  waiting: "waiting",
  done: "done",
  partial: "partial",
  failed: "failed",
  cancelled: "cancelled",
};
const VERDICT: Record<string, { label: string; tone: "accent" | "success" | "muted" }> = {
  research: { label: "research today", tone: "accent" },
  reuse: { label: "reuse today's run", tone: "success" },
  skip: { label: "skip", tone: "muted" },
};
const SLOT_LABEL: Record<string, string> = {
  pending: "waiting for a slot",
  reused: "reused",
  running: "running",
  waiting: "waiting for your computer",
  skipped: "skipped",
  not_started: "not started",
  cancelled_at_deadline: "stopped at the deadline",
  partially_completed: "partially completed",
  budget_exhausted: "budget exhausted",
};

function hour(h: number | null | undefined): string {
  return h == null ? "—" : `${String(h).padStart(2, "0")}:00`;
}

function timeZones(): string[] {
  try {
    const fn = (Intl as unknown as { supportedValuesOf?: (k: string) => string[] }).supportedValuesOf;
    const zones = fn ? fn("timeZone") : [];
    return zones.length ? (zones.includes("UTC") ? zones : ["UTC", ...zones]) : ["UTC"];
  } catch {
    return ["UTC"];
  }
}

function Countdown({ deadline }: { deadline: string | null }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  if (!deadline) return null;
  const left = Math.round((Date.parse(deadline) - now) / 1000);
  if (Number.isNaN(left)) return null;
  if (left <= 0) return <span className="font-mono text-[11px] text-needs">deadline reached</span>;
  return (
    <span className="font-mono text-[11px] tabular-nums text-muted" title="Hard deadline of this pipeline">
      {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")} left
    </span>
  );
}

/* ------------------------------------------------------------ the report */

function Steps({ report }: { report: DailyReport }) {
  const final = !DAILY_ACTIVE.has(report.state);
  const at = STEPS.findIndex((s) => s.stages.includes(report.stage ?? ""));
  return (
    <ol className="flex flex-wrap items-center gap-x-1 gap-y-1 text-[11px]" aria-label="Pipeline stages">
      {STEPS.map((s, i) => {
        const done = (final && report.state !== "failed" && report.state !== "cancelled") || (at >= 0 && i < at);
        const current = !final && i === at;
        const stopped = final && !done && i === at;
        return (
          <li key={s.id} className="flex items-center gap-1">
            {i > 0 ? <span aria-hidden className="text-border">→</span> : null}
            <span
              className={`rounded-sm px-1.5 py-0.5 ${
                current
                  ? "bg-accent-soft font-medium text-accent"
                  : done
                    ? "text-success"
                    : stopped
                      ? "text-danger"
                      : "text-muted"
              }`}
              aria-current={current ? "step" : undefined}
            >
              {done ? "✓ " : current ? "● " : ""}
              {s.label}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

function Verdicts({ items }: { items: DailyVerdict[] }) {
  if (!items.length) return null;
  return (
    <section className="flex flex-col gap-1.5">
      <h4 className="folio">Topic audit</h4>
      <ul className="flex flex-col">
        {items.map((v) => {
          const meta = VERDICT[v.verdict] ?? { label: v.verdict, tone: "muted" as const };
          return (
            <li key={v.interest_id} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 border-t border-border py-1.5 text-xs first:border-t-0">
              <span className="font-medium text-text">{v.label}</span>
              <Badge tone={meta.tone}>{meta.label}</Badge>
              <span className="text-muted">{v.reason}</span>
              <span className="ml-auto font-mono text-[11px] text-muted">
                {[
                  v.ideas != null ? `${v.ideas} ideas` : null,
                  v.approved ? `${v.approved} approved` : null,
                  v.rejected ? `${v.rejected} rejected` : null,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export function DailyReportView({
  channelId,
  report,
  runs,
  onChanged,
}: {
  channelId: string;
  report: DailyReport;
  /** The channel's recent runs: the live state of each child topic run. */
  runs: ChannelRun[] | null;
  onChanged: () => void;
}) {
  const toast = useToast();
  const active = DAILY_ACTIVE.has(report.state);
  const out = report.report || {};
  const slots = (active ? report.progress?.runs : out.runs ?? report.progress?.runs) ?? [];
  const verdicts = (out.interests ?? report.progress?.interests) ?? [];
  const ideas = out.ideas ?? [];
  const byId = useMemo(() => new Map((runs ?? []).map((r) => [r.id, r])), [runs]);
  const audit = out.context ?? report.progress?.audit ?? null;
  const finished = !active && (report.state === "done" || report.state === "partial");

  async function again(interestId: string) {
    const res = await channelApi.researchBatch(channelId, { interest_ids: [interestId], again: true });
    const started = res.runs.filter((r) => r.run_id && !r.duplicate).length;
    toast(started ? "Researching again" : res.runs[0]?.reason || "Nothing new was started", started ? "success" : undefined);
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={STATE_TONE[report.state] ?? "muted"}>{STATE_LABEL[report.state] ?? report.state}</Badge>
        <span className="text-xs text-muted">
          {report.trigger === "scheduled" ? "Scheduled" : "Started by you"} · {report.report_date ?? ""}{" "}
          {ago(report.created_at) ? `· ${ago(report.created_at)}` : ""}
          {out.elapsed_seconds != null ? ` · took ${Math.round(out.elapsed_seconds / 60)} min` : ""}
        </span>
        {active ? <Countdown deadline={report.deadline_at} /> : null}
      </div>
      <Steps report={report} />
      {report.detail ? (
        <p className="flex items-center gap-2 text-sm" role="status">
          {active ? <LiveDot tone="accent" label="live" /> : null}
          {report.detail}
        </p>
      ) : null}
      {report.cancel_requested && active ? <p className="text-xs text-muted">Stopping…</p> : null}
      {report.error ? <Notice tone="warn">{report.error}</Notice> : null}
      {audit ? (
        <p className="text-xs text-muted">
          Channel context:{" "}
          {audit.reused
            ? "today's audit was reused"
            : audit.state === "done"
              ? `refreshed${audit.version ? ` (v${audit.version})` : ""}`
              : audit.state ?? "requested"}
          {audit.note ? ` — ${audit.note}` : ""}
        </p>
      ) : null}

      <Verdicts items={verdicts} />

      {slots.length ? (
        <section className="flex flex-col gap-1.5">
          <h4 className="folio">Topic runs</h4>
          <ul className="flex flex-col">
            {slots.map((slot) => {
              const run = slot.run_id ? byId.get(slot.run_id) : undefined;
              const status = run?.status ?? slot.status;
              const live = LIVE_RUN.has(status);
              const evidence = Number((run?.counters as Record<string, unknown> | undefined)?.evidence ?? NaN);
              const ideasN = run?.ideas_count ?? slot.ideas;
              return (
                <li key={slot.interest_id} className="flex flex-col gap-1 border-t border-border py-2 first:border-t-0">
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    {live ? <LiveDot tone="accent" label="running" /> : null}
                    <span className="font-medium">{slot.label}</span>
                    <Badge tone={live ? "accent" : status === "failed" ? "danger" : status === "done" ? "success" : "muted"}>
                      {SLOT_LABEL[status] ?? status.replace(/_/g, " ")}
                    </Badge>
                    <span className="ml-auto font-mono text-[11px] text-muted">
                      {[
                        live && run?.stage ? run.stage : null,
                        Number.isFinite(evidence) ? `${evidence} evidence` : null,
                        ideasN != null ? `${ideasN} ideas` : null,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  </div>
                  {slot.reason ? <p className="text-xs text-muted">{slot.reason}</p> : null}
                  {run?.detail && live ? <p className="text-xs text-muted">{run.detail}</p> : null}
                  {slot.run_id ? (
                    <RunControls
                      runId={slot.run_id}
                      status={status}
                      label={slot.label}
                      onChanged={onChanged}
                      onAgain={finished ? () => again(slot.interest_id) : undefined}
                    />
                  ) : null}
                </li>
              );
            })}
          </ul>
        </section>
      ) : null}

      {finished || ideas.length ? (
        <section className="flex flex-col gap-2">
          <h4 className="folio">Selected opportunities ({ideas.length})</h4>
          {ideas.length < 3 && finished ? (
            <Notice>
              Fewer than three qualified today: {ideas.length} of the ideas this pipeline&apos;s runs saved passed every
              quality gate. The report is not padded to three.
            </Notice>
          ) : null}
          {ideas.length ? (
            <ol className="flex flex-col gap-2">
              {ideas.map((idea, i) => (
                <li key={idea.idea_id} className="flex flex-col gap-1 rounded-md bg-surface-2/60 p-3">
                  <div className="flex flex-wrap items-baseline gap-2">
                    <span className="font-mono text-[11px] text-muted">{i + 1}</span>
                    <Link href={`/research/ideas/${idea.idea_id}`} className="text-sm font-semibold hover:text-accent">
                      {idea.title}
                    </Link>
                    {idea.verdict ? <Badge tone="success">{idea.verdict.toLowerCase()}</Badge> : null}
                  </div>
                  <p className="text-xs text-muted">
                    Why it was picked:{" "}
                    {[
                      idea.score != null ? `editorial score ${Math.round(idea.score * 10) / 10}` : null,
                      idea.verdict ? `verdict ${idea.verdict.toLowerCase()}` : null,
                      idea.evidence != null ? `${idea.evidence} evidence item${idea.evidence === 1 ? "" : "s"}` : null,
                      idea.interest ? `from “${idea.interest}”` : null,
                      "no failed quality gate, not a repeat",
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                  {idea.why_now ? <p className="text-xs">{idea.why_now}</p> : null}
                  {idea.angle ? <p className="text-xs text-muted">Angle: {idea.angle}</p> : null}
                </li>
              ))}
            </ol>
          ) : null}
        </section>
      ) : null}

      {out.notes?.length ? (
        <ul className="list-disc pl-5 text-xs text-muted">
          {out.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      ) : null}
      {out.dropped?.length ? (
        <details className="text-xs text-muted">
          <summary className="cursor-pointer">Not selected ({out.dropped.length})</summary>
          <ul className="mt-1 flex flex-col gap-0.5">
            {out.dropped.map((d, i) => (
              <li key={`${d.idea_id ?? i}`}>
                {d.idea_id ? (
                  <Link href={`/research/ideas/${d.idea_id}`} className="hover:text-accent">
                    {d.title}
                  </Link>
                ) : (
                  d.title
                )}{" "}
                — {d.reason}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </div>
  );
}

/* ---------------------------------------------------------- the settings */

function DailySettingsForm({
  channelId,
  settings,
  onSaved,
}: {
  channelId: string;
  settings: DailySettings;
  onSaved: (s: DailyStatus) => void;
}) {
  const toast = useToast();
  const [draft, setDraft] = useState<DailySettings>(settings);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const zones = useMemo(() => timeZones(), []);
  const browserZone = useMemo(() => {
    try {
      return Intl.DateTimeFormat().resolvedOptions().timeZone;
    } catch {
      return null;
    }
  }, []);
  useEffect(() => setDraft(settings), [settings]);

  const set = <K extends keyof DailySettings>(k: K, v: DailySettings[K]) => setDraft((d) => ({ ...d, [k]: v }));
  const hours = Array.from({ length: 24 }, (_, h) => h);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const res = await channelApi.saveDaily(channelId, {
        enabled: draft.enabled,
        run_hour: draft.run_hour,
        timezone: draft.timezone,
        quiet_start: draft.quiet_start,
        quiet_end: draft.quiet_end,
        max_interests: draft.max_interests,
        max_ideas: draft.max_ideas,
        deadline_minutes: draft.deadline_minutes,
        daily_run_budget: draft.daily_run_budget,
      });
      onSaved(res);
      toast(draft.enabled ? `Scheduled daily at ${hour(draft.run_hour)} ${draft.timezone}` : "Daily schedule saved (off)", "success");
    } catch (e) {
      setError(errorText(e, "Could not save the schedule"));
    } finally {
      setSaving(false);
    }
  }

  const label = "flex flex-col gap-1 text-xs text-muted";
  const sel = "!px-3 !py-2 !text-xs";
  return (
    <form onSubmit={save} className="flex flex-col gap-3">
      {settings.migrated === false ? (
        <Notice tone="warn">The daily-pipeline migration is not applied on this server; settings cannot be saved yet.</Notice>
      ) : null}
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={draft.enabled} onChange={(e) => set("enabled", e.target.checked)} className="h-4 w-4 accent-[var(--accent)]" />
        Run automatically every day
        <span className="text-xs text-muted">(off by default — nothing runs on a timer until you turn this on)</span>
      </label>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className={label}>
          Hour
          <Select className={sel} value={draft.run_hour} onChange={(e) => set("run_hour", Number(e.target.value))}>
            {hours.map((h) => (
              <option key={h} value={h}>
                {hour(h)}
              </option>
            ))}
          </Select>
        </label>
        <label className={`${label} sm:col-span-2`}>
          Time zone
          <Select className={sel} value={draft.timezone} onChange={(e) => set("timezone", e.target.value)}>
            {(zones.includes(draft.timezone) ? zones : [draft.timezone, ...zones]).map((z) => (
              <option key={z} value={z}>
                {z}
                {z === browserZone ? " (this browser)" : ""}
              </option>
            ))}
          </Select>
        </label>
        <label className={label}>
          Quiet hours from
          <Select
            className={sel}
            value={draft.quiet_start ?? ""}
            onChange={(e) => set("quiet_start", e.target.value === "" ? null : Number(e.target.value))}
          >
            <option value="">none</option>
            {hours.map((h) => (
              <option key={h} value={h}>
                {hour(h)}
              </option>
            ))}
          </Select>
        </label>
        <label className={label}>
          Quiet hours until
          <Select
            className={sel}
            value={draft.quiet_end ?? ""}
            onChange={(e) => set("quiet_end", e.target.value === "" ? null : Number(e.target.value))}
          >
            <option value="">none</option>
            {hours.map((h) => (
              <option key={h} value={h}>
                {hour(h)}
              </option>
            ))}
          </Select>
        </label>
        <label className={label}>
          Deadline (minutes)
          <Select className={sel} value={draft.deadline_minutes} onChange={(e) => set("deadline_minutes", Number(e.target.value))}>
            {[5, 10, 15, 20, 30, 45, 60].map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </Select>
        </label>
        <label className={label}>
          Topics per day
          <Select className={sel} value={draft.max_interests} onChange={(e) => set("max_interests", Number(e.target.value))}>
            {[1, 2, 3, 4, 5].map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </Select>
        </label>
        <label className={label}>
          Ideas in the report (at most)
          <Select className={sel} value={draft.max_ideas} onChange={(e) => set("max_ideas", Number(e.target.value))}>
            {[3, 4, 5].map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </Select>
        </label>
        <label className={label}>
          Topic runs per day (budget)
          <Select className={sel} value={draft.daily_run_budget} onChange={(e) => set("daily_run_budget", Number(e.target.value))}>
            {Array.from({ length: 13 }, (_, n) => n).map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </Select>
        </label>
      </div>
      <p className="text-xs text-muted">
        Quiet hours stop a scheduled pipeline from starting new topic runs; “Discover” started by you is not affected.
      </p>
      {error ? <Notice tone="warn">{error}</Notice> : null}
      <div>
        <Button size="sm" type="submit" disabled={saving || settings.migrated === false}>
          {saving ? "Saving…" : "Save schedule"}
        </Button>
      </div>
    </form>
  );
}

/* ------------------------------------------------------------ the panel */

/**
 * "Discover today's best ideas" for one channel: the daily pipeline (refresh
 * context → audit topics → research up to N topics in parallel → select the
 * best, never padded), its live report, earlier reports, and the opt-in
 * schedule. Every button calls the real `/me/channels/{id}/daily…` route.
 */
export function DailyPanel({
  channelId,
  runs,
  onChanged,
  compact = false,
  onOpenFull,
  onProgress,
}: {
  channelId: string;
  runs: ChannelRun[] | null;
  /** A pipeline started or finished: reload runs and ideas. */
  onChanged: () => void;
  /** A child topic run started or changed state: reload the run list only. */
  onProgress?: () => void;
  /** Overview: the button, the state and the picks only. */
  compact?: boolean;
  onOpenFull?: () => void;
}) {
  const toast = useToast();
  const [data, setData] = useState<DailyStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [pick, setPick] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const wasActive = useRef<string | null>(null);
  const slotSig = useRef("");

  const load = useCallback(async () => {
    try {
      const next = await channelApi.daily(channelId);
      setData(next);
      setError(null);
      const activeId = next.active?.id ?? null;
      const sig = (next.active?.progress?.runs ?? []).map((r) => `${r.run_id}:${r.status}`).join("|");
      if (sig !== slotSig.current) {
        slotSig.current = sig;
        if (sig) onProgress?.();
      }
      if (wasActive.current && !activeId) {
        const done = next.reports.find((r) => r.id === wasActive.current);
        if (done) {
          const n = done.report?.ideas?.length ?? 0;
          toast(
            done.state === "cancelled"
              ? "Daily discovery stopped"
              : done.state === "failed"
                ? "Daily discovery failed"
                : `Daily discovery finished — ${n} opportunit${n === 1 ? "y" : "ies"}${n < 3 ? " (fewer than three qualified)" : ""}`,
            done.state === "failed" ? "danger" : n ? "success" : undefined,
          );
        }
        onChanged();
      }
      wasActive.current = activeId;
      return !!activeId;
    } catch (e) {
      setError(errorText(e, "Could not load the daily pipeline"));
      return false;
    }
  }, [channelId, onChanged, onProgress, toast]);

  // One poll loop: every 4 s while a pipeline is active, restarted by `kick`
  // after an action so a just-started pipeline is followed at once.
  const [kick, setKick] = useState(0);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const tick = async () => {
      const active = await load();
      if (!stopped && active) timer = setTimeout(tick, document.hidden ? POLL_MS * 4 : POLL_MS);
    };
    void tick();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [load, kick]);

  async function discover() {
    setStarting(true);
    setError(null);
    try {
      const res = await channelApi.runDaily(channelId);
      toast(
        res.report.already_running
          ? "Today's discovery is already running"
          : res.waiting_for_worker
            ? "Discovery queued — it starts when your computer is online"
            : "Discovering today's best ideas",
        res.report.already_running ? undefined : "success",
      );
      setPick(null);
      setKick((k) => k + 1);
      onProgress?.();
    } catch (e) {
      setError(errorText(e, "Could not start today's discovery"));
    } finally {
      setStarting(false);
    }
  }

  async function stop(report: DailyReport) {
    setStopping(true);
    try {
      const res = await channelApi.cancelDaily(channelId, report.id);
      toast(res.report?.ok === false ? "Nothing to stop — it already finished" : "Stopping — finished ideas are kept");
      setKick((k) => k + 1);
      onChanged();
    } catch (e) {
      toast(errorText(e, "Could not stop the pipeline"), "danger");
    } finally {
      setStopping(false);
    }
  }

  const active = data?.active ?? null;
  const shown = (pick ? data?.reports.find((r) => r.id === pick) : null) ?? active ?? data?.reports[0] ?? null;
  const s = data?.settings;
  const schedule = s
    ? s.enabled
      ? `Runs daily at ${hour(s.run_hour)} ${s.timezone}${s.quiet_start != null && s.quiet_end != null ? ` · quiet ${hour(s.quiet_start)}–${hour(s.quiet_end)}` : ""}`
      : "Schedule off — runs only when you press Discover"
    : null;

  const header = (
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="flex min-w-0 flex-col gap-1">
        <h2 className="flex items-center gap-2 text-base font-semibold">
          {active ? <LiveDot tone="accent" label="running" /> : null}
          Today&apos;s best ideas
        </h2>
        <p className="text-xs text-muted">
          Refreshes the channel context, audits your topics, researches up to {s?.max_interests ?? 3} of them (
          {data?.limits.parallel ?? 1} at a time) under a {s?.deadline_minutes ?? 15}-minute deadline, then keeps only
          ideas that pass every gate — at most {s?.max_ideas ?? 5}, never padded.
        </p>
        {schedule ? <p className="text-xs text-muted">{schedule}{data?.schedule && s?.enabled ? ` · ${data.schedule.reason}` : ""}</p> : null}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {active ? (
          <Button size="sm" variant="outline" onClick={() => void stop(active)} disabled={stopping || active.cancel_requested}>
            {stopping || active.cancel_requested ? "Stopping…" : "Stop"}
          </Button>
        ) : null}
        <Button size="sm" onClick={() => void discover()} disabled={starting || !!active || !data}>
          {active ? "Discovering…" : starting ? "Starting…" : "Discover today's best ideas"}
        </Button>
      </div>
    </div>
  );

  if (compact) {
    const ideas = shown && !DAILY_ACTIVE.has(shown.state) ? shown.report?.ideas ?? [] : [];
    return (
      <div className="rounded-md bg-surface ring-surface flex flex-col gap-3 p-5">
        {header}
        {error ? <Notice tone="warn">{error}</Notice> : null}
        {!data && !error ? <Skeleton className="h-10" /> : null}
        {shown ? (
          <div className="flex flex-col gap-2 border-t border-border pt-3">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <Badge tone={STATE_TONE[shown.state] ?? "muted"}>{STATE_LABEL[shown.state] ?? shown.state}</Badge>
              <span className="text-muted">
                {shown.detail ?? ""} {ago(shown.created_at) ? `· ${ago(shown.created_at)}` : ""}
              </span>
              {onOpenFull ? (
                <button type="button" className="ml-auto text-accent hover:underline" onClick={onOpenFull}>
                  Open the report
                </button>
              ) : null}
            </div>
            {DAILY_ACTIVE.has(shown.state) ? <Steps report={shown} /> : null}
            {ideas.length ? (
              <ol className="flex flex-col gap-1">
                {ideas.slice(0, 3).map((i) => (
                  <li key={i.idea_id} className="truncate text-sm">
                    <Link href={`/research/ideas/${i.idea_id}`} className="hover:text-accent">
                      {i.title}
                    </Link>
                  </li>
                ))}
              </ol>
            ) : !DAILY_ACTIVE.has(shown.state) && (shown.state === "done" || shown.state === "partial") ? (
              <p className="text-xs text-muted">No idea qualified in this report. The report is not padded.</p>
            ) : null}
          </div>
        ) : data ? (
          <p className="text-xs text-muted">No daily report yet for this channel.</p>
        ) : null}
      </div>
    );
  }

  return (
    <Section title="Daily discovery" live={!!active}>
      <div className="rounded-md bg-surface ring-surface flex flex-col gap-4 p-5">
        {header}
        {error ? <Notice tone="warn">{error}</Notice> : null}
        {!data && !error ? <Skeleton className="h-24" /> : null}
        {data && data.reports.length > 1 ? (
          <div className="flex flex-wrap items-center gap-1.5 text-xs" role="group" aria-label="Daily reports">
            <span className="text-muted">Reports:</span>
            {data.reports.map((r) => (
              <button
                key={r.id}
                type="button"
                aria-pressed={shown?.id === r.id}
                onClick={() => setPick(r.id)}
                className={`rounded-sm px-2 py-1 ${shown?.id === r.id ? "bg-accent-soft text-accent" : "bg-surface-2 text-muted hover:text-text"}`}
              >
                {r.report_date} · {r.trigger === "scheduled" ? "scheduled" : "manual"} · {STATE_LABEL[r.state] ?? r.state}
              </button>
            ))}
          </div>
        ) : null}
        {shown ? (
          <div className="border-t border-border pt-4">
            <DailyReportView channelId={channelId} report={shown} runs={runs} onChanged={() => { setKick((k) => k + 1); onChanged(); }} />
          </div>
        ) : data ? (
          <p className="text-sm text-muted">No daily report yet. Press Discover to run the pipeline now.</p>
        ) : null}
        {data ? (
          <div className="border-t border-border pt-3">
            <button
              type="button"
              className="text-sm text-accent hover:underline"
              aria-expanded={settingsOpen}
              onClick={() => setSettingsOpen((v) => !v)}
            >
              {settingsOpen ? "Hide schedule settings" : "Schedule settings"}
            </button>
            {settingsOpen ? (
              <div className="pt-3">
                <DailySettingsForm channelId={channelId} settings={data.settings} onSaved={setData} />
              </div>
            ) : null}
          </div>
        ) : null}
      </div>
    </Section>
  );
}
