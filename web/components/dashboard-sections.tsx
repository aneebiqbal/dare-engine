"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  effectiveStatus,
  elapsed,
  humanize,
  isExecuting,
  liveJobId,
  relativeTime,
  sourceReason,
  type ActionItem,
  type ActivityItem,
  type DashboardChannel,
  type IdeaSummary,
  type RecentItem,
  type RunSources,
  type WorkerSummary,
} from "@/lib/dashboard-api";
import { researchApi, type ResearchExecutionEvent } from "@/lib/research-api";
import { Badge, Button } from "./ui";
import { Icon } from "./icons";
import { LiveDot, Section } from "./work";
import { WatchAI } from "./live-output";
import { IncidentList, useFixes } from "./channel-overview";
import type { Incident } from "@/lib/workspace-api";

/* ------------------------------------------------------------- primitives */

export function Rows({ children }: { children: ReactNode }) {
  return <ul className="divide-y divide-border rounded-md bg-surface ring-surface">{children}</ul>;
}

export function EmptyRow({ children }: { children: ReactNode }) {
  return <p className="rounded-md bg-surface px-4 py-3 text-sm text-muted ring-surface">{children}</p>;
}

/** Small per-section failure line. Never replaces the rest of the page. */
export function InlineError({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center justify-between gap-3 rounded-md bg-danger-soft px-4 py-2.5 text-xs text-danger ring-1 ring-danger/20"
    >
      <span className="min-w-0 break-words">{message}</span>
      {onRetry && (
        <button type="button" onClick={onRetry} className="shrink-0 font-medium underline underline-offset-2">
          Retry
        </button>
      )}
    </div>
  );
}

const LINK_BTN =
  "inline-flex min-h-[2.75rem] items-center justify-center gap-2 rounded-full px-4 py-2 text-sm font-[560] transition duration-1 ease-out active:scale-[0.98]";
const LINK_VARIANT = {
  primary: "bg-hi text-hi-ink border-[1.5px] border-text hover:shadow-[4px_4px_0_0_var(--text)]",
  outline: "bg-surface text-text border-[1.5px] border-text hover:bg-text hover:text-bg",
};

export function LinkButton({
  href,
  variant = "outline",
  children,
}: {
  href: string;
  variant?: keyof typeof LINK_VARIANT;
  children: ReactNode;
}) {
  return (
    <Link href={href} className={`${LINK_BTN} ${LINK_VARIANT[variant]}`}>
      {children}
    </Link>
  );
}

const Dot = () => <span aria-hidden className="text-border">·</span>;

/** Joins the non-empty parts with a middle dot. */
function Meta({ parts, className = "" }: { parts: ReactNode[]; className?: string }) {
  const shown = parts.filter((p) => p !== null && p !== undefined && p !== false && p !== "");
  if (shown.length === 0) return null;
  return (
    <span className={`flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted ${className}`}>
      {shown.map((p, i) => (
        <span key={i} className="flex min-w-0 items-center gap-2">
          {i > 0 && <Dot />}
          <span className="min-w-0 truncate">{p}</span>
        </span>
      ))}
    </span>
  );
}

/** One shared 1 s clock, only ticking while something needs it. */
export function useNow(active: boolean, everyMs = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    setNow(Date.now());
    const t = setInterval(() => setNow(Date.now()), everyMs);
    return () => clearInterval(t);
  }, [active, everyMs]);
  return now;
}

/* ------------------------------------------------------ A. primary actions */

export function PrimaryActions({
  hasChannels,
  channelsKnown,
  onRunResearch,
  recent,
}: {
  hasChannels: boolean;
  /** False while the channel list has not loaded (or failed to). */
  channelsKnown: boolean;
  onRunResearch: () => void;
  recent: RecentItem | null;
}) {
  const researchDisabled = !channelsKnown || !hasChannels;
  const why = !channelsKnown
    ? "Channels have not loaded yet."
    : !hasChannels
      ? "Create or connect a channel first — research runs per channel."
      : null;
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <LinkButton href="/channels/new" variant="primary">
          <Icon name="plus" /> Create channel
        </LinkButton>
        <LinkButton href="/channels/new?mode=existing">Connect existing channel</LinkButton>
        <Button
          variant="outline"
          size="sm"
          onClick={onRunResearch}
          disabled={researchDisabled}
          aria-describedby={why ? "run-research-why" : undefined}
        >
          <Icon name="search" /> Run research
        </Button>
        {recent?.href && (
          <span className="min-w-0 max-w-full">
            <LinkButton href={recent.href}>
              <span className="shrink-0 text-muted">Continue</span>
              <span className="min-w-0 max-w-[16rem] truncate">{recent.title}</span>
              <Icon name="arrow" className="shrink-0" />
            </LinkButton>
          </span>
        )}
      </div>
      {why && channelsKnown && (
        <p id="run-research-why" className="text-xs text-muted">
          Run research is unavailable: {why}
        </p>
      )}
    </div>
  );
}

