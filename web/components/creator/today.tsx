"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, type Today as TodayResponse } from "@/lib/api";
import { executionApi, type TodayPick } from "@/lib/execution-api";
import {
  dashboardApi,
  dashboardRequest,
  effectiveStatus,
  humanize,
  liveJobId,
  relativeTime,
  type DashboardData,
} from "@/lib/dashboard-api";
import { deliveredItems } from "@/components/chrome/remote-model";
import type { StoredCandidate } from "@/lib/types";
import { recoveryApi } from "@/lib/admin-command-api";
import { ago, researchApi, type BoardCard, type IdeaSummary } from "@/lib/research-api";
import { useActivityControl, useActivityFeed } from "@/components/activity-provider";
import { AttentionSection, InlineError, Welcome } from "@/components/dashboard-sections";
import { useChromeStats } from "@/components/chrome/state";
import { Icon } from "@/components/icons";
import { Block, Go, Ledger, LedgerRow } from "@/components/dash/kit";
import { Lit, LiveWork, actionButton, type WorkRow } from "@/components/dash/brain-now";
import { BrainPresence } from "@/components/brain/presence";
import { DailyPick } from "./daily-pick";
import { FirstVideoCard } from "./first-video";
import { Columns, Rail, Workbench } from "@/components/layout/page";
import { BrainCanvas } from "@/components/landing/brain-canvas";
import { useThemeTone } from "@/components/theme";
import { Button, Skeleton, useToast } from "@/components/ui";
import {
  FactList,
  ReadinessBadge,
  QualityLabel,
  RejectDialog,
  evidenceLine,
  ideaFacts,
  isOpen,
  useChannelChoice,
  useIdeaActions,
  useIdeaDetail,
  type IdeaActionName,
  type IdeaActions,
} from "./idea-parts";

/**
 * The creator's desk at `/`. It answers, in this order and in words: what is
 * the state right now, what is the Brain doing (with its live output), what
 * did it write that did not qualify, and what should I create next.
 *
 * The shell's activity feed already polls; this page reads the full dashboard
 * once and again whenever that feed reports a change.
 */

const sentenceCase = (t: string) => (t ? t.charAt(0).toUpperCase() + t.slice(1) : t);
const time = (i: Pick<IdeaSummary, "created_at">) => (i.created_at ? Date.parse(i.created_at) || 0 : 0);

/** Finished videos first, then writing, then qualified ideas — never idea inventory. */
function scriptTier(i: IdeaSummary): number {
  if (i.has_script && i.script_state === "ready") return 3;
  if (i.script_state === "generating") return 2;
  if (i.recommended) return 1;
  return 0;
}

function rank(ideas: IdeaSummary[]): IdeaSummary[] {
  return [...ideas].sort(
    (a, b) =>
      scriptTier(b) - scriptTier(a) ||
      (b.score ?? -Infinity) - (a.score ?? -Infinity) ||
      time(b) - time(a),
  );
}

function greeting(name: string | null, hour: number | null): string {
  const first = (name ?? "").trim().split(/\s+/)[0];
  const part = hour == null ? "Hello" : hour < 5 ? "Still up" : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  return first ? `${part}, ${first}` : part;
}

function describe(e: unknown): string {
  if (e instanceof ApiError && e.status === 404) return "Today is not available on this server yet (404).";
  return `Today did not load${e instanceof Error && e.message ? `: ${e.message}` : "."}`;
}

/**
 * The idle desk: when nothing is running, the page still says what can be done
 * right now. Only real records — a script that exists, an idea that is open, or
 * the next action the server itself derived.
 */
