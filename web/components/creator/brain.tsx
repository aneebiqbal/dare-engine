"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Block, Go, Ledger, LedgerRow, PageHead, Split, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { CreativeIdentity } from "@/components/creative-identity";
import { LiveOutput } from "@/components/live-output";
import { BrainCanvas } from "@/components/landing/brain-canvas";
import { useThemeTone } from "@/components/theme";
import {
  BRAIN_META,
  brainStateFor,
  operationFor,
  progressLabel,
  stageIndex,
  taskTypeOf,
  titleFor,
  type Capability,
  deliveredItems,
} from "@/components/chrome/remote-model";
import { useActivityFeed } from "@/components/activity-provider";
import { Button, Dialog, Mark, Select, Skeleton, Status, Textarea, useToast } from "@/components/ui";
import {
  channelApi,
  errorText,
  type ChannelMemory,
  type ChannelPersonasView,
  type MemoryRecord,
} from "@/lib/channel-api";
import {
  dashboardRequest,
  effectiveStatus,
  humanize,
  liveJobId,
  relativeTime,
  type ActivityItem,
  type IdeaSummary,
} from "@/lib/dashboard-api";
import { useChromeStats } from "@/components/chrome/state";

/**
 * My Brain: a capability workspace, not a chat beside a list.
 *
 * The organism is driven by the canonical execution projection shared with the
 * Activity remote, so what it shows is what the computer is actually doing.
 * Each capability names its live work, its recent real output and one way in.
 * Memory is inspectable and correctable through the existing creative-brief
 * routes; nothing here invents a state.
 */

type Msg = { id: string | null; role: string; text: string; intent: string | null; at: string | null };
type ChannelLite = { id: string; name: string };
type Proposal = { version?: number | null; status?: string | null; created_at?: string | null; approved_at?: string | null };
type StrategyView = { approved: Proposal | null; draft: Proposal | null; migrated?: boolean };

/** The eight capabilities the brief names, mapped onto real work. */
type CapId =
  | "research"
  | "discovery"
  | "development"
  | "writing"
  | "verification"
  | "production"
  | "memory"
  | "learning";

type Cap = {
  id: CapId;
  label: string;
  blurb: string;
  /** Presentation mapping of the server's own kind/stage onto a capability. */
  match: (kind: string, stage: string) => boolean;
  /** Deliverable tones that count as this capability's output. */
  tone: string[];
  href: string;
  action: string;
};

const CAPS: Cap[] = [
  {
    id: "research",
    label: "Research",
    blurb: "Reads public sources and keeps the evidence.",
    match: (k, s) => k.includes("research") || k.includes("deep") || k.includes("topic") || s === "plan",
    tone: ["research"],
    href: "/research",
    action: "New research",
  },
  {
    id: "discovery",
    label: "Discovery",
    blurb: "Finds what already exists around a subject.",
    match: (k, s) => s === "retrieve" || s === "demand" || s === "gap" || k.includes("discover") || k.includes("reference"),
    tone: ["research"],
    href: "/discover",
    action: "Open Discover",
  },
  {
    id: "development",
    label: "Creative development",
    blurb: "Turns evidence into premises, hooks and angles.",
    match: (k, s) =>
      k.includes("idea") || k.includes("deepen") || k.includes("concept") || s === "ideate" || s === "angle" || s === "qualify",
    tone: ["idea"],
    href: "/ideas",
    action: "See ideas",
  },
  {
    id: "writing",
    label: "Writing",
    blurb: "Composes scripts, titles and narration.",
    match: (k, s) => k.includes("script") || k.includes("treatment") || k.includes("story") || s === "script",
    tone: ["script"],
    href: "/ideas",
    action: "Read scripts",
  },
  {
    id: "verification",
    label: "Verification",
    blurb: "Checks claims against the saved evidence.",
    match: (k, s) =>
      k.includes("inference") || k.includes("claim") || k.includes("editorial") || s === "validate" || s === "gate",
    tone: ["claim"],
    href: "/research",
    action: "Review evidence",
  },
  {
    id: "production",
    label: "Production",
    blurb: "Renders, transcribes and packages the cut.",
    match: (k) => k.includes("render") || k.includes("production") || k.includes("transcri") || k.includes("media"),
    tone: ["script", "production"],
    href: "/production",
    action: "Open production",
  },
  {
    id: "memory",
    label: "Memory",
    blurb: "Remembers your channels, feedback and outcomes.",
    match: (k) => k.includes("memory") || k.includes("persona") || k.includes("onboarding") || k.includes("audit"),
    tone: [],
    href: "#knowledge",
    action: "Correct memory",
  },
  {
    id: "learning",
    label: "Learning",
    blurb: "Updates persona and strategy from what you approve.",
    match: (k) => k.includes("feedback") || k.includes("learn") || k.includes("strategy"),
    tone: [],
    href: "#knowledge",
    action: "See strategy",
  },
];

