"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Block, Go, Ledger, LedgerRow, PageHead, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { Button, Mark, Skeleton, Status, useToast } from "@/components/ui";
import { api, type VideoIdea } from "@/lib/api";
import { errorText } from "@/lib/channel-api";
import { dashboardRequest, relativeTime, type IdeaSummary } from "@/lib/dashboard-api";

/**
 * The Scripts workspace: a small set of exceptional, fully written videos —
 * not an idea inventory. One flagship, up to two more recommendations, the
 * videos being written now, and a searchable library of everything finished.
 *
 * Nothing is shown as a finished video unless the stored body is a recordable
 * script (`has_script` and `script_state === "ready"`); an unscripted idea is
 * never presented as complete.
 */

/**
 * The Scripts library is the whole finished slate, not the most recent page:
 * a script recovered from the archive is older than the fresh ones and would
 * otherwise fall off a 50-row window.
 */
export const FEED_PAGE = 500;
export type FeedFilter = "all" | "approved" | "rejected" | "in_production" | "archived";
export type Feed = { items: IdeaSummary[]; more: boolean };

const s = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v.trim() : null);

export async function loadIdeas(
  filter: FeedFilter = "all",
  channelId: string | null = null,
): Promise<Feed> {
  const qs = new URLSearchParams({ filter, limit: String(FEED_PAGE) });
  if (channelId) qs.set("channel_id", channelId);
  const r = await dashboardRequest<{ items?: unknown[]; next_before?: string | null }>(
    "GET",
    `/ideas/feed?${qs.toString()}`,
  );
  const items = (Array.isArray(r.items) ? r.items : [])
    .map((raw): IdeaSummary | null => {
      const i = (raw ?? {}) as Record<string, unknown>;
      const id = s(i.id);
      if (!id) return null;
      const retry = (i.retry ?? null) as { method?: unknown; path?: unknown } | null;
      const path = retry ? s(retry.path) : null;
      return {
        id,
        title: s(i.title) ?? "Untitled video",
        channel_id: s(i.channel_id),
        channel_name: s(i.channel_name),
        created_at: s(i.created_at),
        status: s(i.status),
        display_status: s(i.display_status),
        evidence_count: typeof i.evidence_count === "number" ? i.evidence_count : null,
        has_script: i.has_script === true,
        script_state: s(i.script_state),
        package_state: s(i.package_state),
        recovery: i.recovery === true,
        approved: i.approved === true,
        score: typeof i.score === "number" ? i.score : null,
        verdict: s(i.verdict),
        is_new: i.is_new === true,
        run_id: s(i.run_id),
        recommended: i.recommended === true,
        updated_at: s(i.updated_at),
        retry: path && /^\/ideas\/[^/]+\/[a-z-]+$/.test(path)
          ? { method: s(retry?.method) ?? "POST", path }
          : null,
      };
    })
    .filter((i): i is IdeaSummary => i !== null);
  return { items, more: !!r.next_before && items.length >= FEED_PAGE };
}

/**
 * The four states, kept distinct: a saved body is only *narration* ready, and
 * only narration plus a filled package is ready to record. Approval is the
 * creator's own assertion and never inferred from the mechanical gates.
 */
const narrationReady = (i: IdeaSummary) => i.has_script && i.script_state === "ready";
const packageReady = (i: IdeaSummary) => narrationReady(i) && i.package_state === "complete";
const readyToRecord = (i: IdeaSummary) => packageReady(i);
const isWriting = (i: IdeaSummary) => i.script_state === "generating";
const isFailed = (i: IdeaSummary) => i.script_state === "failed";

function when(i: IdeaSummary): string {
  return [i.channel_name, relativeTime(i.updated_at ?? i.created_at)].filter(Boolean).join(" · ");
}

function minutes(seconds: number | null | undefined): string | null {
  if (!seconds) return null;
  const m = Math.round(seconds / 60);
  return `${m} min`;
}

/* ------------------------------------------------------------------ cards */

