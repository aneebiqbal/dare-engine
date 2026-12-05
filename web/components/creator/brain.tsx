"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Block, Go, Ledger, LedgerRow, PageHead, Split, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { Button, Dialog, Mark, Select, Skeleton, Status, Textarea, useToast } from "@/components/ui";
import {
  channelApi,
  errorText,
  type ChannelMemory,
  type ChannelPersonasView,
  type MemoryRecord,
} from "@/lib/channel-api";
import { dashboardRequest, relativeTime } from "@/lib/dashboard-api";
import { useChromeStats } from "@/components/chrome/state";

/**
 * My Brain: one conversation with the assistant, beside what it knows about
 * the selected channel (memory, persona versions, strategy state).
 *
 * The chat uses the same contract as the assistant dock (`POST
 * /assistant/chat {text, context}`), read here with its `intent` so a message
 * that made the Brain DO something says so. The server runs "research …" and
 * "add topic …" as soon as it receives them, so this page asks before sending
 * those. Nothing here changes an approved strategy.
 */

type Msg = { id: string | null; role: string; text: string; intent: string | null; at: string | null };
type ChannelLite = { id: string; name: string };
type Proposal = { version?: number | null; status?: string | null; created_at?: string | null; approved_at?: string | null };
type StrategyView = { approved: Proposal | null; draft: Proposal | null; migrated?: boolean };

const QUESTIONS = ["What should I make this week?", "What did you learn from my last rejections?", "Which of my topics is going stale?"];
const COMMANDS = ["Suggest topics"];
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

function MemoryLine({ r }: { r: MemoryRecord }) {
  const when = relativeTime(r.observed_at);
  return (
    <LedgerRow
      title={r.line ?? r.subject ?? "Untitled record"}
      detail={[r.provenance, when].filter(Boolean).join(" · ") || undefined}
    />
  );
}

export function Brain() {
  const toast = useToast();
  const chrome = useChromeStats();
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

  const channel = channels?.find((c) => c.id === channelId) ?? null;
  const counts = memory?.summary.counts ?? {};
  const latest = memory?.summary.latest ?? {};
  const remembered = Object.values(counts).reduce((a, b) => a + (b || 0), 0);
  const kinds = Object.keys(MEMORY_LABEL).filter((k) => (latest[k] ?? []).length > 0);

  const conversation = (
    <Block
      index="Conversation"
      title="Talk it through"
      aside={channel ? <span>About {channel.name}</span> : null}
    >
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
          {QUESTIONS.map((q) => (
            <Button key={q} variant="ghost" size="sm" disabled={busy} onClick={() => submit(q)} className="h-auto py-2 text-left leading-snug">
              {q}
            </Button>
          ))}
          {COMMANDS.map((q) => (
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
    <Block index="Knowledge" title="What it knows">
      <Unavailable>Add a channel and the Brain starts remembering what you research, approve and reject.</Unavailable>
      <Go href="/channels/new" variant="secondary">
        Add a channel
      </Go>
    </Block>
  ) : (
    <>
      <Block
        index="Memory"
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
            <Unavailable>
              Editing memory is not available yet. To correct the Brain, tell it in the conversation: feedback is
              saved as a new record, and nothing is silently removed.
            </Unavailable>
          </>
        ) : null}
      </Block>

      <Block index="Persona" title="Who it writes as" aside={<Go href={`/channels/${channelId}`}>Edit in channel</Go>}>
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

      <Block index="Strategy" title="What you approved">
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
        lede="One conversation that knows your channel. It answers from your persona and topics, remembers what you tell it, and asks before it starts work."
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
