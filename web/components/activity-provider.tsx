"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { ApiError } from "@/lib/api";
import {
  dashboardApi,
  mergeIdeas,
  researchOutcome,
  type ActionItem,
  type ActivityItem,
  type DashboardData,
  type IdeaSummary,
  type RecentItem,
  type WorkerSummary,
} from "@/lib/dashboard-api";
import { useToast } from "./ui";

/**
 * One shared view of "what the AI is doing", for the context rail on every
 * signed-in page.
 *
 * Refresh model: one `GET /dashboard` (skipped when a recent one is cached),
 * then only the cheap `/dashboard/activity` poll — about 4 s while anything is
 * active, 30 s when idle, nothing while the tab is hidden, never more than one
 * request in flight. When the dashboard page is mounted it already runs this
 * exact loop, so it attaches as the poller and publishes its data here; the
 * provider's own loop stays idle and nothing is fetched twice.
 */

export type ActivitySnapshot = {
  active: ActivityItem[];
  worker: WorkerSummary | null;
  recent: RecentItem[];
  ideas: IdeaSummary[];
  actions: ActionItem[];
  /** Number of channels the user has; `null` = not known. */
  channels: number | null;
  cursor: string | null;
};

type FeedState = {
  snap: ActivitySnapshot | null;
  /** First load failed and there is nothing to show. */
  error: string | null;
  /** The last refresh failed; what is shown may be out of date. */
  stale: boolean;
  updatedAt: number | null;
};

type Handlers = { poll: () => void; full: () => void };

type FeedControl = {
  /** Ask for fresh state now (after an action). `full` also reloads recent work. */
  refresh: (opts?: { full?: boolean }) => void;
  /** The dashboard publishes its own state instead of a second poll. */
  publish: (data: DashboardData, stale: boolean) => void;
  /** The dashboard registers itself as the poller; returns the detach. */
  attach: (handlers: Handlers) => () => void;
};

const POLL_ACTIVE_MS = 4_000;
const POLL_IDLE_MS = 30_000;
// `/dashboard` is the only source of recent work and actions; it is re-read
// after a run finishes and on this cadence otherwise.
const FULL_RESYNC_ACTIVE_MS = 60_000;
const FULL_RESYNC_IDLE_MS = 180_000;
// A page change remounts the shell; a full load this recent is reused.
const FULL_REUSE_MS = 60_000;
const IDEAS_KEPT = 12;

// Shared across shell remounts (every page renders its own shell), so a page
// change shows the last known state at once and never doubles a request.
const store: {
  snap: ActivitySnapshot | null;
  lastFull: number;
  updatedAt: number | null;
  fullInflight: Promise<void> | null;
  pollInflight: Promise<void> | null;
  announced: Set<string>;
} = {
  snap: null,
  lastFull: 0,
  updatedAt: null,
  fullInflight: null,
  pollInflight: null,
  announced: new Set(),
};

/**
 * A model-call row that drops out of one poll and is back in the next was the
 * "indicator appears and vanishes" flicker: between two calls of a run (7-8 s
 * apart) a call is briefly neither the run's child nor a standalone job. Such
 * a row is kept for LINGER_MS after it was last seen; a run (`research_run`)
 * is never kept, it is reported in `finished` when it ends.
 */
const LINGER_MS = 6_000;
const lastSeen = new Map<string, number>();
export function withLinger(prev: ActivityItem[], next: ActivityItem[], now = Date.now()): ActivityItem[] {
  const ids = new Set(next.map((a) => a.id));
  for (const a of next) lastSeen.set(a.id, now);
  const kept = prev.filter((a) => {
    if (ids.has(a.id) || a.source !== "job") return false;
    const seen = lastSeen.get(a.id);
    return seen != null && now - seen < LINGER_MS;
  });
  for (const [id, at] of lastSeen) if (now - at > 10 * LINGER_MS) lastSeen.delete(id);
  return kept.length ? [...next, ...kept] : next;
}

function fromDashboard(d: DashboardData): ActivitySnapshot {
  return {
    active: d.active,
    worker: d.worker,
    recent: d.recent,
    ideas: d.ideas,
    actions: d.actions,
    channels: d.channels.length,
    cursor: d.cursor,
  };
}

function describe(e: unknown): string {
  if (e instanceof ApiError) return e.status === 404 ? "not available on this server (404)" : e.message;
  return e instanceof Error && e.message ? e.message : "request failed";
}

const StateContext = createContext<FeedState | null>(null);
const ControlContext = createContext<FeedControl | null>(null);

export function useActivityFeed(): FeedState | null {
  return useContext(StateContext);
}

export function useActivityControl(): FeedControl | null {
  return useContext(ControlContext);
}

