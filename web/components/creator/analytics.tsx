"use client";

import { useCallback, useEffect, useState } from "react";
import { Block, Figure, Figures, Go, Ledger, LedgerRow, PageHead, Split, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { Mark, Select, Skeleton, Status } from "@/components/ui";
import { api } from "@/lib/api";
import { channelApi, errorText, type ChannelMemory } from "@/lib/channel-api";
import { dashboardRequest, relativeTime } from "@/lib/dashboard-api";
import { FEED_PAGE, isReady, loadIdeas, type Feed } from "./studio";

/**
 * Creator analytics: what was observed, and nothing else. Counts come from
 * the creator's own feeds; lessons come from channel memory. Clipdesk does not
 * read private YouTube analytics, so views, CTR and retention are shown as
 * not available, never as a zero. The playbook is guidance the Brain applies,
 * labelled as such: it was not measured on this channel.
 */

type Principle = { id: string; category: string | null; principle: string; sources: { title: string; url: string }[] };
type Observed = { all: Feed; approved: Feed; rejected: Feed; shorts: number | null };
type ChannelLite = { id: string; name: string };

const text = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v : null);
const FINISHED_CLIP = new Set(["ready", "approved", "posted"]);
const LESSON_KINDS: [string, string][] = [
  ["feedback", "What you told it"],
  ["rejected_idea", "What you turned down"],
  ["outcome", "What happened after"],
  ["finding", "What research found"],
];

/** "12", or "50+" when the feed had more than one page behind it. */
const counted = (n: number, more: boolean) => (more ? `${n}+` : String(n));

