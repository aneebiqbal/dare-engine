"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import {
  dashboardApi,
  effectiveStatus,
  elapsed,
  humanize,
  liveJobId,
  relativeTime,
  type ActionItem,
  type ActivityItem,
  type IdeaSummary,
  type RecentItem,
} from "@/lib/dashboard-api";
import { useActivityControl, useActivityFeed, type ActivitySnapshot } from "./activity-provider";
import { ACTIVITY_STATUS, STOPPED_NOTE, budgetPart, queuePart, useNow } from "./dashboard-sections";
import { LiveOutput } from "./live-output";
import { useStickyId, useStickyOpen } from "./run-controls";
import { RailPipelines, groupedIds, usePipelines, visiblePipelines } from "./rail-pipelines";
import { Icon } from "./icons";
import { Badge, useToast } from "./ui";
import { LiveDot } from "./work";
import { AgentDots } from "./agent-dots";
import { RailPageContext } from "./right-rail";

/* ------------------------------------------------------------------ setup */

const STORAGE_KEY = "clipdesk.rail";
const CONNECT_HREF = "/settings/devices";
const STOPPED_SHOWN = 4;

/** "auto": collapsed on lg, open on xl+ (no stored choice yet). */
type RailPref = "auto" | "open" | "closed";

type Pending = "cancel" | "pause" | "resume";

const SMALL_BTN =
  "inline-flex items-center justify-center rounded-full px-3 py-2.5 text-sm font-medium transition duration-1 ease-out disabled:pointer-events-none disabled:opacity-45";
const BTN = {
  ghost: `${SMALL_BTN} text-muted hover:bg-surface-2 hover:text-text`,
  outline: `${SMALL_BTN} border-[1.5px] border-text bg-transparent text-text hover:bg-text hover:text-bg`,
  danger: `${SMALL_BTN} text-danger hover:bg-danger-soft`,
};

/* ------------------------------------------------------------ the actions */

/**
 * Every control in the rail, wired to the server-provided action paths, with
 * an immediate local state (Stopping…, Pausing…) that holds until the poll
 * confirms the change.
 */
function useRailActions(snap: ActivitySnapshot | null) {
  const toast = useToast();
  const control = useActivityControl();
  const [pending, setPending] = useState<Map<string, Pending>>(new Map());
  const [busy, setBusy] = useState<Set<string>>(new Set());
  const [hiddenRecent, setHiddenRecent] = useState<Set<string>>(new Set());

  const refresh = useCallback((full = false) => control?.refresh({ full }), [control]);

  const mark = (id: string, p: Pending | null) =>
    setPending((prev) => {
      const next = new Map(prev);
      if (p) next.set(id, p);
      else next.delete(id);
      return next;
    });
  const flag = (id: string, on: boolean) =>
    setBusy((prev) => {
      const next = new Set(prev);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });

  // A pending state ends when the poll shows the change actually happened.
  useEffect(() => {
    if (pending.size === 0 || !snap) return;
    const byId = new Map(snap.active.map((a) => [a.id, a]));
    let changed = false;
    const next = new Map(pending);
    for (const [id, p] of pending) {
      const item = byId.get(id);
      const done =
        !item ||
        (p === "pause" && item.status === "paused") ||
        (p === "resume" && item.status !== "paused");
      if (done) {
        next.delete(id);
        changed = true;
      }
    }
    if (changed) setPending(next);
  }, [snap, pending]);

  const errText = (e: unknown) => (e instanceof Error && e.message ? e.message : "request failed");

  const cancel = async (a: ActivityItem) => {
    // D4: a pause that has not landed yet never blocks Cancel.
    if (!a.cancel || (pending.has(a.id) && pending.get(a.id) !== "pause")) return;
    mark(a.id, "cancel");
    try {
      const res = await dashboardApi.cancel(a.cancel);
      if (res && res.ok === false) {
        mark(a.id, null);
        toast(`Nothing to stop — it is already ${humanize(res.status ?? "finished").toLowerCase()}`);
      } else {
        toast(`Stopping ${a.label}. Anything already finished is kept.`);
      }
      refresh();
    } catch (e) {
      mark(a.id, null);
      toast(`Could not stop it: ${errText(e)}`, "danger");
    }
  };

  const pause = async (a: ActivityItem) => {
    if (!a.pause || pending.has(a.id)) return;
    mark(a.id, "pause");
    try {
      const res = await dashboardApi.pause(a.pause);
      if (res && res.ok === false) {
        mark(a.id, null);
        toast(`Cannot pause — it is ${humanize(res.status ?? "not running").toLowerCase()}`);
      } else if (res && (res as { status?: string }).status === "paused") {
        toast("Paused. Resume continues from the last checkpoint.", "success");
      } else {
        toast("Pausing at the next checkpoint — the current step finishes first");
      }
      refresh();
    } catch (e) {
      mark(a.id, null);
      toast(`Could not pause: ${errText(e)}`, "danger");
    }
  };

  const resume = async (a: ActivityItem) => {
    if (!a.resume || pending.has(a.id)) return;
    mark(a.id, "resume");
    try {
      const res = await dashboardApi.resume(a.resume);
      toast(res.duplicate ? "Already running" : "Resumed from its last checkpoint", "success");
      refresh();
    } catch (e) {
      mark(a.id, null);
      toast(`Could not resume: ${errText(e)}`, "danger");
    }
  };

  const resumeRecent = async (r: RecentItem) => {
    if (!r.resume || busy.has(r.id)) return;
    flag(r.id, true);
    try {
      const res = await dashboardApi.resume(r.resume);
      setHiddenRecent((prev) => new Set(prev).add(r.id));
      toast(
        res.duplicate
          ? "Already running"
          : `${r.resume.label === "Restart" ? "Restarted" : "Continuing"} — it shows under Running now`,
        "success",
      );
      refresh(true);
    } catch (e) {
      toast(`Could not ${r.resume.label.toLowerCase()}: ${errText(e)}`, "danger");
    } finally {
      flag(r.id, false);
    }
  };

  const retryScript = async (i: IdeaSummary) => {
    if (!i.retry || busy.has(`idea:${i.id}`)) return;
    flag(`idea:${i.id}`, true);
    try {
      await dashboardApi.retryScript(i.retry);
      toast("Writing the script again on your computer", "success");
      refresh(true);
    } catch (e) {
      toast(`Script retry failed: ${errText(e)}`, "danger");
    } finally {
      flag(`idea:${i.id}`, false);
    }
  };

  return { pending, busy, hiddenRecent, cancel, pause, resume, resumeRecent, retryScript, refresh };
}

