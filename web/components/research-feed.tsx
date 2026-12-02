"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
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
import { Badge, Button, Card, Notice, Select, Skeleton, Tabs, useToast } from "./ui";
import { Section, WorkHeader } from "./work";

const PAGE = 30;
const RUN_CHANNELS = 8; // channels whose runs are listed when no channel is selected
const RUNS_PER_CHANNEL = 3;

function channelLabel(c: Channel): string {
  return c.display_name || c.handle || c.channel_ref || "Channel";
}

function statusLabel(s: string): string {
  return s.replace(/_/g, " ");
}

function statusTone(s: string): "muted" | "accent" | "success" | "danger" | "needs" {
  if (s === "approved" || s === "ready_to_publish" || s === "recorded") return "success";
  if (s === "rejected") return "danger";
  if (s === "needs_fact_check") return "needs";
  if (s === "ready_to_review") return "accent";
  return "muted";
}

export function IdeaRow({ idea, showChannel = true }: { idea: IdeaSummary; showChannel?: boolean }) {
  const meta = [
    showChannel ? idea.channel_name : null,
    ago(idea.created_at),
    idea.evidence_count != null ? `${idea.evidence_count} sources` : null,
    idea.script_state === "ready" ? "script ready" : idea.script_state === "generating" ? "writing script" : null,
  ].filter(Boolean);
  return (
    <li className="flex items-start justify-between gap-3 border-b border-border py-2.5 last:border-0">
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
        <Badge tone={statusTone(idea.display_status)}>{statusLabel(idea.display_status || idea.status)}</Badge>
      </div>
    </li>
  );
}

type RunGroup = { channel: Channel; runs: ChannelResearchRun[]; error: string | null };

export function ResearchFeed({ initialChannel = "" }: { initialChannel?: string }) {
  const toast = useToast();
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
    } catch (e) {
      setItems([]);
      setNextBefore(null);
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

  const loadRuns = useCallback(async () => {
    if (runChannels.length === 0) {
      setGroups([]);
      return;
    }
    setRunsLoading(true);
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
    setGroups(result);
    setRunsLoading(false);
  }, [runChannels]);

  useEffect(() => {
    void loadRuns();
  }, [loadRuns]);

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
            <Card>
              <p className="text-sm text-muted">
                {filter === "latest" || filter === "all"
                  ? "No ideas yet. Run research for a channel to get the first ones."
                  : `No ideas match "${IDEA_FILTERS.find((f) => f.id === filter)?.label}".`}
              </p>
            </Card>
          ) : (
            <Card>
              <ul className="flex flex-col">
                {items.map((idea) => (
                  <IdeaRow key={idea.id} idea={idea} showChannel={!channelId} />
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

        <aside className="flex min-w-0 flex-col gap-3 lg:w-96 lg:shrink-0">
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
                            className="flex items-center justify-between gap-2 border-b border-border py-1.5 text-xs last:border-0"
                          >
                            <span className="min-w-0 truncate text-muted">
                              {[
                                run.interest_label,
                                run.status === "running" || run.status === "queued" ? run.stage : null,
                                run.ideas_count != null ? `${run.ideas_count} ideas` : null,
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
                                    : "muted"
                              }
                            >
                              {statusLabel(run.status)}
                            </Badge>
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