const QUESTIONS = ["What should I make this week?", "What did you learn from my last rejections?", "Which of my topics is going stale?"];const COMMANDS = [
  "Find something worth filming today",
  "Research this opportunity",
  "Give me a more original angle",
  "Compare these concepts",
  "Improve this hook",
  "Write a complete script",
  "Learn from my feedback",
  "Review my channel strategy",
];
/** Mirrors the server's deterministic parse: these two start work the moment they arrive. */
const STARTS_WORK = /^\s*(?:(?:research|investigate|explore|look into)\s+\S|(?:add|create|new|start)\s+(?:a\s+)?(?:new\s+)?topic\s+\S)/i;

const DID: Record<string, string> = {
  add_topic: "Added a topic",
  research: "Research command",
  suggest_topics: "Topic suggestions",
  feedback: "Saved as feedback",
};
const MEMORY_LABEL: Record<string, string> = {
  finding: "Research findings",
  rejected_idea: "Ideas you rejected",
  feedback: "Your feedback",
  outcome: "Outcomes",
};

const text = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v : null);

function toMsg(raw: unknown): Msg | null {
  if (typeof raw !== "object" || raw === null) return null;
  const m = raw as Record<string, unknown>;
  const body = text(m.body) ?? text(m.text);
  if (!body) return null;
  return { id: text(m.id), role: text(m.role) ?? "assistant", text: body, intent: text(m.intent), at: text(m.created_at) };
}

function Bubble({ m }: { m: Msg }) {
  const mine = m.role === "user";
  const did = !mine && m.intent ? DID[m.intent] : null;
  return (
    <li className={`flex flex-col gap-1.5 ${mine ? "items-end" : "items-start"} animate-pop`}>
      <div
        className={`max-w-[88%] whitespace-pre-wrap break-words rounded-[14px] px-4 py-3 text-[0.9375rem] leading-[1.55] ${
          mine ? "bg-text text-bg" : "border border-border bg-surface text-text"
        }`}
      >
        <span className="sr-only">{mine ? "You: " : "Brain: "}</span>
        {m.text}
      </div>
      {did ? <span className="folio px-1">{did}</span> : null}
    </li>
  );
}

/** One remembered record, with why it exists: provenance and when it was seen. */
function MemoryLine({ r }: { r: MemoryRecord }) {
  const when = relativeTime(r.observed_at);
  return (
    <LedgerRow
      title={r.line ?? r.subject ?? "Untitled record"}
      detail={[r.provenance, when].filter(Boolean).join(" · ") || undefined}
    />
  );
}

/* --------------------------------------------------------------- capability */

/** Hub placement on the stage, as fractions of its box (the launch page's radial hubs, turned down). */
const HUB_POS: Record<CapId, { x: number; y: number; side: "left" | "right" | "top" | "bottom" }> = {
  research: { x: 0.3, y: 0.26, side: "left" },
  discovery: { x: 0.24, y: 0.52, side: "left" },
  development: { x: 0.34, y: 0.78, side: "left" },
  writing: { x: 0.7, y: 0.26, side: "right" },
  verification: { x: 0.8, y: 0.52, side: "right" },
  production: { x: 0.68, y: 0.78, side: "right" },
  memory: { x: 0.5, y: 0.08, side: "top" },
  learning: { x: 0.5, y: 0.92, side: "bottom" },
};