type RailActions = ReturnType<typeof useRailActions>;

/* ---------------------------------------------------------------- helpers */

function itemState(a: ActivityItem, p: Pending | undefined) {
  if (p === "cancel") return { label: "Stopping…", tone: "muted" as const, live: false };
  if (p === "pause") return { label: "Pausing…", tone: "muted" as const, live: false };
  if (p === "resume") return { label: "Resuming…", tone: "muted" as const, live: false };
  const s = effectiveStatus(a);
  const meta = ACTIVITY_STATUS[s] ?? { label: humanize(s), tone: "muted" as const };
  return { ...meta, live: s === "running" };
}

function summarize(snap: ActivitySnapshot | null): string {
  if (!snap) return "";
  const count = (s: string) => snap.active.filter((a) => effectiveStatus(a) === s).length;
  const parts = [
    count("running") && `${count("running")} running`,
    count("queued") && `${count("queued")} queued`,
    count("waiting_for_worker") && `${count("waiting_for_worker")} waiting for your computer`,
    count("paused") && `${count("paused")} paused`,
  ].filter(Boolean);
  const w = snap.worker;
  const computer = !w
    ? ""
    : w.paired === false
      ? "No computer connected."
      : w.online === true
        ? "Computer online."
        : w.online === false
          ? "Computer offline."
          : "";
  return `${parts.length ? `${parts.join(", ")}.` : "Nothing running."} ${computer}`.trim();
}

