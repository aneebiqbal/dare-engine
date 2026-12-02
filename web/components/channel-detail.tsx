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
  pollJob,
  type ChannelFull,
  type ChannelRun,
  type Feedback,
  type IdeaFilter,
  type IdeaSummary,
  type Interest,
  type SuggestedInterest,
} from "@/lib/channel-api";
import { Badge, Button, Card, Input, Notice, PageState, Skeleton, useToast } from "@/components/ui";
import { Section, StatusBadge, type WorkStatus } from "./work";
import { Avatar, Chip } from "./channel-chip";
import { ChannelPersonaEditor, ReferenceChannels } from "./channels";

const FILTERS: { id: IdeaFilter; label: string }[] = [
  { id: "latest", label: "Latest" },
  { id: "unread", label: "Unread" },
  { id: "recommended", label: "Recommended" },
  { id: "approved", label: "Approved" },
  { id: "rejected", label: "Rejected" },
  { id: "in_production", label: "In production" },
  { id: "all", label: "All" },
];

const ACTIVE = new Set(["queued", "running", "waiting_for_worker", "pending"]);

function runStatus(status: string): WorkStatus {
  if (status === "running") return "running";
  if (status === "failed") return "failed";
  if (status === "done" || status === "partially_completed" || status === "completed") return "done";
  if (status === "waiting_for_worker") return "needs";
  return "idle";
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

function Interests({ channelId, onResearch }: { channelId: string; onResearch: () => void }) {
  const toast = useToast();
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

  async function run(key: string, fn: () => Promise<unknown>, fallback: string, reload = true) {
    setBusy(key);
    setNotice(null);
    try {
      await fn();
      if (reload) await load();
    } catch (e) {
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
      if (res.job_id) {
        setSuggestState("AI suggestions are being generated…");
        const done = await pollJob<{ items?: SuggestedInterest[] } | SuggestedInterest[]>(res.job_id, { signal: alive.current });
        if (alive.current.cancelled) return;
        const ai = Array.isArray(done.result) ? done.result : done.result?.items;
        if (ai?.length) {
          setSuggested((prev) => {
            const seen = new Set(ai.map((x) => x.label.toLowerCase()));
            return [...ai, ...prev.filter((x) => !seen.has(x.label.toLowerCase()))];
          });
        }
        setSuggestState(done.error);
      }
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
    setItems(next);
    void run(
      "move",
      () => Promise.all(changed.map((it) => channelApi.patchInterest(channelId, it.id, { priority: it.priority }))),
      "Could not reorder interests",
    );
  }

  async function research(interest?: Interest) {
    await run(
      interest ? `r:${interest.id}` : "all",
      async () => {
        const res = await channelApi.research(channelId, interest ? { interest_id: interest.id } : {});
        const started = (res.runs || []).filter((r) => !r.duplicate).length;
        const dup = (res.runs || []).length - started;
        toast(
          res.waiting_for_worker
            ? "Queued — waiting for your worker"
            : started
              ? `Research started (${started} run${started === 1 ? "" : "s"})`
              : dup
                ? "Already running for this interest"
                : "No research was started",
          started || res.waiting_for_worker ? "success" : undefined,
        );
        onResearch();
      },
      "Could not start research",
      false,
    );
  }

  const active = (items || []).filter((i) => i.status === "active");
  const have = new Set((items || []).map((i) => i.label.toLowerCase()));
  const open = suggested.filter((x) => !have.has(x.label.toLowerCase()));

  return (
    <Section
      title="Interests"
      count={items?.length}
      action={
        <Button size="sm" onClick={() => void research()} disabled={!!busy || active.length === 0}>
          {busy === "all" ? "Starting…" : "Research all active"}
        </Button>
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
                <div className={`min-w-0 flex-1 ${it.status === "paused" ? "opacity-60" : ""}`}>
                  <p className="truncate text-sm font-medium">{it.label}</p>
                  <p className="truncate text-xs text-muted">
                    {[
                      it.question && it.question !== it.label ? it.question : null,
                      it.status === "paused" ? "Paused" : null,
                      it.last_researched_at ? `Researched ${ago(it.last_researched_at)}` : "Not researched yet",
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

/* -------------------------------------------------------------- ideas feed */

function IdeasFeed({ channelId, bump, onResearch }: { channelId: string; bump: number; onResearch: () => void }) {
  const toast = useToast();
  const [filter, setFilter] = useState<IdeaFilter>("latest");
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
      })
      .catch((e) => !cancelled && setError(errorText(e, "Could not load ideas")));
    return () => {
      cancelled = true;
    };
  }, [channelId, filter, bump]);

  async function more() {
    if (!next) return;
    setLoadingMore(true);
    try {
      const res = await channelApi.feed(channelId, filter, next);
      setItems((prev) => [...(prev || []), ...(res.items || [])]);
      setNext(res.next_before ?? null);
    } catch (e) {
      setError(errorText(e, "Could not load more ideas"));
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
      title="Ideas"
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
            {items.map((idea) => (
              <li key={idea.id} className="border-t border-border first:border-t-0">
                <Link
                  href={`/research/ideas/${idea.id}`}
                  onClick={() => seen(idea)}
                  className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5 hover:text-accent"
                >
                  <span className="min-w-0 flex-1 truncate text-sm font-medium">{idea.title}</span>
                  {idea.is_new ? <Badge tone="accent">New</Badge> : null}
                  {idea.recommended ? <Badge tone="success">Recommended</Badge> : null}
                  {idea.display_status ? <Badge tone="muted">{idea.display_status.replace(/_/g, " ")}</Badge> : null}
                  <span className="font-mono text-[11px] text-muted">
                    {[idea.evidence_count != null ? `${idea.evidence_count} evidence` : null, ago(idea.created_at)].filter(Boolean).join(" · ")}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
        {next && !error ? (
          <div className="pt-3">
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

function failuresOf(run: ChannelRun): string[] {
  const f = run.failures;
  if (!f) return [];
  if (Array.isArray(f)) {
    return f.map((x) => (typeof x === "string" ? x : [x.source, x.reason || x.error].filter(Boolean).join(": "))).filter(Boolean);
  }
  return Object.entries(f).map(([k, v]) => `${k}: ${v}`);
}

function Runs({ channelId, bump, onSettled }: { channelId: string; bump: number; onSettled: () => void }) {
  const [runs, setRuns] = useState<ChannelRun[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState<string | null>(null);
  const wasActive = useRef(false);

  const load = useCallback(async () => {
    try {
      const res = await channelApi.runs(channelId);
      const list = res.runs || [];
      setRuns(list);
      setError(null);
      const active = list.some((r) => ACTIVE.has(r.status));
      if (wasActive.current && !active) onSettled();
      wasActive.current = active;
      return active;
    } catch (e) {
      setError(errorText(e, "Could not load research runs"));
      return false;
    }
  }, [channelId, onSettled]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let cancelled = false;
    const tick = async () => {
      const active = await load();
      if (!cancelled && active) timer = setTimeout(tick, 5000);
    };
    void tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [load, bump]);

  async function cancel(run: ChannelRun) {
    setCancelling(run.id);
    try {
      await channelApi.cancelRun(run.id);
      await load();
    } catch (e) {
      setError(errorText(e, "Could not cancel the run"));
    } finally {
      setCancelling(null);
    }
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
              const failed = failuresOf(run);
              const planned = (run.source_plan || []).map((p) => p.source).filter((x) => !used.some(([k]) => k === x));
              return (
                <li key={run.id} className="flex flex-col gap-1 border-t border-border py-2.5 first:border-t-0">
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <StatusBadge status={runStatus(run.status)} label={run.status.replace(/_/g, " ")} />
                    <span className="min-w-0 flex-1 truncate font-medium">{run.interest_label || "Channel research"}</span>
                    <span className="font-mono text-[11px] text-muted">
                      {[run.stage, run.mode, ago(run.created_at)].filter(Boolean).join(" · ")}
                    </span>
                    {ACTIVE.has(run.status) ? (
                      <button type="button" disabled={cancelling === run.id} onClick={() => void cancel(run)} className="text-xs text-muted hover:text-danger">
                        {cancelling === run.id ? "Cancelling…" : "Cancel"}
                      </button>
                    ) : null}
                  </div>
                  <p className="text-xs text-muted">
                    {used.length ? `Sources used: ${used.map(([k, n]) => `${k} (${n})`).join(", ")}` : ACTIVE.has(run.status) ? "No sources collected yet" : "No sources returned results"}
                    {planned.length && ACTIVE.has(run.status) ? ` · planned: ${planned.join(", ")}` : ""}
                    {run.ideas_count != null ? ` · ${run.ideas_count} ideas` : ""}
                  </p>
                  {failed.length ? <p className="text-xs text-danger">Failed: {failed.join("; ")}</p> : null}
                  {run.error ? <p className="text-xs text-danger">{run.error}</p> : null}
                </li>
              );
            })}
          </ul>
        )}
      </Card>
    </Section>
  );
}

/* ------------------------------------------------------------------ detail */

export function ChannelDetail({ channelId }: { channelId: string }) {
  const [channel, setChannel] = useState<ChannelFull | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [runBump, setRunBump] = useState(0);
  const [ideaBump, setIdeaBump] = useState(0);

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

  const onResearch = useCallback(() => setRunBump((n) => n + 1), []);
  const onSettled = useCallback(() => setIdeaBump((n) => n + 1), []);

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
          <Interests channelId={channelId} onResearch={onResearch} />
          <IdeasFeed channelId={channelId} bump={ideaBump} onResearch={onResearch} />
          <Runs channelId={channelId} bump={runBump} onSettled={onSettled} />

          <details className="group rounded-md bg-surface ring-surface">
            <summary className="flex cursor-pointer items-center justify-between gap-2 px-5 py-4 text-base font-semibold">
              Persona and strategy
              <span className="font-mono text-[11px] font-normal text-muted">
                persona v{channel.persona_version || 0} · strategy v{channel.strategy_version || 0}
              </span>
            </summary>
            <div className="border-t border-border p-5">
              <ChannelPersonaEditor channelId={channelId} embedded onSaved={() => void load()} />
            </div>
          </details>

          <details className="group rounded-md bg-surface ring-surface">
            <summary className="cursor-pointer px-5 py-4 text-base font-semibold">Reference channels</summary>
            <div className="border-t border-border p-5">
              <ReferenceChannels channelId={channelId} />
            </div>
          </details>
        </div>
      ) : null}
    </PageState>
  );
}