function IdleDesk({
  ideas,
  board,
  excludeId,
  next,
}: {
  ideas: IdeaSummary[];
  board?: BoardCard[];
  excludeId?: string | null;
  next: { label: string; href: string } | null;
}) {
  const ready = ideas.filter((i) => isOpen(i) && i.has_script && i.script_state === "ready").slice(0, 3);
  const leads = ideas.filter((i) => isOpen(i) && !i.recommended && i.id !== excludeId).slice(0, 3);
  const making = (board ?? [])
    .filter((c) => c.lane !== "done" && ["preparing", "editing", "review_required", "changes_requested"].includes(String(c.production_status)))
    .slice(0, 3);
  if (!ready.length && !leads.length && !next) return null;
  return (
    <div className="grid items-start gap-8 lg:grid-cols-2">
      {ready.length > 0 ? (
        <Block index="Narration ready" title="Scripts you can read aloud" aside={<Link href="/scripts">All scripts</Link>}>
          <Ledger label="Narration ready">
            {ready.map((i) => (
              <LedgerRow
                key={i.id}
                href={`/research/ideas/${i.id}?tab=script`}
                title={i.title}
                detail={`${evidenceLine(i)} · ${ago(i.created_at)}`}
                actions={<Go href={`/research/ideas/${i.id}?tab=script`}>Read complete script</Go>}
              />
            ))}
          </Ledger>
        </Block>
      ) : null}

      {making.length > 0 ? (
        <Block index="In production" title="Packages being prepared" aside={<Link href="/production">Production board</Link>}>
          <Ledger label="Preparing">
            {making.map((c) => (
              <LedgerRow
                key={c.id}
                href={c.project_only ? (c.project ? `/production/${c.project.id}` : "/production") : `/research/ideas/${c.id}`}
                title={c.title}
                detail={c.blockers.length ? c.blockers.join(", ") : String(c.production_status ?? "").replace(/_/g, " ")}
                lead={<ReadinessBadge idea={c} />}
                actions={
                  c.action.kind === "link" && c.action.href ? (
                    <Go href={c.action.href}>{c.action.label}</Go>
                  ) : (
                    <span className="text-[0.8125rem] text-muted">{c.action.label}</span>
                  )
                }
              />
            ))}
          </Ledger>
        </Block>
      ) : null}

      {leads.length > 0 ? (
        <Block index="Worth a second look" title="Ideas that have not passed the critic yet" aside={<span>{leads.length} open</span>}>
          <Ledger label="Exploratory ideas">
            {leads.map((i) => (
              <LedgerRow
                key={i.id}
                href={`/research/ideas/${i.id}`}
                title={i.title}
                detail={`${evidenceLine(i)} · ${ago(i.created_at)}`}
                actions={<Go href={`/research/ideas/${i.id}`}>Open idea</Go>}
              />
            ))}
          </Ledger>
          <p className="-mt-2 text-[0.8125rem] leading-[1.5] text-muted">
            These are leads, not recommendations. Research one deeper, or say why it misses and the next round learns.
          </p>
        </Block>
      ) : null}

      {ready.length || leads.length ? null : (
        <Block index="Suggested next" title="What to do right now">
          {next ? (
            <Link href={next.href} className="inline-flex items-center gap-2 text-sm font-medium text-accent">
              {next.label} <Icon name="arrow" size={13} />
            </Link>
          ) : null}
        </Block>
      )}
    </div>
  );
}