const HUB_TRANSFORM: Record<"left" | "right" | "top" | "bottom", string> = {
  left: "translate(calc(-100% - 0.7rem), -50%)",
  right: "translate(0.7rem, -50%)",
  top: "translate(-50%, calc(-100% - 0.7rem))",
  bottom: "translate(-50%, 0.7rem)",
};

function matches(cap: Cap, a: ActivityItem): boolean {
  return cap.match((a.kind ?? "").toLowerCase(), (a.stage ?? "").toLowerCase());
}

function CapabilityBody({
  cap,
  active,
  ideas,
  delivered,
}: {
  cap: Cap;
  active: ActivityItem[];
  ideas: IdeaSummary[];
  delivered: ReturnType<typeof deliveredItems>;
}) {
  const mine = active.filter((a) => matches(cap, a));
  const running = mine.find((a) => effectiveStatus(a) === "running") ?? null;
  const job = running ? liveJobId(running) : null;
  const recent = cap.tone.length ? delivered.filter((d) => cap.tone.includes(d.tone)).slice(0, 3) : [];

  return (
    <>
      {running ? (
        <section className="flex flex-col gap-2 border-y border-border py-3">
          <div className="flex items-baseline justify-between gap-2">
            <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-accent">{operationFor(running)}</span>
            <span className="font-mono text-[10px] tabular-nums text-muted">
              {progressLabel(running) ?? "stage "}
            </span>
          </div>
          <p className="app-h3">{titleFor(running, ideas)}</p>
          <p className="font-mono text-[10.5px] text-muted">
            {taskTypeOf(running)}
            {running.model ? ` · ${running.model}` : ""}
            {running.channel_name ? ` · ${running.channel_name}` : ""}
          </p>
          {job ? <LiveOutput jobId={job} compact /> : running.detail ? <p className="text-xs leading-relaxed text-muted">{running.detail}</p> : null}
        </section>
      ) : (
        <p className="text-[0.8125rem] leading-[1.5] text-muted">
          {mine.length
            ? `${mine.length} in the lane. It runs when the mode admits it.`
            : `Nothing in flight. ${cap.blurb}`}
        </p>
      )}

      {recent.length > 0 ? (
        <section className="flex flex-col gap-2">
          <span className="folio">Recent real output</span>
          <Ledger>
            {recent.map((d) => (
              <LedgerRow
                key={d.id}
                href={d.href ?? undefined}
                title={d.title}
                detail={[humanize(d.kind), relativeTime(d.at)].filter(Boolean).join(" · ")}
              />
            ))}
          </Ledger>
        </section>
      ) : cap.tone.length ? (
        <p className="text-[0.8125rem] leading-[1.5] text-muted">No finished deliverable of this kind yet.</p>
      ) : null}
    </>
  );
}

