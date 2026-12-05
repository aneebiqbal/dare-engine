"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import {
  adminOpsApi,
  dashboardRequest,
  humanize,
  relativeTime,
  type AdminOps,
  type OpsAction,
  type OpsDevice,
  type OpsJob,
  type OpsRun,
} from "@/lib/dashboard-api";
import { Badge, Button, Skeleton, useToast } from "./ui";
import { LiveDot, Section, WorkHeader } from "./work";
import { EmptyRow, InlineError, Rows, useNow } from "./dashboard-sections";
import { Icon } from "./icons";
import { AdminPipelinesSection } from "./admin-pipelines";
import { ExecutionSummarySlot } from "./integration-slots";

const POLL_ACTIVE_MS = 10_000;
const POLL_IDLE_MS = 30_000;
const JOBS_SHOWN = 12;

type Tone = "muted" | "accent" | "needs" | "success" | "danger";

const JOB_STATE: Record<string, { label: string; tone: Tone }> = {
  queued: { label: "Queued", tone: "muted" },
  running: { label: "Running", tone: "accent" },
  failed: { label: "Failed", tone: "danger" },
};

const JOB_FLAG: Record<string, { label: string; tone: Tone; hint: string }> = {
  lease_expired: { label: "Lease expired", tone: "danger", hint: "Its worker stopped renewing the lease — the worker is gone." },
  silent: { label: "Silent", tone: "needs", hint: "No heartbeat or update for a while." },
  waiting_long: { label: "Waiting long", tone: "needs", hint: "Could have started a while ago and has not." },
  no_worker: { label: "No capable worker", tone: "needs", hint: "No online worker reports this capability." },
};

const RUN_STATE: Record<string, { label: string; tone: Tone }> = {
  running: { label: "Running", tone: "accent" },
  waiting: { label: "Waiting for worker", tone: "needs" },
  paused: { label: "Paused", tone: "muted" },
  failed: { label: "Failed", tone: "danger" },
  interrupted: { label: "Interrupted", tone: "needs" },
  budget_exhausted: { label: "Out of budget", tone: "needs" },
};

const KEY_TONE: Record<string, Tone> = {
  connected: "success",
  invalid: "danger",
  unreachable: "needs",
  untested: "muted",
};

const JOB_ORDER: Record<string, number> = { running: 1, queued: 2, failed: 3 };

/* ------------------------------------------------------------- primitives */

function Tile({
  label,
  value,
  hint,
  tone = "muted",
  href,
  className = "",
}: {
  label: string;
  value: ReactNode;
  hint?: string | null;
  tone?: Tone;
  href?: string;
  className?: string;
}) {
  const bar = {
    muted: "",
    accent: "signature",
    needs: "shadow-[inset_2px_0_0_var(--needs)]",
    success: "",
    danger: "shadow-[inset_2px_0_0_var(--danger)]",
  }[tone];
  const valueTone = tone === "danger" ? "text-danger" : tone === "needs" ? "text-needs" : "text-text";
  const body = (
    <div className={`flex h-full flex-col gap-1 rounded-md bg-surface px-4 py-3 ring-surface ${bar}`}>
      <span className="folio">{label}</span>
      <span className={`font-mono text-2xl font-semibold tabular-nums tracking-tight ${valueTone}`}>{value}</span>
      {hint && <span className="truncate text-xs text-muted">{hint}</span>}
    </div>
  );
  return href ? (
    <Link href={href} className={`block rounded-md transition hover:opacity-90 ${className}`}>
      {body}
    </Link>
  ) : (
    <div className={className}>{body}</div>
  );
}

/** Two-step button for actions that stop or redo work: click, then confirm. */
function ActionButton({
  action,
  busy,
  onRun,
  context,
}: {
  action: OpsAction;
  busy: boolean;
  onRun: (a: OpsAction) => void;
  context: string;
}) {
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!armed) return;
    const t = setTimeout(() => setArmed(false), 4000);
    return () => clearTimeout(t);
  }, [armed]);
  const destructive = action.id === "cancel";
  return (
    <Button
      variant={armed ? (destructive ? "danger" : "primary") : "outline"}
      size="sm"
      className="shrink-0 !px-2.5 !py-1 !text-xs"
      disabled={busy}
      aria-label={armed ? `Confirm: ${action.label.toLowerCase()} ${context}` : `${action.label} ${context}`}
      onClick={() => {
        if (!armed) {
          setArmed(true);
          return;
        }
        setArmed(false);
        onRun(action);
      }}
    >
      {busy ? "Working…" : armed ? `Confirm ${action.label.toLowerCase()}` : action.label}
    </Button>
  );
}