/** Thumbnail as editorial art — the concept text itself, not a stock image. */
function ThumbnailArt({
  title,
  concept,
  score,
  compact,
}: {
  title: string;
  concept: string | null;
  score?: number | null;
  compact?: boolean;
}) {
  const line = (concept || title).trim();
  return (
    <figure
      className={
        compact
          ? "relative flex aspect-[16/10] flex-col justify-between overflow-hidden rounded-[14px] border-[1.5px] border-text bg-[#151515] p-4 text-[#F5F2EA]"
          : "relative flex aspect-[16/10] flex-col justify-between overflow-hidden rounded-[14px] border-[1.5px] border-text bg-[#151515] p-5 text-[#F5F2EA] sm:p-6"
      }
      aria-label="Thumbnail concept"
    >
      <div className="flex items-start justify-between gap-3">
        <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-[#A9A49B]">Thumbnail</span>
        {typeof score === "number" ? (
          <span className="rounded-[0.12em] bg-hi px-1.5 py-0.5 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-hi-ink">
            {Math.round(score)}
          </span>
        ) : null}
      </div>
      <blockquote className="max-w-[28ch] font-[family-name:var(--font-bricolage)] text-[clamp(1.05rem,2.1vw,1.45rem)] font-semibold leading-[1.12] tracking-[-0.02em]">
        {line}
      </blockquote>
      <figcaption className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-[#A9A49B]">
        Film this frame first
      </figcaption>
    </figure>
  );
}

/** A three-beat storyboard drawn from the stored script — real content, not art. */
function Storyboard({ idea }: { idea: VideoIdea | null }) {
  const beats = (idea?.script?.narrative ?? []).slice(0, 3);
  if (beats.length === 0) return null;
  return (
    <ol className="grid grid-cols-1 gap-2 sm:grid-cols-3" aria-label="First three scenes">
      {beats.map((b, i) => (
        <li key={i} className="flex flex-col gap-1.5 rounded-[10px] border border-border bg-surface-2 p-2.5">
          <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
            {String(i + 1).padStart(2, "0")}
          </span>
          <span className="line-clamp-2 text-[0.8125rem] font-medium leading-[1.35]">{b.beat}</span>
          <span className="line-clamp-2 text-[0.72rem] leading-[1.4] text-muted">{b.visual}</span>
        </li>
      ))}
    </ol>
  );
}

function FilmingNotes({ idea }: { idea: VideoIdea | null }) {
  const prep = (idea?.script as { recording_prep?: Record<string, unknown> } | undefined)?.recording_prep;
  const shots = idea?.script?.shot_list;
  const firstShots = Array.isArray(shots) ? shots.slice(0, 3) : [];
  const setup =
    (typeof prep?.setup === "string" && prep.setup) ||
    (typeof prep?.location === "string" && prep.location) ||
    (typeof prep?.gear === "string" && prep.gear) ||
    null;
  if (!setup && firstShots.length === 0) return null;
  return (
    <div className="rounded-[14px] border border-border bg-surface-2 p-4">
      <span className="folio">How to film it</span>
      {setup ? <p className="mt-2 text-[0.9375rem] leading-[1.55] text-text">{setup}</p> : null}
      {firstShots.length > 0 ? (
        <ol className="mt-3 flex flex-col gap-1.5">
          {firstShots.map((shot, i) => {
            const label =
              typeof shot === "string"
                ? shot
                : typeof shot === "object" && shot && "shot" in shot
                  ? String((shot as { shot?: unknown }).shot ?? "")
                  : typeof shot === "object" && shot && "description" in shot
                    ? String((shot as { description?: unknown }).description ?? "")
                    : JSON.stringify(shot);
            if (!label.trim()) return null;
            return (
              <li key={i} className="flex gap-2 text-[0.8125rem] leading-[1.45] text-muted">
                <span className="font-mono text-text">{String(i + 1).padStart(2, "0")}</span>
                <span>{label}</span>
              </li>
            );
          })}
        </ol>
      ) : null}
    </div>
  );
}

function Readiness({ i }: { i: IdeaSummary }) {
  const narration = narrationReady(i);
  const pkg = packageReady(i);
  if (!narration) {
    return (
      <span className="flex flex-wrap items-center gap-1.5 text-[0.8125rem] text-muted">
        <Status kind={isWriting(i) ? "running" : isFailed(i) ? "failed" : "planned"}>
          {isWriting(i) ? "Writing" : isFailed(i) ? "Stopped" : "No script"}
        </Status>
      </span>
    );
  }
  return (
    <span className="flex flex-wrap items-center gap-1.5 text-[0.8125rem] text-muted">
      <Status kind="done">Narration ready</Status>
      <Status kind={pkg ? "done" : "queued"}>{pkg ? "Package ready" : "Package filling"}</Status>
      {pkg ? (
        i.approved ? (
          <Status kind="success">Approved · ready to record</Status>
        ) : (
          <span className="text-text">Ready to record</span>
        )
      ) : null}
    </span>
  );
}

function CardActions({
  id,
  title,
  archived,
  writing,
  onChanged,
}: {
  id: string;
  title: string;
  archived?: boolean;
  writing?: boolean;
  onChanged?: () => void;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const run = async (key: string, action: () => Promise<unknown>, ok: string) => {
    if (busy) return;
    setBusy(key);
    try {
      await action();
      toast(ok, "success");
      onChanged?.();
    } catch (e) {
      toast(errorText(e, "That action could not finish."), "danger");
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Go href={`/research/ideas/${id}?tab=script`} variant="primary">
        Read script
      </Go>
      <Go href={`/research/ideas/${id}?tab=script`}>Customize</Go>
      <Go href={`/research/ideas/${id}?tab=record`}>Filming guide</Go>
      <Go href={`/production/teleprompter/${id}`}>Teleprompter</Go>
      <a
        href={api.pdfUrl(id)}
        download
        className="inline-flex min-h-[2.75rem] items-center rounded-full px-2 text-[0.8125rem] font-medium text-text underline decoration-border underline-offset-4 hover:decoration-text"
      >
        PDF<span className="sr-only"> of {title}</span>
      </a>
      {writing ? (
        <>
          <Button
            size="sm"
            variant="secondary"
            disabled={!!busy}
            onClick={() => void run("prio", () => api.prioritizeIdea(id), "Prioritized — writing next")}
          >
            {busy === "prio" ? "…" : "Prioritize"}
          </Button>
          <Button
            size="sm"
            variant="ghost"
            disabled={!!busy}
            onClick={() => void run("pause", () => api.pauseScript(id), "Paused — progress kept")}
          >
            {busy === "pause" ? "…" : "Pause"}
          </Button>
        </>
      ) : (
        <Button
          size="sm"
          variant="secondary"
          disabled={!!busy}
          onClick={() => void run("finish", () => api.prioritizeIdea(id), "Finishing this script next")}
        >
          {busy === "finish" ? "…" : "Finish / improve"}
        </Button>
      )}
      {archived ? null : (
        <Button
          size="sm"
          variant="ghost"
          disabled={!!busy}
          onClick={() =>
            void run("arch", () => api.updateIdea(id, { status: "archived" }), "Archived")
          }
        >
          {busy === "arch" ? "…" : "Archive"}
        </Button>
      )}
    </div>
  );
}

/** The flagship: editorial title, why it deserves time, storyboard, narration preview. */
function FeaturedVideo({ i, onChanged }: { i: IdeaSummary; onChanged?: () => void }) {
  const [idea, setIdea] = useState<VideoIdea | null>(null);
  useEffect(() => {
    let live = true;
    api.idea(i.id).then((d) => live && setIdea(d)).catch(() => {});
    return () => {
      live = false;
    };
  }, [i.id]);
  const duration = minutes(idea?.duration_seconds ?? null);
  const premise = idea?.angle || idea?.promise || null;
  const why = idea?.why_now || null;
  const hook = idea?.script?.hook?.trim() || null;
  const thumb =
    (typeof idea?.thumbnail_concept === "string" && idea.thumbnail_concept) ||
    (typeof idea?.script?.thumbnail_concept === "string" && idea.script.thumbnail_concept) ||
    null;
  const mechanism =
    (idea?.concept as { demonstration?: string; unique_contribution?: string } | undefined)?.demonstration ||
    (idea?.concept as { unique_contribution?: string } | undefined)?.unique_contribution ||
    null;
  return (
    <article className="overflow-hidden rounded-[20px] border-[1.5px] border-text bg-surface shadow-float animate-pop">
      <div className="grid gap-8 p-6 sm:p-8 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,0.95fr)]">
        <div className="flex flex-col gap-5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center rounded-[0.12em] bg-hi px-2 py-0.5 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-hi-ink">
              Flagship
            </span>
            {i.channel_name ? (
              <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                {i.channel_name}
              </span>
            ) : null}
            <Readiness i={i} />
          </div>
          <h2 className="app-h1 max-w-[22ch] !leading-[1.05]">{i.title}</h2>
          {premise ? (
            <p className="max-w-[58ch] text-[1.0625rem] leading-[1.5] text-text">{premise}</p>
          ) : null}
          {why ? (
            <div className="max-w-[58ch] border-l-[3px] border-hi pl-4">
              <span className="folio">Why this deserves your time</span>
              <p className="mt-1 text-[0.9375rem] leading-[1.55] text-text">{why}</p>
            </div>
          ) : null}
          {mechanism ? (
            <div className="max-w-[58ch]">
              <span className="folio">The experiment</span>
              <p className="mt-1 text-[0.9375rem] leading-[1.55] text-muted">{mechanism}</p>
            </div>
          ) : null}
          {hook ? (
            <blockquote className="max-w-[52ch] rounded-[14px] border border-border bg-surface-2 px-4 py-3">
              <span className="folio">Opening narration</span>
              <p className="mt-1 text-[0.9375rem] leading-[1.55] text-text">&ldquo;{hook}&rdquo;</p>
            </blockquote>
          ) : null}
          <FilmingNotes idea={idea} />
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[0.8125rem] text-muted">
            {duration ? <span>{duration} spoken</span> : null}
            {idea?.production_effort ? <span>· {idea.production_effort} effort</span> : null}
            <span>· Narration ready to film</span>
          </div>
          <div className="mt-1">
            <CardActions id={i.id} title={i.title} onChanged={onChanged} />
          </div>
        </div>
        <div className="flex flex-col gap-3">
          <ThumbnailArt title={i.title} concept={thumb} score={i.score} />
          <div className="rounded-[14px] border-[1.5px] border-text bg-surface-2 p-3 shadow-[4px_4px_0_0_var(--text)]">
            <Storyboard idea={idea} />
          </div>
          <p className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
            Storyboard · first three scenes from the stored script
          </p>
        </div>
      </div>
    </article>
  );
}

/** Strong alternative: editorial card with thumbnail concept and clear actions. */
function RecommendedVideo({ i }: { i: IdeaSummary }) {
  const [idea, setIdea] = useState<VideoIdea | null>(null);
  useEffect(() => {
    let live = true;
    api.idea(i.id).then((d) => live && setIdea(d)).catch(() => {});
    return () => {
      live = false;
    };
  }, [i.id]);
  const why = idea?.why_now || null;
  const hook = idea?.script?.hook?.trim() || null;
  const thumb =
    (typeof idea?.thumbnail_concept === "string" && idea.thumbnail_concept) ||
    (typeof idea?.script?.thumbnail_concept === "string" && idea.script.thumbnail_concept) ||
    null;
  return (
    <article className="grid gap-5 overflow-hidden rounded-[20px] border border-border bg-surface p-5 animate-pop sm:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] sm:p-6">
      <ThumbnailArt title={i.title} concept={thumb} score={i.score} compact />
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">Also exceptional</span>
          <Readiness i={i} />
        </div>
        <h3 className="max-w-[28ch] text-[1.125rem] font-semibold leading-[1.15] tracking-[-0.02em]">{i.title}</h3>
        {why ? <p className="max-w-[48ch] text-[0.9375rem] leading-[1.55] text-muted">{why}</p> : null}
        {hook ? (
          <p className="max-w-[48ch] text-[0.8125rem] leading-[1.5] text-text">
            <span className="text-muted">Opens: </span>&ldquo;{hook}&rdquo;
          </p>
        ) : null}
        <div className="mt-auto flex flex-wrap items-center gap-2 pt-2">
          <Go href={`/research/ideas/${i.id}?tab=script`} variant="secondary">
            Read script
          </Go>
          <Go href={`/research/ideas/${i.id}?tab=record`}>Filming guide</Go>
          <Go href={`/production/teleprompter/${i.id}`}>Teleprompter</Go>
        </div>
      </div>
    </article>
  );
}

function VideoCard({ i }: { i: IdeaSummary }) {
  const lead = !narrationReady(i) ? (
    <Status kind={isWriting(i) ? "running" : isFailed(i) ? "failed" : "planned"}>
      {isWriting(i) ? "Writing" : isFailed(i) ? "Stopped" : "No script"}
    </Status>
  ) : packageReady(i) ? (
    <Status kind="success">Ready to record</Status>
  ) : (
    <Status kind="queued">Narration ready</Status>
  );
  return (
    <LedgerRow
      href={`/research/ideas/${i.id}?tab=script`}
      lead={lead}
      title={i.title}
      detail={i.recovery ? `Recovered archive · ${when(i)}` : when(i)}
      actions={
        <>
          <Go href={`/research/ideas/${i.id}?tab=script`} variant="secondary">
            Read script
          </Go>
          <Go href={`/production/teleprompter/${i.id}`}>Teleprompter</Go>
        </>
      }
    />
  );
}

/* --------------------------------------------------------------- workspace */

type ChannelOpt = { id: string; name: string };

export function ScriptsWorkspace() {
  const toast = useToast();
  const [feed, setFeed] = useState<Feed | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [retrying, setRetrying] = useState<string | null>(null);
  const [channelId, setChannelId] = useState<string>("all");
  const [channels, setChannels] = useState<ChannelOpt[]>([]);
  const [view, setView] = useState<"library" | "archived">("library");

  const load = useCallback(async () => {
    try {
      const filter: FeedFilter = view === "archived" ? "archived" : "all";
      const next = await loadIdeas(filter, channelId === "all" ? null : channelId);
      setFeed((prev) => {
        if (!prev) return next;
        const same =
          prev.items.length === next.items.length &&
          prev.items.every((item, idx) => {
            const o = next.items[idx];
            return (
              o &&
              item.id === o.id &&
              item.script_state === o.script_state &&
              item.package_state === o.package_state &&
              item.status === o.status &&
              item.score === o.score &&
              item.updated_at === o.updated_at
            );
          });
        return same ? prev : next;
      });
      setError(null);
    } catch (e) {
      setError(errorText(e, "Your scripts could not be loaded."));
    }
  }, [channelId, view]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    let live = true;
    api
      .channels()
      .then((r) => {
        if (!live) return;
        const items = (r.items ?? []).map((c) => ({
          id: String(c.id),
          name: String(c.display_name || "Channel"),
        }));
        setChannels(items);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, []);

  const writingNow = (feed?.items ?? []).some((i) => i.status !== "rejected" && isWriting(i));
  useEffect(() => {
    if (!writingNow) return;
    const id = setInterval(() => void load(), 2_000);
    return () => clearInterval(id);
  }, [writingNow, load]);

  const retry = async (i: IdeaSummary) => {
    setRetrying(i.id);
    try {
      await api.prioritizeIdea(i.id);
      toast("Writing the script again — prioritized", "success");
      await load();
    } catch (e) {
      toast(errorText(e, "The script could not be restarted."), "danger");
    } finally {
      setRetrying(null);
    }
  };

  const items = useMemo(() => (feed?.items ?? []).filter((i) => i.status !== "rejected"), [feed]);
  const finished = useMemo(() => items.filter(narrationReady), [items]);
  const writing = items.filter(isWriting);
  const failed = items.filter(isFailed);
  const none =
    feed !== null &&
    view === "library" &&
    finished.length + writing.length + failed.length === 0;
  const curated = useMemo(
    () =>
      finished.filter(
        (i) =>
          i.status !== "archived" &&
          !i.recovery &&
          (readyToRecord(i) || ((i.score ?? 0) >= 80 && narrationReady(i))),
      ),
    [finished],
  );
  const ranked = useMemo(
    () =>
      [...curated].sort(
        (a, b) => (b.score ?? 0) - (a.score ?? 0) || (b.approved ? 1 : 0) - (a.approved ? 1 : 0),
      ),
    [curated],
  );
  const featured = view === "library" ? ranked[0] ?? null : null;
  const recommendations = view === "library" ? ranked.slice(1, 3) : [];
  const library = (view === "archived" ? items.filter(narrationReady) : finished).filter((i) =>
    query.trim()
      ? i.title.toLowerCase().includes(query.trim().toLowerCase()) ||
        (i.channel_name || "").toLowerCase().includes(query.trim().toLowerCase())
      : true,
  );

  const channelBar = (
    <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Channel">
        <button
          type="button"
          role="tab"
          aria-selected={channelId === "all"}
          onClick={() => setChannelId("all")}
          className={`min-h-[2.5rem] rounded-full border px-3 text-[0.8125rem] font-medium ${
            channelId === "all" ? "border-text bg-hi text-hi-ink" : "border-border bg-surface-2 text-text"
          }`}
        >
          All channels
        </button>
        {channels.map((c) => (
          <button
            key={c.id}
            type="button"
            role="tab"
            aria-selected={channelId === c.id}
            onClick={() => setChannelId(c.id)}
            className={`min-h-[2.5rem] rounded-full border px-3 text-[0.8125rem] font-medium ${
              channelId === c.id ? "border-text bg-hi text-hi-ink" : "border-border bg-surface-2 text-text"
            }`}
          >
            {c.name}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Library view">
        <button
          type="button"
          role="tab"
          aria-selected={view === "library"}
          onClick={() => setView("library")}
          className={`min-h-[2.5rem] rounded-full border px-3 text-[0.8125rem] font-medium ${
            view === "library" ? "border-text bg-text text-bg" : "border-border bg-surface-2 text-text"
          }`}
        >
          Library
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={view === "archived"}
          onClick={() => setView("archived")}
          className={`min-h-[2.5rem] rounded-full border px-3 text-[0.8125rem] font-medium ${
            view === "archived" ? "border-text bg-text text-bg" : "border-border bg-surface-2 text-text"
          }`}
        >
          Archived
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex flex-col gap-10">
      <PageHead
        index="Scripts"
        title={
          <>
            One filmable video. Maybe <Mark>two more</Mark>.
          </>
        }
        lede="The Brain researches privately, ranks ten concepts, and delivers one complete script. Read it, customize it, prioritize it, then record."
        actions={<Go href="/">Back to Today</Go>}
      />

      {channelBar}

      {error ? <InlineError message={error} onRetry={() => void load()} /> : null}
      {feed === null && !error ? (
        <div className="flex flex-col gap-3" role="status" aria-busy="true" aria-label="Loading scripts">
          <Skeleton className="h-64" />
          <Skeleton className="h-20" />
          <Skeleton className="h-20" />
        </div>
      ) : null}

      {none ? (
        <Block index="Scripts" title="No finished videos yet">
          <p className="max-w-[52ch] text-[0.9375rem] leading-[1.55] text-muted">
            The Brain selects one strong concept and writes its script automatically. When a video is ready it
            appears here — never buried in an idea list.
          </p>
          <div>
            <Go href="/" variant="primary" size="lg">
              Back to Today
            </Go>
          </div>
        </Block>
      ) : null}

      {featured ? <FeaturedVideo i={featured} onChanged={() => void load()} /> : null}

      {recommendations.length > 0 ? (
        <Block index="Also exceptional" title="More worth making" aside={<span>{recommendations.length}</span>}>
          <div className="flex flex-col gap-4">
            {recommendations.map((i) => (
              <RecommendedVideo key={i.id} i={i} />
            ))}
          </div>
        </Block>
      ) : null}

      {writing.length > 0 ? (
        <Block index="In progress" title="Writing now" aside={<span>{writing.length}</span>}>
          <Ledger label="Videos being written">
            {writing.map((i) => (
              <LedgerRow
                key={i.id}
                href={`/research/ideas/${i.id}?tab=script`}
                lead={<Status kind="running">Writing</Status>}
                title={i.title}
                detail={when(i)}
                actions={<CardActions id={i.id} title={i.title} writing onChanged={() => void load()} />}
              />
            ))}
          </Ledger>
        </Block>
      ) : null}

      {failed.length > 0 ? (
        <Block index="Stopped" title="Needs a retry" aside={<span>{failed.length}</span>}>
          <Ledger label="Scripts that stopped">
            {failed.map((i) => (
              <LedgerRow
                key={i.id}
                href={`/research/ideas/${i.id}?tab=script`}
                lead={<Status kind="failed">Stopped</Status>}
                title={i.title}
                detail={when(i)}
                actions={
                  <Button variant="secondary" size="sm" disabled={retrying === i.id} onClick={() => void retry(i)}>
                    {retrying === i.id ? "Starting…" : "Resume writing"}
                  </Button>
                }
              />
            ))}
          </Ledger>
        </Block>
      ) : null}

      <Block
        index={view === "archived" ? "Archive" : "Library"}
        title={view === "archived" ? "Archived scripts" : "Every finished script"}
        aside={<span>{library.length}</span>}
      >
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search by title or channel…"
          aria-label="Search your scripts"
          className="min-h-[2.75rem] w-full rounded-[10px] border border-border bg-surface-2 px-3 text-[0.9375rem] outline-none focus:outline-2 focus:outline-offset-[3px] focus:outline-text"
        />
        {library.length === 0 ? (
          <p className="text-[0.9375rem] text-muted">
            {query.trim()
              ? `No finished script matches “${query}”.`
              : view === "archived"
                ? "Nothing archived yet. Archive is only for scripts you put here on purpose."
                : "No finished scripts in this channel yet."}
          </p>
        ) : (
          <Ledger label="Search results">
            {library.map((i) => (
              <VideoCard key={i.id} i={i} />
            ))}
          </Ledger>
        )}
        {feed?.more ? <Unavailable>Showing your {FEED_PAGE} most recent videos.</Unavailable> : null}
      </Block>
    </div>
  );
}
