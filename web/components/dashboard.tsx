"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/api";
import {
  bestOpportunity,
  dashboardApi,
  effectiveStatus,
  ideasFeed,
  isExecuting,
  mergeIdeas,
  researchOutcome,
  type ActivityItem,
  type DashboardChannel,
  type DashboardData,
  type IdeaSummary,
} from "@/lib/dashboard-api";
import { researchApi, type BoardCard } from "@/lib/research-api";
import { Button, Dialog, Skeleton, useToast } from "./ui";
import { Icon } from "./icons";
import { WorkHeader } from "./work";
import {
  AttentionSection,
  ChannelAvatar,
  ChannelsSection,
  CompletedSection,
  IdeasSection,
  InlineError,
  LinkButton,
  LiveExecution,
  Welcome,
} from "./dashboard-sections";
import { ExecutionSummarySlot } from "./integration-slots";
import { Disclosure } from "./studio-kit";
import { OpportunitiesForChannel, ReadyToRecord } from "./dashboard-priorities";
import { BestOpportunity, DailySummary, ProductionNext, SuggestedTopics } from "./dashboard-today";
import { RuntimePanel } from "./dashboard-runtime";
import { useActivityControl } from "./activity-provider";

const POLL_ACTIVE_MS = 4_000;
const POLL_IDLE_MS = 30_000;
const IDEAS_SHOWN = 12;
// A channel deleted, disconnected, or merged elsewhere (another tab, another
// device, or the dashboard itself after a long idle stretch) produces no
// "finished" job, so the activity poll never sees it and a stale card keeps
// linking to a channel id that is already gone. Force a full resync on this
// cadence regardless, so a tab left open can't 404 a channel link forever.
const FULL_RESYNC_MS = 45_000;
// The opportunity feed and production board are secondary reads: fetched
// after the dashboard paints and refreshed with it, at most this often.
const EXTRAS_MIN_MS = 15_000;
const LATEST_SHOWN = 5;

function describe(e: unknown, what: string): string {
  if (e instanceof ApiError) {
    if (e.status === 404) return `${what} is not available on this server yet (404).`;
    return `${what} failed to load: ${e.message}`;
  }
  return `${what} failed to load${e instanceof Error && e.message ? `: ${e.message}` : "."}`;
}

/**
 * The operating surface at `/`, the same for every role.
 *
 * Refresh model: one `GET /dashboard`, then only the cheap
 * `/dashboard/activity` poll (4 s while something runs, 30 s idle, paused when
 * the tab is hidden). Poll results are merged into state; the page is only
 * ever skeletoned on the very first load.
 */