function Meta({ parts }: { parts: ReactNode[] }) {
  const shown = parts.filter((p) => p !== null && p !== undefined && p !== false && p !== "");
  if (shown.length === 0) return null;
  return (
    <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted">
      {shown.map((p, i) => (
        <span key={i} className="flex min-w-0 items-center gap-2">
          {i > 0 && (
            <span aria-hidden className="text-border">
              ·
            </span>
          )}
          <span className="min-w-0 truncate">{p}</span>
        </span>
      ))}
    </span>
  );
}

/* ------------------------------------------------------------------- rows */

function JobRow({
  job,
  now,
  busy,
  onRun,
}: {
  job: OpsJob;
  now: number;
  busy: Set<string>;
  onRun: (a: OpsAction, key: string, what: string) => void;
}) {
  const state = JOB_STATE[job.state] ?? { label: humanize(job.state), tone: "muted" as const };
  const label = humanize(job.kind.toLowerCase());
  return (
    <li className="flex flex-col gap-1.5 px-4 py-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <LiveDot
          tone={state.tone === "accent" ? "accent" : state.tone === "danger" ? "danger" : "muted"}
          label={state.label}
        />
        <span className="min-w-0 flex-1 truncate text-sm font-medium">
          {label}
          {job.stage && <span className="font-normal text-muted"> — {humanize(job.stage)}</span>}
        </span>
        <Badge tone={state.tone} className="shrink-0 self-center">
          {state.label}
        </Badge>
        {job.actions.map((a) => (
          <ActionButton
            key={a.id}
            action={a}
            busy={busy.has(`job:${job.id}:${a.id}`)}
            context={`${label} job`}
            onRun={(x) => onRun(x, `job:${job.id}:${a.id}`, `${label} job`)}
          />
        ))}
      </div>
      {job.flags.length > 0 && (
        <div className="flex flex-wrap gap-1.5 pl-[18px]">
          {job.flags.map((f) => {
            const meta = JOB_FLAG[f] ?? { label: humanize(f), tone: "needs" as const, hint: "" };
            return (
              <Badge key={f} tone={meta.tone} title={meta.hint}>
                {meta.label}
              </Badge>
            );
          })}
        </div>
      )}
      <div className="pl-[18px]">
        <Meta
          parts={[
            job.owner ? (job.mine ? "yours" : job.owner) : null,
            job.device ? `on ${job.device}` : null,
            job.capability ? humanize(job.capability).toLowerCase() : null,
            job.attempts ? `attempt ${job.attempts}` : null,
            job.state === "queued"
              ? `queued ${relativeTime(job.created_at, now) ?? ""}`
              : `updated ${relativeTime(job.updated_at, now) ?? "—"}`,
            job.state === "running" && job.lease_expires_at
              ? `lease ${Date.parse(job.lease_expires_at) < now ? "expired" : "ends"} ${relativeTime(job.lease_expires_at, now) ?? ""}`
              : null,
            <span key="id" className="font-mono">
              {job.id.slice(0, 8)}
            </span>,
          ]}
        />
        {job.error && <p className="mt-1 break-words text-xs text-danger">{job.error}</p>}
      </div>
    </li>
  );
}

