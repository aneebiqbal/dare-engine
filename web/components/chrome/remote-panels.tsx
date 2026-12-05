"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { effectiveStatus, elapsed, humanize, liveJobId as liveJobIdFor, relativeTime } from "@/lib/dashboard-api";
import type { ActivityItem } from "@/lib/dashboard-api";
import { LiveOutput } from "@/components/live-output";
import { LiveDot } from "@/components/work";
import type { ActivitySnapshot } from "@/components/activity-provider";
import { useChromeStats } from "./state";
import { ArtMark, TaskArt } from "./remote-art";
import { Equalizer, StageRing } from "./remote-gauges";
import {
  BRAIN_META,
  brainStateFor,
  capabilityOf,
  deliveredItems,
  deliveredLastHour,
  deliveredToday,
  executionSeconds,
  operationFor,
  progressLabel,
  queuedSeconds,
  stageIndex,
  taskTypeOf,
  titleFor,
  waitingReason,
  type Capability,
} from "./remote-model";
import { RemoteBrain } from "./remote-brain";
import { BigNumber, Empty, Eyebrow, KeyValue } from "./remote-ui";

function useNow(intervalMs = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(id);
  }, [intervalMs]);
  return now;
}

export const CAP_TONE: Record<Capability, string> = {
  Scripts: "bg-hi",
  Research: "bg-lavender",
  Intelligence: "bg-coral",
  Media: "bg-success",
  Production: "bg-muted",
};

const CAP_ORDER: Capability[] = ["Scripts", "Research", "Intelligence", "Media", "Production"];

/* --------------------------------------------------------------------- now */

/** Live guidance for the run, applied by the server at its next checkpoint. */
function GuideForm({ onSubmit }: { onSubmit: (text: string) => void }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="text-xs font-medium text-accent underline decoration-border underline-offset-4"
      >
        Guide at the next checkpoint
      </button>
    );
  }
  return (
    <form
      className="flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit(text);
        setText("");
        setOpen(false);
      }}
    >
      <label className="sr-only" htmlFor="rm-guide">
        Guidance for the next checkpoint
      </label>
      <input
        id="rm-guide"
        autoFocus
        value={text}
        onChange={(e) => setText(e.target.value)}
        maxLength={280}
        placeholder="e.g. more real failures, less theory"
        className="w-full border-b border-text bg-transparent pb-1.5 text-sm text-text placeholder:text-muted focus:outline-none"
      />
      <div className="flex gap-3">
        <button type="submit" disabled={!text.trim()} className="text-xs font-medium text-accent disabled:opacity-40">
          Send
        </button>
        <button type="button" onClick={() => setOpen(false)} className="text-xs text-muted hover:text-text">
          Cancel
        </button>
      </div>
    </form>
  );
}

