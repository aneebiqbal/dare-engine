"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useId, useState } from "react";
import { api } from "@/lib/api";
import { DAILY_ACTIVE, channelApi, errorText, type DailyReport, type SuggestedInterest, type TrendingTopic } from "@/lib/channel-api";
import { humanize, pipelinesApi, relativeTime, type DashboardChannel, type IdeaSummary } from "@/lib/dashboard-api";
import { researchApi, type BoardCard } from "@/lib/research-api";
import { Badge, Button, Skeleton, useToast } from "./ui";
import { LiveDot } from "./work";
import { Icon } from "./icons";
import { Section } from "./work";
import { EmptyRow, InlineError, LinkButton, Rows, useNow } from "./dashboard-sections";

const Dot = () => (
  <span aria-hidden className="text-border">
    ·
  </span>
);

function Facts({ parts }: { parts: (string | null | undefined | false)[] }) {
  const shown = parts.filter((p): p is string => !!p);
  if (shown.length === 0) return null;
  return (
    <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted">
      {shown.map((p, i) => (
        <span key={i} className="flex min-w-0 items-center gap-2">
          {i > 0 && <Dot />}
          <span className="min-w-0 truncate">{p}</span>
        </span>
      ))}
    </span>
  );
}

const score = (n: number | null) => (n == null ? null : `Score ${Math.round(n * 10) / 10}`);

/* ------------------------------------------------------ best opportunity */

/**
 * Today's best opportunity: the highest-scored qualified idea whose script is
 * ready (see `bestOpportunity`). When nothing qualifies it says so and offers
 * the one action that can change that, instead of promoting a weaker idea.
 */
export function BestOpportunity({
  idea,
  loading,
  hasChannels,
  onRunResearch,
  onOpen,
}: {
  idea: IdeaSummary | null;
  loading: boolean;
  hasChannels: boolean;
  onRunResearch: () => void;
  onOpen: (idea: IdeaSummary) => void;
}) {
  const now = useNow(true, 60_000);
  const headingId = useId();
  if (loading && !idea) return <Skeleton className="h-36" />;
  if (!idea) {
    return (
      <section
        aria-labelledby={headingId}
        className="flex flex-col gap-3 rounded-md bg-surface px-6 py-5 ring-surface sm:flex-row sm:items-center sm:justify-between"
      >
        <div className="flex min-w-0 flex-col gap-1">
          <span className="folio" id={headingId}>
            Today&apos;s best opportunity
          </span>
          <p className="text-sm text-muted">
            No qualified idea with a ready script yet. Research finds them; scripts are written as each idea qualifies.
          </p>
        </div>
        {hasChannels ? (
          <Button size="sm" variant="outline" onClick={onRunResearch} className="shrink-0">
            <Icon name="search" /> Run research
          </Button>
        ) : (
          <LinkButton href="/channels/new" variant="primary">
            <Icon name="plus" /> Create channel
          </LinkButton>
        )}
      </section>
    );
  }
  const href = `/research/ideas/${idea.id}`;
  return (
    <section
      aria-labelledby={headingId}
      className="signature flex flex-col gap-4 overflow-hidden rounded-md bg-surface px-6 py-5 ring-surface"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="folio" id={headingId}>
          Today&apos;s best opportunity
        </span>
        {idea.is_new && <Badge tone="accent">New</Badge>}
      </div>
      <div className="flex flex-col gap-2">
        <h2 className="text-balance text-[clamp(1.25rem,2.4vw,1.75rem)] font-semibold leading-tight tracking-[-0.015em]">
          <Link href={href} onClick={() => onOpen(idea)} className="hover:underline">
            {idea.title}
          </Link>
        </h2>
        <Facts
          parts={[
            idea.channel_name,
            score(idea.score),
            idea.verdict ? humanize(idea.verdict.toLowerCase()) : null,
            idea.evidence_count != null
              ? `${idea.evidence_count} ${idea.evidence_count === 1 ? "source" : "sources"}`
              : null,
            "Script ready",
            relativeTime(idea.created_at, now),
          ]}
        />
      </div>
      <div className="flex flex-wrap gap-2">
        <Link
          href={href}
          onClick={() => onOpen(idea)}
          className="inline-flex items-center justify-center gap-2 rounded-md bg-accent px-4 py-2 text-sm font-medium text-accent-ink transition duration-200 ease-out hover:bg-accent/92 active:scale-[0.98]"
        >
          Review the script <Icon name="arrow" />
        </Link>
        <LinkButton href="/research">All research</LinkButton>
      </div>
    </section>
  );
}