export function ActivityProvider({ children }: { children: ReactNode }) {
  const toast = useToast();
  const [state, setState] = useState<FeedState>(() => ({
    snap: store.snap,
    error: null,
    stale: false,
    updatedAt: store.updatedAt,
  }));
  const attached = useRef<Handlers | null>(null);
  const kickLoop = useRef<() => void>(() => {});
  const mounted = useRef(true);

  const commit = useCallback((snap: ActivitySnapshot, stale = false) => {
    store.snap = snap;
    store.updatedAt = Date.now();
    if (mounted.current) setState({ snap, error: null, stale, updatedAt: store.updatedAt });
  }, []);

  const loadFull = useCallback((): Promise<void> => {
    if (store.fullInflight) return store.fullInflight;
    store.fullInflight = (async () => {
      try {
        const d = await dashboardApi.dashboard();
        store.lastFull = Date.now();
        commit(fromDashboard(d));
      } catch (e) {
        if (!mounted.current) return;
        setState((prev) =>
          prev.snap ? { ...prev, stale: true } : { ...prev, error: describe(e), stale: true },
        );
      } finally {
        store.fullInflight = null;
      }
    })();
    return store.fullInflight;
  }, [commit]);

  const pollOnce = useCallback((): Promise<void> => {
    if (!store.snap) return loadFull();
    if (store.pollInflight) return store.pollInflight;
    store.pollInflight = (async () => {
      const before = store.snap as ActivitySnapshot;
      try {
        const res = await dashboardApi.activity(before.cursor);
        const known = new Set(before.ideas.map((i) => i.id));
        const changed = [...res.new_ideas, ...res.updated_ideas.filter((i) => known.has(i.id))];
        commit({
          ...before,
          cursor: res.cursor ?? before.cursor,
          active: res.active ? withLinger(before.active, res.active) : before.active,
          ideas: mergeIdeas(before.ideas, changed, IDEAS_KEPT),
          worker: res.worker ?? before.worker,
        });
        // The dashboard announces its own finishes; this loop only runs on
        // every other page, so the owner hears about a finished run anywhere.
        const finished = res.finished.filter((f) => !store.announced.has(`done:${f.id}`));
        for (const f of finished) {
          store.announced.add(`done:${f.id}`);
          const failed = f.status === "failed" || f.status === "error";
          const cancelled = f.status === "cancelled" || f.status === "canceled";
          const isResearch = !f.kind || f.kind.includes("research");
          const name = isResearch ? "Research" : (f.title ?? "Task");
          if (failed) toast(`${name} failed`, "danger");
          else if (cancelled) toast(`${name} stopped`);
          else if (isResearch) {
            const text = researchOutcome(f);
            toast(text, text.startsWith("No new") ? undefined : "success");
          } else toast(`${name} finished`, "success");
        }
        const busy = (res.active ?? before.active).length > 0;
        const resyncAfter = busy ? FULL_RESYNC_ACTIVE_MS : FULL_RESYNC_IDLE_MS;
        if (finished.length > 0 || Date.now() - store.lastFull > resyncAfter) void loadFull();
      } catch {
        if (mounted.current) setState((prev) => ({ ...prev, stale: true }));
      } finally {
        store.pollInflight = null;
      }
    })();
    return store.pollInflight;
  }, [commit, loadFull, toast]);

  useEffect(() => {
    mounted.current = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const schedule = () => {
      clearTimeout(timer);
      if (stopped || document.hidden || attached.current) return;
      const busy = (store.snap?.active.length ?? 0) > 0;
      timer = setTimeout(tick, busy ? POLL_ACTIVE_MS : POLL_IDLE_MS);
    };
    const tick = async () => {
      if (stopped || attached.current) return;
      await pollOnce();
      schedule();
    };
    kickLoop.current = () => {
      clearTimeout(timer);
      void tick();
    };
    const onVisibility = () => {
      if (document.hidden) clearTimeout(timer);
      else if (attached.current) attached.current.poll();
      else kickLoop.current();
    };
    document.addEventListener("visibilitychange", onVisibility);
    // The dashboard (a child) attaches before this parent effect runs; then
    // it owns the fetching and this loop never starts.
    if (!attached.current) {
      const fresh = store.snap && Date.now() - store.lastFull < FULL_REUSE_MS;
      void (fresh ? pollOnce() : loadFull()).then(schedule);
    }
    return () => {
      stopped = true;
      mounted.current = false;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [loadFull, pollOnce]);

  const control = useMemo<FeedControl>(
    () => ({
      refresh: (opts) => {
        const h = attached.current;
        if (h) {
          if (opts?.full) h.full();
          else h.poll();
          return;
        }
        if (opts?.full) void loadFull().then(() => kickLoop.current());
        else kickLoop.current();
      },
      publish: (data, stale) => {
        store.lastFull = Date.now();
        commit(fromDashboard(data), stale);
      },
      attach: (handlers) => {
        attached.current = handlers;
        return () => {
          if (attached.current === handlers) {
            attached.current = null;
            if (mounted.current) kickLoop.current();
          }
        };
      },
    }),
    [commit, loadFull],
  );

  return (
    <ControlContext.Provider value={control}>
      <StateContext.Provider value={state}>{children}</StateContext.Provider>
    </ControlContext.Provider>
  );
}