function RunRow({
  run,
  now,
  busy,
  onRun,
}: {
  run: OpsRun;
  now: number;
  busy: Set<string>;
  onRun: (a: OpsAction, key: string, what: string) => void;
}) {
  const state = RUN_STATE[run.status] ?? { label: humanize(run.status), tone: "muted" as const };
  const title = run.channel ?? "Research run";
  const head = (
    <span className="block truncate text-sm font-medium">
      {title}
      {run.stage && <span className="font-normal text-muted"> — {humanize(run.stage)}</span>}
    </span>
  );
  const resumable = ["paused", "failed", "interrupted", "budget_exhausted"].includes(run.status);
  return (
    <li className="flex flex-col gap-1.5 px-4 py-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <LiveDot
          tone={run.status === "running" ? "accent" : state.tone === "danger" ? "danger" : "muted"}
          label={state.label}
        />
        <div className="min-w-0 flex-1">
          {run.href ? (
            <Link href={run.href} className="block hover:underline">
              {head}
            </Link>
          ) : (
            head
          )}
        </div>
        <Badge tone={state.tone} className="shrink-0 self-center">
          {state.label}
        </Badge>
        {run.flags.includes("lease_expired") && (
          <Badge tone="danger" className="shrink-0 self-center" title="The research job lost its worker.">
            Lease expired
          </Badge>
        )}
        {run.actions.map((a) => (
          <ActionButton
            key={a.id}
            action={a}
            busy={busy.has(`run:${run.id}:${a.id}`)}
            context={`research on ${title}`}
            onRun={(x) => onRun(x, `run:${run.id}:${a.id}`, `research on ${title}`)}
          />
        ))}
      </div>
      <div className="pl-[18px]">
        <Meta
          parts={[
            run.owner ? (run.mine ? "yours" : run.owner) : null,
            run.mode ? `${run.mode} mode` : null,
            `started ${relativeTime(run.created_at, now) ?? "—"}`,
            run.finished_at ? `stopped ${relativeTime(run.finished_at, now)}` : null,
            run.ideas > 0 ? `${run.ideas} ${run.ideas === 1 ? "idea" : "ideas"} saved` : null,
          ]}
        />
        {(run.error || run.detail) && (
          <p className={`mt-1 break-words text-xs ${run.error ? "text-danger" : "text-muted"}`}>{run.error ?? run.detail}</p>
        )}
        {resumable && !run.mine && (
          <p className="mt-1 text-xs text-muted">
            Only its owner can resume it — resuming runs the work on the resumer&apos;s computer.
          </p>
        )}
      </div>
    </li>
  );
}

function DeviceRow({ d, now }: { d: OpsDevice; now: number }) {
  const online = d.status === "online";
  const seen = relativeTime(d.last_seen_at, now);
  return (
    <li className="flex flex-col gap-1 px-4 py-3">
      <div className="flex items-center gap-3">
        <LiveDot tone={online ? (d.job ? "accent" : "success") : "muted"} label={humanize(d.status)} />
        <span className="min-w-0 flex-1 truncate text-sm font-medium">{d.name}</span>
        <Badge tone={online ? (d.job ? "accent" : "success") : "muted"} className="shrink-0 self-center">
          {online ? (d.job ? "Busy" : "Online") : humanize(d.status)}
        </Badge>
      </div>
      <div className="flex flex-col gap-0.5 pl-[18px] text-xs text-muted">
        <Meta
          parts={[
            d.owner,
            seen ? `heartbeat ${seen}` : "no heartbeat yet",
            d.shared ? "shared" : null,
            d.client_version ? `client ${d.client_version}` : null,
          ]}
        />
        {d.job && (
          <span className="truncate text-text">
            Running {d.job.kind ? humanize(d.job.kind).toLowerCase() : "a job"}
            {d.job.model && (
              <>
                {" "}
                with <span className="font-mono">{d.job.model}</span>
              </>
            )}
            {d.job.since && <span className="text-muted"> · {relativeTime(d.job.since, now)}</span>}
          </span>
        )}
        {online && (d.models.length > 0 || d.default_model) && (
          <span className="truncate">
            Models: <span className="font-mono">{(d.default_model ? [d.default_model] : d.models).slice(0, 2).join(", ")}</span>
            {d.models.length > 2 && ` +${d.models.length - 2} more`}
            {d.loaded.length > 0 && ` · ${d.loaded.length} loaded`}
          </span>
        )}
        {online && d.ollama_reachable === false && <span className="text-needs">Ollama not reachable on this device</span>}
        {online && d.memory && (
          <span>
            Memory {d.memory.used_gb} of {d.memory.total_gb} GB used
          </span>
        )}
      </div>
    </li>
  );
}

function Meter({ used, cap, label }: { used: number; cap: number; label: string }) {
  const pct = cap > 0 ? Math.min(100, (used / cap) * 100) : 0;
  const tone = pct >= 100 ? "bg-danger" : pct >= 80 ? "bg-needs" : "bg-accent";
  return (
    <div
      className="h-1 w-full overflow-hidden rounded-full bg-surface-2"
      role="meter"
      aria-label={label}
      aria-valuenow={used}
      aria-valuemin={0}
      aria-valuemax={cap}
    >
      <div className={`h-full ${tone}`} style={{ width: `${pct}%` }} />
    </div>
  );
}

