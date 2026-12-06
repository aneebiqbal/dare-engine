"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { effectiveStatus, elapsed, humanize, liveJobId as liveJobIdFor, relativeTime } from "@/lib/dashboard-api";
import type { ActivityItem } from "@/lib/dashboard-api";
import { Icon } from "@/components/icons";
import { LiveDot } from "@/components/work";
import { LiveOutput } from "@/components/live-output";
import type { ActivitySnapshot } from "@/components/activity-provider";
import { useChromeStats } from "./state";
import { ArtMark } from "./remote-art";
import { Equalizer, StageTrack } from "./remote-gauges";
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
import { BigNumber, Chip, Empty, Eyebrow, IconButton, KeyValue } from "./remote-ui";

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

/** Live guidance, applied by the server at the run's next checkpoint. */
function GuideControl({ onSubmit }: { onSubmit: (text: string) => void }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  if (!open) {
    return <IconButton label="Guide at the next checkpoint" onClick={() => setOpen(true)}><Icon name="spark" size={15} /></IconButton>;
  }
  return (
    <form
      className="flex flex-col gap-2 border-y border-border py-3"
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
      <div className="flex items-center gap-4">
        <button type="submit" disabled={!text.trim()} className="text-xs font-medium text-accent disabled:opacity-40">
          Send guidance
        </button>
        <button type="button" onClick={() => setOpen(false)} className="text-xs text-muted hover:text-text">
          Cancel
        </button>
      </div>
    </form>
  );
}

