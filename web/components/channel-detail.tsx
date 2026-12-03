"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  CONNECTION_LABEL,
  FEEDBACK,
  ago,
  channelApi,
  compact,
  connectionOf,
  errorText,
  rememberBatch,
  type BatchResult,
  type ChannelContextResult,
  type ChannelFull,
  type ChannelRun,
  type ContextField,
  type ContextProvenance,
  type ContextTopic,
  type Feedback,
  type IdeaFilter,
  type IdeaSummary,
  type Interest,
  type SuggestedInterest,
  type TrendingResult,
  type TrendingTopic,
} from "@/lib/channel-api";
import { mergeIdeas } from "@/lib/dashboard-api";
import {
  ACTIVE_RUN,
  DONE_RUN,
  LIVE_POLL_MS,
  ideaChip,
  runOutcome,
  runSourcesOf,
  scriptFailuresOf,
} from "@/lib/research-live";
import { SourcesSummary } from "./dashboard-sections";
import { Badge, Button, Card, Input, Notice, PageState, Skeleton, Textarea, useToast } from "@/components/ui";
import { Section, StatusBadge, type WorkStatus } from "./work";
import { Avatar, Chip } from "./channel-chip";
import { ChannelPersonaEditor, ReferenceChannels } from "./channels";
import { DailyPanel } from "./channel-daily";
import { BatchList, ChannelMemoryPanel } from "./channel-workspace";
import { RunControls } from "./run-controls";
import { WatchAI } from "./live-output";

const FILTERS: { id: IdeaFilter; label: string }[] = [
  { id: "latest", label: "Latest" },
  { id: "unread", label: "Unread" },
  { id: "recommended", label: "Recommended" },
  { id: "approved", label: "Approved" },
  { id: "rejected", label: "Rejected" },
  { id: "in_production", label: "In production" },
  { id: "all", label: "All" },
];

// `waiting` is a run parked for the local worker: still live, still polled.
const ACTIVE = ACTIVE_RUN;

function runStatus(status: string): WorkStatus {
  if (status === "running") return "running";
  if (status === "failed") return "failed";
  if (DONE_RUN.has(status)) return "done";
  if (status === "waiting_for_worker" || status === "waiting") return "needs";
  return "idle";
}

const RUN_LABEL: Record<string, string> = {
  waiting: "waiting for your computer",
  waiting_for_worker: "waiting for your computer",
  partially_completed: "partially completed",
  budget_exhausted: "budget exhausted",
};

/**
 * What an interest's research line says. "Researched …" is only ever the time
 * a run FINISHED; while one is in flight it reads "Researching…". The
 * interest's own `last_researched_at` is stamped when a run starts, so it is
 * used only when the run history shown here is too short to know better.
 */
function researchedLine(it: Interest, runs: ChannelRun[] | null): string {
  if (runs === null) return it.last_researched_at ? "…" : "Not researched yet";
  const mine = runs.filter((r) => r.interest_id === it.id);
  if (mine.some((r) => ACTIVE.has(r.status))) return "Researching…";
  const finished = mine.find((r) => DONE_RUN.has(r.status));
  if (finished) return `Researched ${ago(finished.finished_at || finished.created_at) ?? "earlier"}`;
  if (mine[0]?.status === "failed") return "Last research failed";
  if (mine[0]?.status === "cancelled") return "Last research was cancelled";
  // No run for this interest in the recent history: an older one may exist.
  if (it.last_researched_at && mine.length === 0 && runs.length >= 20) return `Researched ${ago(it.last_researched_at)}`;
  return "Not researched yet";
}

/* ------------------------------------------------------------------ header */