export function Dashboard() {
  const toast = useToast();
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [pollFailed, setPollFailed] = useState(false);
  const [cancelling, setCancelling] = useState<Set<string>>(new Set());
  const [pausing, setPausing] = useState<Set<string>>(new Set());
  const [resuming, setResuming] = useState<Set<string>>(new Set());
  const [pickerOpen, setPickerOpen] = useState(false);
  const [starting, setStarting] = useState<string | null>(null);
  const [startError, setStartError] = useState<string | null>(null);

  // Mirrors read by the polling loop, so the loop itself never re-subscribes.
  const dataRef = useRef<DashboardData | null>(null);
  const cursorRef = useRef<string | null>(null);
  const refetching = useRef(false);
  const lastFullRef = useRef<number>(0);
  // Ids already announced by a toast. The poll overlaps its cursor by a few
  // seconds, so the same idea or finished run can be reported twice.
  const announced = useRef<Set<string>>(new Set());
  const [retrying, setRetrying] = useState<Set<string>>(new Set());
  const kick = useRef<() => void>(() => {});
  dataRef.current = data;

  // Secondary reads: qualified ideas (for today's best opportunity) and the
  // production board (scripts ready to record, next steps). Never block paint.
  const [qualified, setQualified] = useState<IdeaSummary[] | null>(null);
  const [board, setBoard] = useState<BoardCard[] | null>(null);
  const [boardError, setBoardError] = useState<string | null>(null);
  const [extrasLoading, setExtrasLoading] = useState(true);
  const extrasAt = useRef(0);
  const extrasBusy = useRef(false);
  const loadExtras = useCallback(async (force = false) => {
    if (extrasBusy.current || (!force && Date.now() - extrasAt.current < EXTRAS_MIN_MS)) return;
    extrasBusy.current = true;
    extrasAt.current = Date.now();
    const [f, b] = await Promise.allSettled([ideasFeed("recommended", 30), researchApi.productionBoard()]);
    if (f.status === "fulfilled") setQualified(f.value);
    if (b.status === "fulfilled") {
      setBoard(b.value.cards);
      setBoardError(null);
    } else {
      setBoardError(b.reason instanceof Error ? b.reason.message : "unavailable");
    }
    extrasBusy.current = false;
    setExtrasLoading(false);
  }, []);

  const loadFull = useCallback(async (background: boolean) => {
    if (refetching.current) return;
    refetching.current = true;
    try {
      const next = await dashboardApi.dashboard();
      cursorRef.current = next.cursor ?? cursorRef.current;
      dataRef.current = next;
      setData(next);
      setLoadError(null);
      lastFullRef.current = Date.now();
      void loadExtras();
    } catch (e) {
      // A failed background refresh keeps what is on screen.
      if (!background || !dataRef.current) setLoadError(describe(e, "The dashboard"));
    } finally {
      refetching.current = false;
      setLoading(false);
    }
  }, [loadExtras]);

  const pollOnce = useCallback(async () => {
    if (!dataRef.current) {
      await loadFull(false);
      return;
    }
    let res;
    try {
      res = await dashboardApi.activity(cursorRef.current);
      setPollFailed(false);
    } catch {
      setPollFailed(true);
      return;
    }
    if (res.cursor) cursorRef.current = res.cursor;

    const before = dataRef.current;
    const known = new Set(before.ideas.map((i) => i.id));
    const fresh = res.new_ideas.filter((i) => !known.has(i.id) && !announced.current.has(`idea:${i.id}`));
    // Everything that changed since the cursor: brand-new ideas, and ideas
    // already on screen whose script finished or failed. Merged by id, so a row
    // updates in place and the list stays newest-first.
    const changedIdeas = [
      ...res.new_ideas,
      ...res.updated_ideas.filter((i) => known.has(i.id)),
    ];
    // `changed: false` with no list means "nothing moved" — keep the current rows.
    const nextActive =
      res.active && !(res.changed === false && res.active.length === 0 && before.active.length > 0)
        ? res.active
        : before.active;
    const next: DashboardData = {
      ...before,
      cursor: res.cursor ?? before.cursor,
      active: nextActive,
      ideas: mergeIdeas(before.ideas, changedIdeas, IDEAS_SHOWN),
      channels: fresh.length
        ? before.channels.map((c) => {
            const n = fresh.filter((i) => i.channel_id === c.id && i.is_new).length;
            return n ? { ...c, new_ideas: c.new_ideas + n, ideas_total: c.ideas_total + n } : c;
          })
        : before.channels,
      worker: res.worker ?? before.worker,
    };
    dataRef.current = next;
    setData(next);
    // A script finished or an idea changed: the best opportunity and the
    // production board may have too.
    if (changedIdeas.length > 0) void loadExtras();
    setCancelling((prev) => {
      if (prev.size === 0) return prev;
      const alive = new Set(nextActive.map((a) => a.id));
      const kept = new Set([...prev].filter((id) => alive.has(id)));
      return kept.size === prev.size ? prev : kept;
    });

    for (const i of fresh) announced.current.add(`idea:${i.id}`);
    if (fresh.length > 3) toast(`${fresh.length} new ideas`, "success");
    else for (const i of [...fresh].reverse()) toast(`New idea: ${i.title}`, "success");

    const finished = res.finished.filter((f) => !announced.current.has(`done:${f.id}`));
    if (finished.length > 0) {
      for (const f of finished) {
        announced.current.add(`done:${f.id}`);
        const failed = f.status === "failed" || f.status === "error";
        const cancelled = f.status === "cancelled" || f.status === "canceled";
        const isResearch = !f.kind || f.kind.includes("research");
        const name = isResearch ? "Research" : (f.title ?? "Task");
        if (failed) toast(`${name} failed`, "danger");
        else if (cancelled) toast(`${name} cancelled`);
        else if (isResearch) {
          // The server's own count for this run and its own "nothing new"
          // record; the local count is only a fallback for an older server.
          const local = next.ideas.filter((i) => i.run_id && i.run_id === f.id).length;
          const text = researchOutcome(f, f.ideas == null && local > 0 ? local : undefined);
          toast(text, text.startsWith("No new") ? undefined : "success");
        } else toast(`${name} finished`, "success");
      }
      // Channels, recent work and actions changed too: one quiet full refresh.
      void loadFull(true);
    } else if (Date.now() - lastFullRef.current > FULL_RESYNC_MS) {
      // Nothing finished this poll, so the merge above never reconciled
      // `channels` — periodically resync anyway in case one was deleted,
      // disconnected, or merged elsewhere without a job completing.
      void loadFull(true);
    }
  }, [loadFull, loadExtras, toast]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    let busy = false;
    const schedule = () => {
      clearTimeout(timer);
      if (stopped || document.hidden) return;
      const anyActive = (dataRef.current?.active.length ?? 0) > 0;
      timer = setTimeout(tick, anyActive ? POLL_ACTIVE_MS : POLL_IDLE_MS);
    };
    const tick = async () => {
      if (busy || stopped) return;
      busy = true;
      try {
        await pollOnce();
      } finally {
        busy = false;
        schedule();
      }
    };
    kick.current = () => {
      clearTimeout(timer);
      void tick();
    };
    const onVisibility = () => {
      if (document.hidden) clearTimeout(timer);
      else kick.current();
    };
    document.addEventListener("visibilitychange", onVisibility);
    void loadFull(false).then(schedule);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [loadFull, pollOnce]);

  // The shell's context rail shows this same state. While this page is open
  // it polls for both: the rail's own loop stands down and its actions kick
  // this loop, so nothing is fetched twice.
  const feed = useActivityControl();
  useEffect(() => {
    if (!feed) return;
    return feed.attach({ poll: () => kick.current(), full: () => void loadFull(true) });
  }, [feed, loadFull]);
  useEffect(() => {
    if (feed && data) feed.publish(data, pollFailed);
  }, [feed, data, pollFailed]);

  const cancel = async (item: ActivityItem) => {
    if (!item.cancel) return;
    setCancelling((prev) => new Set(prev).add(item.id));
    try {
      const res = await dashboardApi.cancel(item.cancel);
      if (res && res.ok === false) {
        // The server did not stop anything: it had already finished.
        setCancelling((prev) => {
          const next = new Set(prev);
          next.delete(item.id);
          return next;
        });
        toast(`Nothing to stop — it is already ${(res.status ?? "finished").replace(/_/g, " ")}`);
      } else {
        toast(`Stopping ${item.label}. Anything already finished is kept.`);
      }
      kick.current();
    } catch (e) {
      setCancelling((prev) => {
        const next = new Set(prev);
        next.delete(item.id);
        return next;
      });
      toast(e instanceof Error ? `Could not cancel: ${e.message}` : "Could not cancel", "danger");
    }
  };

  const pause = async (item: ActivityItem) => {
    if (!item.pause) return;
    setPausing((prev) => new Set(prev).add(item.id));
    try {
      const res = await dashboardApi.pause(item.pause);
      if (res && res.ok === false) toast(`Cannot pause — it is ${(res.status ?? "not running").replace(/_/g, " ")}`);
      else toast("Pausing at the next checkpoint — the current step finishes first");
      kick.current();
    } catch (e) {
      toast(e instanceof Error ? `Could not pause: ${e.message}` : "Could not pause", "danger");
    } finally {
      setPausing((prev) => {
        const next = new Set(prev);
        next.delete(item.id);
        return next;
      });
    }
  };

  const resume = async (item: ActivityItem) => {
    if (!item.resume) return;
    setResuming((prev) => new Set(prev).add(item.id));
    try {
      const res = await dashboardApi.resume(item.resume);
      toast(res.duplicate ? "Already resuming" : "Resumed", "success");
      kick.current();
    } catch (e) {
      toast(e instanceof Error ? `Could not resume: ${e.message}` : "Could not resume", "danger");
    } finally {
      setResuming((prev) => {
        const next = new Set(prev);
        next.delete(item.id);
        return next;
      });
    }
  };

  const addInstruction = async (item: ActivityItem, text: string): Promise<boolean> => {
    if (!item.instruct) return false;
    try {
      await dashboardApi.addInstruction(item.instruct, text);
      toast("Instruction added — applied at the next checkpoint", "success");
      kick.current();
      return true;
    } catch (e) {
      toast(e instanceof Error ? `Could not add instruction: ${e.message}` : "Could not add instruction", "danger");
      return false;
    }
  };

  const startResearch = async (channel: DashboardChannel) => {
    setStarting(channel.id);
    setStartError(null);
    try {
      const res = await dashboardApi.startResearch(channel.id);
      setPickerOpen(false);
      const started = res.runs.filter((r) => !r.duplicate).length;
      if (res.waiting_for_worker) toast(`Research queued for ${channel.name} — waiting for your computer`);
      else if (res.runs.length > 0 && started === 0) toast(`Research is already running for ${channel.name}`);
      else toast(`Research started for ${channel.name}`, "success");
      kick.current();
    } catch (e) {
      setStartError(e instanceof Error ? e.message : "Could not start research");
    } finally {
      setStarting(null);
    }
  };

  const retryScript = async (idea: IdeaSummary) => {
    if (!idea.retry || retrying.has(idea.id)) return;
    setRetrying((prev) => new Set(prev).add(idea.id));
    try {
      await dashboardApi.retryScript(idea.retry);
      toast("Writing the script on your computer — it appears here in about 2–4 minutes", "success");
      kick.current();
      void loadFull(true);
    } catch (e) {
      toast(e instanceof Error ? `Script retry failed: ${e.message}` : "Script retry failed", "danger");
    } finally {
      setRetrying((prev) => {
        const next = new Set(prev);
        next.delete(idea.id);
        return next;
      });
    }
  };

  const openIdea = (idea: IdeaSummary) => {
    if (!idea.is_new) return;
    void dashboardApi.ideaSeen(idea.id).catch(() => {});
    setData((prev) =>
      prev
        ? {
            ...prev,
            ideas: prev.ideas.map((i) => (i.id === idea.id ? { ...i, is_new: false } : i)),
            channels: prev.channels.map((c) =>
              c.id === idea.channel_id && c.new_ideas > 0 ? { ...c, new_ideas: c.new_ideas - 1 } : c,
            ),
          }
        : prev,
    );
  };

  const channels = data?.channels ?? [];
  const active = data?.active ?? [];
  // "Running" only while something actually executes; queued or paused work
  // must not make an idle computer look busy.
  const headerStatus = active.some(isExecuting)
    ? "running"
    : active.some((a) => effectiveStatus(a) === "waiting_for_worker")
      ? "needs"
      : undefined;
  // Welcome replaces the work sections only for a genuinely empty workspace.
  // A user with no channel of their own but visible ideas or history (an admin,
  // for instance) still sees that work.
  const firstRun =
    !!data && channels.length === 0 && (data.ideas?.length ?? 0) === 0 && (data.recent?.length ?? 0) === 0;
  // The feed holds every qualified idea (not only the newest twelve); the
  // dashboard's own rows are fresher, so they win on a shared id.
  const best = data
    ? bestOpportunity(mergeIdeas(qualified ?? [], data.ideas.filter((i) => i.recommended)))
    : null;
  const today = new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
  // Only what stops all work (no computer, computer offline) stays on top;
  // failures and counts live in History below.
  const STOPS_ALL = new Set(["worker_offline", "waiting_for_worker"]);
  const blockers = (data?.actions ?? []).filter((a) => STOPS_ALL.has(a.kind));
  const warnings = (data?.actions ?? []).filter((a) => !STOPS_ALL.has(a.kind));
  const queued = active.filter((a) => !isExecuting(a));
  const openPicker = () => {
    setStartError(null);
    setPickerOpen(true);
  };

  return (
    <div className="flex min-w-0 flex-col gap-6">
      <WorkHeader
        eyebrow={today}
        title="Dashboard"
        status={headerStatus}
        actions={
          data && channels.length > 0 ? (
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" variant="outline" onClick={openPicker}>
                <Icon name="search" /> Run research
              </Button>
              <LinkButton href="/channels/new">
                <Icon name="plus" /> New channel
              </LinkButton>
            </div>
          ) : null
        }
      />

      {loadError && <InlineError message={loadError} onRetry={() => void loadFull(false)} />}

      {loading && !data ? (
        <div className="flex flex-col gap-3" role="status" aria-busy="true" aria-label="Loading dashboard">
          <Skeleton className="h-36" />
          <div className="grid gap-3 xl:grid-cols-2">
            <Skeleton className="h-40" />
            <Skeleton className="h-40" />
          </div>
        </div>
      ) : data ? (
        firstRun ? (
          <Welcome worker={data.worker} />
        ) : (
          <>
            {blockers.length ? (
              <AttentionSection
                actions={blockers}
                recent={[]}
                onChanged={() => {
                  kick.current();
                  void loadFull(true);
                }}
              />
            ) : null}
            {channels.length ? (
              <OpportunitiesForChannel channels={channels} onResearch={() => kick.current()} />
            ) : (
              <BestOpportunity idea={best} loading={extrasLoading} hasChannels={false} onRunResearch={openPicker} onOpen={openIdea} />
            )}
          </>
        )
      ) : null}

      {/* Then, in reading order: what is working now, what waits its turn,
          what is ready to record, what just finished. History stays below. */}
      {data && !firstRun && (
        <div className="grid items-start gap-6 xl:grid-cols-2">
          <section className="card flex min-w-0 flex-col gap-3 p-4 sm:p-5" aria-labelledby="dash-working">
            <h2 id="dash-working" className="title-section">
              Currently working
            </h2>
            <ExecutionSummarySlot
              compact
              fallback={
                <LiveExecution
                  title="What is running"
                  active={active}
                  cancelling={cancelling}
                  onCancel={cancel}
                  pausing={pausing}
                  onPause={pause}
                  resuming={resuming}
                  onResume={resume}
                  onInstruct={addInstruction}
                  stale={pollFailed}
                />
              }
            />
          </section>
          <div className="flex min-w-0 flex-col gap-6">
            <section className="card flex min-w-0 flex-col gap-3 p-4 sm:p-5" aria-label="Queued">
              {queued.length === 0 ? (
                <>
                  <h2 className="title-card">Queued</h2>
                  <p className="text-sm text-muted">Nothing is waiting its turn.</p>
                </>
              ) : (
              <LiveExecution
                title="Queued"
                active={queued}
                cancelling={cancelling}
                onCancel={cancel}
                pausing={pausing}
                onPause={pause}
                resuming={resuming}
                onResume={resume}
                onInstruct={addInstruction}
                stale={pollFailed}
              />
              )}
            </section>
            <ReadyToRecord cards={board} loading={extrasLoading} error={boardError} />
            <section className="card flex min-w-0 flex-col gap-3 p-4 sm:p-5" aria-label="Recently completed">
              <CompletedSection recent={data.recent} />
            </section>
          </div>
        </div>
      )}

      {/* History: failures already handled elsewhere, older research, the
          full idea feed and the per-channel summaries. Closed by default. */}
      {data && !firstRun && (
        <div className="flex flex-col gap-3">
          <h2 className="folio">History and everything else</h2>
          <Disclosure
            title="What needs you"
            summary={warnings.length ? `${warnings.length} item${warnings.length === 1 ? "" : "s"}: failures and stopped research` : "Nothing waiting on you"}
          >
            <AttentionSection
              actions={warnings}
              recent={data.recent}
              onChanged={() => {
                kick.current();
                void loadFull(true);
              }}
            />
          </Disclosure>
          <Disclosure title="Production next steps" summary="Every project's next step on the production board">
            <ProductionNext
              title="What to do next"
              cards={board}
              loading={extrasLoading}
              error={boardError}
              onChanged={() => void loadExtras(true)}
            />
          </Disclosure>
          <Disclosure title="Latest ideas" summary={`${data.ideas.length} recent ideas across your channels`}>
            <IdeasSection ideas={data.ideas.slice(0, LATEST_SHOWN)} onOpen={openIdea} onRetry={retryScript} retrying={retrying} />
          </Disclosure>
          <Disclosure title="Daily discovery and topic suggestions" summary="Per-channel daily research and new topics to consider">
            <div className="flex flex-col gap-6">
              <DailySummary channels={channels} onStarted={() => kick.current()} />
              <SuggestedTopics channels={channels} onStarted={() => kick.current()} />
            </div>
          </Disclosure>
          {channels.length > 0 ? (
            <Disclosure title="Channels" summary={`${channels.length} channel${channels.length === 1 ? "" : "s"}`}>
              <ChannelsSection channels={channels} />
            </Disclosure>
          ) : null}
          <Disclosure title="Your computer" summary="Worker, models and hardware">
            <RuntimePanel jobActive={active.length > 0} />
          </Disclosure>
        </div>
      )}
      {firstRun ? <RuntimePanel jobActive={active.length > 0} /> : null}

      <Dialog open={pickerOpen} onClose={() => setPickerOpen(false)} title="Run research on">
        <div className="flex flex-col gap-3">
          <p className="text-xs text-muted">
            Runs a daily research pass on every active interest of the channel you pick. Ideas appear here as each one
            is ready.
          </p>
          <ul className="flex max-h-80 flex-col divide-y divide-border overflow-y-auto rounded-md ring-surface">
            {channels.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  disabled={starting !== null}
                  onClick={() => void startResearch(c)}
                  className="flex w-full items-center gap-3 px-3 py-2.5 text-left transition hover:bg-surface-2 disabled:opacity-50"
                >
                  <ChannelAvatar channel={c} size={28} />
                  <span className="min-w-0 flex-1 truncate text-sm font-medium">{c.name}</span>
                  <span className="shrink-0 text-xs text-muted">
                    {starting === c.id ? "Starting…" : c.active_runs > 0 ? "Research running" : ""}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {startError && <InlineError message={`Research did not start: ${startError}`} />}
        </div>
      </Dialog>
    </div>
  );
}