/* --------------------------------------------------------------------- now */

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
  const waiting = active.filter((a) => ["queued", "waiting_for_worker"].includes(effectiveStatus(a)));
  const job = item ? liveJobIdFor(item) : null;
  const exec = item ? executionSeconds(item) : null;
  const queued = item ? queuedSeconds(item) : null;
  const stage = item?.progress?.done ?? (item ? stageIndex(item) : -1);
  const stageTotal = item?.progress?.total ?? 12;
  const title = item ? titleFor(item, ideas) : "";

  return (
    <div className="flex flex-col gap-5">
      {/* status: organism + one line of state */}
      <div className="flex items-center gap-3">
        <RemoteBrain
          state={state}
          size={56}
          playing={playing}
          done={item && stage >= 0 ? stage : undefined}
          total={stageTotal}
          className="shrink-0"
        />
        <div className="min-w-0 flex-1">
          <p className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
            Brain · <span className="text-accent">{meta.label}</span>
          </p>
          <p className="mt-1 text-xs leading-relaxed text-muted text-balance">
            {item ? `${taskTypeOf(item)}${item.channel_name ? ` · ${item.channel_name}` : ""}` : meta.detail}
          </p>
        </div>
        <Equalizer active={Boolean(job)} />
      </div>

      {item ? (
        <section className="flex flex-col gap-3 border-y border-border py-4">
          <div className="flex items-baseline justify-between gap-2">
            <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-accent">{operationFor(item)}</span>
            <span className="font-mono text-[10px] tabular-nums text-muted">{elapsed(item.started_at, now) ?? "—"}</span>
          </div>

          <h2 className="font-display text-[1.5rem] font-semibold leading-[1.02] tracking-[-0.03em]">{title}</h2>
          <p className="font-mono text-[10.5px] text-muted">
            {taskTypeOf(item)}
            {item.model ?? item.child?.model ? ` · ${item.model ?? item.child?.model}` : ""}
            {item.channel_name ? ` · ${item.channel_name}` : ""}
          </p>

          <StageTrack done={stage >= 0 ? stage : 0} total={stageTotal} live={stage >= 0} />
          <div className="flex items-center justify-between font-mono text-[10px] text-muted">
            <span>{progressLabel(item) ?? "Running"}</span>
            <span>
              {exec != null ? `ran ${Math.round(exec)}s` : "executing"}
              {queued != null && queued > 0 ? ` · waited ${Math.round(queued)}s` : ""}
            </span>
          </div>

          {job ? (
            <LiveOutput jobId={job} compact />
          ) : item.detail ? (
            <p className="text-xs leading-relaxed text-muted">{item.detail}</p>
          ) : null}

          <div className="flex items-center gap-2 pt-1">
            {item.href ? (
              <button
                type="button"
                onClick={() => onOpen(item.href!)}
                className="inline-flex items-center gap-2 rounded-full border-[1.5px] border-text bg-hi px-4 py-2 text-sm font-medium text-hi-ink transition duration-1 ease-out hover:shadow-[3px_3px_0_0_var(--text)] active:scale-[0.97]"
              >
                Open {taskTypeOf(item).toLowerCase()}
                <Icon name="arrow" size={13} />
              </button>
            ) : null}
            {item.pause ? <IconButton label="Pause this mission" onClick={() => onPause(item)}><Icon name="pause" size={15} /></IconButton> : null}
            {item.cancel ? (
              <IconButton label="Stop this mission" danger onClick={() => onStop(item)}>
                <Icon name="stop" size={15} />
              </IconButton>
            ) : null}
            {item.instruct ? <GuideControl onSubmit={(text) => onGuide(item, text)} /> : null}
          </div>
        </section>
      ) : (
        <section className="flex flex-col gap-2 border-y border-border py-4">
          <p className="text-sm leading-relaxed text-muted">{meta.detail}</p>
          <Link href={stats.next.href} className="inline-flex items-center gap-2 text-sm font-medium text-accent">
            {stats.next.label} <Icon name="arrow" size={13} />
          </Link>
        </section>
      )}

      {/* three numbers, measured */}
      <section className="grid grid-cols-3 gap-3">
        <BigNumber value={running.length} label="Generating" tone={running.length ? "hi" : "default"} />
        <BigNumber value={waiting.length} label="Waiting" />
        <BigNumber value={deliveredToday(delivered).length} label="Done today" />
      </section>

      {/* newest artifact */}
      <section className="flex flex-col gap-2">
        <Eyebrow>Latest deliverable</Eyebrow>
        {latest ? (
          <Link href={latest.href ?? "#"} className="group flex items-center gap-3">
            <span className="block h-11 w-11 shrink-0 overflow-hidden rounded-md">
              <ArtMark seed={latest.title} label="" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-medium group-hover:text-accent">{latest.title}</span>
              <span className="block truncate font-mono text-[10px] uppercase tracking-[0.08em] text-muted">
                {latest.channel ?? "Clipdesk"} · {humanize(latest.kind)} · {relativeTime(latest.at, now) ?? ""}
              </span>
            </span>
            <Icon name="arrow" size={13} className="shrink-0 text-muted transition-transform duration-1 ease-out group-hover:translate-x-0.5" />
          </Link>
        ) : (
          <Empty>Nothing delivered yet.</Empty>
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
      <div className="flex min-h-[46vh] flex-col items-center justify-center gap-4 text-center">
        <p className="font-display text-[2rem] font-semibold leading-[0.95] tracking-[-0.03em]">Nothing queued</p>
        <Empty>Start research and it will appear here in seconds.</Empty>
        {snap.worker?.paired === false ? (
          <Link href="/settings/devices" className="inline-flex items-center gap-2 text-sm font-medium text-accent">
            Connect your computer <Icon name="arrow" size={13} />
          </Link>
        ) : null}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex items-center gap-2">
        <Eyebrow>Up next</Eyebrow>
        <span className="flex-1 border-t border-border" />
        <span className="font-mono text-[10px] text-muted">{waiting.length}</span>
      </div>

      {waitingMode ? (
        <div className="flex flex-col gap-1 border-l-2 border-needs pl-3">
          <p className="text-xs font-medium text-needs">Held by the operating mode.</p>
          <p className="text-[11px] leading-relaxed text-muted">Not failed — choose a mode that admits this work.</p>
          <button type="button" onClick={onPrioritize} className="mt-1 self-start text-xs font-medium text-accent underline decoration-border underline-offset-4">
            Choose a mode
          </button>
        </div>
      ) : null}

      {groups.map(([cap, items]) => (
        <section key={cap} className="flex flex-col">
          <div className="flex items-center gap-2 pb-1">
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
                  <li key={a.id} className="border-b border-border last:border-0">
                    <button type="button" onClick={() => toggle(a.id)} aria-expanded={open} className="flex w-full items-start gap-3 py-3 text-left">
                      <span className="w-6 shrink-0 font-display text-lg font-semibold leading-none tracking-[-0.03em] text-muted">
                        {String(n).padStart(2, "0")}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium">{titleFor(a, ideas)}</span>
                        <span className="mt-0.5 block truncate font-mono text-[10px] text-muted">
                          {a.channel_name ?? "Any channel"} · {taskTypeOf(a)}
                          {a.model ? ` · ${a.model}` : ""}
                        </span>
                        <span className="mt-1.5 block">
                          <Chip tone={status === "failed" ? "danger" : status === "paused" ? "muted" : "hi"}>
                            {waitingReason(a)}
                          </Chip>
                        </span>
                      </span>
                      <Icon name="arrow" size={13} className={`mt-1 shrink-0 text-muted transition-transform duration-2 ease-out ${open ? "-rotate-90" : ""}`} />
                    </button>
                    {open ? (
                      <div className="flex flex-col gap-2 pb-4 pl-9 pr-1">
                        {progressLabel(a) ? <KeyValue label="Stage" value={progressLabel(a)} /> : null}
                        {a.detail ? <p className="text-[11px] leading-relaxed text-muted">{a.detail}</p> : null}
                        {a.sources?.evidence != null ? <KeyValue label="Evidence" value={`${a.sources.evidence} saved`} /> : null}
                        <div className="mt-1 flex flex-wrap items-center gap-4">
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
    <div className="flex flex-col gap-5">
      <div className="grid grid-cols-2 gap-4 border-b border-border pb-4">
        <BigNumber value={today.length} label="Delivered today" tone={today.length ? "hi" : "default"} />
        <div className="flex flex-col gap-1.5">
          <span className="font-display text-[2.1rem] font-semibold leading-[0.9] tracking-[-0.035em] tabular-nums">{hour.length}</span>
          <span className="font-mono text-[0.66rem] uppercase tracking-[0.14em] text-muted">Last hour</span>
        </div>
      </div>

      {items.length === 0 ? (
        <div className="flex min-h-[46vh] flex-col items-center justify-center gap-4 text-center">
          <p className="font-display text-[2rem] font-semibold leading-[0.95] tracking-[-0.03em]">Nothing delivered yet</p>
          <Empty>Finished research, scripts and packages appear here — never failed jobs.</Empty>
        </div>
      ) : (
        <ul className="flex flex-col">
          {items.map((d) => {
            const body = (
              <>
                <span className="block h-10 w-10 shrink-0 overflow-hidden rounded-md">
                  <ArtMark seed={d.title} label="" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium">{d.title}</span>
                  <span className="block truncate font-mono text-[10px] uppercase tracking-[0.08em] text-muted">
                    {d.channel ?? "Clipdesk"} · {humanize(d.kind)}
                    {d.package === "pending" ? " · packaging" : ""} · {relativeTime(d.at, now) ?? ""}
                  </span>
                </span>
                <span className="mt-1 shrink-0 text-muted">
                  <Icon name={TONE_ICON[d.tone] ?? "check"} size={14} />
                </span>
              </>
            );
            return (
              <li key={d.id} className="border-b border-border last:border-0">
                {d.href ? (
                  <Link href={d.href} className="group flex items-center gap-3 py-2.5">
                    {body}
                  </Link>
                ) : (
                  <div className="flex items-center gap-3 py-2.5">{body}</div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
