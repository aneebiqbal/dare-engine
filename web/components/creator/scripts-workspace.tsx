"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { Block, Go, Ledger, LedgerRow, PageHead, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { Button, Mark, Skeleton, Status, useToast } from "@/components/ui";
import { ThumbnailConcept } from "@/components/creator/scripts-thumbnail";
import { api, type VideoIdea } from "@/lib/api";
import type { ScriptBeat } from "@/lib/types";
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

function thumbDirection(idea: VideoIdea | null): string | null {
  if (!idea) return null;
  return (
    (typeof idea.thumbnail_concept === "string" && idea.thumbnail_concept) ||
    (typeof idea.script?.thumbnail_concept === "string" && idea.script.thumbnail_concept) ||
    null
  );
}

/** First three beats as a light storyboard — no nested boxes. */
function Storyboard({ idea }: { idea: VideoIdea | null }) {
  const beats = (idea?.script?.narrative ?? []).slice(0, 3);
  if (beats.length === 0) return null;
  return (
    <ol className="grid grid-cols-1 gap-4 sm:grid-cols-3" aria-label="First three scenes">
      {beats.map((b, i) => (
        <li key={i} className="flex min-w-0 flex-col gap-2 border-l-[1.5px] border-border pl-3">
          <span className="folio">Scene {String(i + 1).padStart(2, "0")}</span>
          <span className="text-[0.9375rem] font-medium leading-[1.35]">{b.beat}</span>
          {b.visual?.trim() ? (
            <span className="text-[0.8125rem] leading-[1.45] text-muted">{b.visual}</span>
          ) : null}
        </li>
      ))}
    </ol>
  );
}

function SceneBlock({ beat, index }: { beat: ScriptBeat; index: number }) {
  return (
    <li className="flex flex-col gap-2 py-6 first:pt-0">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="folio">Scene {String(index + 1).padStart(2, "0")}</span>
        <span className="text-[1.0625rem] font-semibold leading-[1.2] tracking-[-0.02em]">{beat.beat}</span>
      </div>
      <p className="max-w-[62ch] text-[1.0625rem] leading-[1.55] text-text">{beat.narration}</p>
      {beat.visual?.trim() ? (
        <p className="max-w-[62ch] text-[0.8125rem] leading-[1.5] text-muted">{beat.visual}</p>
      ) : null}
    </li>
  );
}

