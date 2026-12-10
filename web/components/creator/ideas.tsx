"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { dashboardApi, type DashboardChannel } from "@/lib/dashboard-api";
import { ago, researchApi, type IdeaFilter, type IdeaSummary } from "@/lib/research-api";
import { api } from "@/lib/api";
import { InlineError } from "@/components/dashboard-sections";
import { Block, Go, PageHead, Unavailable } from "@/components/dash/kit";
import { Button, Dialog, Input, Mark, Skeleton, useToast } from "@/components/ui";
import {
  ChannelSwitch,
  FactList,
  ReadinessBadge,
  Pill,
  QualityLabel,
  ReactionBar,
  RejectDialog,
  ScriptPreview,
  evidenceLine,
  ideaFacts,
  useChannelChoice,
  useIdeaActions,
  useIdeaDetail,
  type Fact,
  type IdeaActionName,
  type IdeaActions,
  type Reaction,
} from "./idea-parts";

/**
 * The opportunity workspace at `/ideas`: every idea for one channel, split
 * into what passed the critic (qualified) and what has not (exploratory).
 * A row opens in place and loads its detail only then, so the list stays fast.
 */

const FILTERS: { id: IdeaFilter; label: string }[] = [
  { id: "latest", label: "Open" },
  { id: "recommended", label: "Qualified" },
  { id: "approved", label: "Saved" },
  { id: "in_production", label: "In production" },
  { id: "rejected", label: "Not interested" },
];
const PAGE = 30;
const count = (n: number) => `${n} idea${n === 1 ? "" : "s"}`;