function Header({
  channel,
  onChannel,
}: {
  channel: ChannelFull;
  onChannel: (c: ChannelFull) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const connection = connectionOf(channel);
  const name = channel.display_name || channel.handle || channel.channel_ref;
  const updated = ago(channel.metadata_refreshed_at);
  const lastOk = ago(channel.last_refresh_ok_at);
  const failed = channel.provider_status === "failed";
  const stale = !failed && (channel.freshness === "stale" || channel.provider_status === "stale");

  async function refresh() {
    setBusy(true);
    setError(null);
    try {
      const next = await channelApi.refresh(channel.id);
      if (next?.id) onChannel({ ...channel, ...next });
    } catch (e) {
      setError(errorText(e, "Could not refresh the channel"));
    } finally {
      setBusy(false);
    }
  }

  const facts =
    connection === "planned"
      ? []
      : [
          channel.handle,
          channel.subscribers != null ? `${compact(channel.subscribers)} subscribers` : "subscribers unknown",
          channel.video_count != null ? `${compact(channel.video_count)} videos` : "videos unknown",
        ].filter(Boolean);

  return (
    <header className="flex flex-col gap-3">
      <Link href="/channels" className="folio hover:text-text">
        ← Channels
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 items-center gap-4">
          <Avatar url={channel.avatar_url} name={name} size={56} />
          <div className="flex min-w-0 flex-col gap-1">
            <h1 className="truncate text-[clamp(1.6rem,3.2vw,2.4rem)] font-semibold leading-tight tracking-[-0.02em]">
              {name}
            </h1>
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
              <Badge tone={connection === "oauth" ? "success" : "muted"}>{CONNECTION_LABEL[connection]}</Badge>
              {facts.length ? <span className="font-mono text-[11px]">{facts.join(" · ")}</span> : null}
              {channel.public_url ? (
                <a href={channel.public_url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                  View on YouTube
                </a>
              ) : null}
            </p>
            {channel.category || channel.niches?.length ? (
              <p className="text-xs text-muted">{[channel.category, ...(channel.niches || [])].filter(Boolean).join(" · ")}</p>
            ) : null}
          </div>
        </div>
        {connection !== "planned" ? (
          <div className="flex flex-col items-end gap-1">
            <Button size="sm" variant="outline" onClick={() => void refresh()} disabled={busy}>
              {busy ? "Refreshing…" : "Refresh"}
            </Button>
            <span className="text-xs text-muted">
              {updated ? `Updated ${updated}` : channel.provider_status === "pending" ? "First refresh pending" : "Not refreshed yet"}
            </span>
          </div>
        ) : null}
      </div>
      {connection === "planned" ? (
        <p className="text-xs text-muted">A plan inside Clipdesk. No YouTube channel is linked, so there is no public data to show.</p>
      ) : null}
      {failed ? (
        <Notice tone="warn">
          The last refresh failed. Showing saved data{lastOk ? ` from ${lastOk}` : ""}.
        </Notice>
      ) : stale ? (
        <Notice>This data may be out of date{updated ? ` (updated ${updated})` : ""}. Refresh to check again.</Notice>
      ) : null}
      {error ? <Notice tone="warn">{error}</Notice> : null}
    </header>
  );
}

/* --------------------------------------------------------------- interests */

/** One toast line for a batch response: what started, what was reused, why not. */
function batchToast(res: BatchResult): { text: string; ok: boolean } {
  const started = res.runs.filter((r) => r.run_id && !r.duplicate).length;
  const reused = res.runs.filter((r) => r.duplicate).length;
  const refused = res.runs.filter((r) => !r.run_id);
  if (started === 0 && reused === 0) {
    return { text: refused[0]?.reason ? `Nothing started: ${refused[0].reason}` : "No research was started", ok: false };
  }
  if (started === 0) {
    const why = res.runs.find((r) => r.duplicate)?.reason;
    return {
      text: `Nothing new started — ${reused === 1 ? "the topic is" : `${reused} topics are`} ${
        why && /today/.test(why) ? "already researched today (use Research again)" : "already being researched"
      }`,
      ok: false,
    };
  }
  const parts = [
    started ? `${started} started` : null,
    reused ? `${reused} already running or researched today` : null,
    refused.length ? `${refused.length} not started` : null,
  ].filter(Boolean);
  return {
    text: `${res.waiting_for_worker ? "Queued — waiting for your computer" : "Research batch"}: ${parts.join(", ")}`,
    ok: started > 0,
  };
}

function Interests({
  channelId,
  channelName,
  onResearch,
  runs,
}: {
  channelId: string;
  channelName: string | null;
  onResearch: () => void;
  runs: ChannelRun[] | null;
}) {
  const toast = useToast();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [items, setItems] = useState<Interest[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [suggested, setSuggested] = useState<SuggestedInterest[]>([]);
  const [suggestState, setSuggestState] = useState<string | null>(null);
  const alive = useRef({ cancelled: false });

  useEffect(() => {
    const current = { cancelled: false };
    alive.current = current;
    return () => {
      current.cancelled = true;
    };
  }, []);

  const load = useCallback(async () => {
    try {
      setItems((await channelApi.interests(channelId)).items || []);
      setError(null);
    } catch (e) {
      setError(errorText(e, "Could not load interests"));
    }
  }, [channelId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function run(key: string, fn: () => Promise<unknown>, fallback: string,
                     reload = true, rollback?: () => void) {
    setBusy(key);
    setNotice(null);
    try {
      await fn();
      if (reload) await load();
    } catch (e) {
      rollback?.();
      setNotice(errorText(e, fallback));
    } finally {
      setBusy(null);
    }
  }

  function add(event: React.FormEvent) {
    event.preventDefault();
    const value = text.trim();
    if (!value) return;
    void run(
      "add",
      async () => {
        const res = await channelApi.addInterests(channelId, [
          { label: value, question: value.endsWith("?") ? value : undefined, source: "user" },
        ]);
        setText("");
        if (res?.items) setItems(res.items);
      },
      "Could not add the interest",
    );
  }

  async function suggest() {
    setSuggestState("Loading suggestions…");
    try {
      const res = await channelApi.suggestInterests(channelId);
      setSuggested(res.items || []);
      setSuggestState(res.items?.length ? (res.source === "curated" ? "Starting points from your persona — not research." : null) : "No suggestions came back.");
    } catch (e) {
      setSuggestState(errorText(e, "Could not load suggestions"));
    }
  }

  function addSuggested(it: SuggestedInterest) {
    void run(
      `s:${it.label}`,
      async () => {
        await channelApi.addInterests(channelId, [{ label: it.label, question: it.question || undefined, source: "suggested" }]);
        setSuggested((prev) => prev.filter((x) => x.label !== it.label));
      },
      "Could not add the interest",
    );
  }

  function move(index: number, dir: -1 | 1) {
    if (!items) return;
    const target = index + dir;
    if (target < 0 || target >= items.length) return;
    const order = [...items];
    [order[index], order[target]] = [order[target], order[index]];
    // Keep the server's direction: reuse its priority values in the new order.
    const values = items.map((i) => i.priority);
    const distinct = new Set(values).size === values.length;
    const next = order.map((it, i) => ({ ...it, priority: distinct ? values[i] : i + 1 }));
    const changed = next.filter((it) => items.find((o) => o.id === it.id)?.priority !== it.priority);
    const snapshot = items;
    setItems(next);
    void run(
      "move",
      () => Promise.all(changed.map((it) => channelApi.patchInterest(channelId, it.id, { priority: it.priority }))),
      "Could not reorder interests",
      true,
      () => setItems(snapshot),
    );
  }

  /**
   * The batch route for every research button here: one interest ("Research
   * this"), the selection, or every active interest; `again` asks for a new
   * pass even for a topic researched today. The response is remembered so the
   * Research tab and the activity rail show it as a parent with its runs.
   */
  async function batch(key: string, body: { interest_ids?: string[]; all?: boolean; again?: boolean }) {
    await run(
      key,
      async () => {
        const res = await channelApi.researchBatch(channelId, body);
        rememberBatch({
          channel_id: channelId,
          channel_name: channelName,
          again: !!body.again,
          scope: body.all ? "all" : "selected",
          runs: res.runs,
        });
        const t = batchToast(res);
        toast(t.text, t.ok ? "success" : undefined);
        setSelected(new Set());
        onResearch();
      },
      "Could not start research",
      false,
    );
  }

  async function research(interest: Interest) {
    await batch(`r:${interest.id}`, { interest_ids: [interest.id] });
  }

  const active = (items || []).filter((i) => i.status === "active");
  const chosen = [...selected].filter((id) => (items || []).some((i) => i.id === id && i.status === "active"));
  const toggle = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const have = new Set((items || []).map((i) => i.label.toLowerCase()));
  const open = suggested.filter((x) => !have.has(x.label.toLowerCase()));

  return (
    <Section
      title="Topics"
      count={items?.length}
      action={
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            onClick={() => void batch("selected", { interest_ids: chosen })}
            disabled={!!busy || chosen.length === 0}
            title={chosen.length ? undefined : "Tick topics below first"}
          >
            {busy === "selected" ? "Starting…" : `Research selected${chosen.length ? ` (${chosen.length})` : ""}`}
          </Button>
          <Button size="sm" variant="outline" onClick={() => void batch("all", { all: true })} disabled={!!busy || active.length === 0}>
            {busy === "all" ? "Starting…" : "Research all"}
          </Button>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => void batch("again", chosen.length ? { interest_ids: chosen, again: true } : { all: true, again: true })}
            disabled={!!busy || active.length === 0}
            title="A new pass even for topics researched today"
          >
            {busy === "again" ? "Starting…" : chosen.length ? `Research again (${chosen.length})` : "Research all again"}
          </Button>
        </div>
      }
    >
      <Card className="flex flex-col gap-3">
        <form onSubmit={add} className="flex gap-2">
          <Input
            aria-label="Add a topic or a question"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="A topic, or a question like “Who controls the worldwide money?”"
          />
          <Button type="submit" variant="outline" disabled={busy === "add" || !text.trim()} className="shrink-0">
            Add
          </Button>
        </form>

        {error ? (
          <Notice tone="warn">{error}</Notice>
        ) : items === null ? (
          <Skeleton className="h-16" />
        ) : items.length === 0 ? (
          <p className="text-sm text-muted">No interests yet. Add a topic or a question to research.</p>
        ) : (
          <ul className="flex flex-col">
            {items.map((it, i) => (
              <li key={it.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-border py-2 first:border-t-0">
                <input
                  type="checkbox"
                  className="h-4 w-4 shrink-0 accent-[var(--accent)]"
                  aria-label={`Select ${it.label}`}
                  checked={selected.has(it.id)}
                  disabled={it.status === "paused"}
                  onChange={() => toggle(it.id)}
                />
                <div className={`min-w-0 flex-1 ${it.status === "paused" ? "opacity-60" : ""}`}>
                  <p className="truncate text-sm font-medium">{it.label}</p>
                  <p className="truncate text-xs text-muted">
                    {[
                      it.question && it.question !== it.label ? it.question : null,
                      it.status === "paused" ? "Paused" : null,
                      researchedLine(it, runs),
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                </div>
                <div className="flex items-center gap-1 text-xs">
                  <button type="button" aria-label={`Move ${it.label} up`} disabled={i === 0 || !!busy} onClick={() => move(i, -1)} className="rounded px-2 py-1 text-muted hover:bg-surface-2 hover:text-text disabled:opacity-30">
                    ↑
                  </button>
                  <button type="button" aria-label={`Move ${it.label} down`} disabled={i === items.length - 1 || !!busy} onClick={() => move(i, 1)} className="rounded px-2 py-1 text-muted hover:bg-surface-2 hover:text-text disabled:opacity-30">
                    ↓
                  </button>
                  <button
                    type="button"
                    disabled={!!busy || it.status === "paused"}
                    onClick={() => void research(it)}
                    className="rounded px-2 py-1 text-accent hover:bg-surface-2 disabled:opacity-40"
                  >
                    {busy === `r:${it.id}` ? "Starting…" : "Research this"}
                  </button>
                  <button
                    type="button"
                    disabled={!!busy}
                    aria-pressed={it.status === "paused"}
                    onClick={() =>
                      void run(
                        `p:${it.id}`,
                        () => channelApi.patchInterest(channelId, it.id, { status: it.status === "paused" ? "active" : "paused" }),
                        "Could not update the interest",
                      )
                    }
                    className="rounded px-2 py-1 text-muted hover:bg-surface-2 hover:text-text"
                  >
                    {it.status === "paused" ? "Resume" : "Pause"}
                  </button>
                  <button
                    type="button"
                    disabled={!!busy}
                    aria-label={`Remove ${it.label}`}
                    onClick={() => {
                      if (window.confirm(`Remove “${it.label}” from this channel's interests?`)) {
                        void run(`d:${it.id}`, () => channelApi.deleteInterest(channelId, it.id), "Could not remove the interest");
                      }
                    }}
                    className="rounded px-2 py-1 text-muted hover:bg-surface-2 hover:text-danger"
                  >
                    Remove
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
        {notice ? <Notice tone="warn">{notice}</Notice> : null}

        <TrendingPanel
          channelId={channelId}
          busy={!!busy}
          have={have}
          onAdded={async (label, andResearch) => {
            await load();
            if (!andResearch) return;
            const fresh = (await channelApi.interests(channelId)).items || [];
            setItems(fresh);
            const hit = fresh.find((x) => x.label.toLowerCase() === label.toLowerCase());
            if (hit) await research(hit);
          }}
        />

        <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
          <button type="button" onClick={() => void suggest()} className="text-sm text-accent hover:underline">
            Suggest interests
          </button>
          {suggestState ? <span className="text-xs text-muted" role="status">{suggestState}</span> : null}
          {open.map((it) => (
            <Chip key={it.label} title={it.question || undefined} disabled={!!busy} onClick={() => addSuggested(it)}>
              + {it.label}
            </Chip>
          ))}
        </div>
      </Card>
    </Section>
  );
}

/* ---------------------------------------------------------- trending now */

function compactViews(n: number | null | undefined): string {
  if (!n) return "0";
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${Math.round(n / 1_000)}K`;
  return String(n);
}

function TrendingPanel({
  channelId,
  busy,
  have,
  onAdded,
}: {
  channelId: string;
  busy: boolean;
  have: Set<string>;
  onAdded: (label: string, andResearch: boolean) => Promise<void>;
}) {
  const toast = useToast();
  const [result, setResult] = useState<TrendingResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [adding, setAdding] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function scan() {
    setLoading(true);
    setError(null);
    try {
      setResult(await channelApi.trendingInterests(channelId));
    } catch (e) {
      setError(errorText(e, "Could not check what is trending"));
    } finally {
      setLoading(false);
    }
  }

  async function add(topic: TrendingTopic, andResearch: boolean) {
    setAdding(topic.label);
    try {
      await channelApi.addInterests(channelId, [
        { label: topic.label, question: topic.question || undefined, source: "trending" },
      ]);
      await onAdded(topic.label, andResearch);
      if (!andResearch) toast(`Added “${topic.label}”`, "success");
    } catch (e) {
      toast(errorText(e, "Could not add the topic"), "danger");
    } finally {
      setAdding(null);
    }
  }

  const items = (result?.items ?? []).filter((t) => !have.has(t.label.toLowerCase()));

  return (
    <div className="flex flex-col gap-2 rounded-md bg-surface-2/60 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-sm font-medium">Trending in your niche</p>
          <p className="text-xs text-muted">
            {!result
              ? "Measured from recent uploads, posts or coverage in your niche. No AI guesswork."
              : `Source: ${result.source_label ?? (result.source === "news" ? "news coverage" : result.source === "web" ? "recent web pages" : result.source === "social" ? "social posts" : "YouTube uploads and views")} · last ${result.window_days ?? 14} days${
                  result.source && result.source !== "youtube" ? " (YouTube views were not available)" : ""
                }. No AI guesswork.`}
          </p>
        </div>
        <Button size="sm" variant="outline" onClick={() => void scan()} disabled={loading}>
          {loading ? "Checking…" : result ? "Check again" : "Find trending topics"}
        </Button>
      </div>
      {error && <Notice tone="warn">{error}</Notice>}
      {result && items.length > 0 && result.detail && (
        <p className="text-xs text-needs" role="status">{result.detail}</p>
      )}
      {result && items.length === 0 && !error && (
        <p className="text-xs text-muted" role="status">
          {result.detail ?? "Every trending topic found is already on this channel."}
        </p>
      )}
      {items.length > 0 && (
        <ul className="flex flex-col gap-2">
          {items.map((t) => (
            <li key={t.label} className="flex flex-col gap-1.5 rounded-md bg-surface p-3 ring-surface">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-sm font-semibold">{t.label}</p>
                  <p className="text-xs text-muted">
                    {t.source === "trending_news" || t.source === "trending_web"
                      ? `${t.videos} ${t.source === "trending_news" ? "articles" : "web pages"} · ${t.channels} sites`
                      : `${t.videos} ${t.source === "trending_social" ? "posts" : "videos"} · ${t.channels} ${
                          t.source === "trending_social" ? "creators" : "channels"
                        } · ${t.views == null ? "views not reported" : `${compactViews(t.views)} views`}`}
                    {t.source_label ? ` · source: ${t.source_label}` : ""}
                  </p>
                </div>
                <div className="flex shrink-0 gap-1.5">
                  <Button size="sm" className="!px-3 !py-1.5 !text-xs" disabled={busy || adding !== null} onClick={() => void add(t, true)}>
                    {adding === t.label ? "Starting…" : "Research this"}
                  </Button>
                  <Button size="sm" variant="ghost" className="!px-2 !py-1.5 !text-xs" disabled={busy || adding !== null} onClick={() => void add(t, false)}>
                    Add
                  </Button>
                </div>
              </div>
              <p className="text-xs leading-relaxed">{t.why_now}</p>
              <ul className="flex flex-col gap-0.5">
                {t.evidence.map((e) => (
                  <li key={e.url} className="truncate text-[11px] text-muted">
                    <a href={e.url} target="_blank" rel="noreferrer" className="hover:text-accent">
                      {e.title}
                    </a>
                    {e.views ? ` · ${compactViews(e.views)} views` : ""}
                    {e.channel ? ` · ${e.channel}` : ""}
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/* -------------------------------------------------------------- ideas feed */

function IdeasFeed({
  channelId,
  bump,
  live,
  onResearch,
  initialFilter = "latest",
  title = "Ideas",
}: {
  channelId: string;
  bump: number;
  /** Ticks every ~5 s while this channel has an active run. */
  live: number;
  onResearch: () => void;
  initialFilter?: IdeaFilter;
  title?: string;
}) {
  const toast = useToast();
  const [retrying, setRetrying] = useState<string | null>(null);
  const known = useRef<Set<string> | null>(null);
  const [filter, setFilter] = useState<IdeaFilter>(initialFilter);
  const [items, setItems] = useState<IdeaSummary[] | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [feedback, setFeedback] = useState<Feedback[]>([]);
  const [starting, setStarting] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setItems(null);
    setError(null);
    channelApi
      .feed(channelId, filter)
      .then((res) => {
        if (cancelled) return;
        setItems(res.items || []);
        setNext(res.next_before ?? null);
        known.current = new Set((res.items || []).map((i) => i.id));
      })
      .catch((e) => !cancelled && setError(errorText(e, "Could not load ideas")));
    return () => {
      cancelled = true;
    };
  }, [channelId, filter, bump]);

  // Live merge while a run is active: re-read the first page and merge by id,
  // so an idea appears as soon as it is saved and its row updates in place
  // when its script finishes. No skeleton, no scroll jump.
  useEffect(() => {
    if (live === 0) return;
    let cancelled = false;
    channelApi
      .feed(channelId, filter)
      .then((res) => {
        if (cancelled || known.current === null) return;
        const incoming = res.items || [];
        const fresh = incoming.filter((i) => !known.current?.has(i.id));
        for (const i of incoming) known.current.add(i.id);
        setItems((prev) => mergeIdeas(prev || [], incoming));
        if (filter === "latest" || filter === "all" || filter === "unread") {
          if (fresh.length > 3) toast(`${fresh.length} new ideas`, "success");
          else for (const i of [...fresh].reverse()) toast(`New idea: ${i.title}`, "success");
        }
      })
      .catch(() => undefined); // the next tick retries; the list stays as it is
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [live]);

  /** "Complete script" (no or failed script) and "Rebuild" (a new version of a
   * ready one): both the regenerate route, written in the background. */
  async function retry(idea: IdeaSummary) {
    const rebuild = idea.script_state === "ready";
    if (rebuild && !window.confirm(`Rebuild “${idea.title}”? A new script version is written from the stored evidence; your title and hook edits are kept.`)) return;
    setRetrying(idea.id);
    try {
      await channelApi.retryScript(idea.id);
      toast(
        rebuild
          ? "Rebuilding on your computer — the new version appears in a few minutes"
          : "Writing the script on your computer — it appears here in about 2–4 minutes",
        "success",
      );
      const res = await channelApi.feed(channelId, filter);
      setItems((prev) => mergeIdeas(prev || [], res.items || []));
    } catch (e) {
      toast(errorText(e, rebuild ? "Rebuild failed" : "Could not write the script"), "danger");
    } finally {
      setRetrying(null);
    }
  }

  async function more() {
    if (!next) return;
    setLoadingMore(true);
    try {
      const res = await channelApi.feed(channelId, filter, next);
      setItems((prev) => mergeIdeas(prev || [], res.items || []));
      for (const i of res.items || []) known.current?.add(i.id);
      setNext(res.next_before ?? null);
    } catch (e) {
      setMoreError(errorText(e, "Could not load more ideas"));
    } finally {
      setLoadingMore(false);
    }
  }

  function seen(idea: IdeaSummary) {
    if (!idea.is_new) return;
    setItems((prev) => (prev || []).map((x) => (x.id === idea.id ? { ...x, is_new: false } : x)));
    void channelApi.seen(idea.id).catch(() => undefined);
  }

  async function researchMore() {
    setStarting(true);
    setMoreError(null);
    try {
      const res = await channelApi.research(channelId, { more: true, feedback: feedback.length ? feedback : undefined });
      toast(res.waiting_for_worker ? "Queued — waiting for your worker" : "Researching more ideas", "success");
      setMoreOpen(false);
      setFeedback([]);
      onResearch();
    } catch (e) {
      setMoreError(errorText(e, "Could not start more research"));
    } finally {
      setStarting(false);
    }
  }

  return (
    <Section
      title={title}
      action={
        <Button size="sm" variant="outline" aria-expanded={moreOpen} onClick={() => setMoreOpen((v) => !v)}>
          Research more
        </Button>
      }
    >
      {moreOpen ? (
        <Card className="flex flex-col gap-3">
          <p className="text-sm">What was off about the ideas so far? <span className="text-muted">Optional.</span></p>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Feedback on previous ideas">
            {FEEDBACK.map(([id, label]) => (
              <Chip
                key={id}
                selected={feedback.includes(id)}
                onClick={() => setFeedback((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))}
              >
                {label}
              </Chip>
            ))}
          </div>
          {moreError ? <Notice tone="warn">{moreError}</Notice> : null}
          <div className="flex gap-2">
            <Button size="sm" onClick={() => void researchMore()} disabled={starting}>
              {starting ? "Starting…" : "Start a new run"}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setMoreOpen(false)}>
              Cancel
            </Button>
          </div>
        </Card>
      ) : null}

      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Idea filter">
        {FILTERS.map((f) => (
          <Chip key={f.id} selected={filter === f.id} onClick={() => setFilter(f.id)}>
            {f.label}
          </Chip>
        ))}
      </div>

      <Card>
        {error ? (
          <Notice tone="warn">{error}</Notice>
        ) : items === null ? (
          <Skeleton className="h-24" />
        ) : items.length === 0 ? (
          <p className="text-sm text-muted">
            {filter === "latest" || filter === "all"
              ? "No ideas yet. Research an interest to get the first ones."
              : "Nothing matches this filter."}
          </p>
        ) : (
          <ul className="flex flex-col">
            {items.map((idea) => {
              const chip = ideaChip(idea);
              const open = idea.status !== "rejected" && idea.status !== "archived";
              const writing = idea.script_state === "generating";
              const scriptAction = !open
                ? null
                : writing
                  ? "Writing…"
                  : idea.script_state === "ready"
                    ? "Rebuild"
                    : idea.script_state === "failed"
                      ? "Retry script"
                      : "Complete script";
              return (
                <li key={idea.id} className="flex items-center gap-2 border-t border-border first:border-t-0">
                  <Link
                    href={`/research/ideas/${idea.id}`}
                    onClick={() => seen(idea)}
                    className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1 py-2.5 hover:text-accent"
                  >
                    <span className="min-w-0 flex-1 truncate text-sm font-medium">{idea.title}</span>
                    {idea.is_new ? <Badge tone="accent">New</Badge> : null}
                    {idea.recommended ? <Badge tone="success">Recommended</Badge> : null}
                    {chip ? <Badge tone={chip.tone}>{chip.label}</Badge> : null}
                    <span className="font-mono text-[11px] text-muted">
                      {[idea.evidence_count != null ? `${idea.evidence_count} evidence` : null, ago(idea.created_at)].filter(Boolean).join(" · ")}
                    </span>
                  </Link>
                  {scriptAction ? (
                    <button
                      type="button"
                      disabled={retrying === idea.id || writing}
                      onClick={() => void retry(idea)}
                      title={
                        idea.script_state === "ready"
                          ? "Write a new script version from the stored evidence"
                          : "Write the complete script from the stored evidence"
                      }
                      className={`shrink-0 rounded px-2 py-1 text-xs hover:bg-surface-2 disabled:opacity-40 ${
                        idea.script_state === "ready" ? "text-muted hover:text-text" : "text-accent"
                      }`}
                    >
                      {retrying === idea.id ? "Starting…" : scriptAction}
                      <span className="sr-only"> for {idea.title}</span>
                    </button>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
        {next ? (
          <div className="flex flex-col gap-2 pt-3">
            {moreError ? <Notice tone="warn">{moreError}</Notice> : null}
            <Button size="sm" variant="ghost" onClick={() => void more()} disabled={loadingMore}>
              {loadingMore ? "Loading…" : "Show older"}
            </Button>
          </div>
        ) : null}
      </Card>
    </Section>
  );
}

/* -------------------------------------------------------------------- runs */

function Runs({
  channelId,
  bump,
  onSettled,
  onRuns,
  onTick,
}: {
  channelId: string;
  bump: number;
  onSettled: () => void;
  /** Every loaded run list, so the interests can say "Researching…". */
  onRuns: (runs: ChannelRun[]) => void;
  /** Fired on each poll while a run is active: the ideas feed live-merges. */
  onTick: () => void;
}) {
  const toast = useToast();
  const [runs, setRuns] = useState<ChannelRun[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [kick, setKick] = useState(0);
  const wasActive = useRef(false);
  const liveIds = useRef<Set<string>>(new Set());

  const load = useCallback(async () => {
    try {
      const res = await channelApi.runs(channelId);
      const list = res.runs || [];
      setRuns(list);
      onRuns(list);
      setError(null);
      // A run seen in flight that is now terminal just finished: say what it
      // produced, in the run's own words (ideas saved, or nothing new).
      for (const run of list) {
        if (ACTIVE.has(run.status)) liveIds.current.add(run.id);
        else if (liveIds.current.delete(run.id)) {
          const outcome = runOutcome(run);
          toast(outcome.text, outcome.tone === "info" ? undefined : outcome.tone);
        }
      }
      const active = list.some((r) => ACTIVE.has(r.status));
      if (active) onTick();
      if (wasActive.current && !active) onSettled();
      wasActive.current = active;
      return active;
    } catch (e) {
      setError(errorText(e, "Could not load research runs"));
      return false;
    }
  }, [channelId, onSettled, onRuns, onTick, toast]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let cancelled = false;
    const tick = async () => {
      const active = await load();
      // Polls only while this channel has a run in flight.
      if (!cancelled && active) timer = setTimeout(tick, LIVE_POLL_MS);
    };
    void tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [load, bump, kick]);

  async function again(run: ChannelRun) {
    if (!run.interest_id) return;
    const res = await channelApi.researchBatch(channelId, { interest_ids: [run.interest_id], again: true });
    const t = batchToast(res);
    toast(t.text, t.ok ? "success" : undefined);
  }

  return (
    <Section title="Recent research" count={runs?.length}>
      <Card>
        {error ? <Notice tone="warn">{error}</Notice> : null}
        {runs === null ? (
          error ? null : <Skeleton className="h-16" />
        ) : runs.length === 0 ? (
          <p className="text-sm text-muted">No research has run for this channel yet.</p>
        ) : (
          <ul className="flex flex-col">
            {runs.slice(0, 8).map((run) => {
              const used = Object.entries(run.source_counts || {}).filter(([, n]) => Number(n) > 0);
              const sources = runSourcesOf(run as unknown as Record<string, unknown>);
              const scriptFailures = scriptFailuresOf(run as unknown as Record<string, unknown>);
              const live = ACTIVE.has(run.status);
              const nothingNew = !live && DONE_RUN.has(run.status) && run.result?.no_new_opportunities === true;
              return (
                <li key={run.id} className="flex flex-col gap-1 border-t border-border py-2.5 first:border-t-0">
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <StatusBadge status={runStatus(run.status)} label={RUN_LABEL[run.status] ?? run.status.replace(/_/g, " ")} />
                    <span className="min-w-0 flex-1 truncate font-medium">{run.interest_label || "Channel research"}</span>
                    <span className="font-mono text-[11px] text-muted">
                      {[run.stage, run.mode, ago(run.created_at)].filter(Boolean).join(" · ")}
                    </span>
                  </div>
                  <RunControls
                    runId={run.id}
                    status={run.status}
                    label={run.interest_label || "research run"}
                    onChanged={() => setKick((k) => k + 1)}
                    onAgain={run.interest_id ? () => again(run) : undefined}
                  />
                  <p className="text-xs text-muted">
                    {used.length ? `Evidence by source: ${used.map(([k, n]) => `${k} (${n})`).join(", ")}` : live ? "No evidence collected yet" : "No source returned evidence"}
                    {run.ideas_count != null ? ` · ${run.ideas_count} ${run.ideas_count === 1 ? "idea" : "ideas"}` : ""}
                    {nothingNew ? " · no new qualified ideas this time" : ""}
                  </p>
                  <SourcesSummary sources={sources} />
                  {scriptFailures.length ? <p className="text-xs text-danger">Script failed: {scriptFailures.join("; ")}</p> : null}
                  {run.error ? <p className="break-words text-xs text-danger">{run.error}</p> : null}
                </li>
              );
            })}
          </ul>
        )}
      </Card>
    </Section>
  );
}

/* --------------------------------------------------------- channel context */

const PROVENANCE_LABEL: Record<ContextProvenance, string> = {
  creator_answer: "Your answer",
  youtube_public: "Public YouTube",
  research: "Research",
  model_inference: "Model inference",
};
const PROVENANCE_TONE: Record<ContextProvenance, "success" | "accent" | "muted" | "needs"> = {
  creator_answer: "success",
  youtube_public: "accent",
  research: "muted",
  model_inference: "needs",
};
const CONTEXT_GROUPS: { provenance: ContextProvenance; title: string }[] = [
  { provenance: "creator_answer", title: "From you" },
  { provenance: "youtube_public", title: "Observed on the public channel" },
  { provenance: "research", title: "From this channel's research" },
  { provenance: "model_inference", title: "Model suggestions (not facts)" },
];
const SOURCE_STATUS: Record<string, string> = {
  ok: "read",
  not_connected: "no public channel attached",
  not_configured: "not configured",
  quota_exhausted: "quota used up for today",
  quota_budget_reached: "daily budget reached",
  refused: "refused",
  unreachable: "unreachable",
  skipped: "skipped (time budget)",
  not_found: "channel not found",
  no_device: "no paired computer",
  device_offline: "computer offline",
  timed_out: "timed out",
  failed: "failed",
  empty: "nothing yet",
  not_run: "not run",
};
const FIELD_HINT: Record<string, string> = {
  audience: "Audience",
  audience_level: "Audience level",
  formats: "Formats",
  weekly_time: "Weekly time",
  publishing_cadence: "Planned cadence",
  preferred_duration: "Video length",
  tone: "Tone",
  expertise: "Experience",
  differentiation: "Differentiation",
  avoid: "Avoid",
  equipment: "Equipment",
  languages: "Language",
  goals: "Goals",
};

function ProvenanceBadge({ provenance }: { provenance: ContextProvenance }) {
  return (
    <Badge tone={PROVENANCE_TONE[provenance] ?? "muted"} title={`Source: ${PROVENANCE_LABEL[provenance] ?? provenance}`}>
      {PROVENANCE_LABEL[provenance] ?? provenance}
    </Badge>
  );
}

function valueText(value: ContextField["value"]): string {
  return Array.isArray(value) ? value.join("\n") : String(value ?? "");
}

function ContextRow({
  id,
  item,
  label,
  saving,
  onSave,
}: {
  id: string;
  item?: ContextField;
  label: string;
  saving: boolean;
  onSave: (key: string, value: string | string[] | null) => Promise<boolean>;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const list = Array.isArray(item?.value);

  async function save() {
    const lines = draft
      .split("\n")
      .map((x) => x.trim())
      .filter(Boolean);
    const value = lines.length === 0 ? null : list || lines.length > 1 ? lines : lines[0];
    if (await onSave(id, value)) setEditing(false);
  }

  return (
    <li className="flex flex-col gap-1 border-b border-border py-2 last:border-b-0">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium">{label}</span>
        {item ? <ProvenanceBadge provenance={item.provenance} /> : <Badge>Not known yet</Badge>}
        {item?.edited ? <span className="text-[11px] text-muted">edited {ago(item.edited_at) ?? ""}</span> : null}
        {(item ? item.editable : true) && !editing ? (
          <button
            type="button"
            className="ml-auto text-xs text-accent hover:underline"
            onClick={() => {
              setDraft(item ? valueText(item.value) : "");
              setEditing(true);
            }}
          >
            {item ? "Edit" : "Add"}
          </button>
        ) : null}
      </div>
      {editing ? (
        <div className="flex flex-col gap-2">
          <Textarea
            aria-label={`Edit ${label}`}
            rows={Math.min(6, Math.max(2, draft.split("\n").length))}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="One item per line. Leave empty to clear."
          />
          <div className="flex gap-2">
            <Button size="sm" onClick={() => void save()} disabled={saving}>
              {saving ? "Saving…" : "Save as my answer"}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)} disabled={saving}>
              Cancel
            </Button>
          </div>
        </div>
      ) : item ? (
        Array.isArray(item.value) ? (
          <ul className="list-disc pl-5 text-sm">
            {item.value.map((v) => (
              <li key={v}>{v}</li>
            ))}
          </ul>
        ) : (
          <p className="text-sm">{item.value}</p>
        )
      ) : null}
      {item?.detail && !editing ? <p className="text-[11px] text-muted">{item.detail}</p> : null}
    </li>
  );
}

function ChannelContextPanel({ channelId }: { channelId: string }) {
  const toast = useToast();
  const [data, setData] = useState<ChannelContextResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [saving, setSaving] = useState<string | null>(null);
  const [adding, setAdding] = useState<string | null>(null);
  const [added, setAdded] = useState<string[]>([]);
  const [stopping, setStopping] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const auditState = data?.audit?.state;
  const running = auditState === "running" || auditState === "queued" || auditState === "waiting";

  const load = useCallback(async () => {
    try {
      setData(await channelApi.context(channelId));
      setError(null);
    } catch (e) {
      setError(errorText(e, "Could not load the channel context"));
    }
  }, [channelId]);

  useEffect(() => {
    void load();
  }, [load]);

  // While the audit runs, follow it (it is bounded to about 3.5 minutes).
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => void load(), 3000);
    return () => clearInterval(timer);
  }, [running, load]);

  async function refresh() {
    setStarting(true);
    setError(null);
    setNotice(null);
    try {
      const res = await channelApi.refreshContext(channelId);
      setData((prev) => ({ context: prev?.context ?? null, version: prev?.version ?? 0, ...prev, audit: res.audit }));
      if (res.audit.limited) setNotice(res.audit.detail || "The daily audit limit is reached for this channel.");
      else if (res.audit.already_running) toast("An audit is already running for this channel");
      else toast("Auditing the channel", "success");
      await load();
    } catch (e) {
      setError(errorText(e, "Could not start the channel audit"));
    } finally {
      setStarting(false);
    }
  }

  async function stop() {
    setStopping(true);
    try {
      const res = await channelApi.cancelContext(channelId);
      toast(res.audit.ok === false ? "Nothing to stop — the audit already ended" : "Audit stopped. The previous context is kept.");
      await load();
    } catch (e) {
      toast(errorText(e, "Could not stop the audit"), "danger");
    } finally {
      setStopping(false);
    }
  }

  async function save(key: string, value: string | string[] | null): Promise<boolean> {
    setSaving(key);
    try {
      setData(await channelApi.editContext(channelId, { [key]: value }));
      toast("Saved as your answer", "success");
      return true;
    } catch (e) {
      toast(errorText(e, "Could not save the change"), "danger");
      return false;
    } finally {
      setSaving(null);
    }
  }

  async function addTopic(topic: ContextTopic) {
    setAdding(topic.label);
    try {
      await channelApi.addInterests(channelId, [
        { label: topic.label, question: topic.question || undefined, source: "context" },
      ]);
      setAdded((prev) => [...prev, topic.label.toLowerCase()]);
      toast(`Added “${topic.label}” to Topics`, "success");
    } catch (e) {
      toast(errorText(e, "Could not add the topic"), "danger");
    } finally {
      setAdding(null);
    }
  }

  const doc = data?.context;
  const audit = data?.audit;
  const fields = doc?.fields || {};
  const sources = doc?.sources;

  return (
    <Card className="flex flex-col gap-4 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="text-base font-semibold">Channel context</h2>
          <p className="text-xs text-muted">
            What research prompts know about this channel. Every line shows where it came from; nothing unavailable is
            filled in.
          </p>
        </div>
        <div className="flex flex-col items-end gap-1">
          <div className="flex flex-wrap justify-end gap-2">
            {running ? (
              <Button size="sm" variant="ghost" onClick={() => void stop()} disabled={stopping || !!audit?.cancel_requested}>
                {stopping || audit?.cancel_requested ? "Stopping…" : "Cancel audit"}
              </Button>
            ) : null}
            <Button size="sm" variant="outline" onClick={() => void refresh()} disabled={starting || running}>
              {running ? "Auditing…" : starting ? "Starting…" : "Audit channel"}
            </Button>
          </div>
          <span className="font-mono text-[11px] text-muted">
            {data?.version ? `context v${data.version}` : "no context yet"}
          </span>
        </div>
      </div>

      {error ? <Notice tone="warn">{error}</Notice> : null}
      {data && data.migrated === false ? (
        <Notice tone="warn">The channel-context migration is not applied on this server yet; the audit cannot save.</Notice>
      ) : null}
      {notice ? <Notice>{notice}</Notice> : null}
      {running ? (
        <div className="flex flex-col gap-2 rounded-md bg-surface-2/60 p-3" aria-live="polite">
          <p className="text-xs text-muted" role="status">
            {auditState === "queued" ? "Queued" : "Auditing"}: {audit?.stage || "starting"}… (YouTube and research reads,
            then one model call on your computer)
          </p>
          {audit?.model_job_id ? (
            <WatchAI key={audit.model_job_id} jobId={audit.model_job_id} defaultOpen />
          ) : (
            <p className="text-xs text-muted">The model call has not started yet; its live output appears here when it does.</p>
          )}
        </div>
      ) : audit?.state === "failed" || audit?.state === "interrupted" ? (
        <Notice tone="warn">The last audit did not finish: {audit.error || audit.state}.</Notice>
      ) : audit?.state === "cancelled" ? (
        <p className="text-xs text-muted">The last audit was cancelled; the previous context is kept.</p>
      ) : null}

      {!data && !error ? <Skeleton className="h-32" /> : null}
      {data && !doc && !running ? (
        <Notice>No context yet. Audit the channel to read the persona, the public channel and this channel&apos;s research.</Notice>
      ) : null}

      {doc ? (
        <>
          <p className="flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-muted">
            <span>Audited {ago(doc.generated_at) ?? "earlier"}</span>
            {sources
              ? (Object.keys(PROVENANCE_LABEL) as ContextProvenance[]).map((p) => {
                  const src = sources[p];
                  if (!src) return null;
                  const status = src.status ? SOURCE_STATUS[src.status] ?? src.status : "—";
                  return (
                    <span key={p} title={src.detail || undefined}>
                      {PROVENANCE_LABEL[p]}: {status}
                    </span>
                  );
                })
              : null}
          </p>
          {sources?.youtube_public?.status && !["ok", "not_connected"].includes(sources.youtube_public.status) &&
          sources.youtube_public.detail ? (
            <Notice>{sources.youtube_public.detail}</Notice>
          ) : null}

          {CONTEXT_GROUPS.map((group) => {
            const entries = Object.entries(fields).filter(([, f]) => f.provenance === group.provenance);
            const missing = group.provenance === "creator_answer" ? doc.unknown || [] : [];
            if (!entries.length && !missing.length) return null;
            return (
              <section key={group.provenance} className="flex flex-col gap-1">
                <h3 className="folio">{group.title}</h3>
                <ul className="flex flex-col">
                  {entries.map(([key, item]) => (
                    <ContextRow key={key} id={key} item={item} label={item.label} saving={saving === key} onSave={save} />
                  ))}
                  {missing.map((key) => (
                    <ContextRow key={key} id={key} label={FIELD_HINT[key] ?? key} saving={saving === key} onSave={save} />
                  ))}
                </ul>
              </section>
            );
          })}

          {doc.unavailable?.filter((u) => u.reason !== "not answered yet").length ? (
            <details className="text-xs text-muted">
              <summary className="cursor-pointer">Not available</summary>
              <ul className="mt-1 list-disc pl-5">
                {doc.unavailable
                  .filter((u) => u.reason !== "not answered yet")
                  .map((u) => (
                    <li key={`${u.field}-${u.reason}`}>
                      {u.field.replace(/_/g, " ")}: {u.reason}
                    </li>
                  ))}
              </ul>
            </details>
          ) : null}

          {doc.suggested_topics?.length ? (
            <section className="flex flex-col gap-2">
              <h3 className="folio">Suggested topics</h3>
              <ul className="flex flex-col gap-2">
                {doc.suggested_topics.map((t) => {
                  const done = added.includes(t.label.toLowerCase());
                  return (
                    <li key={t.label} className="flex flex-wrap items-center gap-2 text-sm">
                      <span>{t.label}</span>
                      <ProvenanceBadge provenance={t.provenance} />
                      {t.why ? <span className="text-[11px] text-muted">{t.why}</span> : null}
                      <Button
                        size="sm"
                        variant="ghost"
                        className="ml-auto"
                        disabled={done || adding === t.label}
                        onClick={() => void addTopic(t)}
                      >
                        {done ? "Added" : adding === t.label ? "Adding…" : "Add as topic"}
                      </Button>
                    </li>
                  );
                })}
              </ul>
            </section>
          ) : null}
        </>
      ) : null}
    </Card>
  );
}

/* ------------------------------------------------------------------ detail */

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "strategy", label: "Strategy" },
  { id: "topics", label: "Topics" },
  { id: "research", label: "Research" },
  { id: "ideas", label: "Ideas" },
  { id: "scripts", label: "Scripts" },
  { id: "production", label: "Production" },
  { id: "learning", label: "Learning" },
] as const;

type TabId = (typeof TABS)[number]["id"];

function tabFromHash(): TabId {
  if (typeof window === "undefined") return "overview";
  const raw = window.location.hash.replace(/^#/, "");
  return (TABS.find((t) => t.id === raw)?.id ?? "overview") as TabId;
}

export function ChannelDetail({ channelId }: { channelId: string }) {
  const [channel, setChannel] = useState<ChannelFull | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [runBump, setRunBump] = useState(0);
  const [ideaBump, setIdeaBump] = useState(0);
  const [liveTick, setLiveTick] = useState(0);
  const [runs, setRuns] = useState<ChannelRun[] | null>(null);
  const [tab, setTab] = useState<TabId>("overview");

  const load = useCallback(async () => {
    try {
      const res = await channelApi.list();
      setChannel(res.items.find((x) => x.id === channelId) ?? null);
      setError(null);
    } catch (e) {
      setError(errorText(e, "Could not load the channel"));
    } finally {
      setLoading(false);
    }
  }, [channelId]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    setTab(tabFromHash());
    const onHash = () => setTab(tabFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, [channelId]);

  const selectTab = useCallback((id: TabId) => {
    setTab(id);
    if (typeof window !== "undefined") {
      window.history.replaceState(null, "", `#${id}`);
    }
  }, []);

  const onResearch = useCallback(() => setRunBump((n) => n + 1), []);
  // A finished run is merged like any other tick: the list never blanks.
  const onSettled = useCallback(() => setLiveTick((n) => n + 1), []);
  const onTick = useCallback(() => setLiveTick((n) => n + 1), []);
  // The daily pipeline started, moved or finished: re-read runs and ideas.
  const onDaily = useCallback(() => {
    setRunBump((n) => n + 1);
    setIdeaBump((n) => n + 1);
  }, []);

  const activeRuns = (runs || []).filter((r) => ACTIVE.has(r.status)).length;
  const latestRun = runs?.[0];
  const name = channel ? channel.display_name || channel.handle || channel.channel_ref : null;

  return (
    <PageState
      loading={loading}
      error={error}
      empty={!loading && !channel}
      emptyTitle="Channel not found"
      emptyBody="It may have been removed."
      emptyAction={
        <Link href="/channels" className="text-sm text-accent hover:underline">
          All channels
        </Link>
      }
    >
      {channel ? (
        <div className="flex flex-col gap-6">
          <Header channel={channel} onChannel={setChannel} />

          <nav className="flex flex-wrap gap-1 rounded-md bg-surface p-1 ring-surface" aria-label="Channel workspace">
            {TABS.map((t) => (
              <button
                key={t.id}
                type="button"
                aria-current={tab === t.id ? "page" : undefined}
                onClick={() => selectTab(t.id)}
                className={
                  tab === t.id
                    ? "rounded-md bg-surface-2 px-3 py-1.5 text-xs font-medium text-text"
                    : "rounded-md px-3 py-1.5 text-xs text-muted transition hover:bg-surface-2 hover:text-text"
                }
              >
                {t.label}
                {t.id === "research" && activeRuns ? (
                  <span className="ml-1 font-mono text-[10px] text-accent">{activeRuns}</span>
                ) : null}
              </button>
            ))}
          </nav>

          {tab === "overview" ? (
            <div className="flex flex-col gap-6">
              <DailyPanel channelId={channelId} runs={runs} onChanged={onDaily} onProgress={onResearch} compact onOpenFull={() => selectTab("research")} />
              <Card className="flex flex-col gap-2 p-5">
                <h2 className="text-base font-semibold">Channel health</h2>
                <p className="text-sm text-muted">
                  Persona v{channel.persona_version || 0} · Strategy v{channel.strategy_version || 0} ·{" "}
                  <button type="button" className="text-accent hover:underline" onClick={() => selectTab("strategy")}>
                    Channel context and audit
                  </button>
                  {channel.category ? ` · ${channel.category}` : ""}
                  {channel.niches?.length ? ` · ${channel.niches.join(", ")}` : ""}
                </p>
                <p className="text-sm text-muted">
                  {activeRuns
                    ? `${activeRuns} research run${activeRuns === 1 ? "" : "s"} active`
                    : latestRun
                      ? `Last research: ${latestRun.status.replace(/_/g, " ")}${latestRun.stage ? ` · ${latestRun.stage}` : ""}`
                      : "No research runs yet"}
                </p>
                <div className="flex flex-wrap gap-2 pt-1">
                  <Button size="sm" onClick={() => selectTab("topics")}>
                    Topics
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => selectTab("research")}>
                    Research runs
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => selectTab("ideas")}>
                    Review ideas
                  </Button>
                </div>
              </Card>
              <IdeasFeed channelId={channelId} bump={ideaBump} live={liveTick} onResearch={onResearch} />
            </div>
          ) : null}

          {tab === "research" ? (
            <div className="flex flex-col gap-6">
              <DailyPanel channelId={channelId} runs={runs} onChanged={onDaily} onProgress={onResearch} />
              <BatchList channelId={channelId} runs={runs} onChanged={onResearch} />
            </div>
          ) : null}
          {/* Runs stay mounted on every tab so Topics/Overview keep live research status. */}
          <div className={tab === "research" ? "contents" : "hidden"} aria-hidden={tab !== "research"}>
            <Runs channelId={channelId} bump={runBump} onSettled={onSettled} onRuns={setRuns} onTick={onTick} />
          </div>

          {tab === "strategy" ? (
            <div className="flex flex-col gap-6">
              <ChannelContextPanel channelId={channelId} />
              <Card className="p-5">
                <div className="mb-4 flex items-center justify-between gap-2">
                  <h2 className="text-base font-semibold">Persona and strategy</h2>
                  <span className="font-mono text-[11px] text-muted">
                    persona v{channel.persona_version || 0} · strategy v{channel.strategy_version || 0}
                  </span>
                </div>
                <ChannelPersonaEditor channelId={channelId} embedded onSaved={() => void load()} />
              </Card>
              <Card className="p-5">
                <h2 className="mb-3 text-base font-semibold">Reference channels</h2>
                <ReferenceChannels channelId={channelId} />
              </Card>
            </div>
          ) : null}

          {tab === "topics" ? (
            <div className="flex flex-col gap-6">
              <Interests channelId={channelId} channelName={name} onResearch={onResearch} runs={runs} />
              <BatchList channelId={channelId} runs={runs} onChanged={onResearch} />
            </div>
          ) : null}

          {tab === "ideas" || tab === "scripts" ? (
            <div className="flex flex-col gap-4">
              {tab === "scripts" ? (
                <Card className="flex flex-col gap-2 p-5">
                  <h2 className="text-base font-semibold">Scripts</h2>
                  <p className="text-sm text-muted">
                    Every idea carries its own complete spoken script. Use “Complete script” on an idea without one,
                    “Rebuild” for a new version from the stored evidence, or open the idea for Script Studio (hook,
                    beats, claims) and the teleprompter.
                  </p>
                  <Link href={`/research?channel=${channelId}`} className="text-sm text-accent hover:underline">
                    All research ideas for this channel
                  </Link>
                </Card>
              ) : null}
              <IdeasFeed
                key={tab}
                channelId={channelId}
                bump={ideaBump}
                live={liveTick}
                onResearch={onResearch}
                initialFilter={tab === "scripts" ? "recommended" : "latest"}
                title={tab === "scripts" ? "Scripts" : "Ideas"}
              />
            </div>
          ) : null}

          {tab === "production" ? (
            <div className="flex flex-col gap-4">
              <Card className="flex flex-col gap-2 p-5">
                <h2 className="text-base font-semibold">Production</h2>
                <p className="text-sm text-muted">
                  Approved ideas of this channel that are in production. The production board has every project, its
                  next step, the teleprompter and the publishing record.
                </p>
                <div className="flex flex-wrap gap-3 text-sm">
                  <Link href="/production" className="text-accent hover:underline">
                    Open the production board
                  </Link>
                </div>
              </Card>
              <IdeasFeed
                channelId={channelId}
                bump={ideaBump}
                live={liveTick}
                onResearch={onResearch}
                initialFilter="in_production"
                title="In production"
              />
            </div>
          ) : null}

          {tab === "learning" ? (
            <div className="flex flex-col gap-4">
              <ChannelMemoryPanel channelId={channelId} />
              <Card className="flex flex-col gap-2 p-5">
                <h2 className="text-base font-semibold">How the channel learns</h2>
                <p className="text-sm text-muted">
                  Rejecting an idea with a reason, approving one, “Research more” feedback and production outcomes are
                  recorded in the memory above and given to the next audit, research and selection. Strategy changes
                  are never automatic.
                </p>
                <div>
                  <Button size="sm" variant="outline" onClick={() => selectTab("ideas")}>
                    Review ideas
                  </Button>
                </div>
              </Card>
            </div>
          ) : null}
        </div>
      ) : null}
    </PageState>
  );
}