export function NowView({
  snap,
  active,
  playing,
  onOpen,
  onPause,
  onStop,
  onGuide,
}: {
  snap: ActivitySnapshot;
  active: ActivityItem[];
  playing: boolean;
  onOpen: (href: string) => void;
  onPause: (a: ActivityItem) => void;
  onStop: (a: ActivityItem) => void;
  onGuide: (a: ActivityItem, text: string) => void;
}) {
  const stats = useChromeStats();
  const now = useNow();
  const { state, item } = brainStateFor(active, snap.worker);
  const meta = BRAIN_META[state];
  const ideas = snap.ideas ?? [];
  const delivered = useMemo(() => deliveredItems(snap.recent ?? [], ideas), [snap.recent, ideas]);
  const latest = delivered[0] ?? null;
  const running = active.filter((a) => effectiveStatus(a) === "running");
  const waiting = active.filter((a) => effectiveStatus(a) !== "running");
  const job = item ? liveJobIdFor(item) : null;
  const exec = item ? executionSeconds(item) : null;
  const queued = item ? queuedSeconds(item) : null;
  const stage = item?.progress?.done ?? (item ? stageIndex(item) : -1);
  const stageTotal = item?.progress?.total ?? 12;
  const title = item ? titleFor(item, ideas) : "";

  return (
    <div className="flex flex-col gap-5">
      {/* status instrument: organism + what the Brain is doing */}
      <div className="flex items-center gap-3">
        <RemoteBrain
          state={state}
          size={54}
          playing={playing}
          done={item && stage >= 0 ? stage : undefined}
          total={stageTotal}
          className="shrink-0"
        />
        <div className="min-w-0 flex-1">
          <p className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
            Brain · <span className="text-accent">{meta.label}</span>
          </p>
          <p className="mt-1 truncate text-xs leading-relaxed text-muted">
            {item ? `${taskTypeOf(item)}${item.channel_name ? ` · ${item.channel_name}` : ""}` : meta.detail}
          </p>
        </div>
        <Equalizer active={Boolean(job)} />
      </div>

      {/* the live job */}
      {item ? (
        <section className="flex flex-col gap-3 rounded-md border border-border bg-surface p-3.5">
          <div className="flex items-center justify-between gap-2">
            <span className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.14em] text-text">
              <LiveDot tone={running.length ? "accent" : "muted"} label={meta.label} />
              {operationFor(item)}
            </span>
            <span className="font-mono text-[10px] tabular-nums text-muted">{elapsed(item.started_at, now) ?? "—"}</span>
          </div>

          <h2 className="font-display text-xl font-semibold leading-tight tracking-[-0.03em]">{title}</h2>
          <p className="font-mono text-[11px] text-muted">
            {taskTypeOf(item)}
            {item.model ?? item.child?.model ? ` · ${item.model ?? item.child?.model}` : ""}
            {item.channel_name ? ` · ${item.channel_name}` : ""}
          </p>

          {job ? (
            <LiveOutput jobId={job} compact />
          ) : item.detail ? (
            <p className="text-xs leading-relaxed text-muted">{item.detail}</p>
          ) : null}

          <div className="flex items-center gap-3 border-t border-border pt-2.5">
            <StageRing done={stage >= 0 ? stage : 0} total={stageTotal} label={`Stage ${stage + 1} of ${stageTotal}`} live={stage >= 0} />
            <div className="flex flex-col gap-0.5 font-mono text-[10px] text-muted">
              <span>{progressLabel(item) ?? "Running"}</span>
              <span>
                {exec != null ? `ran ${Math.round(exec)}s` : "executing"}
                {queued != null && queued > 0 ? ` · waited ${Math.round(queued)}s` : ""}
              </span>
              {item.queue_ahead != null ? <span>{item.queue_ahead} ahead in the lane</span> : null}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {item.href ? (
              <button
                type="button"
                onClick={() => onOpen(item.href!)}
                className="inline-flex items-center gap-2 rounded-full border-[1.5px] border-text bg-hi px-3.5 py-2 text-xs font-medium text-hi-ink transition duration-1 ease-out hover:shadow-[3px_3px_0_0_var(--text)] active:scale-[0.97]"
              >
                Open {taskTypeOf(item).toLowerCase()}
                <span aria-hidden>→</span>
              </button>
            ) : null}
            {item.pause ? (
              <button
                type="button"
                onClick={() => onPause(item)}
                className="rounded-full border-[1.5px] border-text px-3.5 py-2 text-xs font-medium transition duration-1 ease-out hover:bg-text hover:text-bg"
              >
                Pause mission
              </button>
            ) : null}
            {item.cancel ? (
              <button
                type="button"
                onClick={() => onStop(item)}
                className="rounded-full border-[1.5px] border-danger px-3.5 py-2 text-xs font-medium text-danger transition duration-1 ease-out hover:bg-danger-soft"
              >
                Stop
              </button>
            ) : null}
            {item.instruct ? <GuideForm onSubmit={(text) => onGuide(item, text)} /> : null}
          </div>
        </section>
      ) : (
        <section className="flex flex-col gap-2 rounded-md border border-border bg-surface p-3.5">
          <p className="text-sm leading-relaxed text-muted">{meta.detail}</p>
          <Link href={stats.next.href} className="inline-flex items-center gap-2 text-sm font-medium text-accent">
            {stats.next.label} <span aria-hidden>→</span>
          </Link>
        </section>
      )}

      {/* the three numbers that matter */}
      <section className="grid grid-cols-3 gap-3 border-y border-border py-3">
        <BigNumber value={running.length} label="Generating" tone={running.length ? "hi" : "default"} />
        <BigNumber value={waiting.length} label="Waiting" />
        <BigNumber value={deliveredToday(delivered).length} label="Done today" />
      </section>

      {/* the newest artifact, as a shelf piece */}
      <section className="flex flex-col gap-2">
        <Eyebrow>Latest deliverable</Eyebrow>
        {latest ? (
          <Link href={latest.href ?? "#"} className="group flex items-center gap-3">
            <span className="block h-16 w-24 shrink-0 overflow-hidden rounded-sm">
              <ArtMark seed={latest.title} label="" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-medium group-hover:text-accent">{latest.title}</span>
              <span className="block truncate font-mono text-[10px] uppercase tracking-[0.08em] text-muted">
                {latest.channel ?? "Clipdesk"} · {humanize(latest.kind)} · {relativeTime(latest.at, now) ?? ""}
              </span>
            </span>
          </Link>
        ) : (
          <Empty>Nothing delivered yet. Finished research and scripts land here.</Empty>
        )}
      </section>
    </div>
  );
}