export function IdeasWorkspace() {
  const [channels, setChannels] = useState<DashboardChannel[] | null>(null);
  const [channelsError, setChannelsError] = useState<string | null>(null);
  const [channelId, chooseChannel] = useChannelChoice(channels ?? [], null);

  // A link from a channel (`/ideas?channel=…`) opens on that channel's ideas.
  const fromLink = useRef(false);
  useEffect(() => {
    if (fromLink.current || !channels?.length) return;
    fromLink.current = true;
    const want = new URLSearchParams(window.location.search).get("channel");
    if (want && channels.some((c) => c.id === want)) chooseChannel(want);
  }, [channels, chooseChannel]);
  const [filter, setFilter] = useState<IdeaFilter>("latest");
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<IdeaSummary[] | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [more, setMore] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [comparing, setComparing] = useState(false);
  const [rejecting, setRejecting] = useState<IdeaSummary | null>(null);
  const request = useRef(0);
  const toast = useToast();

  // Reactions come from the creator's stored preferences, so a refresh keeps
  // the selected state. A like is an evaluation, never an approval.
  const [reactions, setReactions] = useState<Record<string, Reaction>>({});
  const [reactBusy, setReactBusy] = useState<string | null>(null);
  useEffect(() => {
    api
      .profile()
      .then((res) => {
        const r = res.profile?.preferences?.reactions;
        if (r && typeof r === "object") setReactions({ ...(r as Record<string, Reaction>) });
      })
      .catch(() => {});
  }, []);

  const react = useCallback(
    async (id: string, action: "like" | "unlike" | "dislike" | "undislike") => {
      const prev = reactions[id] ?? null;
      const next = action === "like" ? "like" : action === "dislike" ? "dislike" : null;
      setReactions((p) => {
        const copy = { ...p };
        if (next) copy[id] = next;
        else delete copy[id];
        return copy;
      });
      setReactBusy(id);
      try {
        const res = await api.reactIdea(id, action);
        const r = res.preferences?.reactions;
        if (r && typeof r === "object") setReactions({ ...(r as Record<string, Reaction>) });
      } catch (e) {
        setReactions((p) => {
          const copy = { ...p };
          if (prev) copy[id] = prev;
          else delete copy[id];
          return copy;
        });
        toast(e instanceof Error && e.message ? e.message : "Could not save that reaction", "danger");
      } finally {
        setReactBusy(null);
      }
    },
    [reactions, toast],
  );

  useEffect(() => {
    dashboardApi
      .dashboard()
      .then((d) => setChannels(d.channels))
      .catch((e) => {
        setChannels([]);
        setChannelsError(e instanceof Error ? e.message : "unavailable");
      });
  }, []);

  const load = useCallback(
    async (before: string | null) => {
      const mine = ++request.current;
      if (before) setMore(true);
      try {
        const res = await researchApi.feed({ channelId: channelId ?? undefined, filter, limit: PAGE, before });
        if (mine !== request.current) return;
        setItems((prev) => (before && prev ? [...prev, ...res.items.filter((i) => !prev.some((p) => p.id === i.id))] : res.items));
        setNext(res.next_before ?? null);
        setError(null);
      } catch (e) {
        if (mine !== request.current) return;
        setError(e instanceof Error ? e.message : "unavailable");
      } finally {
        if (mine === request.current) setMore(false);
      }
    },
    [channelId, filter],
  );

  useEffect(() => {
    setItems(null);
    setOpen(null);
    void load(null);
  }, [load]);

  const onChanged = useCallback(
    (_id: string, action: IdeaActionName) => {
      if (action === "reject") setPicked((prev) => prev.filter((p) => p !== _id));
      void load(null);
    },
    [load],
  );
  const actions = useIdeaActions(onChanged);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (items ?? []).filter((i) => !q || i.title.toLowerCase().includes(q));
  }, [items, query]);
  const qualified = shown.filter((i) => i.recommended);
  const exploratory = shown.filter((i) => !i.recommended);
  const split = filter === "latest" || filter === "approved" || filter === "in_production";

  const toggle = (id: string) =>
    setPicked((prev) => (prev.includes(id) ? prev.filter((p) => p !== id) : prev.length >= 2 ? [prev[1], id] : [...prev, id]));
  const pickedIdeas = picked.map((id) => (items ?? []).find((i) => i.id === id)).filter((i): i is IdeaSummary => !!i);

  const row = (i: IdeaSummary) => (
    <IdeaRow
      key={i.id}
      idea={i}
      open={open === i.id}
      onToggle={() => {
        setOpen((prev) => (prev === i.id ? null : i.id));
        if (i.is_new) void researchApi.markSeen(i.id).catch(() => {});
      }}
      picked={picked.includes(i.id)}
      onPick={() => toggle(i.id)}
      actions={actions}
      onReject={() => setRejecting(i)}
      reaction={reactions[i.id] ?? null}
      reactBusy={reactBusy === i.id}
      onReact={(action) => void react(i.id, action)}
    />
  );

  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="Ideas"
        title={
          <>
            Every idea worth a <Mark>second</Mark> look
          </>
        }
        lede="Open one to read why it matters, the hook and the thumbnail direction. Save what you would film, drop what you would not, and say why: the next round learns from it."
        actions={<Go href="/research">Run research</Go>}
      />

      <div className="flex flex-col gap-4">
        {channels && channels.length > 1 ? (
          <ChannelSwitch channels={channels} value={channelId} onChange={chooseChannel} all />
        ) : null}
        <div className="flex flex-wrap items-center gap-2">
          <div role="group" aria-label="Show" className="flex flex-wrap gap-2">
            {FILTERS.map((f) => (
              <Pill key={f.id} active={filter === f.id} onClick={() => setFilter(f.id)}>
                {f.label}
              </Pill>
            ))}
          </div>
          <label className="ml-auto flex w-full min-w-0 sm:w-64">
            <span className="sr-only">Search ideas by title</span>
            <Input type="search" placeholder="Search titles" value={query} onChange={(e) => setQuery(e.target.value)} />
          </label>
        </div>
      </div>

      {channelsError ? (
        <p className="-mt-6 text-[0.8125rem] text-muted">Your channels did not load, so ideas from all of them are shown.</p>
      ) : null}

      {error && !items ? (
        <InlineError message={`Ideas did not load: ${error}`} onRetry={() => void load(null)} />
      ) : !items ? (
        <div className="flex flex-col gap-3" role="status" aria-busy="true" aria-label="Loading ideas">
          <Skeleton className="h-20" />
          <Skeleton className="h-20" />
          <Skeleton className="h-20" />
        </div>
      ) : shown.length === 0 ? (
        <EmptyIdeas filtered={filter !== "latest" || !!query.trim()} hasChannel={(channels?.length ?? 1) > 0} />
      ) : split ? (
        <>
          <Block
            index="Passed the critic"
            title="Qualified"
            aside={<span>{count(qualified.length)}</span>}
          >
            {qualified.length > 0 ? (
              <>
                <FeaturedIdea
                  idea={qualified[0]}
                  reaction={reactions[qualified[0].id] ?? null}
                  reactBusy={reactBusy === qualified[0].id}
                  onReact={(a) => void react(qualified[0].id, a)}
                  onReject={() => setRejecting(qualified[0])}
                />
                {qualified.length > 1 ? (
                  <ul className="mt-8 flex flex-col divide-y divide-border border-y border-border">
                    {qualified.slice(1).map(row)}
                  </ul>
                ) : null}
              </>
            ) : (
              <Unavailable>
                Nothing here has passed the critic yet. The ideas below are leads: deepen one or run research again.
              </Unavailable>
            )}
          </Block>
          {exploratory.length > 0 ? (
            <Block index="Not qualified yet" title="Exploratory" aside={<span>{count(exploratory.length)}</span>}>
              <ul className="flex flex-col divide-y divide-border border-y border-border">{exploratory.map(row)}</ul>
            </Block>
          ) : null}
        </>
      ) : (
        <ul className="flex flex-col divide-y divide-border border-y border-border">{shown.map(row)}</ul>
      )}

      {items && next ? (
        <div>
          <Button variant="ghost" size="sm" disabled={more} onClick={() => void load(next)}>
            {more ? "Loading…" : "Show older ideas"}
          </Button>
        </div>
      ) : null}

      {picked.length > 0 ? (
        <div className="sticky bottom-4 z-20 flex flex-wrap items-center gap-3 self-start rounded-[20px] border border-border bg-surface px-5 py-3 shadow-float">
          <span className="text-[0.8125rem] text-text">
            {picked.length === 1 ? "Pick one more to compare" : "Two ideas picked"}
          </span>
          <Button variant="secondary" size="sm" disabled={picked.length < 2} onClick={() => setComparing(true)}>
            Compare
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setPicked([])}>
            Clear
          </Button>
        </div>
      ) : null}

      <Dialog open={comparing && pickedIdeas.length === 2} onClose={() => setComparing(false)} title="Side by side">
        {comparing && pickedIdeas.length === 2 ? <Compare a={pickedIdeas[0]} b={pickedIdeas[1]} /> : null}
      </Dialog>
      <RejectDialog idea={rejecting} actions={actions} onClose={() => setRejecting(null)} />
    </div>
  );
}