/** The living network with one hub per capability (launch §03 composition). */
function CapabilityStage({
  caps,
  active,
  ideas,
  selected,
  onSelect,
  tone,
  energy,
}: {
  caps: Cap[];
  active: ActivityItem[];
  ideas: IdeaSummary[];
  selected: CapId;
  onSelect: (id: CapId) => void;
  tone: "light" | "dark";
  energy: number;
}) {
  const [paused, setPaused] = useState(false);
  return (
    <div className="relative min-h-[clamp(19rem,38vw,28rem)] overflow-hidden" data-brain-stage>
      <BrainCanvas
        variant="network"
        tone={tone}
        hub={caps.findIndex((c) => c.id === selected)}
        paused={paused}
        energy={energy}
        className="absolute inset-0 h-full w-full"
      />
      <div role="group" aria-label="Brain capabilities" className="absolute inset-0">
        {caps.map((c, i) => {
          const p = HUB_POS[c.id];
          const mine = active.filter((a) => matches(c, a));
          const running = mine.find((a) => effectiveStatus(a) === "running") ?? null;
          const now = running ?? mine[0] ?? null;
          const isSel = selected === c.id;
          return (
            <button
              key={c.id}
              type="button"
              aria-pressed={isSel}
              onClick={() => onSelect(c.id)}
              title={now ? titleFor(now, ideas) : c.blurb}
              className={`absolute hidden min-h-[2.75rem] items-center gap-2 whitespace-nowrap rounded-full border px-3 text-[0.8125rem] font-[540] tracking-[-0.01em] transition-[background-color,color,border-color] duration-1 ease-out lg:inline-flex ${
                isSel ? "border-text bg-hi text-hi-ink" : "border-border bg-bg/85 text-text hover:border-text"
              }`}
              style={{ left: `${p.x * 100}%`, top: `${p.y * 100}%`, transform: HUB_TRANSFORM[p.side] }}
            >
              <span
                aria-hidden
                className={`h-1.5 w-1.5 shrink-0 rounded-full ${running ? "bg-hi animate-live" : mine.length ? "bg-text" : "bg-border"}`}
              />
              <span aria-hidden className="font-mono text-[0.62rem] uppercase tracking-[0.1em] opacity-60">
                0{i + 1}
              </span>
              {c.label}
            </button>
          );
        })}
      </div>
      <button
        type="button"
        onClick={() => setPaused((v) => !v)}
        aria-pressed={paused}
        className="absolute bottom-0 left-0 inline-flex min-h-[2.75rem] items-center gap-2 rounded-full border border-border bg-bg/80 px-3 font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted transition hover:border-text hover:text-text"
      >
        <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
          {paused ? <path d="M2 1v8l7-4-7-4Z" fill="currentColor" /> : <path d="M2 1h2v8H2zM6 1h2v8H6z" fill="currentColor" />}
        </svg>
        {paused ? "Play" : "Pause"}
        <span className="sr-only"> the Brain animation</span>
      </button>
    </div>
  );
}

/** One capability in focus: what it does, what it is doing, what it has made. */
function CapabilityPanel({
  cap,
  index,
  total,
  active,
  ideas,
  delivered,
}: {
  cap: Cap;
  index: number;
  total: number;
  active: ActivityItem[];
  ideas: IdeaSummary[];
  delivered: ReturnType<typeof deliveredItems>;
}) {
  return (
    <section className="hidden min-w-0 flex-col gap-5 border-l border-border pl-6 md:flex">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="folio">
          0{index + 1} <span className="text-muted">/ 0{total}</span>
        </span>
        <Go href={cap.href}>{cap.action}</Go>
      </div>
      <div key={cap.id} className="flex flex-col gap-4 animate-entry">
        <h3 className="app-h3">{cap.label}</h3>
        <CapabilityBody cap={cap} active={active} ideas={ideas} delivered={delivered} />
      </div>
      <div className="flex gap-1" aria-hidden>
        {Array.from({ length: total }).map((_, i) => (
          <i key={i} className={`h-[3px] flex-1 rounded-full ${i === index ? "bg-hi" : "bg-border"}`} />
        ))}
      </div>
    </section>
  );
}

/** Small screens: every capability as a complete row; nothing depends on the stage. */
function CapabilityList({
  caps,
  active,
  ideas,
  delivered,
}: {
  caps: Cap[];
  active: ActivityItem[];
  ideas: IdeaSummary[];
  delivered: ReturnType<typeof deliveredItems>;
}) {
  return (
    <ol className="flex flex-col border-t border-border md:hidden">
      {caps.map((c, i) => (
        <li key={c.id} className="flex flex-col gap-3 border-b border-border py-5">
          <div className="flex items-baseline gap-3">
            <span className="folio text-border">0{i + 1}</span>
            <h3 className="app-h3">{c.label}</h3>
          </div>
          <CapabilityBody cap={c} active={active} ideas={ideas} delivered={delivered} />
          <div>
            <Go href={c.href}>{c.action}</Go>
          </div>
        </li>
      ))}
    </ol>
  );
}

/* ------------------------------------------------------------------ brain */