/* ------------------------------------------------------------------- queue */

export function QueueView({
  snap,
  active,
  waitingMode,
  onPrioritize,
  onResume,
  onStop,
}: {
  snap: ActivitySnapshot;
  active: ActivityItem[];
  waitingMode: boolean;
  onPrioritize: () => void;
  onResume: (a: ActivityItem) => void;
  onStop: (a: ActivityItem) => void;
}) {
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [showAll, setShowAll] = useState(false);
  const ideas = snap.ideas ?? [];
  const waiting = active
    .filter((a) => effectiveStatus(a) !== "running")
    .sort((a, b) => {
      const qa = a.queue_ahead ?? Number.MAX_SAFE_INTEGER;
      const qb = b.queue_ahead ?? Number.MAX_SAFE_INTEGER;
      return qa - qb || (a.started_at ?? "").localeCompare(b.started_at ?? "");
    });
  const groups = useMemo(() => {
    const map = new Map<Capability, ActivityItem[]>();
    for (const a of waiting) {
      const cap = capabilityOf(a);
      map.set(cap, [...(map.get(cap) ?? []), a]);
    }
    return [...map.entries()].sort((a, b) => CAP_ORDER.indexOf(a[0]) - CAP_ORDER.indexOf(b[0]));
  }, [waiting]);

  const flat = groups.flatMap(([_, items]) => items);
  const visible = showAll ? flat : flat.slice(0, 8);
  let n = 0;

  const toggle = (id: string) =>
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  if (waiting.length === 0) {
    return (
      <div className="flex flex-col gap-4">
        <Empty>Nothing waiting. Start research and it will queue here.</Empty>
        {snap.worker?.paired === false ? (
          <Link href="/settings/devices" className="inline-flex items-center gap-2 text-sm font-medium text-accent">
            Connect your computer <span aria-hidden>→</span>
          </Link>
        ) : null}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <section className="flex flex-col gap-2">
        <Eyebrow>Up next</Eyebrow>
        {waitingMode ? (
          <div className="flex flex-col gap-1 border-l-2 border-needs pl-3">
            <p className="text-sm font-medium text-needs">Autonomy is not admitting background work.</p>
            <p className="text-xs leading-relaxed text-muted">Held by the operating mode, not failed.</p>
            <button type="button" onClick={onPrioritize} className="mt-1 self-start text-xs font-medium text-accent underline decoration-border underline-offset-4">
              Reprioritize
            </button>
          </div>
        ) : null}
      </section>

      {groups.map(([cap, items]) => (
        <section key={cap} className="flex flex-col gap-1">
          <div className="flex items-center gap-2 pb-1 pt-2">
            <span aria-hidden className={`h-2 w-2 rounded-full ${CAP_TONE[cap]}`} />
            <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">{cap}</span>
            <span className="flex-1 border-t border-border" />
            <span className="font-mono text-[10px] text-muted">{items.length}</span>
          </div>
          <ol>
            {visible
              .filter((a) => capabilityOf(a) === cap)
              .map((a) => {
                n += 1;
                const open = expanded.has(a.id);
                const status = effectiveStatus(a);
                return (
                  <li key={a.id} className="border-b border-border">
                    <button
                      type="button"
                      onClick={() => toggle(a.id)}
                      aria-expanded={open}
                      className="flex w-full items-start gap-3 py-3 text-left"
                    >
                      <span className="w-7 shrink-0 font-display text-xl font-semibold leading-none tracking-[-0.03em] text-muted">
                        {String(n).padStart(2, "0")}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium">{titleFor(a, ideas)}</span>
                        <span className="mt-0.5 block truncate font-mono text-[10px] text-muted">
                          {a.channel_name ?? "Any channel"} · {taskTypeOf(a)}
                          {a.model ? ` · ${a.model}` : ""}
                        </span>
                        <span
                          className={`mt-1.5 block h-8 w-24 overflow-hidden rounded-sm ${status === "failed" ? "ring-1 ring-danger" : ""}`}
                        >
                          <ArtMark seed={titleFor(a, ideas)} label="" />
                        </span>
                        <span className={`mt-1.5 block font-mono text-[9.5px] uppercase tracking-[0.1em] ${status === "failed" ? "text-danger" : "text-muted"}`}>
                          {waitingReason(a)}
                        </span>
                      </span>
                      <span aria-hidden className="mt-1 text-muted">
                        {open ? "–" : "+"}
                      </span>
                    </button>
                    {open ? (
                      <div className="flex flex-col gap-2 pb-4 pl-10 pr-2">
                        {progressLabel(a) ? <KeyValue label="Stage" value={progressLabel(a)} /> : null}
                        {a.detail ? <p className="text-xs leading-relaxed text-muted">{a.detail}</p> : null}
                        {a.sources?.evidence != null ? <KeyValue label="Evidence" value={`${a.sources.evidence} saved`} /> : null}
                        <div className="mt-1 flex flex-wrap gap-4">
                          {a.resume ? (
                            <button type="button" onClick={() => onResume(a)} className="text-xs font-medium text-accent underline decoration-border underline-offset-4">
                              Bring forward
                            </button>
                          ) : null}
                          {a.cancel ? (
                            <button type="button" onClick={() => onStop(a)} className="text-xs font-medium text-danger underline decoration-danger/40 underline-offset-4">
                              Cancel
                            </button>
                          ) : null}
                        </div>
                      </div>
                    ) : null}
                  </li>
                );
              })}
          </ol>
        </section>
      ))}

      {flat.length > 8 ? (
        <button
          type="button"
          onClick={() => setShowAll((v) => !v)}
          className="self-start text-xs font-medium text-accent underline decoration-border underline-offset-4"
        >
          {showAll ? "Show preview" : `Show all ${flat.length}`}
        </button>
      ) : null}
    </div>
  );
}

/* --------------------------------------------------------------- delivered */

const TONE_ICON: Record<string, string> = {
  script: "scroll",
  research: "search",
  idea: "spark",
  production: "film",
  claim: "check",
};

export function DeliveredView({ snap }: { snap: ActivitySnapshot }) {
  const now = useNow(30_000);
  const items = useMemo(() => deliveredItems(snap.recent ?? [], snap.ideas ?? []), [snap.recent, snap.ideas]);
  const today = deliveredToday(items, now);
  const hour = deliveredLastHour(items, now);

  return (
    <div className="flex flex-col gap-6">
      <section className="flex items-end justify-between gap-4">
        <BigNumber value={today.length} label="Delivered today" tone={today.length ? "hi" : "default"} />
        <div className="flex flex-col items-end gap-1.5 pb-1">
          <span className="font-display text-[1.5rem] font-semibold leading-none tracking-[-0.03em] tabular-nums">{hour.length}</span>
          <span className="font-mono text-[0.66rem] uppercase tracking-[0.14em] text-muted">Last hour</span>
        </div>
      </section>

      {items.length === 0 ? (
        <div className="flex flex-col gap-4">
          <div className="h-32 overflow-hidden rounded-md">
            <TaskArt seed="nothing-delivered-yet" label="" wide />
          </div>
          <Empty>Nothing delivered yet. Finished research, scripts and packages appear here — never failed jobs.</Empty>
        </div>
      ) : (
        <ul className="grid grid-cols-2 gap-x-3 gap-y-4">
          {items.map((d) => {
            const body = (
              <>
                <span className="relative block aspect-video w-full overflow-hidden rounded-sm">
                  <ArtMark seed={d.title} label="" />
                  <span className="absolute bottom-1.5 right-1.5 rounded-full bg-bg/85 p-1 text-text">
                    <svg viewBox="0 0 24 24" width="10" height="10" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden>
                      <path d={TONE_PATH[TONE_ICON[d.tone]] ?? TONE_PATH.check} strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  </span>
                </span>
                <span className="mt-1.5 block truncate text-xs font-medium">{d.title}</span>
                <span className="block truncate font-mono text-[9.5px] uppercase tracking-[0.08em] text-muted">
                  {d.channel ?? "Clipdesk"} · {relativeTime(d.at, now) ?? ""}
                </span>
              </>
            );
            return (
              <li key={d.id} className="animate-pop">
                {d.href ? (
                  <Link href={d.href} className="block transition-opacity hover:opacity-80">
                    {body}
                  </Link>
                ) : (
                  body
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

const TONE_PATH: Record<string, string> = {
  scroll: "M5 4h11a2 2 0 0 1 2 2v13a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6M9 9h6M9 13h6",
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM20 20l-3.5-3.5",
  spark: "M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M18 6l-2.5 2.5M8.5 15.5 6 18",
  film: "M3 4h18v16H3zM7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4",
  check: "m5 13 4 4L19 7",
};