/* --------------------------------------------------------------- featured */

/**
 * The strongest qualified idea, presented as a real opportunity rather than
 * one more row: premise, hook, payoff and effort, with the same reversible
 * feedback as the list. Compact, never a marketing card (skill v6 §AL).
 */
function FeaturedIdea({
  idea,
  reaction,
  reactBusy,
  onReact,
  onReject,
}: {
  idea: IdeaSummary;
  reaction: Reaction | null;
  reactBusy: boolean;
  onReact: (action: "like" | "unlike" | "dislike" | "undislike") => void;
  onReject: () => void;
}) {
  const { detail, loading, error } = useIdeaDetail(idea.id);
  const facts = detail ? ideaFacts(detail) : [];
  const shown = facts.filter((f) => ["premise", "hook", "payoff", "effort", "why"].includes(f.key)).slice(0, 5);
  const href = `/research/ideas/${idea.id}`;
  return (
    <article className="flex flex-col gap-5 rounded-[20px] border border-border bg-surface p-6">
      <div className="flex flex-wrap items-center gap-2">
        <QualityLabel recommended={idea.recommended} />
        <ReadinessBadge idea={idea} />
        {idea.channel_name ? <span className="folio">{idea.channel_name}</span> : null}
      </div>
      <h3 className="app-h2 max-w-[26ch]">
        <Link href={href} className="underline-offset-4 hover:underline">
          {idea.title}
        </Link>
      </h3>
      {loading && !detail ? (
        <Skeleton className="h-16" />
      ) : error && !detail ? (
        <p className="text-[0.8125rem] text-muted">The details did not load. Open the idea to read it.</p>
      ) : shown.length ? (
        <FactList facts={shown} />
      ) : null}
      <div className="flex flex-wrap items-center gap-2 border-t border-border pt-5">
        <ReactionBar reaction={reaction} busy={reactBusy} onReact={onReact} />
        <Go href={href} variant="ghost" size="sm">
          Open
        </Go>
        <Button variant="danger" size="sm" onClick={onReject}>
          Not for me
        </Button>
      </div>
    </article>
  );
}

/* -------------------------------------------------------------------- row */