/* --------------------------------------------- scripts + production steps */

function BoardRow({
  card,
  busy,
  onRun,
  now,
}: {
  card: BoardCard;
  busy: boolean;
  onRun: (card: BoardCard) => void;
  now: number;
}) {
  const a = card.action;
  const detail = card.project_only ? (card.project ? `/production/${card.project.id}` : "/production") : `/research/ideas/${card.id}`;
  const actionEl =
    a.kind === "link" && a.href ? (
      <Link
        href={a.href}
        className="shrink-0 rounded-md px-2.5 py-1 text-xs font-medium ring-surface transition hover:bg-surface-2"
      >
        {a.label}
      </Link>
    ) : a.kind === "start" || a.kind === "post" ? (
      <Button
        variant="outline"
        size="sm"
        className="shrink-0 !px-2.5 !py-1 !text-xs"
        disabled={busy}
        onClick={() => onRun(card)}
      >
        {busy ? "Working…" : a.label}
      </Button>
    ) : (
      <span className="shrink-0 text-xs text-muted">{a.label}</span>
    );
  return (
    <li className="flex items-center gap-3 px-4 py-2.5">
      <div className="min-w-0 flex-1">
        <Link href={detail} className="block truncate text-sm font-medium hover:underline">
          {card.title}
        </Link>
        <Facts
          parts={[
            card.channel_name,
            card.blockers.length ? card.blockers.join(", ") : null,
            card.project ? `${humanize(card.project.stage).toLowerCase()} · ${card.project.clips.ready}/${card.project.clips.total} clips` : null,
            card.due_date ? `due ${new Date(card.due_date).toLocaleDateString(undefined, { day: "numeric", month: "short" })}` : null,
            !card.project && !card.due_date ? relativeTime(card.updated_at ?? card.created_at, now) : null,
          ]}
        />
      </div>
      {actionEl}
    </li>
  );
}

/**
 * Scripts ready to record and the next step of everything else in production,
 * from `GET /production/board`. Each row's button is the board's own action:
 * a link, "Write script" (the regenerate route) or "Start production".
 */
export function ProductionNext({
  cards,
  loading,
  error,
  onChanged,
  title = "Scripts ready to record",
}: {
  cards: BoardCard[] | null;
  loading: boolean;
  error: string | null;
  onChanged: () => void;
  title?: string;
}) {
  const toast = useToast();
  const router = useRouter();
  const now = useNow(true, 60_000);
  const [busy, setBusy] = useState<string | null>(null);

  const run = async (card: BoardCard) => {
    setBusy(card.id);
    try {
      if (card.action.kind === "start") {
        const project = await api.createProjectFromIdea(card.id);
        toast(project.duplicate ? "Opening the existing project" : "Production started", "success");
        router.push(`/production/${project.id}`);
        return;
      }
      if (card.action.kind === "post") {
        await researchApi.retryScript(card.id);
        toast("Writing the script — this row updates when it is ready", "success");
        onChanged();
      }
    } catch (e) {
      toast(e instanceof Error ? `Could not ${card.action.label.toLowerCase()}: ${e.message}` : "Action failed", "danger");
    } finally {
      setBusy(null);
    }
  };

  const ready = (cards ?? []).filter((c) => c.lane === "ready");
  const next = (cards ?? []).filter((c) => c.lane !== "ready" && c.lane !== "done");

  return (
    <>
      <Section
        title={title}
        count={ready.length || undefined}
        action={
          <Link href="/production" className="text-xs text-muted hover:text-text">
            Production board
          </Link>
        }
      >
        {error && !cards ? (
          <InlineError message={`Production did not load: ${error}`} onRetry={onChanged} />
        ) : loading && !cards ? (
          <Skeleton className="h-20" />
        ) : ready.length === 0 ? (
          <EmptyRow>Nothing is ready to record. Approve an idea with a finished, fact-checked script to see it here.</EmptyRow>
        ) : (
          <Rows>
            {ready.slice(0, 5).map((c) => (
              <BoardRow key={c.id} card={c} busy={busy === c.id} onRun={(x) => void run(x)} now={now} />
            ))}
          </Rows>
        )}
      </Section>
      {cards && next.length > 0 && (
        <Section title="Production next steps" count={next.length}>
          <Rows>
            {next.slice(0, 5).map((c) => (
              <BoardRow key={c.id} card={c} busy={busy === c.id} onRun={(x) => void run(x)} now={now} />
            ))}
          </Rows>
          {next.length > 5 && (
            <Link href="/production" className="text-xs text-muted hover:text-text">
              {next.length - 5} more on the production board
            </Link>
          )}
        </Section>
      )}
    </>
  );
}

