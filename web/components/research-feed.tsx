"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type Channel } from "@/lib/api";
import {
  IDEA_FILTERS,
  ago,
  errorMessage,
  researchApi,
  type ChannelResearchRun,
  type IdeaFilter,
  type IdeaSummary,
} from "@/lib/research-api";
import { mergeIdeas } from "@/lib/dashboard-api";
import { LIVE_POLL_MS, ideaChip, isActiveRun, runOutcome, runSourcesOf } from "@/lib/research-live";
import { SourcesSummary } from "./dashboard-sections";
import { Badge, Button, Card, Notice, Select, Skeleton, Tabs, useToast } from "./ui";
import { Section, WorkHeader } from "./work";
import { RunControls } from "./run-controls";
import { BrainCanvas } from "./landing/brain-canvas";
import { useThemeTone } from "./theme";

const PAGE = 30;
const RUN_CHANNELS = 8; // channels whose runs are listed when no channel is selected
const RUNS_PER_CHANNEL = 3;

function channelLabel(c: Channel): string {
  return c.display_name || c.handle || c.channel_ref || "Channel";
}

function statusLabel(s: string): string {
  return s.replace(/_/g, " ");
}

export function IdeaRow({
  idea,
  showChannel = true,
  onRetry,
  retrying = false,
  actionHref,
  actionLabel = "Start production",
  onAction,
  actionBusy,
  index = 0,
}: {
  idea: IdeaSummary;
  showChannel?: boolean;
  /** Re-run a failed script through the existing regenerate route. */
  onRetry?: (idea: IdeaSummary) => void;
  retrying?: boolean;
  /** Optional contextual action (e.g. open the production workspace). */
  actionHref?: string;
  actionLabel?: string;
  /** Optional button action (e.g. create the production project, then navigate). */
  onAction?: (idea: IdeaSummary) => void;
  actionBusy?: boolean;
  index?: number;
}) {
  const meta = [
    showChannel ? idea.channel_name : null,
    ago(idea.created_at),
    idea.evidence_count != null ? `${idea.evidence_count} sources` : null,
    idea.script_state === "ready" ? "script ready" : null,
  ].filter(Boolean);
  const chip = ideaChip(idea);
  const open = idea.status !== "rejected" && idea.status !== "archived";
  const writing = idea.script_state === "generating";
  // "Complete script" / "Retry script" / "Rebuild": all the regenerate route.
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
    <li
      className="animate-pop flex items-start justify-between gap-3 border-b border-border py-2.5 last:border-0"
      style={{ animationDelay: `${Math.min(index, 6) * 55}ms` }}
    >
      <div className="min-w-0">
        <Link
          href={`/research/ideas/${idea.id}`}
          className="text-sm font-medium leading-snug hover:text-accent"
        >
          {idea.title || "Untitled idea"}
        </Link>
        {meta.length ? <p className="truncate text-xs text-muted">{meta.join(" · ")}</p> : null}
      </div>
      <div className="flex shrink-0 items-center gap-1.5">
        {idea.is_new ? <Badge tone="accent">New</Badge> : null}
        {chip ? (
          <Badge tone={chip.tone}>{chip.label}</Badge>
        ) : null}
        {scriptAction && onRetry ? (
          <button
            type="button"
            disabled={retrying || writing}
            onClick={() => onRetry(idea)}
            title={idea.script_state === "ready" ? "Write a new script version from the stored evidence" : "Write the complete script from the stored evidence"}
            className={`rounded px-2 py-0.5 text-xs hover:bg-surface-2 disabled:opacity-40 ${
              idea.script_state === "ready" ? "text-muted hover:text-text" : "text-accent"
            }`}
          >
            {retrying ? "Starting…" : scriptAction}
            <span className="sr-only"> for {idea.title}</span>
          </button>
        ) : null}
        {onAction ? (
          <button
            type="button"
            disabled={actionBusy}
            onClick={() => onAction(idea)}
            className="rounded px-2 py-0.5 text-xs text-accent hover:bg-surface-2 disabled:opacity-40"
          >
            {actionBusy ? "Starting…" : actionLabel}
          </button>
        ) : actionHref ? (
          <Link
            href={actionHref}
            className="rounded px-2 py-0.5 text-xs text-accent hover:bg-surface-2"
          >
            {actionLabel}
          </Link>
        ) : null}
      </div>
    </li>
  );
}