export function CreatorToday({ displayName }: { displayName: string | null }) {
  const toast = useToast();
  const router = useRouter();
  const tone = useThemeTone();
  const feed = useActivityFeed();
  const control = useActivityControl();
  const chrome = useChromeStats();

  const [data, setData] = useState<DashboardData | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [ideas, setIdeas] = useState<IdeaSummary[] | null>(null);
  const [ideasError, setIdeasError] = useState<string | null>(null);
  const [board, setBoard] = useState<BoardCard[] | null>(null);
  const [dismissed, setDismissed] = useState<Set<string>>(new Set());
  const [rejecting, setRejecting] = useState<IdeaSummary | null>(null);
  const [starting, setStarting] = useState(false);
  const [boardBusy, setBoardBusy] = useState<string | null>(null);
  // What the model wrote that never became an idea: shown so the work is visible.
  const [concepts, setConcepts] = useState<StoredCandidate[] | null>(null);
  const [waitingConcepts, setWaitingConcepts] = useState(0);
  const [recovering, setRecovering] = useState(false);
  // Rendered on the client only, so the server and the browser agree.
  const [hour, setHour] = useState<number | null>(null);
  useEffect(() => setHour(new Date().getHours()), []);
  // The daily execution pick: one filmable video, its format and first action.
  const [today, setToday] = useState<TodayPick | null>(null);
  // An unfinished recording leads. The creator can still ask for another idea.
  const [showAnother, setShowAnother] = useState(false);

  const channels = useMemo(() => data?.channels ?? [], [data]);
  const fallback = useMemo(
    () => (channels.find((c) => c.ideas_total > 0) ?? channels[0])?.id ?? null,
    [channels],
  );
  const [channelId] = useChannelChoice(channels, fallback);
  const channel = channels.find((c) => c.id === channelId) ?? null;

  const loadData = useCallback(async () => {
    try {
      setData(await dashboardApi.dashboard());
      setLoadError(null);
    } catch (e) {
      setLoadError(describe(e));
    }
    researchApi
      .productionBoard()
      .then((b) => setBoard(b.cards))
      .catch(() => setBoard((prev) => prev ?? []));
  }, []);

  const loadIdeas = useCallback(async (id: string) => {
    try {
      const res = await researchApi.feed({ channelId: id, filter: "latest", limit: 30 });
      setIdeas(res.items);
      setIdeasError(null);
    } catch (e) {
      setIdeasError(e instanceof Error ? e.message : "unavailable");
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    setIdeas(null);
    setConcepts(null);
    setToday(null);
    if (!channelId) return;
    executionApi
      .today(channelId)
      .then(setToday)
      .catch(() => setToday(null));
    void loadIdeas(channelId);
    api
      .storedCandidates(channelId, "concept")
      .then((r) => setConcepts(r.items))
      .catch(() => setConcepts([]));
    recoveryApi
      .status(channelId)
      .then((r) => setWaitingConcepts(r.waiting))
      .catch(() => setWaitingConcepts(0));
  }, [channelId, loadIdeas]);

  // The shell's feed is the poller. When it reports different work or
  // different ideas, re-read once; nothing is polled twice.
  const signature = feed?.snap
    ? `${feed.snap.active.length}|${feed.snap.ideas.map((i) => `${i.id}:${i.display_status}`).join(",")}|${feed.snap.actions.length}`
    : null;
  const seen = useRef<string | null>(null);
  useEffect(() => {
    if (signature == null) return;
    if (seen.current != null && seen.current !== signature) {
      void loadData();
      if (channelId) void loadIdeas(channelId);
    }
    seen.current = signature;
  }, [signature, loadData, loadIdeas, channelId]);

  const refresh = useCallback(() => {
    void loadData();
    if (channelId) void loadIdeas(channelId);
    control?.refresh({ full: true });
  }, [loadData, loadIdeas, channelId, control]);

  const onChanged = useCallback(
    (id: string, action: IdeaActionName) => {
      if (action === "reject") setDismissed((prev) => new Set(prev).add(id));
      refresh();
    },
    [refresh],
  );
  const actions = useIdeaActions(onChanged);

  const ranked = useMemo(
    () => rank((ideas ?? []).filter((i) => isOpen(i) && !dismissed.has(i.id))),
    [ideas, dismissed],
  );
  const hero = ranked[0] ?? null;
  const others = ranked.slice(1, 3);
  const delivered = useMemo(
    () => deliveredItems(data?.recent ?? [], ranked as unknown as Parameters<typeof deliveredItems>[1]),
    [data, ranked],
  );

  const startResearch = async () => {
    if (!channel) return;
    setStarting(true);
    try {
      const res = await dashboardApi.startResearch(channel.id);
      const started = res.runs.filter((r) => !r.duplicate).length;
      if (res.waiting_for_worker) toast(`Research queued for ${channel.name}. It starts when your computer is online.`);
      else if (res.runs.length > 0 && started === 0) toast(`Research is already running for ${channel.name}`);
      else toast(`Research started for ${channel.name}`, "success");
      control?.refresh({ full: true });
    } catch (e) {
      toast(e instanceof Error ? `Research did not start: ${e.message}` : "Research did not start", "danger");
    } finally {
      setStarting(false);
    }
  };

  const runBoard = async (card: BoardCard) => {
    setBoardBusy(card.id);
    try {
      if (card.action.kind === "start") {
        const project = await api.createProjectFromIdea(card.id);
        router.push(`/production/${project.id}`);
        return;
      }
      await researchApi.retryScript(card.id);
      toast("Writing the script. This row updates when it is ready.", "success");
      refresh();
    } catch (e) {
      toast(e instanceof Error ? `Could not ${card.action.label.toLowerCase()}: ${e.message}` : "Action failed", "danger");
    } finally {
      setBoardBusy(null);
    }
  };

  const working = (feed?.snap?.active.length ?? data?.active.length ?? 0) > 0;
  const channelRunning = (channel?.active_runs ?? 0) > 0;
  const firstRun =
    !!data && channels.length === 0 && data.ideas.length === 0 && data.recent.length === 0;
  const upNext = (board ?? [])
    .filter((c) => c.id !== hero?.id && c.lane !== "done" && (!channelId || !c.channel_id || c.channel_id === channelId))
    .slice(0, 3);
  const stoppedRuns = (data?.recent ?? []).some((r) => r.resume);
  const needsYou = (data?.actions.length ?? 0) > 0 || stoppedRuns;
  // An unfinished recording beats generating another idea: finishing is the
  // point of the product now.
  const unfinished = (board ?? []).find(
    (c) => c.lane === "ready" || c.lane === "editing",
  );
  // Completion dominates: while a recording is unfinished, the recommendation
  // is hidden unless the creator explicitly asks for another idea.
  const completionFirst = Boolean(unfinished && !unfinished.project_only) && !showAnother;

  const recoverConcepts = async () => {
    if (!channelId) return;
    setRecovering(true);
    try {
      const res = await recoveryApi.recover(channelId, true);
      toast(
        res.created > 0
          ? `${res.created} exploratory idea${res.created === 1 ? "" : "s"} added to your desk`
          : res.near_duplicates + res.already_ideas > 0
            ? "Those concepts were already on your desk"
            : "Nothing usable was found in the stored concepts",
        res.created > 0 ? "success" : undefined,
      );
      setWaitingConcepts((await recoveryApi.status(channelId)).waiting);
      refresh();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not bring the concepts in", "danger");
    } finally {
      setRecovering(false);
    }
  };

  const active = feed?.snap?.active ?? data?.active ?? [];
  const running = active.filter((x) => effectiveStatus(x) === "running");
  const waiting = active.filter((x) => effectiveStatus(x) === "waiting_for_worker");
  const blockers = (data?.actions ?? []).filter((x) => x.severity === "blocker");
  const lastRun = (data?.recent ?? []).find((r) => r.kind.includes("research") || r.resume) ?? data?.recent?.[0] ?? null;
  const unpaired = data?.worker?.paired === false;

  const act = async (label: string, target: { method: string; path: string } | null) => {
    if (!target) return;
    if (label === "Stop" && !window.confirm("Stop this? What it has already saved is kept.")) return;
    try {
      await dashboardRequest(target.method, target.path, {});
      toast(label === "Stop" ? "Stopping" : label === "Pause" ? "Pausing at the next safe point" : "Resumed", "success");
      control?.refresh({ full: true });
    } catch (e) {
      toast(e instanceof Error ? e.message : `Could not ${label.toLowerCase()}`, "danger");
    }
  };

  const rows: WorkRow[] = active.map((x) => {
    const st = effectiveStatus(x);
    return {
      id: x.id,
      title: x.label,
      where: x.channel_name,
      status: st === "waiting_for_worker" ? "waiting" : st,
      doing: sentenceCase(x.detail || x.child?.label || (x.stage ? x.stage.replace(/_/g, " ") : st === "running" ? "Working" : "Waiting its turn")),
      progress: x.progress ? { done: x.progress.done, total: x.progress.total } : null,
      startedAt: x.started_at,
      model: x.model ?? x.child?.model ?? null,
      jobId: liveJobId(x),
      reason: st === "waiting_for_worker" ? x.reason || "Waiting for your computer to come online." : st === "queued" && x.queue_ahead ? `${x.queue_ahead} ahead of it in the queue.` : null,
      actions: (
        <>
          {x.pause ? (
            <Button size="sm" variant="ghost" onClick={() => void act("Pause", x.pause)}>
              Pause
            </Button>
          ) : null}
          {x.resume ? (
            <Button size="sm" variant="secondary" onClick={() => void act("Resume", x.resume)}>
              Resume
            </Button>
          ) : null}
          {x.cancel ? (
            <Button size="sm" variant="danger" onClick={() => void act("Stop", x.cancel)}>
              Stop
            </Button>
          ) : null}
        </>
      ),
    };
  });

  // The desk answers one question: what should I do right now? Real creative
  // work leads; the worker connection is a fact, not the headline.
  const state: { sentence: React.ReactNode; sub?: React.ReactNode; action?: React.ReactNode } = !data
    ? { sentence: "Checking on the Brain" }
    : firstRun
      ? { sentence: <>Give the Brain a <Lit>channel</Lit></>, sub: "It researches, invents ideas and writes scripts for one channel at a time." }
      : unfinished && !unfinished.project_only
        ? {
            sentence: <>Finish the video you <Lit>started</Lit></>,
            sub: unfinished.title,
            action: (
              <>
                <Link href={`/record/${unfinished.id}`} className={actionButton}>
                  Continue recording
                </Link>
                <button
                  type="button"
                  className="text-[0.9375rem] font-medium text-muted underline underline-offset-4 hover:text-text"
                  onClick={() => setShowAnother(true)}
                >
                  Not this one? Show another idea
                </button>
              </>
            ),
          }
      : today?.pick
        ? {
            // The recommendation card below owns the one primary action; the
            // header states the objective instead of competing with it.
            sentence: <>Make your <Lit>next video</Lit></>,
            sub: today.pick.title,
          }
      : hero && hero.has_script && hero.script_state === "ready"
        ? hero.display_status === "needs_fact_check"
          ? {
              sentence: <>A script is written — <Lit>claims</Lit> to check</>,
              sub: hero.title,
              action: (
                <Link href={`/research/ideas/${hero.id}?tab=facts`} className={actionButton}>
                  Review the claims
                </Link>
              ),
            }
          : {
              sentence: <>A video is <Lit>ready</Lit> to film</>,
              sub: hero.title,
              action: (
                <Link href={`/research/ideas/${hero.id}?tab=script`} className={actionButton}>
                  Read complete script
                </Link>
              ),
            }
        : hero && hero.script_state === "generating"
          ? {
              sentence: <>The Brain is <Lit>writing</Lit> your video</>,
              sub: hero.title,
              action: (
                <Link href={`/research/ideas/${hero.id}?tab=script`} className={actionButton}>
                  Watch it write
                </Link>
              ),
            }
          : running.length > 0
            ? {
                sentence: <>The Brain is <Lit>working</Lit></>,
                sub: `${running[0].label}${running[0].channel_name ? ` for ${running[0].channel_name}` : ""}. ${rows.find((r) => r.id === running[0].id)?.doing ?? ""}`,
                action: (
                  <a href="#now" className={actionButton}>
                    Watch it
                  </a>
                ),
              }
            : blockers.length > 0
              ? {
                  sentence: <><Lit>{blockers.length}</Lit> {blockers.length === 1 ? "thing is" : "things are"} blocked</>,
                  sub: blockers[0].title,
                  action: (
                    <a href="#needs" className={actionButton}>
                      See what to fix
                    </a>
                  ),
                }
              : hero
                ? {
                    sentence: <>A concept is waiting for its <Lit>script</Lit></>,
                    sub: hero.title,
                    action: (
                      <Link href="/scripts" className={actionButton}>
                        Open Scripts
                      </Link>
                    ),
                  }
                : waiting.length > 0
                  ? {
                      sentence: <>Work is <Lit>waiting</Lit> for your computer</>,
                      sub: "It is paired but not answering. Start the worker and the queue moves.",
                      action: (
                        <Link href="/settings/devices" className={actionButton}>
                          Check your computer
                        </Link>
                      ),
                    }
                  : unpaired
                    ? {
                        sentence: <>Your computer is <Lit>not connected</Lit></>,
                        sub: "Research and scripts run on your own machine. Until it is paired and online, work only queues.",
                        action: (
                          <Link href="/settings/devices" className={actionButton}>
                            Connect your computer
                          </Link>
                        ),
                      }
                    : {
                        sentence: <>Nothing is <Lit>running</Lit></>,
                        sub: channel
                          ? `No finished video for ${channel.name} yet. Research selects one and writes the script automatically.`
                          : "Research selects one video and writes the script automatically.",
                        action: channel ? (
                          <button type="button" className={actionButton} disabled={starting} onClick={() => void startResearch()}>
                            {starting ? "Starting…" : "Run research"}
                          </button>
                        ) : null,
                      };

  return (
    <Workbench mode="dashboard">
      <header className="flex flex-wrap items-end justify-between gap-x-10 gap-y-6 lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(0,20rem)]">
        {/* The header reserves a fixed desktop height and a fixed right-hand
            track, so neither the state sentence nor the web font swapping in
            can change the header's height or wrap the Brain card (CLS). On a
            phone it wraps, so it keeps a minimum instead of a fixed box. */}
        <div className="flex min-h-[15rem] min-w-0 flex-col gap-4 lg:h-[16.5rem] lg:min-h-0">
          <p className="folio">
            {greeting(displayName, hour)} · {channel?.name ?? "No channel"}
          </p>
          <h1 className="app-h1 max-w-[22ch]">{state.sentence}</h1>
          {state.sub ? (
            <p className="max-w-[56ch] text-[0.9375rem] leading-[1.55] text-muted">{state.sub}</p>
          ) : null}
          {state.action ? <div className="flex flex-wrap items-center gap-3">{state.action}</div> : null}
        </div>
        <BrainPresence
          variant="compact"
          className="min-w-[17rem] rounded-[20px] border border-border bg-surface px-5 py-4"
        />
      </header>

      {/* Channel switching lives in the sidebar only: two selectors on one
          screen is one too many (skill v6 §AL). */}

      {loadError && !data ? <InlineError message={loadError} onRetry={() => void loadData()} /> : null}

      {!data && !loadError ? (
        <div className="flex flex-col gap-4" role="status" aria-busy="true" aria-label="Loading today">
          <Skeleton className="h-72" />
          <Skeleton className="h-24" />
        </div>
      ) : null}

      {data && firstRun ? <Welcome worker={data.worker} /> : null}

      {data && !firstRun ? (
        <Columns>
        <div className="flex min-w-0 flex-col gap-12">
          <div className="flex flex-col gap-2 border-t-[1.5px] border-text pt-5">
            <span className="folio">{completionFirst ? "Finish what you started" : today?.first_video ? "Your first video" : "Make your next video"}</span>
            <h2 className="app-h2">
              {completionFirst
                ? "The video already in progress"
                : today?.first_video
                ? "The one worth making first"
                : today?.pick
                ? "The one worth making today"
                : hero && hero.has_script && hero.script_state === "ready"
                  ? "The video the Brain chose for you"
                  : hero && hero.script_state === "generating"
                    ? "Writing your video"
                    : hero
                      ? "Selected — script coming next"
                      : "No finished video yet"}
            </h2>
            {today?.pick && !completionFirst && !today.first_video ? (
              <p className="max-w-[52ch] text-[0.9375rem] leading-[1.55] text-muted">
                One idea checked against what you can actually film today — format, time and camera
                included. Two alternatives at most.
              </p>
            ) : null}
          </div>

          {channels.length === 0 ? (
            <EmptyDesk
              tone={tone}
              line="You have ideas here, but no channel of your own yet. Add one and the Brain researches for it."
              action={
                <Go href="/channels/new" variant="primary" size="lg">
                  Add a channel
                </Go>
              }
            />
          ) : ideasError && !ideas ? (
            <InlineError
              message={`Ideas did not load: ${ideasError}`}
              onRetry={() => channelId && void loadIdeas(channelId)}
            />
          ) : !ideas ? (
            <Skeleton className="h-72" />
          ) : today && today.first_video && !completionFirst ? (
            <FirstVideoCard data={today.first_video} />
          ) : today && !completionFirst ? (
            <DailyPick channelId={channelId} initial={today} onData={setToday} />
          ) : hero ? (
            <Hero
              key={hero.id}
              idea={hero}
              actions={actions}
              onReject={() => setRejecting(hero)}
              onOpen={() => void researchApi.markSeen(hero.id).catch(() => {})}
            />
          ) : (
            <EmptyDesk
              tone={tone}
              line={
                channelRunning
                  ? `Research is running for ${channel?.name ?? "this channel"}. The first idea lands here when it is ready.`
                  : `No open ideas for ${channel?.name ?? "this channel"} yet. Run research and the best one lands here.`
              }
              action={
                channelRunning ? (
                  <Go href="/research" variant="ghost" size="lg">
                    Open research
                  </Go>
                ) : (
                  <Button size="lg" onClick={() => void startResearch()} disabled={starting}>
                    {starting ? "Starting…" : "Run research"}
                  </Button>
                )
              }
            />
          )}

          <Block id="now" index="Right now" title={rows.length ? "What the Brain is doing" : "Nothing is running"} rule={false}>
            <LiveWork
              rows={rows}
              empty={
                <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
                  {lastRun
                    ? `The last research ${lastRun.status === "done" ? "finished" : `ended (${String(lastRun.status ?? "stopped").replace(/_/g, " ")})`}${relativeTime(lastRun.at) ? ` ${relativeTime(lastRun.at)}` : ""}.`
                    : "No research has run yet."}{" "}
                  Start one and you can watch every step here.
                </p>
              }
            />
          </Block>

          {waitingConcepts > 0 && channelId ? (
            <Block
              index="Written, not yet on your desk"
              title={`${waitingConcepts} concept${waitingConcepts === 1 ? "" : "s"} the Brain already wrote`}
              aside={<Go href={`/channels/${channelId}#discover`}>All stored concepts</Go>}
            >
              <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
                Research wrote these and then stopped before saving them. Bring them in as exploratory ideas: each
                is checked on its own, nothing is regenerated, and none is treated as a recommendation until it
                passes the quality check.
              </p>
              {concepts && concepts.length > 0 ? (
                <ul className="flex flex-col divide-y divide-border border-y border-border">
                  {concepts
                    .filter((c) => c.validation !== "rejected")
                    .slice(0, 3)
                    .map((c) => (
                      <li key={c.id} className="flex flex-col gap-1 py-4">
                        <span className="text-[0.9375rem] font-medium leading-snug">{c.title}</span>
                        {c.premise || c.hook ? (
                          <span className="max-w-[68ch] text-[0.8125rem] leading-[1.5] text-muted">{c.premise || c.hook}</span>
                        ) : null}
                      </li>
                    ))}
                </ul>
              ) : null}
              <div>
                <Button size="lg" variant="outline" disabled={recovering} onClick={() => void recoverConcepts()}>
                  {recovering ? "Bringing them in…" : "Turn them into ideas"}
                </Button>
              </div>
            </Block>
          ) : null}

          {!today?.pick && others.length > 0 ? (
            <Block
              index="Also exceptional"
              title="Up to two more finished videos"
              aside={
                <Link href="/scripts" className="font-medium text-text underline underline-offset-4">
                  All scripts
                </Link>
              }
            >
              <Ledger label="More videos">
                {others.map((i) => (
                  <LedgerRow
                    key={i.id}
                    href={`/research/ideas/${i.id}?tab=script`}
                    title={i.title}
                    detail={[evidenceLine(i), ago(i.created_at)].filter(Boolean).join(" · ")}
                    lead={<QualityLabel recommended={i.recommended} />}
                    actions={
                      <Go href={i.has_script && i.script_state === "ready" ? `/research/ideas/${i.id}?tab=script` : `/research/ideas/${i.id}`}>
                        {i.has_script && i.script_state === "ready" ? "Read script" : "Open"}
                      </Go>
                    }
                  />
                ))}
              </Ledger>
            </Block>
          ) : null}

          {!working && !today?.pick ? (
            <IdleDesk ideas={ranked} board={board ?? []} excludeId={hero?.id ?? null} next={chrome.next} />
          ) : null}

        </div>
        <Rail className="lg:sticky lg:top-8 lg:self-start">
          {needsYou ? (
            <div className="border-t-[1.5px] border-text pt-5">
              <div id="needs" className="scroll-mt-24">
                <AttentionSection actions={data.actions} recent={data.recent} onChanged={refresh} />
              </div>
            </div>
          ) : null}

          {upNext.length > 0 ? (
            <Block
              index="Production"
              title="Up next"
              aside={
                <Link href="/production" className="font-medium text-text underline underline-offset-4">
                  Production board
                </Link>
              }
            >
              <Ledger label="Up next in production">
                {upNext.map((c) => (
                  <LedgerRow
                    key={c.id}
                    href={c.project_only ? (c.project ? `/production/${c.project.id}` : "/production") : `/research/ideas/${c.id}`}
                    title={c.title}
                    detail={c.blockers.length ? c.blockers.join(", ") : undefined}
                    actions={
                      c.action.kind === "link" && c.action.href ? (
                        <Go href={c.action.href}>{c.action.label}</Go>
                      ) : c.action.kind === "start" || c.action.kind === "post" ? (
                        <Button variant="ghost" size="sm" disabled={boardBusy === c.id} onClick={() => void runBoard(c)}>
                          {boardBusy === c.id ? "Working…" : c.action.label}
                        </Button>
                      ) : (
                        <span className="text-[0.8125rem] text-muted">{c.action.label}</span>
                      )
                    }
                  />
                ))}
              </Ledger>
            </Block>
          ) : null}

          {delivered.length > 0 ? (
            <Block
              index="Recently finished"
              title="Ready for you"
              aside={
                <Link href="/scripts" className="font-medium text-text underline underline-offset-4">
                  All work
                </Link>
              }
            >
              <Ledger label="Recently finished">
                {delivered.slice(0, 5).map((d) => (
                  <LedgerRow
                    key={d.id}
                    href={d.href ?? undefined}
                    title={d.title}
                    detail={[humanize(d.kind), relativeTime(d.at)].filter(Boolean).join(" · ") || undefined}
                  />
                ))}
              </Ledger>
            </Block>
          ) : null}

          {hero && !channelRunning ? (
            <p className="text-[0.8125rem] leading-[1.5] text-muted">
              Want fresh ones for {channel?.name ?? "this channel"}?{" "}
              {/* The rail keeps the next action and the live state; this line is a
                  secondary prompt, so it lives under the up-next ledger. */}
              <button
                type="button"
                onClick={() => void startResearch()}
                disabled={starting}
                className="font-medium text-text underline underline-offset-4 disabled:opacity-50"
              >
                {starting ? "Starting…" : "Run research"}
              </button>
            </p>
          ) : null}
        </Rail>
        </Columns>
      ) : null}

      <RejectDialog idea={rejecting} actions={actions} onClose={() => setRejecting(null)} />
    </Workbench>
  );
}

/**
 * The highlighter mark. `/` also loads the launch stylesheet (for the
 * signed-out front door), whose unscoped `.cd-mark::before` reads a variable
 * that only exists under `.cd`, so the shared `Mark` paints nothing on this
 * one route. Same values, drawn with an element instead.
 */
function Highlight({ children }: { children: React.ReactNode }) {
  return (
    <span className="relative z-0 whitespace-nowrap dark:text-hi-ink">
      <span
        aria-hidden
        className="absolute inset-x-[-0.08em] bottom-[4%] top-[12%] -z-10 -rotate-[1.2deg] rounded-[0.12em] bg-hi"
      />
      {children}
    </span>
  );
}

/* ------------------------------------------------------------------- hero */

function Hero({
  idea,
  actions,
  onReject,
  onOpen,
}: {
  idea: IdeaSummary;
  actions: IdeaActions;
  onReject: () => void;
  onOpen: () => void;
}) {
  const { detail, loading, error } = useIdeaDetail(idea.id);
  const facts = detail ? ideaFacts(detail) : [];
  const lead = facts.filter((f) => f.key === "why" || f.key === "angle" || f.key === "premise");
  const rest = facts.filter((f) => !lead.includes(f));
  const scriptReady = idea.has_script && idea.script_state === "ready";
  const writing = idea.script_state === "generating";
  const href = scriptReady || writing ? `/research/ideas/${idea.id}?tab=script` : `/research/ideas/${idea.id}`;

  return (
    <article
      aria-labelledby={`hero-${idea.id}`}
      className="flex flex-col gap-8 rounded-[20px] border border-border bg-surface p-6 shadow-float animate-pop sm:p-8"
    >
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-2">
          <QualityLabel recommended={idea.recommended} />
          <ReadinessBadge idea={idea} />
          {idea.channel_name ? <span className="folio">{idea.channel_name}</span> : null}
        </div>
        <h2 id={`hero-${idea.id}`} className="app-h2 max-w-[24ch] !text-[clamp(1.6rem,2.6vw,2.25rem)]">
          {idea.title}
        </h2>
        {scriptReady ? (
          <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
            Complete narration is ready. Open the script, teleprompter, or filming package from Scripts.
          </p>
        ) : writing ? (
          <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
            The Brain selected this concept and is writing the full narration now.
          </p>
        ) : !idea.recommended ? (
          <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
            This one has not passed the critic yet. Treat it as a lead, not a recommendation.
          </p>
        ) : null}
      </div>

      {scriptReady && typeof detail?.thumbnail_concept === "string" && detail.thumbnail_concept ? (
        <figure className="relative flex aspect-[16/10] max-w-xl flex-col justify-between overflow-hidden rounded-[14px] border-[1.5px] border-text bg-[#151515] p-5 text-[#F5F2EA]">
          <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-[#A9A49B]">Thumbnail direction</span>
          <blockquote className="max-w-[28ch] font-[family-name:var(--font-bricolage)] text-[clamp(1.05rem,2vw,1.35rem)] font-semibold leading-[1.12] tracking-[-0.02em]">
            {detail.thumbnail_concept}
          </blockquote>
          <figcaption className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-[#A9A49B]">
            Why film this one · {idea.score != null ? `score ${Math.round(idea.score)}` : "chosen for you"}
          </figcaption>
        </figure>
      ) : null}

      {loading && !detail ? (
        <div className="flex flex-col gap-3" role="status" aria-label="Loading the idea">
          <Skeleton className="h-16" />
          <Skeleton className="h-16" />
        </div>
      ) : error && !detail ? (
        <p className="text-[0.8125rem] text-muted">The details did not load ({error}). Open the idea to read it.</p>
      ) : (
        <>
          {lead.length > 0 ? <FactList facts={lead} /> : null}
          {rest.length > 0 ? (
            <div className="border-t border-border pt-6">
              <FactList facts={rest} columns />
            </div>
          ) : null}
        </>
      )}

      <p className="text-[0.8125rem] leading-[1.5] text-muted">
        {evidenceLine(idea, detail)}.{" "}
        <Link href={href} onClick={onOpen} className="font-medium text-text underline underline-offset-4">
          {(idea.evidence_count ?? detail?.sources?.length ?? 0) > 0 ? "Read the evidence" : "Open the idea"}
        </Link>
      </p>

      <div className="flex flex-wrap items-center gap-2 border-t border-border pt-6">
        {/* The header carries the page's one primary action; the idea's own
            actions are secondary so two buttons never compete (skill v6 §AH). */}
        {scriptReady ? (
          <span onClick={onOpen}>
            <Go href={href} variant="ghost" size="lg">
              Read complete script
            </Go>
          </span>
        ) : writing ? (
          <span onClick={onOpen}>
            <Go href={href} variant="ghost" size="lg">
              Watch it write
            </Go>
          </span>
        ) : (
          <Button size="lg" variant="outline" disabled={actions.busy !== null} onClick={() => void actions.script(idea.id)}>
            {actions.is("script", idea.id) ? "Starting…" : "Generate script"}
          </Button>
        )}
        {scriptReady ? (
          <>
            <Go href={`/research/ideas/${idea.id}?tab=record`} size="sm">
              Filming guide
            </Go>
            <Go href={`/production/teleprompter/${idea.id}`} size="sm">
              Teleprompter
            </Go>
            <Button size="sm" variant="ghost" disabled={actions.busy !== null} onClick={() => void actions.produce(idea.id)}>
              {actions.is("produce", idea.id) ? "Starting…" : "Start production"}
            </Button>
          </>
        ) : (
          <span onClick={onOpen}>
            <Go href={href} size="sm">
              Open
            </Go>
          </span>
        )}
        <Go href="/scripts" size="sm">
          Scripts
        </Go>
        <Button variant="danger" size="sm" disabled={actions.busy !== null} onClick={onReject}>
          Not for me
        </Button>
      </div>
    </article>
  );
}

/* ------------------------------------------------------------ empty state */

function EmptyDesk({ tone, line, action }: { tone: "light" | "dark"; line: string; action: React.ReactNode }) {
  return (
    <section className="flex flex-col items-start gap-6 rounded-[20px] border border-border bg-surface p-6 sm:flex-row sm:items-center sm:p-8">
      <BrainCanvas
        variant="network"
        tone={tone}
        className="h-28 w-28 shrink-0 rounded-full border border-border"
        scale={0.5}
        scaleSmall={0.5}
      />
      <div className="flex min-w-0 flex-col items-start gap-5">
        <p className="max-w-[46ch] text-[0.9375rem] leading-[1.55] text-text">{line}</p>
        {action}
      </div>
    </section>
  );
}