/* ------------------------------------------------------- suggested topics */

type Suggestion = (SuggestedInterest | TrendingTopic) & { kind: "suggested" | "trending" };

const isTrend = (s: Suggestion): s is TrendingTopic & { kind: "trending" } => s.kind === "trending";

const compact = (n: number) =>
  n >= 1_000_000 ? `${Math.round(n / 100_000) / 10}M` : n >= 1_000 ? `${Math.round(n / 100) / 10}k` : String(n);

/**
 * Research-backed topic suggestions for one channel (`interests/suggest`,
 * mined from its own evidence — no model call), and on request what is
 * trending in its niche (`interests/trending`, real YouTube views). Each one
 * can be added as an interest, or added and researched right away.
 */
export function SuggestedTopics({ channels, onStarted }: { channels: DashboardChannel[]; onStarted: () => void }) {
  const toast = useToast();
  const selectId = useId();
  const [channelId, setChannelId] = useState<string | null>(channels[0]?.id ?? null);
  const [items, setItems] = useState<Suggestion[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [trendLoading, setTrendLoading] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [added, setAdded] = useState<Set<string>>(new Set());

  useEffect(() => {
    if (!channelId || !channels.some((c) => c.id === channelId)) setChannelId(channels[0]?.id ?? null);
  }, [channels, channelId]);

  const load = useCallback(async (id: string) => {
    setLoading(true);
    setError(null);
    setNote(null);
    try {
      const res = await channelApi.suggestInterests(id);
      setItems(res.items.slice(0, 5).map((x) => ({ ...x, kind: "suggested" as const })));
      if (res.source === "curated" && res.items.length > 0) setNote("From the channel's stated pillars — no research history yet.");
    } catch (e) {
      setItems(null);
      setError(e instanceof Error ? e.message : "Could not load suggestions");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setAdded(new Set());
    if (channelId) void load(channelId);
  }, [channelId, load]);

  const trending = async () => {
    if (!channelId) return;
    setTrendLoading(true);
    setError(null);
    try {
      const res = await channelApi.trendingInterests(channelId);
      if (res.items.length === 0) {
        setNote(res.detail ?? `Nothing is trending in this niche right now (${humanize(res.status).toLowerCase()}).`);
      } else {
        setItems(res.items.slice(0, 5).map((x) => ({ ...x, kind: "trending" as const })));
        setNote(
          `${res.source_label ? `Source: ${res.source_label}` : res.source === "news" ? "Source: news coverage" : "Source: YouTube"} · last ${
            res.window_days ?? 14
          } days${res.source && res.source !== "youtube" ? " (YouTube views were not available)" : ""}. Measured, not guessed.`,
        );
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load trending topics");
    } finally {
      setTrendLoading(false);
    }
  };

  const add = async (s: Suggestion, research: boolean) => {
    if (!channelId) return;
    const key = `${s.label}:${research ? "r" : "a"}`;
    setBusy(key);
    try {
      const res = await channelApi.addInterests(channelId, [
        { label: s.label, question: s.question || undefined, source: s.kind },
      ]);
      setAdded((prev) => new Set(prev).add(s.label.toLowerCase()));
      if (!research) {
        toast(`Added “${s.label}” to the channel's interests`, "success");
        return;
      }
      const interest = res.items.find((i) => i.label.toLowerCase() === s.label.toLowerCase());
      const start = await channelApi.research(channelId, interest ? { interest_id: interest.id } : {});
      const fresh = start.runs.filter((r) => !r.duplicate).length;
      toast(
        start.waiting_for_worker
          ? `Research on “${s.label}” queued — waiting for your computer`
          : start.runs.length > 0 && fresh === 0
            ? "Research is already running for this channel"
            : `Researching “${s.label}”`,
        "success",
      );
      onStarted();
    } catch (e) {
      toast(e instanceof Error ? `Could not ${research ? "start research" : "add it"}: ${e.message}` : "Failed", "danger");
    } finally {
      setBusy(null);
    }
  };

  if (channels.length === 0) return null;
  return (
    <Section
      title="Suggested topics"
      action={
        <div className="flex items-center gap-2">
          {channels.length > 1 && (
            <>
              <label htmlFor={selectId} className="sr-only">
                Channel
              </label>
              <select
                id={selectId}
                value={channelId ?? ""}
                onChange={(e) => setChannelId(e.target.value)}
                className="max-w-[10rem] truncate rounded bg-surface px-2 py-1 text-xs text-text ring-surface"
              >
                {channels.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </>
          )}
          <Button
            variant="ghost"
            size="sm"
            className="!px-2 !py-1 !text-xs"
            onClick={() => void trending()}
            disabled={trendLoading || !channelId}
          >
            {trendLoading ? "Checking…" : "Trending now"}
          </Button>
        </div>
      }
    >
      {error && <InlineError message={error} onRetry={() => channelId && void load(channelId)} />}
      {loading && !items ? (
        <Skeleton className="h-24" />
      ) : items && items.length > 0 ? (
        <Rows>
          {items.map((s) => {
            const done = added.has(s.label.toLowerCase());
            return (
              <li key={`${s.kind}:${s.label}`} className="flex flex-col gap-1 px-4 py-2.5">
                <div className="flex items-center gap-3">
                  <span className="min-w-0 flex-1 truncate text-sm font-medium" title={s.label}>
                    {s.label}
                  </span>
                  {done ? (
                    <Badge tone="success" className="shrink-0 self-center">
                      Added
                    </Badge>
                  ) : (
                    <>
                      <Button
                        variant="ghost"
                        size="sm"
                        className="shrink-0 !px-2 !py-1 !text-xs"
                        disabled={busy !== null}
                        onClick={() => void add(s, false)}
                      >
                        {busy === `${s.label}:a` ? "Adding…" : "Add"}
                        <span className="sr-only"> {s.label} as an interest</span>
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        className="shrink-0 !px-2 !py-1 !text-xs"
                        disabled={busy !== null}
                        onClick={() => void add(s, true)}
                      >
                        {busy === `${s.label}:r` ? "Starting…" : "Research"}
                        <span className="sr-only"> {s.label} now</span>
                      </Button>
                    </>
                  )}
                </div>
                {isTrend(s) ? (
                  <Facts
                    parts={[
                      s.why_now,
                      s.source === "trending_news" || s.source === "trending_web"
                        ? `${s.videos} ${s.source === "trending_news" ? "articles" : "web pages"}`
                        : `${s.videos} ${s.source === "trending_social" ? "posts" : "videos"}`,
                      s.source === "trending_news" || s.source === "trending_web"
                        ? null
                        : s.views == null
                          ? "views not reported"
                          : `${compact(s.views)} views`,
                      s.source_label ? `source: ${s.source_label}` : null,
                    ]}
                  />
                ) : s.question ? (
                  <span className="truncate text-xs text-muted">{s.question}</span>
                ) : null}
              </li>
            );
          })}
        </Rows>
      ) : !loading && !error ? (
        <EmptyRow>No new topics to suggest for this channel yet. Try “Trending now”.</EmptyRow>
      ) : null}
      {note && <p className="text-xs text-muted">{note}</p>}
    </Section>
  );
}

/* ------------------------------------------------------- daily summary */

const DAILY_POLL_MS = 5_000;

/**
 * Today's daily discovery per channel (`GET /me/ui/pipelines`): the state of
 * the latest pipeline, its picks — never padded to three — and a real
 * "Discover today's best ideas" button (`POST …/daily/run`) per channel.
 */
export function DailySummary({ channels, onStarted }: { channels: DashboardChannel[]; onStarted: () => void }) {
  const toast = useToast();
  const now = useNow(true, 30_000);
  const [reports, setReports] = useState<DailyReport[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [kick, setKick] = useState(0);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const tick = async () => {
      try {
        const res = await pipelinesApi.mine();
        if (stopped) return;
        setReports(res.daily);
        setError(null);
        if (res.daily.some((d) => DAILY_ACTIVE.has(d.state))) timer = setTimeout(tick, document.hidden ? DAILY_POLL_MS * 6 : DAILY_POLL_MS);
      } catch (e) {
        if (!stopped) setError(errorText(e, "Daily discovery did not load"));
      }
    };
    void tick();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [kick]);

  const discover = async (c: DashboardChannel) => {
    setBusy(c.id);
    try {
      const res = await channelApi.runDaily(c.id);
      toast(
        res.report.already_running
          ? `Discovery is already running for ${c.name}`
          : res.waiting_for_worker
            ? `Discovery queued for ${c.name} — waiting for your computer`
            : `Discovering today's best ideas for ${c.name}`,
        res.report.already_running ? undefined : "success",
      );
      setKick((k) => k + 1);
      onStarted();
    } catch (e) {
      toast(errorText(e, "Could not start the discovery"), "danger");
    } finally {
      setBusy(null);
    }
  };

  if (channels.length === 0) return null;
  const latest = new Map<string, DailyReport>();
  for (const r of reports ?? []) if (!latest.has(r.channel_id)) latest.set(r.channel_id, r);
  const rows = channels.slice(0, 6);

  return (
    <Section title="Daily discovery" live={(reports ?? []).some((d) => DAILY_ACTIVE.has(d.state))}>
      {error && !reports ? <InlineError message={error} onRetry={() => setKick((k) => k + 1)} /> : null}
      {!reports && !error ? (
        <Skeleton className="h-20" />
      ) : (
        <Rows>
          {rows.map((c) => {
            const r = latest.get(c.id);
            const active = !!r && DAILY_ACTIVE.has(r.state);
            const ideas = r?.report?.ideas ?? [];
            const finished = !!r && (r.state === "done" || r.state === "partial");
            return (
              <li key={c.id} className="flex flex-col gap-1.5 px-4 py-2.5">
                <div className="flex items-center gap-3">
                  {active ? <LiveDot tone="accent" label="running" /> : null}
                  <Link href={`/channels/${c.id}#research`} className="min-w-0 flex-1 truncate text-sm font-medium hover:underline">
                    {c.name}
                  </Link>
                  {r ? (
                    <Badge tone={active ? "accent" : r.state === "failed" ? "danger" : r.state === "partial" ? "needs" : "muted"}>
                      {r.state}
                    </Badge>
                  ) : null}
                  {active ? (
                    <Link href={`/channels/${c.id}#research`} className="shrink-0 rounded-md px-2.5 py-1 text-xs font-medium ring-surface transition hover:bg-surface-2">
                      Follow
                    </Link>
                  ) : (
                    <Button
                      variant="outline"
                      size="sm"
                      className="shrink-0 !px-2.5 !py-1 !text-xs"
                      disabled={busy !== null}
                      onClick={() => void discover(c)}
                    >
                      {busy === c.id ? "Starting…" : "Discover"}
                      <span className="sr-only"> today&apos;s best ideas for {c.name}</span>
                    </Button>
                  )}
                </div>
                <Facts
                  parts={
                    r
                      ? [
                          r.detail,
                          finished && ideas.length < 3 ? "fewer than three qualified — not padded" : null,
                          r.trigger === "scheduled" ? "scheduled" : "started by you",
                          relativeTime(r.finished_at ?? r.created_at, now),
                        ]
                      : ["No discovery in the last 36 h"]
                  }
                />
                {ideas.length ? (
                  <ul className="flex flex-col gap-0.5 pl-1">
                    {ideas.slice(0, 3).map((i) => (
                      <li key={i.idea_id} className="truncate text-xs">
                        <Link href={`/research/ideas/${i.idea_id}`} className="hover:text-accent">
                          {i.title}
                        </Link>
                        {i.score != null ? <span className="text-muted"> · score {Math.round(i.score * 10) / 10}</span> : null}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </li>
            );
          })}
        </Rows>
      )}
      {channels.length > rows.length ? (
        <Link href="/channels" className="text-xs text-muted hover:text-text">
          {channels.length - rows.length} more channels
        </Link>
      ) : null}
    </Section>
  );
}