function IdeaRow({
  idea,
  open,
  onToggle,
  picked,
  onPick,
  actions,
  onReject,
  reaction,
  reactBusy,
  onReact,
}: {
  idea: IdeaSummary;
  open: boolean;
  onToggle: () => void;
  picked: boolean;
  onPick: () => void;
  actions: IdeaActions;
  onReject: () => void;
  reaction: Reaction | null;
  reactBusy: boolean;
  onReact: (action: "like" | "unlike" | "dislike" | "undislike") => void;
}) {
  const panel = `idea-panel-${idea.id}`;
  return (
    <li className="flex flex-col py-1 animate-pop">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={panel}
          onClick={onToggle}
          className="group flex min-h-[2.75rem] min-w-[12rem] flex-1 items-start gap-3 rounded-[10px] text-left"
        >
          <span
            aria-hidden
            className={`mt-1 inline-block h-2 w-2 shrink-0 rotate-45 border-b-[1.5px] border-r-[1.5px] border-text transition-transform duration-2 ease-out ${
              open ? "translate-y-[-1px] rotate-[225deg]" : ""
            }`}
          />
          <span className="flex min-w-0 flex-col gap-1.5">
            <span className="text-[0.9375rem] font-medium leading-snug text-text group-hover:underline group-hover:underline-offset-4">
              {idea.title}
            </span>
            <span className="text-[0.8125rem] leading-[1.5] text-muted">
              {[idea.channel_name, evidenceLine(idea), ago(idea.created_at)].filter(Boolean).join(" · ")}
            </span>
          </span>
        </button>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <ReactionBar compact reaction={reaction} busy={reactBusy} onReact={onReact} />
          {idea.is_new ? <span className="folio text-text">New</span> : null}
          <ReadinessBadge idea={idea} />
          <label className="flex min-h-[2.75rem] cursor-pointer items-center gap-2 rounded-full border border-border px-3 text-[0.8125rem] text-muted hover:border-text hover:text-text">
            <input type="checkbox" checked={picked} onChange={onPick} className="h-4 w-4 accent-[var(--text)]" />
            Compare
          </label>
        </div>
      </div>
      {open ? (
        <IdeaPanel
          id={panel}
          idea={idea}
          actions={actions}
          onReject={onReject}
          reaction={reaction}
          reactBusy={reactBusy}
          onReact={onReact}
        />
      ) : null}
    </li>
  );
}

