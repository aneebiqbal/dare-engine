"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Block, Go, Ledger, LedgerRow, PageHead, Split, Unavailable } from "@/components/dash/kit";
import { Icon } from "@/components/icons";
import { InlineError } from "@/components/dashboard-sections";
import { CreativeIdentity } from "@/components/creative-identity";
import { LiveOutput } from "@/components/live-output";
import {
  BRAIN_META,
  brainStateFor,
  operationFor,
  titleFor,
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
import { BrainPresence } from "@/components/brain/presence";
import { Columns, Rail, Workbench } from "@/components/layout/page";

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
/** The list header under the counts, so the same label is not read twice. */
const MEMORY_HEADER: Record<string, string> = {
  finding: "Latest finding",
  rejected_idea: "Latest rejected idea",
  feedback: "Latest feedback",
  outcome: "Latest outcome",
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

function matches(cap: Cap, a: ActivityItem): boolean {
  return cap.match((a.kind ?? "").toLowerCase(), (a.stage ?? "").toLowerCase());
}

/* ------------------------------------------------------------------ activity */

const TONE_LABEL: Record<string, string> = {
  research: "Research",
  idea: "Ideas",
  script: "Scripts",
  claim: "Fact checks",
  production: "Production",
};

/** What the Brain is actually doing right now, in plain words. */
function WorkingOn({ active, ideas, loading = false }: {
  active: ActivityItem[];
  ideas: IdeaSummary[];
  loading?: boolean;
}) {
  const running = active.filter((a) => effectiveStatus(a) === "running");
  return (
    <div className="flex flex-col gap-5">
      <Ledger label="Working on">
        {loading ? (
          <li className="flex flex-col gap-2 py-4" aria-busy="true" role="status" aria-label="Loading active work">
            <Skeleton className="h-4 w-2/3" />
            <Skeleton className="h-3 w-1/3" />
          </li>
        ) : active.length === 0 ? (
          <li className="py-4 text-[0.9375rem] leading-[1.55] text-muted">
            Nothing is running. Research, scripts and media jobs appear here the moment they start.
          </li>
        ) : (
          active.slice(0, 6).map((a) => {
            const st = effectiveStatus(a);
            const job = liveJobId(a);
            return (
              <li key={a.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-4">
                <div className="flex min-w-[14rem] flex-1 flex-col gap-1">
                  <span className="text-[0.9375rem] font-medium leading-snug">{titleFor(a, ideas)}</span>
                  <span className="text-[0.8125rem] leading-[1.5] text-muted">
                    {operationFor(a)}
                    {a.channel_name ? ` · ${a.channel_name}` : ""}
                    {a.progress && a.progress.total ? ` · ${a.progress.done}/${a.progress.total}` : ""}
                  </span>
                  {job ? <LiveOutput jobId={job} compact /> : null}
                </div>
                <Status kind={st === "running" ? "live" : st === "waiting_for_worker" ? "queued" : "muted"}>
                  {st === "waiting_for_worker" ? "waiting" : st.replace(/_/g, " ")}
                </Status>
              </li>
            );
          })
        )}
      </Ledger>
      {running.length === 0 && active.length > 0 ? (
        <p className="text-[0.8125rem] leading-[1.5] text-muted">
          Nothing is executing right now. Queued work starts when your computer is online and the lane is free.
        </p>
      ) : null}
    </div>
  );
}

/** Finished work the creator can actually use, grouped by what it is. */
function ReadyForYou({ delivered, loading = false }: {
  delivered: ReturnType<typeof deliveredItems>;
  loading?: boolean;
}) {
  const groups = useMemo(() => {
    const map = new Map<string, ReturnType<typeof deliveredItems>>();
    for (const d of delivered) {
      const key = d.tone || "production";
      const list = map.get(key);
      if (list) list.push(d);
      else map.set(key, [d]);
    }
    return [...map.entries()];
  }, [delivered]);
  if (loading) {
    // Reserve the loaded height so finished work does not push the page down.
    return (
      <div className="grid items-start gap-8 lg:grid-cols-2" aria-busy="true" role="status" aria-label="Loading finished work">
        {[0, 1].map((col) => (
          <div key={col} className="flex flex-col gap-2">
            <Skeleton className="h-4 w-24" />
            <Skeleton className="h-14" />
            <Skeleton className="h-14" />
            <Skeleton className="h-14" />
          </div>
        ))}
      </div>
    );
  }
  if (delivered.length === 0) {
    return (
      <p className="text-[0.9375rem] leading-[1.55] text-muted">
        Nothing finished yet. When research, an idea or a script completes, it lands here.
      </p>
    );
  }
  return (
    <div className="grid items-start gap-8 lg:grid-cols-2">
      {groups.map(([tone, items]) => (
        <div key={tone} className="flex min-w-0 flex-col gap-2">
          <span className="folio">{TONE_LABEL[tone] ?? tone}</span>
          <Ledger label={TONE_LABEL[tone] ?? tone}>
            {items.slice(0, 4).map((d) => (
              <LedgerRow
                key={d.id}
                href={d.href ?? undefined}
                title={d.title}
                detail={[humanize(d.kind), relativeTime(d.at)].filter(Boolean).join(" · ") || undefined}
              />
            ))}
          </Ledger>
        </div>
      ))}
    </div>
  );
}

/**
 * Wayfinding, not a wall of pills (skill v5 §U, critic finding 13). Only the
 * capabilities with real work are shown; the full map is one disclosure away.
 */
function CapabilityStrip({ caps, active }: { caps: Cap[]; active: ActivityItem[] }) {
  const live = caps.filter((c) => active.some((a) => matches(c, a)));
  if (live.length === 0) {
    // `WorkingOn` already says nothing is running; offer the full map only.
    return (
      <details className="group">
        <summary className="inline-flex min-h-[2.75rem] cursor-pointer list-none items-center text-xs text-muted hover:text-text">
          All {caps.length} capabilities
          <Icon name="arrow" size={12} className="ml-1 transition-transform duration-2 ease-out group-open:-rotate-90" />
        </summary>
        <ol className="mt-1 grid gap-1 sm:grid-cols-2">
          {caps.map((c) => (
            <li key={c.id}>
              <Link
                href={c.href}
                className="flex min-h-[2.75rem] items-center gap-2 px-2 text-[0.8125rem] text-muted hover:text-text"
              >
                <span className="min-w-0 flex-1 truncate">{c.label}</span>
                <span className="hidden max-w-[16ch] truncate text-[11px] sm:inline">{c.blurb}</span>
              </Link>
            </li>
          ))}
        </ol>
      </details>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      <ol className="flex flex-wrap gap-2">
        {live.map((c) => {
          const mine = active.filter((a) => matches(c, a));
          const running = mine.some((a) => effectiveStatus(a) === "running");
          return (
            <li key={c.id}>
              <Link
                href={c.href}
                className="inline-flex min-h-[2.75rem] items-center gap-2 rounded-full border border-border bg-bg/60 px-3 text-[0.8125rem] font-[540] text-text transition hover:border-text"
              >
                <span
                  aria-hidden
                  className={`h-1.5 w-1.5 rounded-full ${running ? "bg-hi animate-live" : "bg-text"}`}
                />
                {c.label}
              </Link>
            </li>
          );
        })}
      </ol>
      <details className="group">
        <summary className="inline-flex min-h-[2.75rem] cursor-pointer list-none items-center text-xs text-muted hover:text-text">
          All {caps.length} capabilities
          <Icon name="arrow" size={12} className="ml-1 transition-transform duration-2 ease-out group-open:-rotate-90" />
        </summary>
        <ol className="mt-1 grid gap-1 sm:grid-cols-2">
          {caps.map((c) => (
            <li key={c.id}>
              <Link
                href={c.href}
                className="flex min-h-[2.75rem] items-center gap-2 px-2 text-[0.8125rem] text-muted hover:text-text"
              >
                <span className="min-w-0 flex-1 truncate">{c.label}</span>
                <span className="hidden max-w-[16ch] truncate text-[11px] sm:inline">{c.blurb}</span>
              </Link>
            </li>
          ))}
        </ol>
      </details>
    </div>
  );
}

/**
 * Real failures and missing prerequisites, each with the recovery action the
 * creator can take now (skill v5 §X). Technical job ids stay in the Activity
 * panel; this block is the plain-language version.
 */
function NeedsAttention({ actions, paired, online }: {
  actions: { id: string; severity: string; title: string; detail?: string | null; href?: string | null }[];
  paired: boolean | null;
  online: boolean | null;
}) {
  const blockers = actions.filter((a) => a.severity === "blocker" || a.severity === "warning").slice(0, 4);
  const offline = paired === false || online === false;
  if (!offline && blockers.length === 0) return null;
  return (
    <Block index="Needs attention" title="What needs you">
      <ul className="flex flex-col divide-y divide-border">
        {offline ? (
          <li className="flex flex-wrap items-center gap-3 py-3 first:pt-0">
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-medium">Your computer is not connected</span>
              <span className="block text-xs text-muted">
                Work that needs the device is queued, not lost. It resumes when a worker comes online.
              </span>
            </span>
            <Link href="/settings/devices" className="inline-flex min-h-[2.75rem] items-center text-xs font-medium text-accent hover:underline">
              Connect a device
            </Link>
          </li>
        ) : null}
        {blockers.map((a) => (
          <li key={a.id} className="flex flex-wrap items-center gap-3 py-3 first:pt-0 last:pb-0">
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-medium">{a.title}</span>
              {a.detail ? <span className="block text-xs text-muted">{a.detail}</span> : null}
            </span>
            <Link
              href={a.href ?? "/"}
              className="inline-flex min-h-[2.75rem] items-center text-xs font-medium text-accent hover:underline"
            >
              {a.href ? "Handle it" : "Open Today"}
            </Link>
          </li>
        ))}
      </ul>
    </Block>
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

  const channel = channels?.find((c) => c.id === channelId) ?? null;
  const counts = memory?.summary.counts ?? {};
  const latest = memory?.summary.latest ?? {};
  const remembered = Object.values(counts).reduce((a, b) => a + (b || 0), 0);
  const kinds = Object.keys(MEMORY_LABEL).filter((k) => (latest[k] ?? []).length > 0);

  const conversation = (
    <Block id="conversation" index="03 · Talk it through" title="Talk it through" aside={channel ? <span className="hidden sm:block">About {channel.name}</span> : null}>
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
    <Block index="04 · What it knows" title="What it knows">
      <Unavailable>Add a channel and the Brain starts remembering what you research, approve and reject.</Unavailable>
      <Go href="/channels/new" variant="secondary">
        Add a channel
      </Go>
    </Block>
  ) : (
    <>
      <Block
        id="knowledge"
        index="04 · Recently learned"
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
                  <span className="folio">{MEMORY_HEADER[k]}</span>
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

      <Block index="05 · Identity" title="What it writes as" aside={<Go href={`/channels/${channelId}`}>Edit in channel</Go>}>
        <CreativeIdentity channelId={channelId} />
      </Block>

      <Block index="06 · Persona" title="The active voice">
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

      <Block index="07 · Strategy" title="What you approved">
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
    <Workbench mode="dashboard">
      <header className="flex flex-wrap items-end justify-between gap-x-10 gap-y-6 lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
        <PageHead
          index="My Brain"
          title={
            <>
              What your <Mark>Brain</Mark> is doing
            </>
          }
          lede="What it is working on, what it has finished for you, and what it knows about your channel — in plain words."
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
        <BrainPresence
          variant="detailed"
          className="min-w-[19rem] rounded-[20px] border border-border bg-surface px-5 py-4"
        />
      </header>

      {loadError ? <InlineError message={loadError} onRetry={() => void loadBase()} /> : null}

      <Columns>
        <div className="flex min-w-0 flex-col gap-12">
          {/* 01 · real execution state, from the canonical projection */}
          <Block
            index="01 · Working on"
            title={item ? `${meta.label} · ${titleFor(item, ideas)}` : `The Brain is ${meta.label.toLowerCase()}`}
            aside={
              <span className="max-w-[30ch] text-right text-[0.8125rem] leading-[1.5] text-muted">{meta.detail}</span>
            }
          >
            <WorkingOn active={active} ideas={ideas} loading={!snap && !loadError} />
            <CapabilityStrip caps={CAPS} active={active} />
          </Block>

          <Block index="02 · Ready for you" title="Finished work you can use">
            <ReadyForYou delivered={delivered} loading={!snap && !loadError} />
          </Block>
        </div>
        <Rail className="lg:sticky lg:top-8 lg:self-start">
          <NeedsAttention actions={snap?.actions ?? []} paired={chrome.paired} online={chrome.online} />
        </Rail>
      </Columns>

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
    </Workbench>
  );
}