type RunGroup = { channel: Channel; runs: ChannelResearchRun[]; error: string | null };

export function ResearchFeed({ initialChannel = "" }: { initialChannel?: string }) {
  const toast = useToast();
  const tone = useThemeTone();
  const [channels, setChannels] = useState<Channel[] | null>(null);
  const [channelsError, setChannelsError] = useState<string | null>(null);
  const [channelId, setChannelId] = useState(initialChannel);
  const [filter, setFilter] = useState<IdeaFilter>("latest");

  const [items, setItems] = useState<IdeaSummary[]>([]);
  const [nextBefore, setNextBefore] = useState<string | null>(null);
  const [feedLoading, setFeedLoading] = useState(true);
  const [feedError, setFeedError] = useState<string | null>(null);
  const [moreLoading, setMoreLoading] = useState(false);

  const [topPick, setTopPick] = useState<IdeaSummary | null>(null);

  const [groups, setGroups] = useState<RunGroup[]>([]);
  const [runsLoading, setRunsLoading] = useState(false);
  const [starting, setStarting] = useState<string | null>(null);
  const [retrying, setRetrying] = useState<string | null>(null);
  // Live-merge bookkeeping: ideas already listed, runs seen in flight.
  const knownIdeas = useRef<Set<string> | null>(null);
  const liveRuns = useRef<Set<string>>(new Set());

  useEffect(() => {
    api
      .channels()
      .then((r) => setChannels(r.items))
      .catch((e) => {
        setChannels([]);
        setChannelsError(errorMessage(e, "Could not load your channels"));
      });
  }, []);

  const loadFeed = useCallback(async () => {
    setFeedLoading(true);
    setFeedError(null);
    try {
      const r = await researchApi.feed({ channelId: channelId || undefined, filter, limit: PAGE });
      setItems(r.items ?? []);
      setNextBefore(r.next_before ?? null);
      knownIdeas.current = new Set((r.items ?? []).map((i) => i.id));
    } catch (e) {
      setItems([]);
      setNextBefore(null);
      knownIdeas.current = null;
      setFeedError(errorMessage(e, "Could not load ideas"));
    } finally {
      setFeedLoading(false);
    }
  }, [channelId, filter]);

  useEffect(() => {
    void loadFeed();
  }, [loadFeed]);

  // The single strongest recommendation stays visible whatever filter is on.
  useEffect(() => {
    let live = true;
    researchApi
      .feed({ channelId: channelId || undefined, filter: "recommended", limit: 1 })
      .then((r) => {
        if (live) setTopPick(r.items?.find((i) => i.recommended) ?? r.items?.[0] ?? null);
      })
      .catch(() => {
        if (live) setTopPick(null);
      });
    return () => {
      live = false;
    };
  }, [channelId]);

  const runChannels = useMemo(() => {
    if (!channels) return [];
    if (channelId) return channels.filter((c) => c.id === channelId);
    return channels.slice(0, RUN_CHANNELS);
  }, [channels, channelId]);

  const loadRuns = useCallback(async (quiet = false) => {
    if (runChannels.length === 0) {
      setGroups([]);
      return;
    }
    if (!quiet) setRunsLoading(true);
    const result = await Promise.all(
      runChannels.map(async (channel): Promise<RunGroup> => {
        try {
          const r = await researchApi.channelRuns(channel.id);
          return { channel, runs: (r.runs ?? []).slice(0, RUNS_PER_CHANNEL), error: null };
        } catch (e) {
          return { channel, runs: [], error: errorMessage(e, "Could not load research runs") };
        }
      }),
    );
    // A run seen in flight that is now terminal just finished: say what it
    // produced, in the run's own words (ideas saved, or nothing new).
    for (const { channel, runs } of result) {
      for (const run of runs) {
        const id = run.id ?? run.run_id;
        if (!id) continue;
        if (isActiveRun(run.status)) liveRuns.current.add(id);
        else if (liveRuns.current.delete(id)) {
          const outcome = runOutcome(run);
          toast(`${channelLabel(channel)}: ${outcome.text}`, outcome.tone === "info" ? undefined : outcome.tone);
        }
      }
    }
    setGroups(result);
    setRunsLoading(false);
  }, [runChannels, toast]);

  useEffect(() => {
    void loadRuns();
  }, [loadRuns]);

  /** Re-read the first page and merge by id: rows update in place, new ones appear. */
  const mergeFeed = useCallback(async () => {
    if (knownIdeas.current === null) return;
    try {
      const r = await researchApi.feed({ channelId: channelId || undefined, filter, limit: PAGE });
      const known = knownIdeas.current;
      if (known === null) return;
      const incoming = r.items ?? [];
      const fresh = incoming.filter((i) => !known.has(i.id));
      for (const i of incoming) known.add(i.id);
      setItems((prev) => mergeIdeas(prev, incoming));
      if (filter === "latest" || filter === "all" || filter === "unread") {
        if (fresh.length > 3) toast(`${fresh.length} new ideas`, "success");
        else for (const i of [...fresh].reverse()) toast(`New idea: ${i.title}`, "success");
      }
    } catch {
      /* the next tick retries; the list stays as it is */
    }
  }, [channelId, filter, toast]);

  // Poll every ~5 s, but only while a listed channel has a run in flight.
  const anyActive = groups.some((g) => g.runs.some((r) => isActiveRun(r.status)));
  useEffect(() => {
    if (!anyActive) return;
    const timer = setInterval(() => {
      if (document.hidden) return;
      void loadRuns(true);
      void mergeFeed();
    }, LIVE_POLL_MS);
    return () => {
      clearInterval(timer);
      // The run that just finished may have saved its last idea after the
      // previous tick: one final merge.
      void mergeFeed();
    };
  }, [anyActive, loadRuns, mergeFeed]);

  async function retryScript(idea: IdeaSummary) {
    const rebuild = idea.script_state === "ready";
    if (rebuild && !window.confirm(`Rebuild “${idea.title}”? A new script version is written from the stored evidence; your title and hook edits are kept.`)) return;
    setRetrying(idea.id);
    try {
      await researchApi.retryScript(idea.id);
      toast(
        rebuild
          ? "Rebuilding on your computer — the new version appears in a few minutes"
          : "Writing the script on your computer — it appears here in about 2–4 minutes",
        "success",
      );
      await mergeFeed();
    } catch (e) {
      toast(errorMessage(e, "Script retry failed"), "danger");
    } finally {
      setRetrying(null);
    }
  }

  async function loadMore() {
    if (!nextBefore) return;
    setMoreLoading(true);
    try {
      const r = await researchApi.feed({
        channelId: channelId || undefined,
        filter,
        limit: PAGE,
        before: nextBefore,
      });
      for (const i of r.items ?? []) knownIdeas.current?.add(i.id);
      setItems((prev) => {
        const seen = new Set(prev.map((i) => i.id));
        return [...prev, ...(r.items ?? []).filter((i) => !seen.has(i.id))];
      });
      setNextBefore(r.next_before ?? null);
    } catch (e) {
      toast(errorMessage(e, "Could not load more ideas"), "danger");
    } finally {
      setMoreLoading(false);
    }
  }

  async function runResearch(channel: Channel) {
    setStarting(channel.id);
    try {
      const r = await researchApi.startResearch(channel.id);
      const started = r.runs?.filter((x) => !x.duplicate).length ?? 0;
      if (r.waiting_for_worker) {
        toast("Research queued. It starts when your local worker is online.", "success");
      } else if (started === 0 && (r.runs?.length ?? 0) > 0) {
        toast("Research is already running for this channel.", "success");
      } else if (started === 0) {
        toast("Nothing to research yet. Add an interest to this channel first.", "danger");
      } else {
        toast(`Research started for ${channelLabel(channel)}.`, "success");
      }
      void loadRuns();
    } catch (e) {
      toast(errorMessage(e, "Could not start research"), "danger");
    } finally {
      setStarting(null);
    }
  }

  const selected = channels?.find((c) => c.id === channelId) ?? null;

  return (
    <div className="flex flex-col gap-6">
      <WorkHeader
        eyebrow="Research"
        title="Ideas"
        actions={
          <>
            <Select
              aria-label="Channel"
              value={channelId}
              onChange={(e) => setChannelId(e.target.value)}
            >
              <option value="">All channels</option>
              {(channels ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {channelLabel(c)}
                </option>
              ))}
            </Select>
            {selected ? (
              <Button size="sm" disabled={starting === selected.id} onClick={() => runResearch(selected)}>
                {starting === selected.id ? "Starting…" : "Run research"}
              </Button>
            ) : null}
          </>
        }
      />

      {channelsError ? <Notice tone="warn">{channelsError}</Notice> : null}

      {topPick ? (
        <Link
          href={`/research/ideas/${topPick.id}`}
          className="flex items-center gap-3 rounded-md bg-surface-2 px-4 py-3 text-sm ring-surface transition hover:text-accent"
        >
          <span className="shrink-0 font-mono text-[10px] uppercase tracking-[0.2em] text-accent">
            Top pick
          </span>
          <span className="min-w-0 truncate font-medium">{topPick.title}</span>
          {topPick.channel_name ? (
            <span className="hidden shrink-0 text-xs text-muted sm:inline">{topPick.channel_name}</span>
          ) : null}
        </Link>
      ) : null}

      <div className="flex flex-col gap-6 lg:flex-row lg:items-start">
        <div className="flex min-w-0 flex-1 flex-col gap-3">
          <div className="overflow-x-auto">
            <Tabs tabs={IDEA_FILTERS} active={filter} onChange={(id) => setFilter(id as IdeaFilter)} />
          </div>
          {feedLoading ? (
            <div className="flex flex-col gap-2" role="status" aria-busy="true" aria-label="Loading ideas">
              {Array.from({ length: 5 }).map((_, i) => (
                <Skeleton key={i} className="h-12" />
              ))}
            </div>
          ) : feedError ? (
            <Notice tone="warn">
              {feedError}{" "}
              <button type="button" className="underline" onClick={() => void loadFeed()}>
                Retry
              </button>
            </Notice>
          ) : items.length === 0 ? (
            <Card className="flex flex-col items-center gap-4 px-6 py-12 text-center">
              <BrainCanvas variant="network" tone={tone} className="h-28 w-28" scale={0.5} scaleSmall={0.5} />
              <div className="flex flex-col gap-2">
                <h3 className="app-h3">
                  {filter === "latest" || filter === "all" ? "No ideas yet" : "Nothing matches this filter"}
                </h3>
                <p className="max-w-sm text-sm leading-relaxed text-muted">
                  {filter === "latest" || filter === "all"
                    ? "Run research for a channel and the ideas appear here as each one is ready."
                    : `No ideas match "${IDEA_FILTERS.find((f) => f.id === filter)?.label}".`}
                </p>
              </div>
              {selected ? (
                <Button size="sm" disabled={starting === selected.id} onClick={() => runResearch(selected)}>
                  {starting === selected.id ? "Starting…" : "Run research"}
                </Button>
              ) : (
                <Link href="/channels/new">
                  <Button size="sm" variant="outline">New channel</Button>
                </Link>
              )}
            </Card>
          ) : (
            <Card>
              <ul className="flex flex-col">
                {items.map((idea, i) => (
                  <IdeaRow
                    key={idea.id}
                    idea={idea}
                    index={i}
                    showChannel={!channelId}
                    onRetry={retryScript}
                    retrying={retrying === idea.id}
                  />
                ))}
              </ul>
              {nextBefore ? (
                <div className="pt-3">
                  <Button variant="outline" size="sm" disabled={moreLoading} onClick={loadMore}>
                    {moreLoading ? "Loading…" : "Load more"}
                  </Button>
                </div>
              ) : null}
            </Card>
          )}
        </div>

        <aside aria-label="Research runs" className="flex min-w-0 flex-col gap-3 lg:w-96 lg:shrink-0">
          <Section title="Research runs">
            {channels === null || (runsLoading && groups.length === 0) ? (
              <Skeleton className="h-24" />
            ) : channels.length === 0 ? (
              <Card>
                <p className="text-sm text-muted">
                  Add a channel to start researching.{" "}
                  <Link href="/channels/new" className="text-accent hover:underline">
                    New channel
                  </Link>
                </p>
              </Card>
            ) : (
              <Card className="flex flex-col gap-4">
                {groups.map(({ channel, runs, error }) => (
                  <div key={channel.id} className="flex flex-col gap-1">
                    <div className="flex items-center justify-between gap-2">
                      <Link
                        href={`/channels/${channel.id}`}
                        className="min-w-0 truncate text-sm font-medium hover:text-accent"
                      >
                        {channelLabel(channel)}
                      </Link>
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={starting === channel.id}
                        onClick={() => runResearch(channel)}
                      >
                        {starting === channel.id ? "Starting…" : "Run research"}
                      </Button>
                    </div>
                    {error ? (
                      <p className="text-xs text-danger">{error}</p>
                    ) : runs.length === 0 ? (
                      <p className="text-xs text-muted">No research runs yet.</p>
                    ) : (
                      <ul className="flex flex-col">
                        {runs.map((run, i) => (
                          <li
                            key={run.id ?? run.run_id ?? i}
                            className="flex flex-col gap-1 border-b border-border py-1.5 text-xs last:border-0"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="min-w-0 truncate text-muted">
                                {[
                                  run.interest_label,
                                  isActiveRun(run.status) ? run.stage : null,
                                  run.ideas_count != null ? `${run.ideas_count} ideas` : null,
                                  !isActiveRun(run.status) && run.result?.no_new_opportunities === true
                                    ? "no new qualified ideas"
                                    : null,
                                  !isActiveRun(run.status) && (run.result?.recovery_pending ?? 0) > 0
                                    ? `${run.result?.recovery_pending} held for recovery`
                                    : null,
                                  ago(run.created_at),
                                ]
                                  .filter(Boolean)
                                  .join(" · ") || "Research run"}
                                {run.status === "failed" && run.error ? ` · ${run.error}` : ""}
                              </span>
                              <Badge
                                tone={
                                  run.status === "failed"
                                    ? "danger"
                                    : run.status === "running"
                                      ? "accent"
                                      : run.status === "waiting"
                                        ? "needs"
                                        : "muted"
                                }
                              >
                                {run.status === "waiting" ? "waiting for your computer" : statusLabel(run.status)}
                              </Badge>
                            </div>
                            <SourcesSummary sources={runSourcesOf(run as unknown as Record<string, unknown>)} />
                            {run.id ?? run.run_id ? (
                              <RunControls
                                runId={(run.id ?? run.run_id) as string}
                                status={run.status}
                                label={run.interest_label || channelLabel(channel)}
                                onChanged={() => void loadRuns(true)}
                              />
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                ))}
                {!channelId && channels.length > RUN_CHANNELS ? (
                  <p className="text-xs text-muted">
                    Showing {RUN_CHANNELS} of {channels.length} channels. Pick a channel above to see its runs.
                  </p>
                ) : null}
              </Card>
            )}
          </Section>
        </aside>
      </div>
    </div>
  );
}