function RailSection({ title, count, children, action }: { title: string; count?: number; children: ReactNode; action?: ReactNode }) {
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
            <span className="rounded-full bg-surface-2 px-1.5 py-0.5 text-[10px] leading-none tracking-normal text-muted">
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

function Muted({ children }: { children: ReactNode }) {
  return <p className="rounded-md bg-surface-2/60 px-3 py-2 text-xs text-muted">{children}</p>;
}

/** What wants a decision: blockers and warnings the server already raised. */
function NeedsYou({ items }: { items: ActionItem[] }) {
  if (items.length === 0) return <Muted>Nothing is waiting on you.</Muted>;
  return (
    <ul className="flex flex-col gap-2">
      {items.slice(0, 4).map((a) => (
        <li
          key={a.id}
          className="flex flex-col gap-1.5 rounded-md border border-border bg-surface px-3 py-2.5"
        >
          <span className="flex items-center gap-2 text-sm">
            <span
              aria-hidden
              className={`h-1.5 w-1.5 shrink-0 rounded-full ${a.severity === "blocker" ? "bg-danger" : "bg-hi"}`}
            />
            <span className="min-w-0 flex-1 truncate font-medium text-text">{a.title}</span>
            {a.count ? (
              <span className="shrink-0 font-mono text-[10px] text-muted">×{a.count}</span>
            ) : null}
          </span>
          {a.detail ? <span className="pl-3.5 text-xs text-muted">{a.detail}</span> : null}
          {a.href ? (
            <Link href={a.href} className="pl-3.5 text-xs font-medium text-accent hover:underline">
              Handle it
            </Link>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

/* ------------------------------------------------------- a. your computer */

function ComputerStatus({ snap, now }: { snap: ActivitySnapshot | null; now: number }) {
  const w = snap?.worker ?? null;
  if (!snap) return <Muted>Checking…</Muted>;
  if (!w || w.paired == null) {
    return <Muted>The server did not report your computer&apos;s status.</Muted>;
  }
  if (w.paired === false) {
    return (
      <div className="flex flex-col gap-2 rounded-md bg-surface px-3 py-2.5 ring-surface">
        <span className="flex items-center gap-2 text-sm">
          <LiveDot tone="muted" label="Not paired" />
          No computer connected
        </span>
        <p className="text-xs text-muted">Research and scripts run on your own computer. Nothing can start until one is paired.</p>
        <Link href={CONNECT_HREF} className={`${BTN.outline} self-start`}>
          Connect your computer
        </Link>
      </div>
    );
  }
  const name = w.device_name ?? "Your computer";
  const seen = relativeTime(w.last_seen_at, now);
  const working = (snap.active ?? []).filter((a) => effectiveStatus(a) === "running").length;
  if (w.online === true) {
    return (
      <div className="flex flex-col gap-1 rounded-md bg-surface px-3 py-2.5 ring-surface">
        <span className="flex items-center gap-2 text-sm">
          <LiveDot tone="success" label="Online" />
          <span className="min-w-0 truncate font-medium">{name}</span>
          <span className="ml-auto shrink-0 text-xs text-success">Online</span>
        </span>
        <p className="text-xs text-muted">
          {working > 0 ? `Working on ${working} ${working === 1 ? "task" : "tasks"}` : "Connected and idle"}
          {seen ? ` · heartbeat ${seen}` : ""}
        </p>
      </div>
    );
  }
  if (w.online == null) {
    return (
      <div className="flex flex-col gap-1 rounded-md bg-surface px-3 py-2.5 ring-surface">
        <span className="flex items-center gap-2 text-sm">
          <LiveDot tone="muted" label="Status unknown" />
          <span className="min-w-0 truncate font-medium">{name}</span>
          <span className="ml-auto shrink-0 text-xs text-muted">Paired</span>
        </span>
        <p className="text-xs text-muted">
          The server did not say whether it is online{seen ? ` · last heartbeat ${seen}` : ""}.
        </p>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-2 rounded-md bg-surface px-3 py-2.5 ring-surface">
      <span className="flex items-center gap-2 text-sm">
        <LiveDot tone="danger" label="Offline" />
        <span className="min-w-0 truncate font-medium">{name}</span>
        <span className="ml-auto shrink-0 text-xs text-danger">Offline</span>
      </span>
      <p className="text-xs text-muted">
        {seen ? `Last heartbeat ${seen}. ` : "No heartbeat recorded. "}
        Start the Clipdesk worker on it to continue queued work.
      </p>
      <Link href={CONNECT_HREF} className={`${BTN.outline} self-start`}>
        Open device setup
      </Link>
    </div>
  );
}

/* --------------------------------------------------------- b. running now */

function WatchToggle({ jobId, label, ownerId }: { jobId: string; label: string; ownerId: string }) {
  // Open state belongs to the run, not to one model call: it survives the
  // run moving on to its next call and a remount between polls.
  const [open, setOpen] = useStickyOpen(`rail:${ownerId}`);
  const panelId = useId();
  return (
    <div className="flex flex-col gap-1.5">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-controls={panelId}
        className="self-start rounded-sm text-xs font-medium text-accent hover:underline"
      >
        {open ? "Hide AI output" : "Watch the AI write"}
        <span className="sr-only"> for {label}</span>
      </button>
      <div id={panelId} hidden={!open}>
        {open && <LiveOutput jobId={jobId} compact />}
      </div>
    </div>
  );
}

function GuideForm({ a, onDone }: { a: ActivityItem; onDone: () => void }) {
  const toast = useToast();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const id = useId();
  async function send(e: React.FormEvent) {
    e.preventDefault();
    if (!a.instruct || !text.trim()) return;
    setBusy(true);
    try {
      const res = (await dashboardApi.addInstruction(a.instruct, text.trim())) as { ok?: boolean; status?: string } | null;
      if (res && res.ok === false) {
        // D10: the run ended before the guidance arrived; not an error.
        toast(`Not added — the run is already ${humanize(res.status ?? "finished").toLowerCase()}`);
        onDone();
        return;
      }
      toast("Guidance added — applied at the next checkpoint", "success");
      setText("");
      onDone();
    } catch (err) {
      toast(`Could not add guidance: ${err instanceof Error ? err.message : "request failed"}`, "danger");
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={send} className="flex items-center gap-1">
      <label htmlFor={id} className="sr-only">
        Guidance for {a.label}
      </label>
      <input
        id={id}
        value={text}
        maxLength={300}
        onChange={(e) => setText(e.target.value)}
        placeholder="Guide the next step…"
        className="min-w-0 flex-1 rounded bg-surface-2 px-2 py-1 text-xs text-text ring-surface"
      />
      <button type="submit" className={BTN.outline} disabled={busy || !text.trim()}>
        {busy ? "Sending…" : "Send"}
      </button>
    </form>
  );
}

function RunningItem({ a, now, actions }: { a: ActivityItem; now: number; actions: RailActions }) {
  const [guiding, setGuiding] = useState(false);
  const p = actions.pending.get(a.id);
  const st = itemState(a, p);
  const time = elapsed(a.started_at, now);
  const status = effectiveStatus(a);
  // Stage index is not work share — never render it as a percent bar.
  const stageLabel =
    a.progress && a.progress.total > 0
      ? (a.progress.label ?? `Stage ${a.progress.done + 1} of ${a.progress.total}`)
      : null;
  // A run's current model call is null for the 7-8 s between two calls; keep
  // showing the last one instead of unmounting the panel (it used to vanish).
  const jobId = useStickyId(`rail:${a.id}`, liveJobId(a));
  const facts = [
    a.detail ?? (a.stage ? humanize(a.stage) : null),
    stageLabel,
    status === "queued" ? queuePart(a.queue_ahead) : null,
    budgetPart(a.counters, now),
    typeof a.partial?.ideas === "number" && a.partial.ideas > 0 ? `${a.partial.ideas} ideas so far` : null,
    status === "running" && !a.child && a.worker_name ? `on ${a.worker_name}` : null,
  ].filter((x): x is string => !!x);
  const title = (
    <>
      <span className="block truncate text-sm font-medium">{a.label}</span>
      {a.channel_name && <span className="block truncate text-xs text-muted">{a.channel_name}</span>}
    </>
  );
  return (
    <li className={`flex flex-col gap-2 px-3 py-2.5 ${p === "cancel" ? "opacity-60" : ""}`}>
      <div className="flex items-start gap-2">
        <span className="mt-1.5">
          <LiveDot
            tone={st.live ? "accent" : st.tone === "danger" ? "danger" : "muted"}
            label={st.label}
          />
        </span>
        <div className="min-w-0 flex-1">
          {a.href ? (
            <Link href={a.href} className="block rounded-sm hover:underline">
              {title}
            </Link>
          ) : (
            title
          )}
        </div>
        {time && (
          <span className="shrink-0 pt-0.5 font-mono text-[11px] tabular-nums text-muted" title="Elapsed">
            {time}
          </span>
        )}
      </div>
      <div className="flex flex-col gap-1.5 pl-[14px]">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <Badge tone={st.tone}>{st.label}</Badge>
        </div>
        {facts.length > 0 && <p className="break-words text-xs leading-relaxed text-muted">{facts.join(" · ")}</p>}
        {a.reason && (
          <p className={`text-xs ${status === "failed" ? "text-danger" : "text-needs"}`}>
            {a.reason}{" "}
            {status === "waiting_for_worker" && (
              <Link href={CONNECT_HREF} className="underline underline-offset-2">
                Device setup
              </Link>
            )}
          </p>
        )}
        {a.child && (
          <p className="break-words text-xs text-muted">
            <span aria-hidden className="text-border">
              ↳{" "}
            </span>
            <span className="text-text">{a.child.label ?? "Local AI task"}</span>
            {[
              a.child.status ? (ACTIVITY_STATUS[a.child.status]?.label ?? humanize(a.child.status)) : null,
              a.child.model,
              a.child.status === "running" && a.child.worker_name ? `on ${a.child.worker_name}` : null,
            ]
              .filter(Boolean)
              .map((x) => ` · ${x}`)
              .join("")}
          </p>
        )}
        {(a.pause || a.resume || a.cancel) && (
          <div className="flex flex-wrap items-center gap-1">
            {a.resume && (
              <button
                type="button"
                className={BTN.outline}
                disabled={!!p}
                onClick={() => void actions.resume(a)}
              >
                {p === "resume" ? "Resuming…" : "Resume"}
              </button>
            )}
            {a.pause && (
              <button
                type="button"
                className={BTN.ghost}
                disabled={!!p}
                onClick={() => void actions.pause(a)}
              >
                {p === "pause" ? "Pausing…" : "Pause"}
                <span className="sr-only"> {a.label}</span>
              </button>
            )}
            {a.cancel && (
              <button
                type="button"
                className={BTN.danger}
                disabled={!!p && p !== "pause"}
                onClick={() => void actions.cancel(a)}
              >
                {p === "cancel" ? "Stopping…" : "Cancel"}
                <span className="sr-only"> {a.label}</span>
              </button>
            )}
            {a.instruct && a.source === "research_run" && (
              <button type="button" className={BTN.ghost} aria-expanded={guiding} onClick={() => setGuiding((g) => !g)}>
                Guide<span className="sr-only"> {a.label}</span>
              </button>
            )}
          </div>
        )}
        {guiding && a.instruct ? <GuideForm a={a} onDone={() => setGuiding(false)} /> : null}
        {jobId && p !== "cancel" && <WatchToggle jobId={jobId} label={a.label} ownerId={a.id} />}
      </div>
    </li>
  );
}

/* ------------------------------------------------------------ c. next step */

type Step = {
  key: string;
  title: string;
  body: string | null;
  href?: string;
  linkLabel?: string;
  run?: { label: string; busyLabel: string; busy: boolean; onClick: () => void };
  tone: "needs" | "accent" | "muted";
};

/** The single most useful thing to do, from state the server already sent. */
function nextStep(snap: ActivitySnapshot, actions: RailActions, pipes?: ReturnType<typeof usePipelines>): Step | null {
  const w = snap.worker;
  const active = snap.active;
  const waiting = active.filter((a) => effectiveStatus(a) === "waiting_for_worker");
  if (w?.paired === false) {
    return {
      key: "pair",
      title: "Connect your computer",
      body: waiting.length
        ? `${waiting.length} ${waiting.length === 1 ? "task is" : "tasks are"} waiting for it.`
        : "Local AI runs research and scripts on it.",
      href: CONNECT_HREF,
      linkLabel: "Connect",
      tone: "needs",
    };
  }
  if (w?.paired && w.online === false && waiting.length > 0) {
    return {
      key: "offline",
      title: `Start the worker on ${w.device_name ?? "your computer"}`,
      body: `${waiting.length} ${waiting.length === 1 ? "task is" : "tasks are"} waiting for it.`,
      href: CONNECT_HREF,
      linkLabel: "Device setup",
      tone: "needs",
    };
  }
  const stopped = snap.recent.find(
    (r) => r.kind === "research_run" && r.resume && r.status !== "cancelled" && !actions.hiddenRecent.has(r.id),
  );
  if (stopped?.resume) {
    const resume = stopped.resume;
    return {
      key: `stopped:${stopped.id}`,
      title: `${resume.label} research: ${stopped.title}`,
      body: stopped.status ? (STOPPED_NOTE[stopped.status] ?? humanize(stopped.status)) : null,
      run: {
        label: resume.label,
        busyLabel: "Starting…",
        busy: actions.busy.has(stopped.id),
        onClick: () => void actions.resumeRecent(stopped),
      },
      tone: "needs",
    };
  }
  const report = (pipes?.data?.daily ?? []).find(
    (d) => (d.state === "done" || d.state === "partial") && (d.report?.ideas?.length ?? 0) > 0 &&
      Date.now() - Date.parse(d.finished_at ?? "") < 12 * 3600 * 1000,
  );
  if (report) {
    const n = report.report?.ideas?.length ?? 0;
    return {
      key: `daily:${report.id}`,
      title: `Review today's ${n} best idea${n === 1 ? "" : "s"}`,
      body: [report.channel_name, report.report?.ideas?.[0]?.title].filter(Boolean).join(" · "),
      href: `/channels/${report.channel_id}#research`,
      linkLabel: "Open report",
      tone: "accent",
    };
  }
  const review = snap.ideas.find((i) => i.display_status === "ready_to_review");
  if (review) {
    return {
      key: `review:${review.id}`,
      title: "Review a ready script",
      body: review.title,
      href: `/research/ideas/${review.id}`,
      linkLabel: "Review",
      tone: "accent",
    };
  }
  const failedScript = snap.ideas.find((i) => i.retry);
  if (failedScript) {
    return {
      key: `script:${failedScript.id}`,
      title: "A script failed to write",
      body: failedScript.title,
      run: {
        label: "Retry script",
        busyLabel: "Retrying…",
        busy: actions.busy.has(`idea:${failedScript.id}`),
        onClick: () => void actions.retryScript(failedScript),
      },
      href: `/research/ideas/${failedScript.id}`,
      linkLabel: "Open",
      tone: "needs",
    };
  }
  const blocker = snap.actions.find((x) => x.href && x.severity === "blocker") ?? snap.actions.find((x) => x.href);
  if (blocker?.href) {
    return { key: `action:${blocker.id}`, title: blocker.title, body: blocker.detail, href: blocker.href, linkLabel: "Open", tone: "needs" };
  }
  if (snap.channels === 0) {
    return {
      key: "channel",
      title: "Create your first channel",
      body: "Research runs per channel.",
      href: "/channels/new",
      linkLabel: "Create",
      tone: "accent",
    };
  }
  if (active.length === 0 && snap.channels != null && snap.channels > 0) {
    return {
      key: "research",
      title: "Nothing is running",
      body: "Run research on a channel to get new ideas.",
      href: "/research",
      linkLabel: "Go to research",
      tone: "muted",
    };
  }
  return null;
}

function NextStepCard({ step }: { step: Step | null }) {
  if (!step) return <Muted>Nothing needs you right now.</Muted>;
  return (
    <div className={`flex flex-col gap-2 rounded-md bg-surface px-3 py-2.5 ring-surface ${step.tone !== "muted" ? "signature" : ""}`}>
      <span className="text-sm font-medium">{step.title}</span>
      {step.body && <span className="line-clamp-2 break-words text-xs text-muted">{step.body}</span>}
      <div className="flex flex-wrap items-center gap-1">
        {step.run && (
          <button type="button" className={BTN.outline} disabled={step.run.busy} onClick={step.run.onClick}>
            {step.run.busy ? step.run.busyLabel : step.run.label}
          </button>
        )}
        {step.href && (
          <Link href={step.href} className={step.run ? BTN.ghost : BTN.outline}>
            {step.linkLabel ?? "Open"}
            <Icon name="arrow" size={12} className="ml-1" />
          </Link>
        )}
      </div>
    </div>
  );
}

/* ------------------------------------------------------ d. recently stopped */

function StoppedList({ items, now, actions }: { items: RecentItem[]; now: number; actions: RailActions }) {
  if (items.length === 0) return <Muted>No stopped runs.</Muted>;
  return (
    <ul className="divide-y divide-border rounded-md bg-surface ring-surface">
      {items.map((r) => {
        const when = relativeTime(r.at, now);
        const note = r.status ? (STOPPED_NOTE[r.status] ?? humanize(r.status)) : null;
        const body = (
          <>
            <span className="block truncate text-sm">{r.title}</span>
            <span className="block truncate text-xs text-muted">
              {[note, r.channel_name, when].filter(Boolean).join(" · ")}
            </span>
          </>
        );
        return (
          <li key={r.id} className="flex items-center gap-2 px-3 py-2">
            <div className="min-w-0 flex-1">
              {r.href ? (
                <Link href={r.href} className="block rounded-sm hover:underline">
                  {body}
                </Link>
              ) : (
                body
              )}
            </div>
            {r.resume && (
              <button
                type="button"
                className={`${BTN.outline} shrink-0`}
                disabled={actions.busy.has(r.id)}
                onClick={() => void actions.resumeRecent(r)}
              >
                {actions.busy.has(r.id) ? "Starting…" : r.resume.label}
                <span className="sr-only"> {r.title}</span>
              </button>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/* ------------------------------------------------------------- the body */

function RailBody({ headerAction, titleId }: { headerAction: ReactNode; titleId: string }) {
  const feed = useActivityFeed();
  const snap = feed?.snap ?? null;
  const actions = useRailActions(snap);
  const allActive = snap?.active ?? [];
  const now = useNow(true, allActive.length > 0 ? 1000 : 30_000);
  const pipes = usePipelines(true);
  const grouped = groupedIds(pipes, now);
  const pipeCount = visiblePipelines(pipes, now).count;
  // Runs and jobs shown under a parent are not repeated in the flat list.
  const active = allActive.filter((a) => !grouped.has(a.id));
  const summary = summarize(snap);
  const stopped = useMemo(
    () =>
      (snap?.recent ?? [])
        .filter((r) => r.kind === "research_run" && r.resume && !actions.hiddenRecent.has(r.id))
        .slice(0, STOPPED_SHOWN),
    [snap, actions.hiddenRecent],
  );
  const needs = (snap?.actions ?? []).filter(
    (a) => a.severity === "blocker" || a.severity === "warning",
  );
  const step = snap ? nextStep(snap, actions, pipes) : null;
  const runningCount = active.filter((a) => effectiveStatus(a) === "running").length;
  const updated = feed?.updatedAt ? relativeTime(new Date(feed.updatedAt).toISOString(), now) : null;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex min-h-[61px] items-center gap-2 border-b border-border px-4 py-3">
        <h2 id={titleId} className="flex items-center gap-2 text-sm font-semibold">
          {runningCount > 0 && <LiveDot tone="accent" label="Work running" />}
          Activity
          <AgentDots working={runningCount > 0} label="Agent status" />
        </h2>
        <span className="ml-auto truncate text-[11px] text-muted">
          {feed?.stale ? "Reconnecting…" : updated ? `Updated ${updated}` : ""}
        </span>
        {headerAction}
      </div>
      <p className="sr-only" aria-live="polite" aria-atomic="true">
        {summary}
      </p>
      <div className="flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto px-4 py-4">
        {!snap && feed?.error ? (
          <div role="alert" className="flex flex-col gap-2 rounded-md bg-danger-soft px-3 py-2.5 text-xs text-danger">
            <span>Activity could not be loaded: {feed.error}</span>
            <button type="button" className="self-start font-medium underline underline-offset-2" onClick={() => actions.refresh(true)}>
              Retry
            </button>
          </div>
        ) : null}

        <RailSection title="System space">
          <ComputerStatus snap={snap} now={now} />
        </RailSection>

        <RailSection title="Needs you" count={needs.length}>
          {snap ? <NeedsYou items={needs} /> : <Muted>{feed?.error ? "Unavailable." : "Loading…"}</Muted>}
        </RailSection>

        {pipeCount > 0 ? (
          <RailSection title="Pipelines" count={pipeCount}>
            <RailPipelines pipes={pipes} active={allActive} now={now} onChanged={() => actions.refresh()} />
          </RailSection>
        ) : null}

        <RailSection title="Working on" count={active.length}>
          {!snap ? (
            <Muted>{feed?.error ? "Unavailable." : "Loading…"}</Muted>
          ) : active.length === 0 ? (
            <Muted>
              {pipeCount > 0
                ? "Nothing else is running."
                : "Nothing is running. Your computer is not doing any Clipdesk work."}
            </Muted>
          ) : (
            <ul className="divide-y divide-border overflow-hidden rounded-md bg-surface ring-surface">
              {active.map((a) => (
                <RunningItem key={`${a.source}:${a.id}`} a={a} now={now} actions={actions} />
              ))}
            </ul>
          )}
        </RailSection>

        <RailSection title="What to do">
          {snap ? <NextStepCard step={step} /> : <Muted>{feed?.error ? "Unavailable." : "Loading…"}</Muted>}
        </RailSection>

        {/* Page context and model status: layout owned by right-rail.tsx (workstream G). */}
        <RailPageContext />

        <RailSection title="Recently stopped" count={stopped.length}>
          {snap ? <StoppedList items={stopped} now={now} actions={actions} /> : <Muted>{feed?.error ? "Unavailable." : "Loading…"}</Muted>}
        </RailSection>
      </div>
    </div>
  );
}

/* ---------------------------------------------------------- desktop rail */

function readPref(): RailPref {
  try {
    const v = localStorage.getItem(STORAGE_KEY);
    return v === "open" || v === "closed" ? v : "auto";
  } catch {
    return "auto";
  }
}

function writePref(v: RailPref) {
  try {
    localStorage.setItem(STORAGE_KEY, v);
  } catch {
    /* storage unavailable: the choice lasts for this page only */
  }
}

/** Compact strip shown while the rail is collapsed. */
function CollapsedStrip({ onExpand, controls }: { onExpand: () => void; controls: string }) {
  const feed = useActivityFeed();
  const snap = feed?.snap ?? null;
  const w = snap?.worker;
  const running = (snap?.active ?? []).filter((a) => effectiveStatus(a) === "running").length;
  const total = snap?.active.length ?? 0;
  const name = w?.device_name ?? "Computer";
  let computer: { tone: "muted" | "success" | "danger"; label: string };
  if (!w || w.paired == null) computer = { tone: "muted", label: "Computer status unknown" };
  else if (w.paired === false) computer = { tone: "muted", label: "No computer connected" };
  else if (w.online === true) computer = { tone: "success", label: `${name} online` };
  else if (w.online === false) computer = { tone: "danger", label: `${name} offline` };
  else computer = { tone: "muted", label: `${name} status unknown` };
  const label = `Show activity panel. ${computer.label}. ${total ? `${total} active, ${running} running.` : "Nothing running."}`;
  return (
    <button
      type="button"
      onClick={onExpand}
      aria-expanded={false}
      aria-controls={controls}
      aria-label={label}
      title={label}
      className="flex h-full w-full flex-col items-center gap-4 py-4 text-muted transition hover:bg-surface-2 hover:text-text"
    >
      <span aria-hidden className="text-sm">«</span>
      <span aria-hidden className="flex flex-col items-center gap-1">
        <Icon name="chip" size={16} />
        <span
          className={`h-1.5 w-1.5 rounded-full ${
            computer.tone === "success" ? "bg-success" : computer.tone === "danger" ? "bg-danger" : "bg-surface-3"
          }`}
        />
      </span>
      {total > 0 && (
        <span aria-hidden className="flex flex-col items-center gap-1">
          <span className={`h-1.5 w-1.5 rounded-full ${running ? "bg-hi ring-1 ring-text animate-live" : "bg-surface-3"}`} />
          <span className="font-mono text-xs tabular-nums text-text">{total}</span>
        </span>
      )}
      <span aria-hidden className="folio [writing-mode:vertical-rl]">Activity</span>
    </button>
  );
}

/**
 * The right-hand context rail on lg+ screens: open (≈300 px) or collapsed to
 * a 52 px strip. The choice is remembered; until one is made it is collapsed
 * on lg and open on xl+, so the main column never gets cramped.
 */
export function ContextRail() {
  const [pref, setPref] = useState<RailPref>("auto");
  const bodyId = useId();
  const titleId = useId();

  useEffect(() => setPref(readPref()), []);

  const set = (v: RailPref) => {
    setPref(v);
    writePref(v);
  };
  const collapse = () => set("closed");
  const expand = () => set("open");

  const collapseBtn = (
    <button
      type="button"
      onClick={collapse}
      aria-expanded={true}
      aria-controls={bodyId}
      aria-label="Collapse activity panel"
      className="shrink-0 rounded-md p-1.5 text-muted transition hover:bg-surface-2 hover:text-text"
    >
      <span aria-hidden>»</span>
    </button>
  );

  // In "auto" both forms are rendered and CSS picks one per breakpoint, so
  // there is no flash before the stored choice is read.
  const width =
    pref === "open" ? "w-[300px]" : pref === "closed" ? "w-[52px]" : "w-[52px] xl:w-[300px]";
  const showBody = pref === "open" ? "flex" : pref === "closed" ? "hidden" : "hidden xl:flex";
  const showStrip = pref === "open" ? "hidden" : pref === "closed" ? "flex" : "flex xl:hidden";

  return (
    <aside
      aria-labelledby={titleId}
      className={`sticky top-0 hidden h-[100dvh] shrink-0 self-start border-l border-border bg-surface motion-safe:transition-[width] motion-safe:duration-2 motion-safe:ease-out lg:block ${width}`}
    >
      <div id={bodyId} className={`${showBody} h-full min-h-0 flex-col`}>
        {/* Not mounted while collapsed by choice: no 1 s clock for a hidden panel. */}
        {pref !== "closed" && <RailBody headerAction={collapseBtn} titleId={titleId} />}
      </div>
      <div className={`${showStrip} h-full`}>
        <CollapsedStrip onExpand={expand} controls={bodyId} />
      </div>
    </aside>
  );
}

/* ---------------------------------------------------- small screens sheet */

/** Header button below lg: opens the same rail content as a sheet. */
export function ActivityButton() {
  const feed = useActivityFeed();
  const [open, setOpen] = useState(false);
  const pathname = usePathname();
  const panelRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const titleId = useId();
  const active = feed?.snap?.active ?? [];
  const running = active.filter((a) => effectiveStatus(a) === "running").length;

  useEffect(() => setOpen(false), [pathname]);

  useEffect(() => {
    if (!open) return;
    const panel = panelRef.current;
    const selector =
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
    panel?.querySelector<HTMLElement>(selector)?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        return;
      }
      if (e.key !== "Tab" || !panel) return;
      const items = Array.from(panel.querySelectorAll<HTMLElement>(selector));
      if (items.length === 0) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    const trigger = triggerRef.current;
    return () => {
      document.removeEventListener("keydown", onKey);
      trigger?.focus();
    };
  }, [open]);

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setOpen(true)}
        aria-haspopup="dialog"
        aria-expanded={open}
        className="flex items-center gap-2 rounded-md bg-surface px-3 py-1.5 text-sm ring-surface transition hover:bg-surface-2 lg:hidden"
      >
        {running > 0 ? <LiveDot tone="accent" label="Work running" /> : null}
        Activity
        {active.length > 0 && (
          <span className="font-mono text-xs tabular-nums text-muted">
            {active.length}
            <span className="sr-only"> active</span>
          </span>
        )}
      </button>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/50" onClick={() => setOpen(false)} aria-hidden />
          <div
            ref={panelRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby={titleId}
            className="absolute right-0 top-0 flex h-full w-full max-w-sm flex-col border-l border-border bg-surface shadow-float"
          >
            <RailBody
              titleId={titleId}
              headerAction={
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  aria-label="Close activity"
                  className="shrink-0 rounded-md p-1.5 text-muted transition hover:bg-surface-2 hover:text-text"
                >
                  <Icon name="close" size={16} />
                </button>
              }
            />
          </div>
        </div>
      )}
    </>
  );
}