/* ------------------------------------------------------ G. action required */

export function ActionRequired({ actions }: { actions: ActionItem[] }) {
  if (actions.length === 0) return null;
  return (
    <Section title="Action required" count={actions.length}>
      <Rows>
        {actions.map((a) => {
          const blocker = a.severity === "blocker";
          const body = (
            <div className="flex items-center gap-3 px-4 py-2.5">
              <Badge tone={blocker ? "danger" : "needs"} className="shrink-0 self-center">
                {blocker ? "Blocker" : "Warning"}
              </Badge>
              <div className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium">{a.title}</span>
                {a.detail && <span className="block truncate text-xs text-muted">{a.detail}</span>}
              </div>
              {a.href && <Icon name="arrow" className="shrink-0 text-muted" />}
            </div>
          );
          return (
            <li key={a.id}>
              {a.href ? (
                <Link href={a.href} className="block transition hover:bg-surface-2/60">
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
  );
}

/* -------------------------------------------------------- D. live execution */

export const ACTIVITY_STATUS: Record<string, { label: string; tone: "accent" | "needs" | "danger" | "muted" }> = {
  running: { label: "Running", tone: "accent" },
  queued: { label: "Queued", tone: "muted" },
  waiting_for_worker: { label: "Waiting for your computer", tone: "needs" },
  failed: { label: "Failed", tone: "danger" },
  paused: { label: "Paused", tone: "muted" },
  budget_exhausted: { label: "Budget exhausted", tone: "needs" },
};

const BUDGET_COUNTERS = new Set([
  "budget_seconds", "budget_remaining_seconds", "active_seconds",
  "queued_seconds", "wall_seconds", "deadline_epoch",
]);

function counterParts(counters: Record<string, unknown> | null): string[] {
  if (!counters) return [];
  return Object.entries(counters)
    .filter(([k, v]) => !BUDGET_COUNTERS.has(k))
    .filter(([, v]) => typeof v === "number" || (typeof v === "string" && v !== ""))
    .slice(0, 5)
    .map(([k, v]) => `${humanize(k).toLowerCase()} ${v}`);
}

/**
 * The execution ceiling and what is left of it, or null when not recorded.
 * With the persisted deadline the countdown is live; without it the last
 * checkpoint's snapshot is shown. A run past its ceiling says so plainly
 * rather than looking like it is still working on borrowed time.
 */
export function budgetPart(counters: Record<string, unknown> | null, now: number = Date.now()): string | null {
  const total = typeof counters?.budget_seconds === "number" ? counters.budget_seconds : null;
  if (total == null) return null;
  const minutes = (s: number) => (s >= 90 ? `${Math.round(s / 60)} min` : `${Math.round(s)}s`);
  const deadline = typeof counters?.deadline_epoch === "number" ? counters.deadline_epoch : null;
  if (deadline != null) {
    const left = deadline - now / 1000;
    return left > 0
      ? `${minutes(left)} of ${minutes(total)} budget left`
      : `over its ${minutes(total)} budget — finishing the current step, then stopping`;
  }
  const left = typeof counters?.budget_remaining_seconds === "number"
    ? counters.budget_remaining_seconds
    : null;
  if (left == null) return `budget ${minutes(total)}`;
  return left > 0 ? `${minutes(left)} of ${minutes(total)} left` : `budget ${minutes(total)} used`;
}

/** Why a queued run has not started: what is ahead of it in the lane. */
export function queuePart(ahead: number | null | undefined): string | null {
  if (ahead == null) return null;
  if (ahead === 0) return "next in line — starts when the worker picks it up";
  return `${ahead} ${ahead === 1 ? "run" : "runs"} ahead — research runs one at a time so each finishes fast`;
}

/**
 * Source transparency for one research run: what was selected, what was
 * actually queried, how many requests succeeded, how much evidence came back,
 * and every source that failed or had no credentials, with its reason.
 * Numbers the run did not record are omitted, never shown as zero.
 */
export function SourcesSummary({ sources, className = "" }: { sources: RunSources | null; className?: string }) {
  if (!sources) return null;
  const { selected, queried, failed, skipped, missing_credentials: missing } = sources;
  const notQueried = queried ? selected.filter((x) => !queried.includes(x)) : [];
  const otherSkipped = skipped.filter((x) => !missing.includes(x.source));
  const level = sources.coverage ? (sources.coverage.level ?? sources.coverage.label ?? sources.coverage.status) : null;
  return (
    <div className={`flex flex-col gap-0.5 text-xs text-muted ${className}`}>
      <Meta
        parts={[
          selected.length ? `${selected.length} ${selected.length === 1 ? "source" : "sources"} selected` : null,
          queried ? `${queried.length} queried${queried.length ? ` (${queried.join(", ")})` : ""}` : null,
          sources.requests != null && sources.successful_requests != null
            ? `${sources.successful_requests}/${sources.requests} requests succeeded`
            : sources.successful_requests != null
              ? `${sources.successful_requests} requests succeeded`
              : null,
          sources.evidence != null ? `${sources.evidence} evidence` : null,
          sources.socialcrawl_credits_used != null
            ? `SocialCrawl ${sources.socialcrawl_credits_used} cr` +
              (sources.socialcrawl_requests != null ? ` (${sources.socialcrawl_requests} req)` : "")
            : null,
          typeof level === "string" || typeof level === "number" ? `coverage ${level}` : null,
        ]}
      />
      {failed.length > 0 && (
        <p className="break-words text-danger">
          Failed:{" "}
          {failed
            .map((f) => `${f.source} — ${sourceReason(f.reason)}${f.count && f.count > 1 ? ` ×${f.count}` : ""}`)
            .join("; ")}
        </p>
      )}
      {missing.length > 0 && <p className="break-words text-needs">Missing credentials: {missing.join(", ")}</p>}
      {otherSkipped.length > 0 && (
        <p className="break-words">
          Not used: {otherSkipped.map((x) => `${x.source}${x.reason ? ` — ${x.reason}` : ""}`).join("; ")}
        </p>
      )}
      {notQueried.length > 0 && <p className="break-words">Selected but not queried: {notQueried.join(", ")}</p>}
    </div>
  );
}

/**
 * The run's execution timeline from `/me/research-runs/{id}/events` (cursor
 * `after=`). Fetched every 2 s while the run executes and every 10 s while it
 * is queued or paused; nothing while the tab is hidden.
 *
 * The API also serves these events as SSE (`…/events/stream`), but the
 * same-origin `/api` proxy buffers whole responses, so an endless stream would
 * never reach the browser and would hold an upstream connection open. The
 * cursor poll is used until the proxy streams.
 */
export function RunEventTimeline({ runId, executing }: { runId: string; executing: boolean }) {
  const [events, setEvents] = useState<ResearchExecutionEvent[]>([]);
  const afterRef = useRef<string | null>(null);
  const runIdRef = useRef(runId);
  runIdRef.current = runId;

  useEffect(() => {
    afterRef.current = null;
    setEvents([]);
  }, [runId]);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let busy = false;
    let stream: EventSource | null = null;

    const append = (items: ResearchExecutionEvent[]) => {
      if (items.length === 0) return;
      afterRef.current = items[items.length - 1]?.id ?? afterRef.current;
      setEvents((prev) => {
        const seen = new Set(prev.map((e) => e.id));
        const next = items.filter((e) => !seen.has(e.id));
        if (next.length === 0) return prev;
        return [...prev, ...next].slice(-80);
      });
    };

    // While the run executes, events are pushed (server-sent events through
    // the same-origin proxy) instead of polled every 2 s. Any stream error
    // falls back to the incremental poll below; nothing is lost because the
    // poll resumes from the last event id.
    const openStream = (): boolean => {
      if (!executing || typeof EventSource === "undefined" || document.hidden) return false;
      const after = afterRef.current ? `?after=${encodeURIComponent(afterRef.current)}` : "";
      try {
        stream = new EventSource(
          `/api/me/research-runs/${encodeURIComponent(runIdRef.current)}/events/stream${after}`,
        );
      } catch {
        stream = null;
        return false;
      }
      stream.addEventListener("execution", (msg) => {
        try {
          append([JSON.parse((msg as MessageEvent).data) as ResearchExecutionEvent]);
        } catch {
          /* ignore a malformed frame */
        }
      });
      stream.onerror = () => {
        stream?.close();
        stream = null;
        if (!cancelled) schedule();
      };
      return true;
    };

    const tick = async () => {
      if (busy || cancelled) return;
      busy = true;
      try {
        const res = await researchApi.runEvents(runIdRef.current, afterRef.current);
        if (cancelled) return;
        append(res.items ?? []);
      } catch {
        /* keep prior timeline; activity poll still drives status */
      } finally {
        busy = false;
        schedule();
      }
    };
    const schedule = () => {
      clearTimeout(timer);
      if (cancelled || document.hidden) return;
      timer = setTimeout(() => void tick(), executing ? 2_000 : 10_000);
    };
    const onVisibility = () => {
      if (document.hidden) {
        clearTimeout(timer);
        stream?.close();
        stream = null;
      } else if (!stream) {
        void tick().then(() => { if (!cancelled && !stream) openStream(); });
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    // Backlog first (one request), then push; the poll is the fallback.
    void (async () => {
      await tick();
      if (!cancelled && openStream()) clearTimeout(timer);
    })();
    return () => {
      cancelled = true;
      clearTimeout(timer);
      stream?.close();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [runId, executing]);

  if (events.length === 0) return null;
  const recent = events.slice(-12);
  return (
    <ul
      aria-label="Execution timeline"
      tabIndex={0}
      className="mt-2 max-h-40 space-y-1 overflow-y-auto border-l border-border pl-3 text-xs text-muted"
    >
      {recent.map((e) => (
        <li key={e.id} className={e.severity === "error" ? "text-danger" : e.severity === "warn" ? "text-needs" : undefined}>
          <span className="font-mono text-[10px] text-muted/80">{e.event_type}</span>
          {" · "}
          {e.message}
        </li>
      ))}
    </ul>
  );
}

function InstructionRow({ item, onInstruct }: { item: ActivityItem; onInstruct: (item: ActivityItem, text: string) => Promise<boolean> }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  if (!item.instruct) return null;
  if (!open) {
    return (
      <Button variant="ghost" size="sm" className="shrink-0 !px-2 !py-1" onClick={() => setOpen(true)}>
        Add instruction
      </Button>
    );
  }
  return (
    <div className="mt-2 flex items-center gap-2 pl-[18px]">
      <input
        autoFocus
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="e.g. Exclude paid plugins"
        maxLength={300}
        className="min-w-0 flex-1 rounded-md border border-border bg-surface px-2 py-1 text-xs"
        onKeyDown={(e) => {
          if (e.key === "Enter" && text.trim() && !busy) {
            setBusy(true);
            void onInstruct(item, text.trim()).then((ok) => {
              setBusy(false);
              if (ok) {
                setText("");
                setOpen(false);
              }
            });
          }
          if (e.key === "Escape") setOpen(false);
        }}
      />
      <Button
        size="sm"
        className="shrink-0 !px-2 !py-1"
        disabled={busy || !text.trim()}
        onClick={() => {
          setBusy(true);
          void onInstruct(item, text.trim()).then((ok) => {
            setBusy(false);
            if (ok) {
              setText("");
              setOpen(false);
            }
          });
        }}
      >
        {busy ? "Sending…" : "Send"}
      </Button>
      <Button variant="ghost" size="sm" className="shrink-0 !px-2 !py-1" onClick={() => setOpen(false)}>
        Cancel
      </Button>
    </div>
  );
}

export function LiveExecution({
  active,
  cancelling,
  onCancel,
  pausing,
  onPause,
  resuming,
  onResume,
  onInstruct,
  stale,
  title = "Live execution",
}: {
  active: ActivityItem[];
  cancelling: Set<string>;
  onCancel: (item: ActivityItem) => void;
  pausing: Set<string>;
  onPause: (item: ActivityItem) => void;
  resuming: Set<string>;
  onResume: (item: ActivityItem) => void;
  onInstruct: (item: ActivityItem, text: string) => Promise<boolean>;
  /** The last activity poll failed; what is shown may be out of date. */
  stale: boolean;
  title?: string;
}) {
  const now = useNow(active.length > 0);
  return (
    <Section title={title} count={active.length || undefined} live={active.some(isExecuting)}>
      {stale && <p className="text-xs text-muted">Live updates are not reaching this page right now — retrying.</p>}
      {active.length === 0 ? (
        <EmptyRow>Nothing is running. Your computer is not doing any Clipdesk work.</EmptyRow>
      ) : (
        <Rows>
          {active.map((a) => {
            // A run still waiting for its turn is shown as queued, not running.
            const status = effectiveStatus(a);
            const meta = ACTIVITY_STATUS[status] ?? { label: humanize(status), tone: "muted" as const };
            const executing = status === "running";
            const watchId = liveJobId(a);
            // Stage index is not work share — never render it as a percent bar.
            const stageLabel =
              a.progress && a.progress.total > 0
                ? (a.progress.label ?? `Stage ${a.progress.done + 1} of ${a.progress.total}`)
                : null;
            const time = elapsed(a.started_at, now);
            const partialIdeas = a.partial?.ideas;
            const isResearch = a.source === "research_run";
            const title = (
              <span className="block truncate text-sm font-medium">
                {a.label}
                {a.channel_name && <span className="font-normal text-muted"> — {a.channel_name}</span>}
              </span>
            );
            return (
              <li key={`${a.source}:${a.id}`} className="flex flex-col gap-1.5 px-4 py-3">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
                  <LiveDot
                    tone={meta.tone === "accent" ? "accent" : meta.tone === "danger" ? "danger" : "muted"}
                    label={meta.label}
                  />
                  <div className="min-w-[10rem] flex-1">
                    {a.href ? (
                      <Link href={a.href} className="block hover:underline">
                        {title}
                      </Link>
                    ) : (
                      title
                    )}
                  </div>
                  <Badge tone={meta.tone} className="shrink-0 self-center">
                    {meta.label}
                  </Badge>
                  {time && (
                    <span className="shrink-0 font-mono text-xs tabular-nums text-muted" title="Elapsed">
                      {time}
                    </span>
                  )}
                  {a.pause && (
                    <Button
                      variant="ghost"
                      size="sm"
                      className="shrink-0 !px-2 !py-1"
                      disabled={pausing.has(a.id)}
                      onClick={() => onPause(a)}
                    >
                      {pausing.has(a.id) ? "Pausing…" : "Pause"}
                    </Button>
                  )}
                  {a.resume && (
                    <Button
                      variant="outline"
                      size="sm"
                      className="shrink-0 !px-2 !py-1"
                      disabled={resuming.has(a.id)}
                      onClick={() => onResume(a)}
                    >
                      {resuming.has(a.id) ? "Resuming…" : "Resume"}
                    </Button>
                  )}
                  {a.cancel && (
                    <Button
                      variant="ghost"
                      size="sm"
                      className="shrink-0 !px-2 !py-1"
                      disabled={cancelling.has(a.id)}
                      onClick={() => onCancel(a)}
                    >
                      {cancelling.has(a.id) ? "Cancelling…" : "Cancel"}
                    </Button>
                  )}
                </div>
                <div className="pl-[18px]">
                  <Meta
                    parts={[
                      a.stage ? humanize(a.stage) : null,
                      a.detail,
                      stageLabel,
                      queuePart(a.queue_ahead),
                      budgetPart(a.counters, now),
                      ...counterParts(a.counters),
                      typeof partialIdeas === "number" ? `${partialIdeas} ideas so far` : null,
                      // "on <device>" only while it actually executes there.
                      executing && !a.child && a.worker_name ? `on ${a.worker_name}` : null,
                      !a.child && a.model ? <span className="font-mono">{a.model}</span> : null,
                    ]}
                  />
                  {a.reason && (
                    <p className={`mt-1 text-xs ${a.status === "failed" ? "text-danger" : "text-needs"}`}>
                      {a.reason}
                    </p>
                  )}
                  <SourcesSummary sources={a.sources} className="mt-1.5" />
                  {isResearch && <RunEventTimeline runId={a.id} executing={executing} />}
                  {isResearch && <InstructionRow item={a} onInstruct={onInstruct} />}
                  {/* Only jobs with model text to stream: a render, transcription
                      or another user's job has none, so the toggle would be dead. */}
                  {watchId && (
                    <div className="mt-2 border-l border-border pl-3">
                      <WatchAI jobId={watchId} defaultOpen={(a.child?.status ?? status) === "running"} />
                    </div>
                  )}
                  {a.child && (
                    <div className="mt-2 flex items-center gap-2 border-l border-border pl-3 text-xs text-muted">
                      <span aria-hidden className="text-border">
                        ↳
                      </span>
                      <Meta
                        parts={[
                          <span key="l" className="text-text">
                            {a.child.label ?? "Local AI task"}
                          </span>,
                          a.child.status ? (ACTIVITY_STATUS[a.child.status]?.label ?? humanize(a.child.status)) : null,
                          a.child.stage ? humanize(a.child.stage) : null,
                          a.child.model ? <span className="font-mono">{a.child.model}</span> : null,
                          a.child.status === "running" && a.child.worker_name ? `on ${a.child.worker_name}` : null,
                        ]}
                      />
                    </div>
                  )}
                </div>
              </li>
            );
          })}
        </Rows>
      )}
    </Section>
  );
}

/* -------------------------------------------------------------- B. channels */

const CONNECTION_LABEL: Record<string, string> = {
  planned: "Planned in Clipdesk",
  public: "Public channel",
  verified: "Verified owner",
};

export function ChannelAvatar({ channel, size = 32 }: { channel: Pick<DashboardChannel, "name" | "avatar_url" | "avatar_color">; size?: number }) {
  const [broken, setBroken] = useState(false);
  const style = { width: size, height: size };
  if (channel.avatar_url && !broken) {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={channel.avatar_url}
        alt=""
        style={style}
        className="shrink-0 rounded-full bg-surface-2 object-cover"
        referrerPolicy="no-referrer"
        onError={() => setBroken(true)}
      />
    );
  }
  return (
    <span
      aria-hidden
      style={{ ...style, ...(channel.avatar_color ? { backgroundColor: channel.avatar_color, color: "#fff" } : {}) }}
      className={`flex shrink-0 items-center justify-center rounded-full text-sm font-semibold ${
        channel.avatar_color ? "" : "bg-surface-2 text-muted"
      }`}
    >
      {(channel.name.trim()[0] ?? "?").toUpperCase()}
    </span>
  );
}

export function ChannelsSection({ channels }: { channels: DashboardChannel[] }) {
  const now = useNow(true, 60_000);
  return (
    <Section
      title="Channels"
      count={channels.length}
      action={
        <Link href="/channels" className="text-xs text-muted hover:text-text">
          All channels
        </Link>
      }
    >
      <Rows>
        {channels.map((c) => {
          const researched = relativeTime(c.last_research_at, now);
          return (
            <li key={c.id}>
              <Link
                href={`/channels/${c.id}`}
                className="flex items-center gap-3 px-4 py-2.5 transition hover:bg-surface-2/60"
              >
                <ChannelAvatar channel={c} />
                <div className="min-w-0 flex-1">
                  <span className="flex items-center gap-2">
                    <span className="truncate text-sm font-medium">{c.name}</span>
                    {c.handle && <span className="truncate text-xs text-muted">{c.handle}</span>}
                  </span>
                  <Meta
                    parts={[
                      c.platform ? humanize(c.platform) : null,
                      c.category ? humanize(c.category) : null,
                      c.connection ? (CONNECTION_LABEL[c.connection] ?? humanize(c.connection)) : null,
                      // "Researched …" is only ever the time a run FINISHED.
                      c.active_runs > 0
                        ? "Researching…"
                        : researched
                          ? `Researched ${researched}`
                          : "Not researched yet",
                    ]}
                  />
                </div>
                {c.active_runs > 0 && (
                  <span className="flex shrink-0 items-center gap-2 text-xs text-accent">
                    <LiveDot tone="accent" label="Research running" />
                    Researching
                  </span>
                )}
                {c.new_ideas > 0 && (
                  <Badge tone="accent" className="shrink-0 self-center">
                    {c.new_ideas} new
                  </Badge>
                )}
              </Link>
            </li>
          );
        })}
      </Rows>
    </Section>
  );
}

/* ---------------------------------------------------------- E. latest ideas */

const IDEA_STATUS: Record<string, { label: string; tone: "muted" | "accent" | "needs" | "success" | "danger" }> = {
  researching: { label: "Researching", tone: "accent" },
  generating_script: { label: "Generating script", tone: "accent" },
  ready_to_review: { label: "Ready to review", tone: "needs" },
  needs_fact_check: { label: "Needs fact-check", tone: "needs" },
  script_failed: { label: "Script failed", tone: "danger" },
  approved: { label: "Approved", tone: "success" },
  assigned: { label: "Assigned", tone: "muted" },
  recorded: { label: "Recorded", tone: "muted" },
  ready_to_publish: { label: "Ready to publish", tone: "success" },
  rejected: { label: "Rejected", tone: "danger" },
};

const SCRIPT_LABEL: Record<string, string> = {
  ready: "Script ready",
  generating: "Script generating",
  failed: "Script failed",
  none: "No script",
};

export function IdeasSection({
  ideas,
  onOpen,
  onRetry,
  retrying,
}: {
  ideas: IdeaSummary[];
  onOpen: (idea: IdeaSummary) => void;
  /** Re-run a failed script through the existing regenerate route. */
  onRetry?: (idea: IdeaSummary) => void;
  retrying?: Set<string>;
}) {
  const now = useNow(true, 60_000);
  return (
    <Section
      title="Latest ideas"
      count={ideas.length || undefined}
      action={
        <Link href="/research" className="text-xs text-muted hover:text-text">
          All research
        </Link>
      }
    >
      {ideas.length === 0 ? (
        <EmptyRow>No ideas yet. Run research on a channel to generate some.</EmptyRow>
      ) : (
        <Rows>
          {ideas.map((i, index) => {
            const status = i.display_status
              ? (IDEA_STATUS[i.display_status] ?? { label: humanize(i.display_status), tone: "muted" as const })
              : null;
            const script = i.script_state
              ? (SCRIPT_LABEL[i.script_state] ?? humanize(i.script_state))
              : i.has_script
                ? "Script ready"
                : null;
            return (
              <li
                key={i.id}
                className="animate-pop flex items-center transition hover:bg-surface-2/60"
                style={{ animationDelay: `${Math.min(index, 6) * 55}ms` }}
              >
                <Link
                  href={`/research/ideas/${i.id}`}
                  onClick={() => onOpen(i)}
                  className="flex min-w-0 flex-1 items-center gap-3 px-4 py-2.5"
                >
                  <div className="min-w-0 flex-1">
                    <span className="flex items-center gap-2">
                      {i.is_new && (
                        <Badge tone="accent" className="shrink-0 self-center">
                          New
                        </Badge>
                      )}
                      <span className="truncate text-sm font-medium">{i.title}</span>
                    </span>
                    <Meta
                      parts={[
                        i.channel_name,
                        relativeTime(i.created_at, now),
                        i.evidence_count != null
                          ? `${i.evidence_count} ${i.evidence_count === 1 ? "source" : "sources"}`
                          : null,
                        script,
                        i.verdict ? humanize(i.verdict) : null,
                        i.score != null ? `Score ${Math.round(i.score * 10) / 10}` : null,
                      ]}
                    />
                  </div>
                  {status && (
                    <Badge tone={status.tone} className="shrink-0 self-center">
                      {status.label}
                    </Badge>
                  )}
                </Link>
                {i.retry && onRetry && (
                  <Button
                    variant="ghost"
                    size="sm"
                    className="mr-2 shrink-0 !px-2 !py-1"
                    disabled={retrying?.has(i.id)}
                    onClick={() => onRetry(i)}
                  >
                    {retrying?.has(i.id) ? "Retrying…" : "Retry"}
                  </Button>
                )}
              </li>
            );
          })}
        </Rows>
      )}
    </Section>
  );
}

/* ----------------------------------------------------------- F. recent work */

const RECENT_KIND: Record<string, string> = {
  research_run: "Research",
  idea: "Idea",
  script: "Script",
  approval: "Approved",
  assignment: "Assigned",
  dossier: "Dossier PDF",
  recording: "Recording",
  clip: "Clip",
  export: "Export",
};

export const STOPPED_NOTE: Record<string, string> = {
  interrupted: "Stopped before it finished",
  failed: "Failed",
  budget_exhausted: "Ran out of time",
  cancelled: "Cancelled",
};

export function RecentSection({
  recent,
  onResume,
  resuming,
}: {
  recent: RecentItem[];
  onResume?: (item: RecentItem) => void;
  resuming?: Set<string>;
}) {
  const now = useNow(true, 60_000);
  return (
    <Section title="Recent work">
      {recent.length === 0 ? (
        <EmptyRow>No recent work yet.</EmptyRow>
      ) : (
        <Rows>
          {recent.map((r) => {
            const body = (
              // Two lines, every part allowed to shrink: a long title or channel
              // name truncates instead of pushing the row past the column.
              <div className="flex min-w-0 items-start gap-3 px-4 py-2">
                <span className="w-[5.5rem] shrink-0 truncate pt-0.5 font-mono text-[10px] uppercase tracking-[0.14em] text-muted">
                  {RECENT_KIND[r.kind] ?? humanize(r.kind)}
                </span>
                <div className="min-w-0 flex-1 overflow-hidden">
                  <span className="block truncate text-sm">{r.title}</span>
                  <Meta
                    parts={[
                      r.channel_name,
                      r.status ? (STOPPED_NOTE[r.status] ?? humanize(r.status)) : null,
                    ]}
                  />
                </div>
                <span className="shrink-0 whitespace-nowrap pt-0.5 text-xs text-muted">{relativeTime(r.at, now)}</span>
              </div>
            );
            return (
              <li key={`${r.kind}:${r.id}`} className="flex items-center">
                <div className="min-w-0 flex-1">
                  {r.href ? (
                    <Link href={r.href} className="block transition hover:bg-surface-2/60">
                      {body}
                    </Link>
                  ) : (
                    body
                  )}
                </div>
                {r.resume && onResume && (
                  <Button
                    variant="outline"
                    size="sm"
                    className="mr-3 shrink-0 !px-2.5 !py-1 !text-xs"
                    disabled={resuming?.has(r.id)}
                    onClick={() => onResume(r)}
                  >
                    {resuming?.has(r.id) ? "Starting…" : r.resume.label}
                  </Button>
                )}
              </li>
            );
          })}
        </Rows>
      )}
    </Section>
  );
}

/* ------------------------------------------------------------- first run */

export function Welcome({ worker }: { worker: WorkerSummary | null }) {
  const paired = worker?.paired === true;
  const steps: { label: string; body: string; href?: string; done?: boolean }[] = [
    {
      label: "Create your first channel",
      body: "Plan a new channel in Clipdesk or connect one you already run.",
      href: "/channels/new",
    },
    {
      label: "Connect your computer",
      body: paired
        ? `${worker?.device_name ?? "A computer"} is paired.`
        : "Pair this computer so local AI can run research and scripts.",
      href: "/settings/devices",
      done: paired,
    },
    {
      label: "Choose your interests",
      body: "Pick what the channel should research. Available once a channel exists.",
    },
    {
      label: "Start research",
      body: "Run research on the channel and review the ideas it produces here.",
    },
  ];
  return (
    <section className="flex flex-col gap-4 rounded-md bg-surface px-6 py-8 ring-surface">
      <div className="flex flex-col gap-1">
        <h2 className="text-xl font-semibold tracking-tight">Welcome to Clipdesk.</h2>
        <p className="text-sm text-muted">Four steps to your first researched ideas.</p>
      </div>
      <ol className="flex flex-col divide-y divide-border">
        {steps.map((s, i) => {
          const body = (
            <div className="flex items-center gap-4 py-3">
              <span className="w-6 shrink-0 font-mono text-xs text-muted">{String(i + 1).padStart(2, "0")}</span>
              <div className="min-w-0 flex-1">
                <span className="block text-sm font-medium">{s.label}</span>
                <span className="block text-xs text-muted">{s.body}</span>
              </div>
              {s.done ? (
                <Badge tone="success" className="shrink-0 self-center">
                  Done
                </Badge>
              ) : s.href ? (
                <Icon name="arrow" className="shrink-0 text-muted" />
              ) : null}
            </div>
          );
          return (
            <li key={s.label}>
              {s.href ? (
                <Link href={s.href} className="block transition hover:bg-surface-2/60">
                  {body}
                </Link>
              ) : (
                body
              )}
            </li>
          );
        })}
      </ol>
      <div>
        <LinkButton href="/channels/new" variant="primary">
          <Icon name="plus" /> Create your first channel
        </LinkButton>
      </div>
    </section>
  );
}

/* ------------------------------------------- the five questions: attention */

/**
 * What needs the creator: the server's actions, where failures are already
 * grouped by cause (one line, one fix, not one warning per run), plus the runs
 * that stopped before finishing, as one group with Resume all.
 */
export function AttentionSection({
  actions,
  recent,
  onChanged,
}: {
  actions: ActionItem[];
  recent: RecentItem[];
  onChanged: () => void;
}) {
  const covered = new Set(actions.flatMap((a) => a.fix?.run_ids ?? []));
  const stopped = recent.filter((r) => r.resume && !covered.has(r.id.replace(/^research_run:/, "")));
  const incidents: Incident[] = actions.map((a) => ({
    id: a.id,
    kind: a.kind,
    severity: a.severity,
    title: a.title,
    detail: a.detail,
    cause: a.cause ?? null,
    count: a.count ?? 1,
    // Count actions (claims, approvals, recordings) fix by opening their list.
    fix: a.fix ?? (a.href ? { label: a.kind === "worker_offline" || a.kind === "waiting_for_worker" ? "Check your computer" : "Open", href: a.href } : null),
    href: a.href,
  }));
  if (stopped.length) {
    const names = stopped.map((r) => r.title).filter(Boolean);
    incidents.push({
      id: "stopped_runs",
      kind: "stopped_runs",
      severity: "warning",
      title:
        stopped.length === 1
          ? `Stopped before it finished: ${names[0] ?? "a research run"}`
          : `${stopped.length} research runs stopped before they finished`,
      detail: stopped.length === 1 ? (stopped[0].status ? STOPPED_NOTE[stopped[0].status] ?? null : null) : names.slice(0, 3).join(", ") + (names.length > 3 ? ` +${names.length - 3}` : ""),
      cause: "stopped",
      count: stopped.length,
      fix: { label: stopped.length === 1 ? stopped[0].resume!.label : "Resume all", href: null, run_ids: stopped.map((r) => r.id.replace(/^research_run:/, "")) },
      href: null,
    });
  }
  return <AttentionList incidents={incidents} onChanged={onChanged} />;
}

function AttentionList({ incidents, onChanged }: { incidents: Incident[]; onChanged: () => void }) {
  const fixes = useFixes("", onChanged, () => undefined);
  return (
    <Section title="What needs you" count={incidents.reduce((n, i) => n + (i.count ?? 1), 0) || undefined}>
      <div className="rounded-md bg-surface px-4 py-3 ring-surface">
        <IncidentList incidents={incidents} fixes={fixes} />
      </div>
    </Section>
  );
}

/* ------------------------------------------- the five questions: completed */

const DONE_STATUS = new Set(["done", "completed", "partially_completed", "ready", "approved", "exported", "rendered", "uploaded"]);

export function CompletedSection({ recent }: { recent: RecentItem[] }) {
  const now = useNow(true, 60_000);
  // Finished work only: a new idea is not "completed" until its script is (the script row says so).
  const done = recent
    .filter((r) => !r.resume && r.kind !== "idea" && r.kind !== "assignment")
    .filter((r) => r.kind !== "research_run" || !r.status || DONE_STATUS.has(r.status))
    .slice(0, 6);
  return (
    <Section title="What has completed" count={done.length || undefined}>
      {done.length === 0 ? (
        <EmptyRow>Nothing has finished recently.</EmptyRow>
      ) : (
        <Rows>
          {done.map((r) => {
            const body = (
              <div className="flex min-w-0 items-start gap-3 px-4 py-2">
                <span aria-hidden className="mt-0.5 text-success">
                  <Icon name="check" size={13} />
                </span>
                <div className="min-w-0 flex-1 overflow-hidden">
                  <span className="block truncate text-sm">{r.title}</span>
                  <Meta parts={[RECENT_KIND[r.kind] ?? humanize(r.kind), r.channel_name, r.status ? humanize(r.status) : null]} />
                </div>
                <span className="shrink-0 whitespace-nowrap pt-0.5 text-xs text-muted">{relativeTime(r.at, now)}</span>
              </div>
            );
            return (
              <li key={`${r.kind}:${r.id}`}>
                {r.href ? (
                  <Link href={r.href} className="block transition hover:bg-surface-2/60">
                    {body}
                  </Link>
                ) : (
                  body
                )}
              </li>
            );
          })}
        </Rows>
      )}
    </Section>
  );
}