function IdeaPanel({
  id,
  idea,
  actions,
  onReject,
  reaction,
  reactBusy,
  onReact,
}: {
  id: string;
  idea: IdeaSummary;
  actions: IdeaActions;
  onReject: () => void;
  reaction: Reaction | null;
  reactBusy: boolean;
  onReact: (action: "like" | "unlike" | "dislike" | "undislike") => void;
}) {
  const { detail, loading, error } = useIdeaDetail(idea.id);
  const facts = detail ? ideaFacts(detail) : [];
  const closed = idea.status === "rejected" || idea.status === "archived";
  const approved = idea.status === "approved";
  const scriptReady = idea.script_state === "ready";
  const writing = idea.script_state === "generating";
  const href = `/research/ideas/${idea.id}`;
  const idle = actions.busy === null;

  return (
    <div id={id} className="flex flex-col gap-6 pb-6 pl-5 animate-entry">
      <div className="flex flex-wrap items-center gap-2">
        <QualityLabel recommended={idea.recommended} />
      </div>
      <ReactionBar reaction={reaction} busy={reactBusy} onReact={onReact} />
      {loading && !detail ? (
        <Skeleton className="h-24" />
      ) : error && !detail ? (
        <p className="text-[0.8125rem] text-muted">The details did not load ({error}). Open the idea to read it.</p>
      ) : facts.length > 0 ? (
        <FactList facts={facts} columns />
      ) : (
        <p className="text-[0.8125rem] text-muted">This idea has no written detail yet.</p>
      )}
      {detail ? <ScriptPreview detail={detail} state={idea.script_state} /> : null}
      <div className="flex flex-wrap items-center gap-2">
        {scriptReady ? (
          <Button variant="ghost" size="sm" disabled={!idle} onClick={() => void actions.hook(idea.id)}>
            {actions.is("hook", idea.id) ? "Improving…" : "Improve hook"}
          </Button>
        ) : null}
        {!closed && !approved ? (
          <Button size="sm" disabled={!idle} onClick={() => void actions.approve(idea.id)}>
            {actions.is("approve", idea.id) ? "Saving…" : "Save for production"}
          </Button>
        ) : null}
        {!closed ? (
          <Button
            variant={approved ? "primary" : "ghost"}
            size="sm"
            disabled={writing || !idle}
            onClick={() => void actions.script(idea.id)}
          >
            {writing ? "Writing the script…" : actions.is("script", idea.id) ? "Starting…" : scriptReady ? "Rewrite script" : "Develop into a script"}
          </Button>
        ) : null}
        {!closed ? (
          <Button variant="ghost" size="sm" disabled={!idle} onClick={() => void actions.deepen(idea.id)}>
            {actions.is("deepen", idea.id) ? "Starting…" : "Research deeper"}
          </Button>
        ) : null}
        <Go href={href}>{closed ? "View idea" : "Open and edit"}</Go>
        {!closed ? (
          <Button variant="danger" size="sm" disabled={!idle} onClick={onReject}>
            Not interested
          </Button>
        ) : null}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- compare */

function Compare({ a, b }: { a: IdeaSummary; b: IdeaSummary }) {
  const da = useIdeaDetail(a.id);
  const db = useIdeaDetail(b.id);
  if ((da.loading && !da.detail) || (db.loading && !db.detail)) return <Skeleton className="h-48" />;
  const fa = da.detail ? ideaFacts(da.detail) : [];
  const fb = db.detail ? ideaFacts(db.detail) : [];
  const keys: Pick<Fact, "key" | "label">[] = [];
  for (const f of [...fa, ...fb]) if (!keys.some((k) => k.key === f.key)) keys.push({ key: f.key, label: f.label });
  const cell = (facts: Fact[], key: string) => facts.find((f) => f.key === key)?.value ?? "—";
  return (
    <div className="flex max-h-[58vh] flex-col gap-5 overflow-y-auto pr-1">
      <div className="grid grid-cols-2 gap-x-6 gap-y-3">
        {[a, b].map((i) => (
          <div key={i.id} className="flex min-w-0 flex-col gap-2">
            <QualityLabel recommended={i.recommended} />
            <Link href={`/research/ideas/${i.id}`} className="app-h3 underline-offset-4 hover:underline">
              {i.title}
            </Link>
            <span className="text-[0.8125rem] text-muted">{evidenceLine(i)}</span>
          </div>
        ))}
      </div>
      {keys.map((k) => (
        <div key={k.key} className="flex flex-col gap-2 border-t border-border pt-4">
          <span className="folio">{k.label}</span>
          <div className="grid grid-cols-2 gap-x-6">
            <p className="text-[0.8125rem] leading-[1.5] text-text">{cell(fa, k.key)}</p>
            <p className="text-[0.8125rem] leading-[1.5] text-text">{cell(fb, k.key)}</p>
          </div>
        </div>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------ empty state */

function EmptyIdeas({ filtered, hasChannel }: { filtered: boolean; hasChannel: boolean }) {
  return (
    <section className="flex flex-col items-start gap-5 rounded-[20px] border border-border bg-surface p-6 sm:flex-row sm:items-center sm:p-8">
      <svg width="88" height="88" viewBox="0 0 88 88" fill="none" aria-hidden className="shrink-0 text-text">
        <rect x="14" y="22" width="52" height="44" rx="6" stroke="currentColor" strokeWidth="1.5" />
        <path d="M24 36h32M24 46h22M24 56h14" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
        <circle cx="66" cy="24" r="9" fill="#D4FF45" stroke="currentColor" strokeWidth="1.5" />
        <path d="M66 20v8M62 24h8" stroke="#151515" strokeWidth="1.5" strokeLinecap="round" />
      </svg>
      <div className="flex min-w-0 flex-col items-start gap-4">
        <p className="max-w-[46ch] text-[0.9375rem] leading-[1.55] text-text">
          {filtered
            ? "No ideas match this view. Try another filter or clear the search."
            : hasChannel
              ? "No ideas yet. Run research and they collect here as each one is ready."
              : "Add a channel first. Ideas are researched for one channel at a time."}
        </p>
        {!filtered ? (
          <Go href={hasChannel ? "/research" : "/channels/new"} variant="primary" size="lg">
            {hasChannel ? "Run research" : "Add a channel"}
          </Go>
        ) : null}
      </div>
    </section>
  );
}