/** Comfortable in-page reading for the flagship script. */
function ScriptReader({ idea }: { idea: VideoIdea | null }) {
  const beats = idea?.script?.narrative ?? [];
  const hook = idea?.script?.hook?.trim();
  if (beats.length === 0 && !hook) return null;
  const [open, setOpen] = useState(false);
  const preview = beats.slice(0, open ? beats.length : 2);
  return (
    <section className="flex flex-col gap-4 border-t border-border pt-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-1">
          <span className="folio">Read the script</span>
          <p className="text-[0.8125rem] text-muted">
            {beats.length} scene{beats.length === 1 ? "" : "s"}
            {idea?.script?.estimated_minutes ? ` · about ${idea.script.estimated_minutes} min spoken` : ""}
          </p>
        </div>
        {idea ? (
          <Go href={`/research/ideas/${idea.id}?tab=script`} variant="ghost">
            Customize
          </Go>
        ) : null}
      </div>
      {hook ? (
        <blockquote className="max-w-[62ch] border-l-[3px] border-hi pl-4 text-[1.0625rem] leading-[1.55]">
          &ldquo;{hook}&rdquo;
        </blockquote>
      ) : null}
      <ol className="flex flex-col divide-y divide-border">
        {preview.map((b, i) => (
          <SceneBlock key={`${i}:${b.beat}`} beat={b} index={i} />
        ))}
      </ol>
      {beats.length > 2 ? (
        <Button variant="ghost" size="sm" className="self-start" onClick={() => setOpen((v) => !v)}>
          {open ? "Show fewer scenes" : `Read all ${beats.length} scenes`}
        </Button>
      ) : null}
    </section>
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
    <div className="flex flex-col gap-2 border-t border-border pt-5">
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

/** One plain label — no package jargon on the page. */
function filmLabel(i: IdeaSummary): { kind: "running" | "failed" | "planned" | "done" | "queued"; text: string } {
  if (isWriting(i)) return { kind: "running", text: "Writing now" };
  if (isFailed(i)) return { kind: "failed", text: "Paused — tap resume" };
  if (!narrationReady(i)) return { kind: "planned", text: "Not written yet" };
  if (packageReady(i)) return { kind: "done", text: i.approved ? "Saved · ready to film" : "Ready to film" };
  return { kind: "queued", text: "Script ready · finishing details" };
}

function FilmStatus({ i, quiet }: { i: IdeaSummary; quiet?: boolean }) {
  const { kind, text } = filmLabel(i);
  if (quiet) return <span className="text-[0.8125rem] text-muted">{text}</span>;
  return (
    <Status kind={kind === "done" && i.approved ? "success" : kind}>{text}</Status>
  );
}

/** A collapsed-by-default region for work the creator did not ask to see. */
function Disclosure({
  label,
  count,
  defaultOpen = false,
  children,
}: {
  label: string;
  count?: number;
  defaultOpen?: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <section className="flex flex-col gap-3">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex min-h-[2.75rem] items-center justify-between gap-3 rounded-full border border-border bg-surface-2 px-4 text-left text-[0.8125rem] font-medium text-text transition-colors hover:border-text"
      >
        <span className="flex min-w-0 items-center gap-2">
          <span className="folio">{label}</span>
          {typeof count === "number" ? (
            <span className="rounded-full border border-border bg-surface px-2 py-0.5 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
              {count}
            </span>
          ) : null}
        </span>
        <svg
          width="16"
          height="16"
          viewBox="0 0 16 16"
          fill="none"
          aria-hidden="true"
          className={`shrink-0 transition-transform duration-200 ${open ? "rotate-180" : ""}`}
        >
          <path
            d="M4 6l4 4 4-4"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </button>
      {open ? <div className="flex flex-col gap-4">{children}</div> : null}
    </section>
  );
}

function WritingControls({
  id,
  title,
  onChanged,
}: {
  id: string;
  title: string;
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
      toast(errorText(e, "That could not finish."), "danger");
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button
        size="sm"
        variant="secondary"
        disabled={!!busy}
        onClick={() => void run("prio", () => api.prioritizeIdea(id), "Moved to the front of the queue")}
      >
        {busy === "prio" ? "…" : "Write next"}
      </Button>
      <Button
        size="sm"
        variant="ghost"
        disabled={!!busy}
        onClick={() => void run("pause", () => api.pauseScript(id), "Paused — progress saved")}
      >
        {busy === "pause" ? "…" : "Pause"}
      </Button>
      <Go href={`/research/ideas/${id}?tab=script`}>
        Watch it arrive<span className="sr-only"> — {title}</span>
      </Go>
    </div>
  );
}

function CardActions({
  id,
  title,
  archived,
  writing,
  approved,
  onChanged,
}: {
  id: string;
  title: string;
  archived?: boolean;
  writing?: boolean;
  approved?: boolean;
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
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Go href={`/research/ideas/${id}?tab=script`} variant="primary">
          Read script
        </Go>
        <Go href={`/production/teleprompter/${id}`}>Teleprompter</Go>
        <Go href={`/research/ideas/${id}?tab=record`}>Filming guide</Go>
        {writing ? (
          <>
            <Button
              size="sm"
              variant="secondary"
              disabled={!!busy}
              onClick={() => void run("prio", () => api.prioritizeIdea(id), "Moved to the front of the queue")}
            >
              {busy === "prio" ? "…" : "Write next"}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={!!busy}
              onClick={() => void run("pause", () => api.pauseScript(id), "Paused — your progress is saved")}
            >
              {busy === "pause" ? "…" : "Pause"}
            </Button>
          </>
        ) : approved ? null : (
          <Button
            size="sm"
            variant="secondary"
            disabled={!!busy}
            onClick={() => void run("finish", () => api.updateIdea(id, { status: "approved" }), "Finished — it is on your production board")}
          >
            {busy === "finish" ? "…" : "Finish"}
          </Button>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[0.8125rem]">
        <Go href={`/research/ideas/${id}?tab=script`}>Customize</Go>
        <a
          href={api.pdfUrl(id)}
          download
          className="font-medium text-muted underline decoration-border underline-offset-4 hover:text-text hover:decoration-text"
        >
          Download PDF<span className="sr-only"> of {title}</span>
        </a>
        {archived ? null : (
          <button
            type="button"
            disabled={!!busy}
            onClick={() => void run("arch", () => api.updateIdea(id, { status: "archived" }), "Moved to archive")}
            className="font-medium text-muted underline decoration-border underline-offset-4 hover:text-text hover:decoration-text disabled:opacity-50"
          >
            {busy === "arch" ? "Archiving…" : "Archive"}
          </button>
        )}
      </div>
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
  const thumb = thumbDirection(idea);
  const mechanism =
    (idea?.concept as { demonstration?: string; unique_contribution?: string } | undefined)?.demonstration ||
    (idea?.concept as { unique_contribution?: string } | undefined)?.unique_contribution ||
    null;
  return (
    <article className="overflow-hidden rounded-[20px] border border-border bg-surface shadow-float animate-pop">
      <div className="grid gap-10 p-6 sm:p-8 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,0.85fr)] lg:gap-12">
        <div className="flex min-w-0 flex-col gap-6">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <span className="folio">Start here</span>
            {i.channel_name ? <span className="text-[0.8125rem] text-muted">{i.channel_name}</span> : null}
            <FilmStatus i={i} />
          </div>
          <h2 className="app-h2 max-w-[24ch]">{i.title}</h2>
          {premise ? <p className="max-w-[58ch] text-[0.9375rem] leading-[1.55] text-text">{premise}</p> : null}
          {why ? (
            <div className="max-w-[58ch] border-l-[3px] border-hi pl-4">
              <span className="folio">Why now</span>
              <p className="mt-1 text-[0.9375rem] leading-[1.55] text-text">{why}</p>
            </div>
          ) : null}
          {mechanism ? (
            <div className="max-w-[58ch]">
              <span className="folio">What you will show</span>
              <p className="mt-1 text-[0.9375rem] leading-[1.55] text-muted">{mechanism}</p>
            </div>
          ) : null}
          <ScriptReader idea={idea} />
          <FilmingNotes idea={idea} />
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[0.8125rem] text-muted">
            {duration ? <span>{duration} spoken</span> : null}
            {idea?.production_effort ? <span>· {idea.production_effort} to make</span> : null}
          </div>
          <CardActions id={i.id} title={i.title} approved={i.approved} onChanged={onChanged} />
        </div>
        <div className="flex min-w-0 flex-col gap-8 lg:pt-2">
          <ThumbnailConcept ideaId={i.id} title={i.title} direction={thumb} />
          <div className="flex flex-col gap-3">
            <span className="folio">First three scenes</span>
            <Storyboard idea={idea} />
          </div>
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
  const thumb = thumbDirection(idea);
  return (
    <article className="grid gap-6 rounded-[20px] border border-border bg-surface p-5 animate-pop sm:grid-cols-[minmax(0,0.42fr)_minmax(0,1fr)] sm:p-6">
      <ThumbnailConcept ideaId={i.id} title={i.title} direction={thumb} compact />
      <div className="flex min-w-0 flex-col gap-3">
        <FilmStatus i={i} />
        <h3 className="max-w-[32ch] text-[1.125rem] font-semibold leading-[1.15] tracking-[-0.02em]">{i.title}</h3>
        {why ? <p className="max-w-[48ch] text-[0.9375rem] leading-[1.55] text-muted">{why}</p> : null}
        {hook ? (
          <p className="max-w-[48ch] text-[0.8125rem] leading-[1.5] text-text line-clamp-3">
            &ldquo;{hook}&rdquo;
          </p>
        ) : null}
        <div className="mt-auto flex flex-wrap items-center gap-2 pt-2">
          <Go href={`/research/ideas/${i.id}?tab=script`} variant="secondary">
            Read script
          </Go>
          <Go href={`/production/teleprompter/${i.id}`}>Teleprompter</Go>
        </div>
      </div>
    </article>
  );
}

/** Library tile — thumbnail direction plus title, not a bare ledger row. */
function LibraryVideoCard({ i }: { i: IdeaSummary }) {
  return (
    <li>
      <Link
        href={`/research/ideas/${i.id}?tab=script`}
        className="group flex h-full flex-col gap-3 rounded-[14px] border border-border bg-surface p-4 transition-[box-shadow,transform] duration-1 ease-out hover:-translate-y-0.5 hover:shadow-[4px_4px_0_0_var(--text)]"
      >
        <ThumbnailConcept ideaId={i.id} title={i.title} direction={null} compact />
        <div className="flex min-w-0 flex-col gap-1.5">
          <FilmStatus i={i} quiet />
          <span className="text-[0.9375rem] font-medium leading-snug text-text group-hover:underline">
            {i.title}
          </span>
          <span className="text-[0.8125rem] text-muted">{i.recovery ? `Recovered · ${when(i)}` : when(i)}</span>
        </div>
      </Link>
    </li>
  );
}

/* --------------------------------------------------------------- workspace */

type ChannelOpt = { id: string; name: string; handle?: string | null };

export function ScriptsWorkspace() {
  const toast = useToast();
  const [feed, setFeed] = useState<Feed | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [retrying, setRetrying] = useState<string | null>(null);
  const [channelId, setChannelId] = useState<string>("all");
  const [channels, setChannels] = useState<ChannelOpt[]>([]);
  const [view, setView] = useState<"library" | "saved" | "archived">("library");

  const load = useCallback(async () => {
    try {
      const filter: FeedFilter =
        view === "archived" ? "archived" : view === "saved" ? "approved" : "all";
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
          // Two channels can share a display name; the handle tells them apart.
          handle: c.handle ? `@${String(c.handle).replace(/^@+/, "")}` : null,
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
      await api.resumeScript(i.id);
      toast("Resuming from its saved place", "success");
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
  const showCurated = view === "library";
  const featured = showCurated ? ranked[0] ?? null : null;
  const recommendations = showCurated ? ranked.slice(1, 3) : [];
  const libraryBase =
    view === "archived"
      ? items.filter(narrationReady)
      : view === "saved"
        ? finished.filter((i) => i.approved)
        : finished;
  const library = libraryBase.filter((i) =>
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
          className={`min-h-[2.75rem] rounded-full border px-3 text-[0.8125rem] font-medium ${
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
            className={`min-h-[2.75rem] rounded-full border px-3 text-[0.8125rem] font-medium ${
              channelId === c.id ? "border-text bg-hi text-hi-ink" : "border-border bg-surface-2 text-text"
            }`}
          >
            {c.name}
            {c.handle ? <span className="text-muted">· {c.handle}</span> : null}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Library view">
        {(
          [
            ["library", "All scripts"],
            ["saved", "Saved"],
            ["archived", "Archived"],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={view === id}
            onClick={() => setView(id)}
            className={`min-h-[2.75rem] rounded-full border px-3 text-[0.8125rem] font-medium ${
              view === id ? "border-text bg-text text-bg" : "border-border bg-surface-2 text-text"
            }`}
          >
            {label}
          </button>
        ))}
      </div>
    </div>
  );

  return (
    <div className="flex flex-col gap-10">
      <PageHead
        index="Scripts"
        title={
          <>
            Videos worth filming — starting with <Mark>one</Mark>
          </>
        }
        lede="Finished scripts live here. Read comfortably, tweak a line, send one to the teleprompter, or ask Clipdesk to polish another pass."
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
        <Block index="Next picks" title="Two more worth your afternoon" aside={<span>{recommendations.length}</span>}>
          <div className="flex flex-col gap-4">
            {recommendations.map((i) => (
              <RecommendedVideo key={i.id} i={i} />
            ))}
          </div>
        </Block>
      ) : null}

      {writing.length > 0 || failed.length > 0 ? (
        <Disclosure label="Activity" count={writing.length + failed.length}>
          {writing.length > 0 ? (
            <Block index="In progress" title="Currently writing" aside={<span>{writing.length}</span>}>
              <Ledger label="Videos being written">
                {writing.map((i) => (
                  <LedgerRow
                    key={i.id}
                    href={`/research/ideas/${i.id}?tab=script`}
                    lead={<Status kind="running">Writing</Status>}
                    title={i.title}
                    detail={when(i)}
                    actions={
                      <WritingControls id={i.id} title={i.title} onChanged={() => void load()} />
                    }
                  />
                ))}
              </Ledger>
            </Block>
          ) : null}
          {failed.length > 0 ? (
            <Block index="Paused" title="Pick up where it stopped" aside={<span>{failed.length}</span>}>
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
        </Disclosure>
      ) : null}

      <Block
        index={view === "archived" ? "Archive" : view === "saved" ? "Saved" : "Library"}
        title={
          view === "archived"
            ? "Archived scripts"
            : view === "saved"
              ? "Scripts you saved for production"
              : "Complete script library"
        }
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
                ? "Nothing archived yet. Archive is only for scripts you tuck away on purpose."
                : view === "saved"
                  ? "Save a script from its page when you are ready to film it — it will show up here."
                  : "No finished scripts in this channel yet."}
          </p>
        ) : query.trim() ? (
          <Ledger label="Search results">
            {library.map((i) => (
              <LedgerRow
                key={i.id}
                href={`/research/ideas/${i.id}?tab=script`}
                lead={<FilmStatus i={i} />}
                title={i.title}
                detail={when(i)}
                actions={
                  <Go href={`/research/ideas/${i.id}?tab=script`} variant="secondary">
                    Read script
                  </Go>
                }
              />
            ))}
          </Ledger>
        ) : (
          <ul
            className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-[repeat(auto-fit,minmax(19rem,1fr))]"
            aria-label="Finished scripts"
          >
            {library.map((i) => (
              <LibraryVideoCard key={i.id} i={i} />
            ))}
          </ul>
        )}
        {feed?.more ? <Unavailable>Showing your {FEED_PAGE} most recent videos.</Unavailable> : null}
      </Block>

      <Disclosure label="Research and execution">
        <Ledger label="Technical record">
          {library.slice(0, 8).map((i) => (
            <LedgerRow
              key={i.id}
              href={`/research/ideas/${i.id}?tab=script`}
              lead={
                <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                  {i.run_id ? "run" : "—"}
                </span>
              }
              title={i.title}
              detail={`${i.evidence_count ?? 0} evidence · ${i.verdict ?? "unrated"}${i.score != null ? ` · score ${i.score}` : ""}`}
            />
          ))}
        </Ledger>
      </Disclosure>
    </div>
  );
}