/* ------------------------------------------------------------------- page */

/**
 * The admin operations dashboard: organization health at a glance, from one
 * `GET /admin/operations`. Polls every 10 s while work is live, 30 s idle,
 * and not at all while the tab is hidden. Every row action is the endpoint the
 * server listed for that row; rows without a safe action show none.
 */
type AdminCompleted = {
  runs: { id: string; channel_id: string | null; channel_name: string | null; topic: string | null; status: string; ideas: number; finished_at: string | null }[];
  counts: { runs: number; ideas: number; scripts: number; daily: number | null };
};

/** What finished across the product in the last 24 h (`GET /admin/ui/completed`). */
function AdminCompletedPanel({ now, tick }: { now: number; tick: number }) {
  const [data, setData] = useState<AdminCompleted | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    dashboardRequest<AdminCompleted>("GET", "/admin/ui/completed")
      .then((d) => live && (setData(d), setError(null)))
      .catch((e) => live && setError(e instanceof Error ? e.message : "unavailable"));
    return () => {
      live = false;
    };
  }, [tick]);
  return (
    <Section title="What has completed" count={data?.counts.runs || undefined}>
      {error ? (
        <EmptyRow>Completions did not load: {error}</EmptyRow>
      ) : !data ? (
        <Skeleton className="h-24" />
      ) : (
        <div className="flex flex-col gap-3 rounded-md bg-surface px-4 py-3 ring-surface">
          <Meta
            parts={[
              `${data.counts.runs} research run${data.counts.runs === 1 ? "" : "s"}`,
              `${data.counts.ideas} new idea${data.counts.ideas === 1 ? "" : "s"}`,
              `${data.counts.scripts} script${data.counts.scripts === 1 ? "" : "s"} ready`,
              data.counts.daily != null ? `${data.counts.daily} daily discover${data.counts.daily === 1 ? "y" : "ies"}` : null,
              "last 24 h",
            ]}
          />
          {data.runs.length === 0 ? (
            <p className="text-sm text-muted">Nothing finished in the last 24 hours.</p>
          ) : (
            <ul className="flex flex-col divide-y divide-border">
              {data.runs.slice(0, 6).map((r) => (
                <li key={r.id} className="flex items-start gap-2 py-1.5 text-sm">
                  <span aria-hidden className="mt-0.5 text-success">
                    <Icon name="check" size={12} />
                  </span>
                  <div className="flex min-w-0 flex-1 flex-col">
                    {r.channel_id ? (
                      <Link href={`/channels/${r.channel_id}#research`} className="truncate hover:text-accent">
                        {r.topic || "Channel research"}
                      </Link>
                    ) : (
                      <span className="truncate">{r.topic || "Research"}</span>
                    )}
                    <span className="font-mono text-[11px] text-muted">
                      {[r.channel_name, `${r.ideas} idea${r.ideas === 1 ? "" : "s"}`, relativeTime(r.finished_at, now)].filter(Boolean).join(" · ")}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Section>
  );
}

/** The next things an operator should do, from the state on screen. */
function adminNextSteps(d: AdminOps): { id: string; title: string; detail: string | null; href: string; label: string }[] {
  const out: { id: string; title: string; detail: string | null; href: string; label: string }[] = [];
  if (d.workers.online === 0) {
    out.push({ id: "pair", title: "Bring a worker online", detail: "Local AI work waits until a computer is connected.", href: "/admin/local-workers", label: "Workers" });
  }
  if (d.jobs.stuck) {
    out.push({ id: "stuck", title: `Unstick ${d.jobs.stuck} job${d.jobs.stuck === 1 ? "" : "s"}`, detail: "Requeue jobs whose worker is gone; cancel ones nobody can run.", href: "/admin/jobs", label: "Job queue" });
  }
  const badKeys = d.integrations.keys.filter((k) => k.configured && (k.status === "invalid" || k.status === "unreachable"));
  if (badKeys.length) {
    out.push({ id: "keys", title: `Fix ${badKeys.length} provider key${badKeys.length === 1 ? "" : "s"}`, detail: badKeys.map((k) => k.label).join(", "), href: "/admin/setup", label: "Keys" });
  }
  if (d.research.failed.length) {
    out.push({ id: "runs", title: "Review stopped research", detail: `${d.research.failed.length} run${d.research.failed.length === 1 ? "" : "s"} grouped by cause under What needs you.`, href: "#research-runs", label: "Research runs" });
  }
  return out.slice(0, 4);
}

export function AdminOperations() {
  const toast = useToast();
  const [data, setData] = useState<AdminOps | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [busy, setBusy] = useState<Set<string>>(new Set());
  const [showAllJobs, setShowAllJobs] = useState(false);
  const dataRef = useRef<AdminOps | null>(null);
  const inFlight = useRef(false);
  const kick = useRef<() => void>(() => {});
  const now = useNow(true, 15_000);
  const [completedTick, setCompletedTick] = useState(0);

  const load = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    try {
      const next = await adminOpsApi.load();
      dataRef.current = next;
      setData(next);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load operations");
    } finally {
      inFlight.current = false;
    }
  }, []);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const schedule = () => {
      clearTimeout(timer);
      if (stopped || document.hidden) return;
      const d = dataRef.current;
      const live = !!d && (d.jobs.running > 0 || d.jobs.queued > 0 || d.research.active.length > 0);
      timer = setTimeout(tick, live ? POLL_ACTIVE_MS : POLL_IDLE_MS);
    };
    const tick = async () => {
      await load();
      schedule();
    };
    kick.current = () => {
      clearTimeout(timer);
      void tick();
    };
    const onVisibility = () => {
      if (document.hidden) clearTimeout(timer);
      else kick.current();
    };
    document.addEventListener("visibilitychange", onVisibility);
    void tick();
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [load]);

  const refresh = async () => {
    setRefreshing(true);
    await load();
    setCompletedTick((n) => n + 1);
    setRefreshing(false);
  };

  const run = async (action: OpsAction, key: string, what: string) => {
    setBusy((prev) => new Set(prev).add(key));
    try {
      const res = await adminOpsApi.act(action);
      if (res && res.ok === false) {
        toast(`Nothing changed — ${what} is already ${humanize(String(res.status ?? "finished")).toLowerCase()}`);
      } else if (res && res.duplicate === true) {
        toast(`${what} is already running`);
      } else {
        const done =
          action.id === "cancel" ? "Cancelling" : action.id === "requeue" ? "Requeued" : action.id === "resume" ? "Resumed" : "Done";
        toast(`${done}: ${what}`, "success");
      }
    } catch (e) {
      toast(e instanceof Error ? `Could not ${action.label.toLowerCase()} ${what}: ${e.message}` : "Action failed", "danger");
    } finally {
      setBusy((prev) => {
        const next = new Set(prev);
        next.delete(key);
        return next;
      });
      kick.current();
    }
  };

  const d = data;
  const jobs = d
    ? [...d.jobs.items].sort(
        (a, b) =>
          Number(b.flags.length > 0) - Number(a.flags.length > 0) ||
          (JOB_ORDER[a.state] ?? 9) - (JOB_ORDER[b.state] ?? 9),
      )
    : [];
  const shownJobs = showAllJobs ? jobs : jobs.slice(0, JOBS_SHOWN);
  const keys = d?.integrations.keys ?? [];
  const configuredKeys = keys.filter((k) => k.configured);
  const missingKeys = keys.filter((k) => !k.configured);
  const sc = d?.budgets.socialcrawl;
  const updated = relativeTime(d?.generated_at, now);
  const live = !!d && (d.jobs.running > 0 || d.research.active.some((r) => r.status === "running"));
  const blockers = d?.issues.filter((i) => i.severity === "blocker").length ?? 0;

  return (
    <div className="flex flex-col gap-8" data-tour="admin-overview">
      <WorkHeader
        eyebrow="Admin"
        title="Operations"
        status={live ? "running" : blockers ? "needs" : d ? "idle" : undefined}
        actions={
          <div className="flex items-center gap-3">
            {updated && (
              <span className="text-xs text-muted" aria-live="polite">
                Updated {updated}
              </span>
            )}
            <Button variant="outline" size="sm" onClick={() => void refresh()} disabled={refreshing}>
              {refreshing ? "Refreshing…" : "Refresh"}
            </Button>
          </div>
        }
      />

      {error && (
        <InlineError
          message={d ? `Could not refresh (${error}). Showing the last known state.` : `Operations did not load: ${error}`}
          onRetry={() => void refresh()}
        />
      )}

      {!d && !error ? (
        <div className="flex flex-col gap-3" role="status" aria-busy="true" aria-label="Loading operations">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton key={i} className="h-20" />
            ))}
          </div>
          <Skeleton className="h-32" />
          <Skeleton className="h-64" />
        </div>
      ) : d ? (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
            <Tile
              label="Workers online"
              value={`${d.workers.online}/${d.workers.total}`}
              hint={d.workers.online === 0 ? "Local AI cannot run" : `${d.workers.devices.filter((x) => x.job).length} busy`}
              tone={d.workers.online === 0 ? "danger" : "success"}
              href="/admin/local-workers"
              className="col-span-2"
            />
            <Tile
              label="Queue"
              value={d.jobs.queued + d.jobs.running}
              hint={`${d.jobs.running} running · ${d.jobs.queued} queued`}
              tone={d.jobs.running > 0 ? "accent" : "muted"}
              href="/admin/jobs"
            />
            <Tile
              label="Stuck"
              value={d.jobs.stuck}
              hint={d.jobs.stuck ? "Expired, silent or unservable" : "Nothing stuck"}
              tone={d.jobs.stuck ? "needs" : "muted"}
            />
            <Tile
              label={`Failed ${d.thresholds.failed_window_hours ?? 24} h`}
              value={d.jobs.failed_recent}
              hint={d.research.failed.length ? `+ ${d.research.failed.length} research ${d.research.failed.length === 1 ? "run" : "runs"} stopped` : "Jobs"}
              tone={d.jobs.failed_recent ? "danger" : "muted"}
            />
            <Tile
              label="Research live"
              value={d.research.active.length}
              hint={
                d.research.active.length
                  ? `${d.research.active.filter((r) => r.status === "running").length} running`
                  : "No run in progress"
              }
              tone={d.research.active.length ? "accent" : "muted"}
            />
          </div>

          <div className="grid items-start gap-8 xl:grid-cols-2">
            <Section title="What is running" live={live}>
              <ExecutionSummarySlot
                compact
                fallback={
                  <div className="rounded-md bg-surface px-4 py-3 text-sm ring-surface">
                    <Meta
                      parts={[
                        `${d.jobs.running} job${d.jobs.running === 1 ? "" : "s"} running`,
                        `${d.jobs.queued} queued`,
                        `${d.research.active.length} research run${d.research.active.length === 1 ? "" : "s"} live`,
                        `${d.workers.online}/${d.workers.total} workers online`,
                      ]}
                    />
                  </div>
                }
              />
            </Section>
            {d.issues.length > 0 ? (
              <Section title="What needs you" count={d.issues.length}>
                <Rows>
                  {d.issues.map((i) => {
                    const body = (
                      <div className="flex items-center gap-3 px-4 py-2.5">
                        <Badge tone={i.severity === "blocker" ? "danger" : "needs"} className="shrink-0 self-center">
                          {i.severity === "blocker" ? "Blocker" : "Warning"}
                        </Badge>
                        <div className="min-w-0 flex-1">
                          <span className="block text-sm font-medium">{i.title}</span>
                          {i.detail && <span className="block break-words text-xs text-muted">{i.detail}</span>}
                        </div>
                        {i.href && <Icon name="arrow" className="shrink-0 text-muted" aria-hidden />}
                      </div>
                    );
                    return (
                      <li key={i.id}>
                        {i.href ? (
                          <Link href={i.href} className="block transition hover:bg-surface-2/60">
                            {body}
                          </Link>
                        ) : (
                          body
                        )}
                      </li>
                    );
                  })}
                </Rows>
              </Section>
            ) : (
              <Section title="What needs you">
                <p className="flex items-center gap-2 text-sm text-muted">
                  <LiveDot tone="success" label="Healthy" /> Nothing needs attention.
                </p>
              </Section>
            )}
            <AdminCompletedPanel now={now} tick={completedTick} />
            <Section title="What to do next">
              {adminNextSteps(d).length === 0 ? (
                <EmptyRow>All clear. Nothing is blocked.</EmptyRow>
              ) : (
                <Rows>
                  {adminNextSteps(d).map((n) => (
                    <li key={n.id} className="flex items-center gap-3 px-4 py-2.5">
                      <div className="min-w-0 flex-1">
                        <span className="block text-sm font-medium">{n.title}</span>
                        {n.detail ? <span className="block truncate text-xs text-muted">{n.detail}</span> : null}
                      </div>
                      <Link href={n.href} className="shrink-0 text-xs font-medium text-accent hover:underline">
                        {n.label}
                      </Link>
                    </li>
                  ))}
                </Rows>
              )}
            </Section>
          </div>

          <div className="grid gap-8 xl:grid-cols-[minmax(0,1fr)_22rem]">
            <div className="flex min-w-0 flex-col gap-8">
              <Section
                title="Job queue"
                count={jobs.length || undefined}
                live={d.jobs.running > 0}
                action={
                  <Link href="/admin/jobs" className="text-xs text-muted hover:text-text">
                    All jobs
                  </Link>
                }
              >
                {jobs.length === 0 ? (
                  <EmptyRow>
                    No queued or running jobs, and none failed in the last {d.thresholds.failed_window_hours ?? 24} hours.
                  </EmptyRow>
                ) : (
                  <>
                    <Rows>
                      {shownJobs.map((j) => (
                        <JobRow key={j.id} job={j} now={now} busy={busy} onRun={run} />
                      ))}
                    </Rows>
                    {jobs.length > JOBS_SHOWN && (
                      <Button variant="ghost" size="sm" className="self-start" onClick={() => setShowAllJobs((v) => !v)}>
                        {showAllJobs ? "Show fewer" : `Show all ${jobs.length}`}
                      </Button>
                    )}
                  </>
                )}
                <details className="text-xs text-muted">
                  <summary className="cursor-pointer select-none hover:text-text">What the flags and actions mean</summary>
                  <p className="mt-1.5">
                    Stuck = lease expired, silent for {Math.round((d.thresholds.silent_running_seconds ?? 600) / 60)} min,
                    queued over {Math.round((d.thresholds.stuck_queued_seconds ?? 900) / 60)} min, or no online worker can
                    run it. Cancel is offered on your own local-AI jobs; requeue on failed jobs (not cancelled ones) and on
                    running jobs whose worker lease expired.
                  </p>
                </details>
              </Section>

              <div id="research-runs" className="scroll-mt-20" />
              <Section title="Research runs" count={d.research.active.length + d.research.failed.length || undefined} live={live}>
                {d.research.active.length + d.research.failed.length === 0 ? (
                  <EmptyRow>No research is running, and none stopped in the last 7 days.</EmptyRow>
                ) : (
                  <Rows>
                    {[...d.research.active, ...d.research.failed].map((r) => (
                      <RunRow key={r.id} run={r} now={now} busy={busy} onRun={run} />
                    ))}
                  </Rows>
                )}
              </Section>

              <AdminPipelinesSection />
            </div>

            <div className="flex min-w-0 flex-col gap-8">
              <Section
                title="Workers"
                count={d.workers.total || undefined}
                action={
                  <Link href="/admin/local-workers" className="text-xs text-muted hover:text-text">
                    Manage
                  </Link>
                }
              >
                {d.workers.devices.length === 0 ? (
                  <EmptyRow>No computer is paired. Pair one under Local AI workers.</EmptyRow>
                ) : (
                  <Rows>
                    {d.workers.devices.map((x) => (
                      <DeviceRow key={x.id} d={x} now={now} />
                    ))}
                  </Rows>
                )}
              </Section>

              <Section
                title="Budgets today"
                action={
                  <Link href="/admin/setup" className="text-xs text-muted hover:text-text">
                    Limits
                  </Link>
                }
              >
                <div className="flex flex-col gap-4 rounded-md bg-surface px-4 py-3 ring-surface">
                  {sc && (
                    <div className="flex flex-col gap-1.5">
                      <div className="flex items-baseline justify-between gap-3">
                        <span className="text-sm font-medium">SocialCrawl</span>
                        <span className="font-mono text-xs tabular-nums text-muted">
                          {sc.settings?.enabled
                            ? `${sc.today.credits_used}${sc.settings.daily_budget != null ? ` / ${sc.settings.daily_budget}` : ""} cr`
                            : "off"}
                        </span>
                      </div>
                      {sc.settings?.enabled && sc.settings.daily_budget ? (
                        <Meter used={sc.today.credits_used} cap={sc.settings.daily_budget} label="SocialCrawl credits used today" />
                      ) : null}
                      <Meta
                        parts={[
                          `${sc.today.requests} ${sc.today.requests === 1 ? "request" : "requests"} today`,
                          sc.balance?.credits_remaining != null
                            ? `${sc.balance.credits_remaining} credits left (as of ${relativeTime(sc.balance.created_at, now) ?? "last request"})`
                            : null,
                          sc.failed_24h ? <span className="text-danger">{sc.failed_24h} failed in 24 h</span> : null,
                        ]}
                      />
                    </div>
                  )}
                  {d.budgets.providers.length === 0 ? (
                    <p className="text-xs text-muted">No paid provider requests in the last 7 days.</p>
                  ) : (
                    d.budgets.providers.map((u) => (
                      <div key={u.provider} className="flex flex-col gap-1.5">
                        <div className="flex items-baseline justify-between gap-3">
                          <span className="text-sm font-medium">{humanize(u.provider)}</span>
                          <span className="font-mono text-xs tabular-nums text-muted">
                            {u.units_today}
                            {u.daily_cap ? ` / ${u.daily_cap}` : ""} units
                          </span>
                        </div>
                        {u.daily_cap ? (
                          <Meter used={u.units_today} cap={u.daily_cap} label={`${u.provider} units used today`} />
                        ) : null}
                        <span className="text-xs text-muted">
                          {u.requests_today} requests today · {u.requests_7d} in 7 days
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </Section>

              <Section
                title="Integrations"
                action={
                  <Link href="/admin/setup" className="text-xs text-muted hover:text-text">
                    Keys
                  </Link>
                }
              >
                <div className="flex flex-col gap-3 rounded-md bg-surface px-4 py-3 ring-surface">
                  {d.integrations.errors.length > 0 && (
                    <p className="text-xs text-danger">Could not read: {d.integrations.errors.join(", ")}</p>
                  )}
                  <ul className="flex flex-col gap-1.5" aria-label="Configured keys">
                    {configuredKeys.map((k) => (
                      <li key={k.name} className="flex items-center justify-between gap-3 text-sm">
                        <span className="min-w-0 truncate" title={k.status_detail ?? undefined}>
                          {k.label}
                        </span>
                        <Badge tone={KEY_TONE[k.status] ?? "muted"} className="shrink-0 self-center">
                          {humanize(k.status)}
                        </Badge>
                      </li>
                    ))}
                  </ul>
                  {missingKeys.length > 0 && (
                    <details className="text-xs text-muted">
                      <summary className="cursor-pointer select-none hover:text-text">
                        {missingKeys.length} not configured
                      </summary>
                      <p className="mt-1.5">{missingKeys.map((k) => k.label).join(", ")}</p>
                    </details>
                  )}
                  {d.integrations.sources.length > 0 && (
                    <div className="flex flex-col gap-1.5 border-t border-border pt-3">
                      <span className="folio">Research sources</span>
                      <ul className="grid grid-cols-1 gap-x-4 gap-y-1 sm:grid-cols-2 xl:grid-cols-1" aria-label="Research sources">
                        {[...d.integrations.sources]
                          .sort((a, b) => Number(b.status === "available") - Number(a.status === "available"))
                          .map((s) => (
                            <li key={s.id} className="flex min-w-0 items-center gap-2 text-xs" title={s.reason ?? undefined}>
                              <span
                                aria-hidden
                                className={`inline-block h-1.5 w-1.5 shrink-0 rounded-full ${
                                  s.status === "available" ? "bg-success" : s.status === "disabled" ? "bg-surface-3" : "bg-needs"
                                }`}
                              />
                              <span className={`min-w-0 truncate ${s.status === "available" ? "text-text" : "text-muted"}`}>
                                {s.label}
                              </span>
                              <span className="sr-only"> — {s.status}</span>
                            </li>
                          ))}
                      </ul>
                    </div>
                  )}
                </div>
              </Section>
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}