export function Brain() {
  const toast = useToast();
  const feed = useActivityFeed();
  const chrome = useChromeStats();
  const snap = feed?.snap ?? null;
  /** Questions are answered by the model on the creator's computer. */
  const noComputer = chrome.paired === false || chrome.online === false;
  const [slow, setSlow] = useState(false);
  const [channels, setChannels] = useState<ChannelLite[] | null>(null);
  const [channelId, setChannelId] = useState<string>("");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [cap, setCap] = useState<CapId>("research");

  const [messages, setMessages] = useState<Msg[] | null>(null);
  const [chatError, setChatError] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<string | null>(null);
  const scroller = useRef<HTMLDivElement>(null);

  const [memory, setMemory] = useState<ChannelMemory | null>(null);
  const [personas, setPersonas] = useState<ChannelPersonasView | null>(null);
  const [strategy, setStrategy] = useState<StrategyView | null>(null);
  const [knowError, setKnowError] = useState<string | null>(null);
  const [knowLoading, setKnowLoading] = useState(false);
  const [activating, setActivating] = useState<{ id: string; name: string } | null>(null);
  const [activateBusy, setActivateBusy] = useState(false);

  const loadBase = useCallback(async () => {
    setLoadError(null);
    try {
      const [list, hist] = await Promise.all([
        channelApi.list(),
        dashboardRequest<{ messages?: unknown[] }>("GET", "/assistant/history"),
      ]);
      const items = (list.items ?? []).map((c) => {
        const raw = c as unknown as Record<string, unknown>;
        return { id: String(raw.id), name: text(raw.display_name) ?? text(raw.name) ?? "Untitled channel" };
      });
      setChannels(items);
      setChannelId((cur) => cur || items[0]?.id || "");
      setMessages((Array.isArray(hist.messages) ? hist.messages : []).map(toMsg).filter((m): m is Msg => !!m));
    } catch (e) {
      setLoadError(errorText(e, "Your Brain could not be loaded."));
    }
  }, []);

  const loadKnowledge = useCallback(async (id: string) => {
    if (!id) return;
    setKnowLoading(true);
    setKnowError(null);
    const [m, p, s] = await Promise.allSettled([
      channelApi.memory(id, "audit"),
      channelApi.personas(id),
      dashboardRequest<StrategyView>("GET", `/me/channels/${id}/strategy`),
    ]);
    setMemory(m.status === "fulfilled" ? m.value : null);
    setPersonas(p.status === "fulfilled" ? p.value : null);
    setStrategy(s.status === "fulfilled" ? s.value : null);
    const failed = [m, p, s].find((r) => r.status === "rejected") as PromiseRejectedResult | undefined;
    if (failed) setKnowError(errorText(failed.reason, "Some of what the Brain knows could not be loaded."));
    setKnowLoading(false);
  }, []);

  useEffect(() => {
    void loadBase();
  }, [loadBase]);
  useEffect(() => {
    void loadKnowledge(channelId);
  }, [channelId, loadKnowledge]);
  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, busy]);

  // An answer can take minutes on a local model: say so instead of spinning silently.
  useEffect(() => {
    if (!busy) {
      setSlow(false);
      return;
    }
    const id = setTimeout(() => setSlow(true), 8000);
    return () => clearTimeout(id);
  }, [busy]);

  const send = async (raw: string) => {
    const value = raw.trim();
    if (!value || busy) return;
    setBusy(true);
    setChatError(null);
    setDraft("");
    setMessages((prev) => [...(prev ?? []), { id: null, role: "user", text: value, intent: null, at: null }]);
    try {
      const res = await dashboardRequest<Record<string, unknown>>("POST", "/assistant/chat", {
        text: value,
        context: { pathname: "/brain", ...(channelId ? { channel_id: channelId } : {}) },
      });
      const saved = toMsg(res.message);
      setMessages((prev) => [
        ...(prev ?? []),
        {
          id: saved?.id ?? null,
          role: "assistant",
          text: text(res.reply) ?? saved?.text ?? "…",
          intent: text(res.intent),
          at: saved?.at ?? null,
        },
      ]);
      // A command may have added a topic, saved feedback or started research.
      if (text(res.intent) && text(res.intent) !== "question") void loadKnowledge(channelId);
    } catch (e) {
      setChatError(errorText(e, "The Brain could not reply."));
    } finally {
      setBusy(false);
    }
  };

  /** Commands that start work wait for a yes; questions go straight through. */
  const submit = (raw: string) => {
    if (STARTS_WORK.test(raw)) setConfirm(raw.trim());
    else void send(raw);
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    submit(draft);
  };

  const activate = async () => {
    if (!activating || !channelId) return;
    setActivateBusy(true);
    try {
      await channelApi.activatePersona(channelId, activating.id);
      toast(`${activating.name} is now the active persona`, "success");
      setActivating(null);
      await loadKnowledge(channelId);
    } catch (e) {
      toast(errorText(e, "Could not switch persona."), "danger");
    } finally {
      setActivateBusy(false);
    }
  };

  /* -------------------------------------------------------------- derived */

  const active = useMemo(() => snap?.active ?? [], [snap]);
  const ideas = useMemo(() => snap?.ideas ?? [], [snap]);
  const delivered = useMemo(() => deliveredItems(snap?.recent ?? [], snap?.ideas ?? []), [snap]);
  const { state, item } = brainStateFor(active, snap?.worker ?? null);
  const meta = BRAIN_META[state];
  const selected = CAPS.find((c) => c.id === cap) ?? CAPS[0];
  const tone = useThemeTone();
  // The organism is calm when idle and alive while work actually executes.
  const energy = state === "offline" ? 0 : state === "sleeping" || state === "waiting" ? 0.3 : 0.9;

  const channel = channels?.find((c) => c.id === channelId) ?? null;
  const counts = memory?.summary.counts ?? {};
  const latest = memory?.summary.latest ?? {};
  const remembered = Object.values(counts).reduce((a, b) => a + (b || 0), 0);
  const kinds = Object.keys(MEMORY_LABEL).filter((k) => (latest[k] ?? []).length > 0);

  const conversation = (
    <Block id="conversation" index="02 · Conversation" title="Talk it through" aside={channel ? <span className="hidden sm:block">About {channel.name}</span> : null}>
      {messages === null && !loadError ? (
        <div className="flex flex-col gap-3" role="status" aria-busy="true" aria-label="Loading conversation">
          <Skeleton className="h-14 w-2/3" />
          <Skeleton className="ml-auto h-10 w-1/2" />
        </div>
      ) : (
        <div
          ref={scroller}
          className="max-h-[32rem] overflow-y-auto rounded-[20px] border border-border bg-surface-2 p-4 sm:p-5"
          tabIndex={0}
          role="log"
          aria-label="Conversation with your Brain"
          aria-live="polite"
        >
          {(messages ?? []).length === 0 && !busy ? (
            <p className="py-6 text-[0.9375rem] leading-[1.55] text-muted">
              Nothing said yet. Ask a question below, or start with one of the prompts.
            </p>
          ) : (
            <ul className="flex flex-col gap-4">
              {(messages ?? []).map((m, i) => (
                <Bubble key={m.id ?? `local-${i}`} m={m} />
              ))}
              {busy ? (
                <li className="flex flex-col gap-1" role="status">
                  <span className="folio">Thinking…</span>
                  {slow ? (
                    <span className="max-w-[46ch] text-[0.8125rem] leading-[1.5] text-muted">
                      {noComputer
                        ? "Still waiting. Answers come from the model on your computer, and none is connected right now."
                        : "Still working. Answers come from the model on your computer and can take a few minutes."}
                    </span>
                  ) : null}
                </li>
              ) : null}
            </ul>
          )}
        </div>
      )}

      {chatError ? <InlineError message={chatError} /> : null}

      {noComputer ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-[14px] border border-border bg-needs-soft px-5 py-4">
          <p className="max-w-[48ch] text-[0.8125rem] leading-[1.5] text-text">
            {chrome.paired === false ? "No computer is connected." : "Your computer is offline."} The Brain can still
            save feedback and topics, but questions need its model to answer.
          </p>
          <Go href="/settings/devices" variant="secondary">
            Connect your computer
          </Go>
        </div>
      ) : null}

      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap gap-2">
          {COMMANDS.map((q) => (
            <Button key={q} variant="ghost" size="sm" disabled={busy} onClick={() => submit(q)} className="h-auto py-2 text-left leading-snug">
              {q}
            </Button>
          ))}
          {QUESTIONS.map((q) => (
            <Button key={q} variant="outline" size="sm" disabled={busy} onClick={() => submit(q)}>
              {q}
            </Button>
          ))}
        </div>
        <form onSubmit={onSubmit} className="flex flex-col gap-3">
          <label htmlFor="brain-input" className="sr-only">
            Message your Brain
          </label>
          <Textarea
            id="brain-input"
            rows={3}
            value={draft}
            maxLength={2000}
            placeholder="Ask about your channel, or tell it what you liked and didn't."
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                e.preventDefault();
                submit(draft);
              }
            }}
          />
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="max-w-[46ch] text-[0.8125rem] leading-[1.5] text-muted">
              “Research …” and “add topic …” are commands: the Brain asks before it runs them. Feedback such as
              “funnier” or “too generic” is saved to steer the next ideas.
            </p>
            <Button type="submit" disabled={busy || !draft.trim()}>
              {busy ? "Sending…" : "Send"}
            </Button>
          </div>
        </form>
      </div>
    </Block>
  );

  const knowledge = !channelId ? (
    <Block index="03 · Knowledge" title="What it knows">
      <Unavailable>Add a channel and the Brain starts remembering what you research, approve and reject.</Unavailable>
      <Go href="/channels/new" variant="secondary">
        Add a channel
      </Go>
    </Block>
  ) : (
    <>
      <Block
        id="knowledge"
        index="03 · Memory"
        title="What it remembers"
        aside={memory ? <span>Last {memory.summary.window_days} days</span> : null}
      >
        {knowError ? <InlineError message={knowError} onRetry={() => void loadKnowledge(channelId)} /> : null}
        {knowLoading && !memory ? (
          <Skeleton className="h-24" />
        ) : memory && memory.migrated === false ? (
          <Unavailable>Channel memory is not set up on this server yet.</Unavailable>
        ) : memory ? (
          <>
            <dl className="grid grid-cols-2 gap-x-6 gap-y-4">
              {Object.entries(MEMORY_LABEL).map(([k, label]) => (
                <div key={k} className="flex flex-col gap-1">
                  <dt className="folio">{label}</dt>
                  <dd className="font-display text-[1.5rem] font-semibold leading-none tracking-[-0.03em]">{counts[k] ?? 0}</dd>
                </div>
              ))}
            </dl>
            {remembered === 0 ? (
              <p className="text-[0.8125rem] leading-[1.5] text-muted">
                Nothing remembered for {channel?.name ?? "this channel"} yet. Finished research, rejections and your
                feedback land here.
              </p>
            ) : (
              kinds.map((k) => (
                <div key={k} className="flex flex-col gap-2">
                  <span className="folio">{MEMORY_LABEL[k]}</span>
                  <Ledger label={MEMORY_LABEL[k]}>
                    {(latest[k] ?? []).slice(0, 4).map((r, i) => (
                      <MemoryLine key={`${k}-${i}`} r={r} />
                    ))}
                  </Ledger>
                </div>
              ))
            )}
            <p className="text-[0.8125rem] leading-[1.5] text-muted">
              Each line names where it came from. To change one, edit the identity below — or tell the Brain in the
              conversation and it saves your correction as a new record.
            </p>
          </>
        ) : null}
      </Block>

      <Block index="04 · Identity" title="What it writes as" aside={<Go href={`/channels/${channelId}`}>Edit in channel</Go>}>
        <CreativeIdentity channelId={channelId} />
      </Block>

      <Block index="05 · Persona" title="The active voice">
        {knowLoading && !personas ? (
          <Skeleton className="h-16" />
        ) : personas && personas.items.length > 0 ? (
          <Ledger label="Personas">
            {personas.items.map((p) => (
              <LedgerRow
                key={p.id}
                title={p.name}
                detail={`Persona v${p.persona_version} · Strategy v${p.strategy_version}`}
                actions={
                  p.is_active ? (
                    <Status kind="live">Active</Status>
                  ) : (
                    <Button variant="ghost" size="sm" onClick={() => setActivating({ id: p.id, name: p.name })}>
                      Make active
                    </Button>
                  )
                }
              />
            ))}
          </Ledger>
        ) : personas ? (
          <Unavailable>No persona yet. Build one from the channel page.</Unavailable>
        ) : null}
      </Block>

      <Block index="06 · Strategy" title="What you approved">
        {knowLoading && !strategy ? (
          <Skeleton className="h-16" />
        ) : strategy ? (
          <>
            <Ledger label="Strategy state">
              <LedgerRow
                title={strategy.approved?.version != null ? `Version ${strategy.approved.version} is approved` : "No approved strategy yet"}
                detail={
                  strategy.approved
                    ? `Approved ${relativeTime(strategy.approved.approved_at ?? strategy.approved.created_at) ?? "earlier"}`
                    : "Research still runs from your topics; a strategy sharpens it."
                }
                actions={strategy.approved ? <Status kind="done">Approved</Status> : <Status kind="planned">None</Status>}
              />
              {strategy.draft ? (
                <LedgerRow
                  title={`A proposal${strategy.draft.version != null ? ` (v${strategy.draft.version})` : ""} is waiting for you`}
                  detail={`Drafted ${relativeTime(strategy.draft.created_at) ?? "recently"}. It changes nothing until you approve it.`}
                  actions={
                    <Go href={`/channels/${channelId}`} variant="secondary">
                      Review it
                    </Go>
                  }
                />
              ) : null}
            </Ledger>
            <p className="text-[0.8125rem] leading-[1.5] text-muted">
              The Brain does not change an approved strategy without you. It can only propose a new version.
            </p>
          </>
        ) : null}
      </Block>
    </>
  );

  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="My Brain"
        title={
          <>
            Ask your <Mark>Brain</Mark> anything
          </>
        }
        lede="One conversation that knows your channel. Watch each capability work, correct what it remembers, and turn an answer into research, an idea or a script."
        actions={
          channels && channels.length > 1 ? (
            <label className="flex items-center gap-3">
              <span className="folio">Channel</span>
              <Select value={channelId} onChange={(e) => setChannelId(e.target.value)} className="min-w-[12rem]">
                {channels.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </label>
          ) : null
        }
      />

      {loadError ? <InlineError message={loadError} onRetry={() => void loadBase()} /> : null}

      {/* 01 · the organism and its capabilities, from the canonical projection */}
      <Block
        index="01 · Capabilities"
        title={item ? `${meta.label} · ${titleFor(item, ideas)}` : `The Brain is ${meta.label.toLowerCase()}`}
        aside={<span className="max-w-[26ch] text-right text-[0.8125rem] leading-[1.5] text-muted">{meta.detail}</span>}
      >
        <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
          <CapabilityStage
            caps={CAPS}
            active={active}
            ideas={ideas}
            selected={cap}
            onSelect={setCap}
            tone={tone}
            energy={energy}
          />
          <CapabilityPanel
            cap={selected}
            index={CAPS.indexOf(selected)}
            total={CAPS.length}
            active={active}
            ideas={ideas}
            delivered={delivered}
          />
        </div>
        <CapabilityList caps={CAPS} active={active} ideas={ideas} delivered={delivered} />
      </Block>

      <Split main={conversation} side={knowledge} />

      <Dialog open={confirm !== null} onClose={() => setConfirm(null)} title="Run this command?">
        <div className="flex flex-col gap-5">
          <p className="text-[0.9375rem] leading-[1.55]">
            “{confirm}” makes the Brain start work{channel ? ` on ${channel.name}` : ""}: it can add a topic or queue
            research on your computer.
          </p>
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="ghost" onClick={() => setConfirm(null)}>
              Not now
            </Button>
            <Button
              onClick={() => {
                const value = confirm ?? "";
                setConfirm(null);
                void send(value);
              }}
            >
              Run it
            </Button>
          </div>
        </div>
      </Dialog>

      <Dialog open={activating !== null} onClose={() => setActivating(null)} title="Switch persona?">
        <div className="flex flex-col gap-5">
          <p className="text-[0.9375rem] leading-[1.55]">
            New ideas and scripts for {channel?.name ?? "this channel"} will be written as “{activating?.name}”. Work
            already finished keeps the version it was made with.
          </p>
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="ghost" onClick={() => setActivating(null)}>
              Keep current
            </Button>
            <Button disabled={activateBusy} onClick={() => void activate()}>
              {activateBusy ? "Switching…" : "Make active"}
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