export function CreatorAnalytics() {
  const [observed, setObserved] = useState<Observed | null>(null);
  const [observedError, setObservedError] = useState<string | null>(null);
  const [channels, setChannels] = useState<ChannelLite[] | null>(null);
  const [channelId, setChannelId] = useState("");
  const [memory, setMemory] = useState<ChannelMemory | null>(null);
  const [memoryError, setMemoryError] = useState<string | null>(null);
  const [memoryLoading, setMemoryLoading] = useState(false);
  const [principles, setPrinciples] = useState<Principle[] | null>(null);
  const [playbookError, setPlaybookError] = useState<string | null>(null);

  const loadObserved = useCallback(async () => {
    setObservedError(null);
    try {
      const [all, approved, rejected, clips] = await Promise.all([
        loadIdeas("all"),
        loadIdeas("approved"),
        loadIdeas("rejected"),
        api.clips("?page_size=50").catch(() => null),
      ]);
      setObserved({
        all,
        approved,
        rejected,
        shorts: clips ? (clips.items ?? []).filter((c) => FINISHED_CLIP.has(c.state)).length : null,
      });
    } catch (e) {
      setObservedError(errorText(e, "Your production history could not be loaded."));
    }
  }, []);

  const loadPlaybook = useCallback(async () => {
    setPlaybookError(null);
    try {
      const r = await dashboardRequest<{ principles?: unknown[] }>("GET", "/me/playbook");
      setPrinciples(
        (Array.isArray(r.principles) ? r.principles : [])
          .map((raw): Principle | null => {
            const p = (raw ?? {}) as Record<string, unknown>;
            const body = text(p.principle);
            if (!body) return null;
            const sources = (Array.isArray(p.sources) ? p.sources : [])
              .map((x) => x as Record<string, unknown>)
              .filter((x) => /^https:\/\//.test(text(x.url) ?? ""))
              .map((x) => ({ title: text(x.title) ?? "Source", url: text(x.url) as string }));
            return { id: text(p.id) ?? body.slice(0, 12), category: text(p.category), principle: body, sources };
          })
          .filter((p): p is Principle => p !== null),
      );
    } catch (e) {
      setPlaybookError(errorText(e, "The playbook could not be loaded."));
    }
  }, []);

  const loadMemory = useCallback(async (id: string) => {
    if (!id) return;
    setMemoryLoading(true);
    setMemoryError(null);
    try {
      setMemory(await channelApi.memory(id, "audit"));
    } catch (e) {
      setMemory(null);
      setMemoryError(errorText(e, "Lessons for this channel could not be loaded."));
    } finally {
      setMemoryLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadObserved();
    void loadPlaybook();
    channelApi
      .list()
      .then((list) => {
        const items = (list.items ?? []).map((c) => {
          const raw = c as unknown as Record<string, unknown>;
          return { id: String(raw.id), name: text(raw.display_name) ?? text(raw.name) ?? "Untitled channel" };
        });
        setChannels(items);
        setChannelId((cur) => cur || items[0]?.id || "");
      })
      .catch(() => setChannels([]));
  }, [loadObserved, loadPlaybook]);

  useEffect(() => {
    void loadMemory(channelId);
  }, [channelId, loadMemory]);

  const scripts = observed ? observed.all.items.filter(isReady).length : 0;
  const latest = memory?.summary.latest ?? {};
  const lessons = LESSON_KINDS.filter(([k]) => (latest[k] ?? []).length > 0);
  const channel = channels?.find((c) => c.id === channelId) ?? null;

  const main = (
    <>
      <Block
        index="Observed"
        title="What you made"
        aside={<span>Counted from your {FEED_PAGE} most recent ideas</span>}
      >
        {observedError ? (
          <InlineError message={observedError} onRetry={() => void loadObserved()} />
        ) : !observed ? (
          <div role="status" aria-busy="true" aria-label="Loading production history">
            <Skeleton className="h-24" />
          </div>
        ) : (
          <>
            <Figures>
              <Figure
                size="lg"
                label="Ideas approved"
                value={
                  observed.approved.items.length
                    ? <Mark>{counted(observed.approved.items.length, observed.approved.more)}</Mark>
                    : counted(observed.approved.items.length, observed.approved.more)
                }
                href="/ideas"
              />
              <Figure label="Ideas rejected" value={counted(observed.rejected.items.length, observed.rejected.more)} hint="Each one steers the next round." />
              <Figure label="Scripts written" value={counted(scripts, observed.all.more)} href="/studio" />
              <Figure
                label="Shorts finished"
                value={observed.shorts == null ? "—" : String(observed.shorts)}
                hint={observed.shorts == null ? "Could not be counted right now." : undefined}
                href={observed.shorts ? "/clips" : undefined}
              />
            </Figures>
            <p className="max-w-[60ch] text-[0.8125rem] leading-[1.5] text-muted">
              These are counts of work in Clipdesk, not audience numbers. A “+” means there are more than the{" "}
              {FEED_PAGE} most recent.
            </p>
          </>
        )}
      </Block>

      <Block
        index="Observed"
        title="Lessons from your own decisions"
        aside={
          channels && channels.length > 1 ? (
            <label className="flex items-center gap-3">
              <span className="folio">Channel</span>
              <Select value={channelId} onChange={(e) => setChannelId(e.target.value)} className="min-w-[11rem]">
                {channels.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </label>
          ) : memory ? (
            <span>Last {memory.summary.window_days} days</span>
          ) : null
        }
      >
        {memoryError ? (
          <InlineError message={memoryError} onRetry={() => void loadMemory(channelId)} />
        ) : channels && channels.length === 0 ? (
          <>
            <Unavailable>Lessons are kept per channel. Add one and they start to collect.</Unavailable>
            <div>
              <Go href="/channels/new" variant="secondary">
                Add a channel
              </Go>
            </div>
          </>
        ) : memoryLoading || (!memory && !memoryError) ? (
          <div role="status" aria-busy="true" aria-label="Loading lessons">
            <Skeleton className="h-20" />
          </div>
        ) : lessons.length === 0 ? (
          <p className="max-w-[56ch] text-[0.9375rem] leading-[1.55] text-muted">
            No lessons recorded for {channel?.name ?? "this channel"} yet. Approve, reject or comment on ideas and what
            you decide is kept here, dated and sourced.
          </p>
        ) : (
          lessons.map(([k, label]) => (
            <div key={k} className="flex flex-col gap-2">
              <span className="folio">{label}</span>
              <Ledger label={label}>
                {(latest[k] ?? []).slice(0, 5).map((r, i) => (
                  <LedgerRow
                    key={`${k}-${i}`}
                    title={r.line ?? r.subject ?? "Untitled record"}
                    detail={[r.provenance, relativeTime(r.observed_at)].filter(Boolean).join(" · ") || undefined}
                  />
                ))}
              </Ledger>
            </div>
          ))
        )}
      </Block>
    </>
  );

  const side = (
    <>
      <Block index="Not measured" title="Audience performance" aside={<Status kind="planned">Planned</Status>}>
        <Unavailable>
          Views, click-through rate and retention are not available. Clipdesk does not read your private YouTube
          analytics, so it shows nothing here instead of a guess.
        </Unavailable>
        <Unavailable>
          Successful formats are not available either: without audience numbers, no format can honestly be called a
          winner.
        </Unavailable>
      </Block>

      <Block index="Brain’s suggestions" title="Guidance it applies" aside={<Status kind="preview">Not measured</Status>}>
        <p className="text-[0.8125rem] leading-[1.5] text-muted">
          These are the Brain’s working principles, from published platform guidance. They are predictions about what
          tends to work, not results from your channel.
        </p>
        {playbookError ? (
          <InlineError message={playbookError} onRetry={() => void loadPlaybook()} />
        ) : principles === null ? (
          <div role="status" aria-busy="true" aria-label="Loading guidance">
            <Skeleton className="h-24" />
          </div>
        ) : principles.length === 0 ? (
          <Unavailable>No guidance is published on this server.</Unavailable>
        ) : (
          <Ledger label="Principles the Brain applies">
            {principles.slice(0, 5).map((p) => (
              <LedgerRow
                key={p.id}
                title={p.principle}
                detail={
                  p.sources[0] ? (
                    <a
                      href={p.sources[0].url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="underline decoration-border underline-offset-4 hover:decoration-text"
                    >
                      {p.sources[0].title}
                    </a>
                  ) : undefined
                }
              />
            ))}
          </Ledger>
        )}
      </Block>
    </>
  );

  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="Analytics"
        title={
          <>
            What your work has <span className="app-serif">actually</span> shown
          </>
        }
        lede="Only what was observed: what you made and what you decided. Anything the Brain predicts is labelled as a prediction."
      />
      <Split main={main} side={side} />
    </div>
  );
}
