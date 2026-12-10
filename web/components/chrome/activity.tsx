"use client";

import { useRouter } from "next/navigation";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
  type PointerEvent,
} from "react";
import { api } from "@/lib/api";
import {
  dashboardApi,
  dashboardRequest,
  effectiveStatus,
  relativeTime,
  type ActivityItem,
} from "@/lib/dashboard-api";
import { useActivityControl, useActivityFeed } from "@/components/activity-provider";
import { Icon } from "@/components/icons";
import { LiveDot } from "@/components/work";
import { useToast } from "@/components/ui";
import { RailPageContext } from "@/components/right-rail";
import { useChromeStats } from "./state";
import { dedupeActive, deliveredItems, deliveredToday } from "./remote-model";
import { DeliveredView, NowView, QueueView } from "./remote-panels";
import {
  AttentionCenter,
  ComputerView,
  ConfirmDialog,
  ControlView,
  type GoldenTimeState,
} from "./remote-system";
import { TransportButton } from "./remote-ui";

/**
 * The Activity remote: five views (Now, Queue, Delivered, Computer, Control),
 * one scroll container and a persistent transport dock.
 *
 * All state comes from the shared `useActivityFeed` snapshot and the canonical
 * execution APIs; this file adds no second scheduler or connection manager.
 */

type View = "now" | "queue" | "delivered" | "computer" | "control";

type TabDef = { id: View; label: string; icon: string };
const TABS: TabDef[] = [
  { id: "now", label: "Now", icon: "target" },
  { id: "queue", label: "Queue", icon: "layers" },
  { id: "delivered", label: "Done", icon: "check" },
  { id: "computer", label: "Device", icon: "chip" },
  { id: "control", label: "Mode", icon: "gear" },
];

function TabBar({
  view,
  onChange,
  queueCount,
  alert,
}: {
  view: View;
  onChange: (v: View) => void;
  queueCount: number;
  alert: boolean;
}) {
  const onKey = (e: KeyboardEvent) => {
    const idx = TABS.findIndex((t) => t.id === view);
    let next = idx;
    if (e.key === "ArrowRight") next = (idx + 1) % TABS.length;
    else if (e.key === "ArrowLeft") next = (idx - 1 + TABS.length) % TABS.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = TABS.length - 1;
    else return;
    e.preventDefault();
    onChange(TABS[next].id);
    document.getElementById(`rmtab-${TABS[next].id}`)?.focus();
  };
  return (
    <div role="tablist" aria-label="Activity views" className="grid grid-cols-5 gap-1" onKeyDown={onKey}>
      {TABS.map((t) => {
        const active = t.id === view;
        const badge = t.id === "queue" ? queueCount : 0;
        return (
          <button
            key={t.id}
            id={`rmtab-${t.id}`}
            role="tab"
            aria-selected={active}
            aria-controls={`rmpanel-${t.id}`}
            tabIndex={active ? 0 : -1}
            onClick={() => onChange(t.id)}
            className={`relative flex flex-col items-center gap-1 rounded-md py-1.5 transition duration-1 ease-out ${
              active ? "bg-text text-bg" : "text-muted hover:bg-surface-2 hover:text-text"
            }`}
          >
            <Icon name={t.icon} size={15} />
            <span className="font-mono text-[8.5px] uppercase tracking-[0.08em]">{t.label}</span>
            {badge > 0 ? (
              <span
                className={`absolute right-1 top-1 rounded-full px-1 font-mono text-[8.5px] leading-none ${
                  active ? "bg-hi text-hi-ink" : "bg-surface-2 text-muted"
                }`}
              >
                {badge}
              </span>
            ) : null}
            {t.id === "control" && alert ? (
              <span aria-hidden className="absolute left-1 top-1 h-1.5 w-1.5 rounded-full bg-coral" title="Needs attention" />
            ) : null}
          </button>
        );
      })}
    </div>
  );
}

const msg = (e: unknown, fallback: string) => (e instanceof Error && e.message ? e.message : fallback);

function RemoteBody({ onNavigate, onCollapse }: { onNavigate?: () => void; onCollapse?: () => void }) {
  const router = useRouter();
  const toast = useToast();
  const feed = useActivityFeed();
  const control = useActivityControl();
  const snap = feed?.snap ?? null;
  const [view, setView] = useState<View>("now");
  const [pageOpen, setPageOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [golden, setGolden] = useState<GoldenTimeState | null>(null);
  const [confirm, setConfirm] = useState<{
    title: string;
    body: string;
    confirmLabel: string;
    run: () => Promise<void>;
  } | null>(null);

  const activeRaw = snap?.active ?? [];
  const active = useMemo(() => dedupeActive(activeRaw), [activeRaw]);
  const recent = snap?.recent ?? [];
  const ideas = snap?.ideas ?? [];
  const actions = snap?.actions ?? [];
  const waiting = active.filter((a) => ["queued", "waiting_for_worker"].includes(effectiveStatus(a)));
  const executing = active.filter((a) => effectiveStatus(a) === "running");
  const needsYou = actions.filter((a) => a.severity === "blocker" || a.severity === "warning").length;
  const delivered = useMemo(() => deliveredItems(recent, ideas), [recent, ideas]);
  const todayCount = deliveredToday(delivered).length;

  const loadGolden = useCallback(async () => {
    try {
      setGolden((await api.goldenTime()) as GoldenTimeState);
    } catch {
      /* the dial stays at its last honest reading */
    }
  }, []);
  useEffect(() => {
    void loadGolden();
    const id = setInterval(loadGolden, 20_000);
    return () => clearInterval(id);
  }, [loadGolden]);

  const refresh = useCallback(
    (full = true) => {
      control?.refresh(full ? { full: true } : undefined);
    },
    [control],
  );

  const applyMode = useCallback(
    async (mode: string) => {
      setBusy(`mode:${mode}`);
      try {
        await api.setGoldenTimeMode(mode);
        await loadGolden();
        toast(`Autonomous mode: ${mode}`, "success");
      } catch (e) {
        toast(msg(e, "Could not change the mode."), "danger");
      } finally {
        setBusy(null);
      }
    },
    [loadGolden, toast],
  );

  const resumeOne = useCallback(
    async (a?: ActivityItem) => {
      const action = a?.resume ?? recent.find((r) => r.resume)?.resume;
      if (!action) return;
      setBusy("resume");
      try {
        await dashboardApi.resume(action);
        toast("Resuming from the last checkpoint.");
        refresh();
      } catch (e) {
        toast(msg(e, "Could not resume that work."), "danger");
      } finally {
        setBusy(null);
      }
    },
    [recent, refresh, toast],
  );

  const stopOne = useCallback(
    (a?: ActivityItem) => {
      if (!a?.cancel) return;
      setConfirm({
        title: "Stop this mission?",
        body: `“${a.label}” stops at its next checkpoint. Work already saved stays saved.`,
        confirmLabel: "Stop mission",
        run: async () => {
          try {
            await dashboardApi.cancel(a.cancel!);
            toast("Stopping…");
            refresh();
          } catch (e) {
            toast(msg(e, "Could not stop that mission."), "danger");
          }
        },
      });
    },
    [refresh, toast],
  );

  const pauseMission = useCallback(
    async (a: ActivityItem) => {
      if (!a.pause) return;
      setBusy(a.id);
      try {
        await dashboardApi.pause(a.pause);
        toast("Pausing at the next checkpoint.");
        refresh();
      } catch (e) {
        toast(msg(e, "Could not pause that mission."), "danger");
      } finally {
        setBusy(null);
      }
    },
    [refresh, toast],
  );

  const recover = useCallback(async () => {
    setConfirm({
      title: "Recover resources?",
      body: "Clipdesk unloads the models it loaded and reassesses. Nothing else is touched; the next job reloads what it needs.",
      confirmLabel: "Recover",
      run: async () => {
        setBusy("recover");
        try {
          const out = await api.recoverGoldenTime();
          await loadGolden();
          toast(
            out.recovered ? `Recovered: ${out.available_gb_after} GB free` : "No owned resources to release.",
            out.recovered ? "success" : "info",
          );
        } catch (e) {
          toast(msg(e, "Recovery failed."), "danger");
        } finally {
          setBusy(null);
        }
      },
    });
  }, [loadGolden, toast]);

  const retryRuns = useCallback(
    async (ids: string[]) => {
      setBusy("retry");
      let ok = 0;
      try {
        for (const id of ids.slice(0, 5)) {
          try {
            await dashboardRequest("POST", `/me/research-runs/${encodeURIComponent(id)}/resume`);
            ok += 1;
          } catch {
            /* one bad run must not stop the others */
          }
        }
        toast(ok ? `Resuming ${ok} ${ok === 1 ? "run" : "runs"}.` : "Those runs could not be resumed.", ok ? "success" : "danger");
        refresh();
      } finally {
        setBusy(null);
      }
    },
    [refresh, toast],
  );

  /** Live guidance is applied by the server at the run's next checkpoint. */
  const guideMission = useCallback(
    async (a: ActivityItem, text: string) => {
      if (!a.instruct || !text.trim()) return;
      setBusy(`guide:${a.id}`);
      try {
        await dashboardApi.addInstruction(a.instruct, text.trim());
        toast("Guidance saved for the next checkpoint.");
      } catch (e) {
        toast(msg(e, "Could not save that guidance."), "danger");
      } finally {
        setBusy(null);
      }
    },
    [toast],
  );

  const resumable = active.find((a) => a.resume) ?? null;
  const stoppable = executing.find((a) => a.cancel) ?? null;
  const paused = golden?.mode === "paused";

  const go = (href: string) => {
    onNavigate?.();
    router.push(href);
  };

  return (
    <div className="flex h-full min-h-0 w-full min-w-0 flex-col">
      {/* sticky header: views + live connection state */}
      <div className="sticky top-0 z-10 flex min-w-0 flex-col gap-2 border-b border-border bg-bg px-4 pb-3 pt-3">
        <div className="flex items-center justify-between gap-2">
          <span className="flex items-center gap-2 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
            <LiveDot tone={executing.length ? "accent" : needsYou ? "danger" : "muted"} label={executing.length ? "working" : needsYou ? "needs you" : "idle"} />
            Activity
          </span>
          <span className="flex min-w-0 flex-1 items-center justify-end gap-2">
            <span className="truncate font-mono text-[10px] text-muted" role="status">
              {feed?.stale ? "Reconnecting…" : feed?.updatedAt ? `Updated ${relativeTime(new Date(feed.updatedAt).toISOString())}` : "Loading…"}
            </span>
            <button
              type="button"
              onClick={() => go("/brain")}
              aria-label="Open the Brain"
              title="Open the Brain"
              className="shrink-0 rounded-full border border-border p-1.5 text-muted transition hover:bg-surface-2 hover:text-text"
            >
              <Icon name="spark" size={12} />
            </button>
            {onCollapse ? (
              <button
                type="button"
                onClick={onCollapse}
                aria-label="Collapse activity panel"
                title="Collapse"
                className="shrink-0 rounded-full border border-border p-2 text-muted transition hover:bg-surface-2 hover:text-text"
              >
                <span aria-hidden className="text-[10px] leading-none">»</span>
              </button>
            ) : null}
          </span>
        </div>
        <TabBar view={view} onChange={setView} queueCount={waiting.length} alert={needsYou > 0} />
      </div>

      <p className="sr-only" aria-live="polite" aria-atomic="true">
        {executing.length
          ? `${executing.length} generating, ${waiting.length} waiting`
          : needsYou
            ? `${needsYou} ${needsYou === 1 ? "thing needs" : "things need"} you`
            : "Idle"}
      </p>

      {/* one scroll container */}
      <div className="min-h-0 w-full min-w-0 flex-1 overflow-y-auto overflow-x-hidden overscroll-contain px-4 py-4">
        {!snap ? (
          <p className="rounded-md bg-surface-2/60 px-3 py-2.5 text-xs text-muted">
            {feed?.error ?? "Connecting to your Brain…"}
          </p>
        ) : (
          <div role="tabpanel" id={`rmpanel-${view}`} aria-labelledby={`rmtab-${view}`}>
            {view === "now" ? (
              <div className="flex flex-col gap-5">
                {/* Current work first: a warning must never precede what the
                    Brain is actually doing. Notices are compact and expandable. */}
                <NowView
                  snap={snap}
                  active={active}
                  playing
                  onOpen={go}
                  onPause={(a) => void pauseMission(a)}
                  onStop={(a) => stopOne(a)}
                  onGuide={(a, text) => void guideMission(a, text)}
                />
                <AttentionCenter actions={actions} onRetry={retryRuns} busy={busy !== null} collapsible />
                <div>
                  <button
                    type="button"
                    onClick={() => setPageOpen((v) => !v)}
                    aria-expanded={pageOpen}
                    className="flex w-full items-center justify-between border-b border-border py-2.5 text-xs font-medium"
                  >
                    This page
                    <Icon name="arrow" size={12} className={`rotate-90 transition-transform duration-2 ease-out ${pageOpen ? "-rotate-90" : ""}`} />
                  </button>
                  {pageOpen ? (
                    <div className="px-1 py-1">
                      {/* Mounted only when opened: the hardware monitor polls telemetry. */}
                      <RailPageContext />
                    </div>
                  ) : null}
                </div>
              </div>
            ) : null}
            {view === "queue" ? (
              <QueueView
                snap={snap}
                active={active}
                waitingMode={Boolean(golden && (golden.mode === "paused" || golden.mode === "interactive"))}
                onPrioritize={() => setView("control")}
                onResume={(a) => void resumeOne(a)}
                onStop={(a) => stopOne(a)}
              />
            ) : null}
            {view === "delivered" ? <DeliveredView snap={snap} /> : null}
            {view === "computer" ? <ComputerView active={active} /> : null}
            {view === "control" ? (
              <div className="flex flex-col gap-5">
                <AttentionCenter actions={actions} onRetry={retryRuns} busy={busy !== null} />
                <ControlView
                  golden={golden}
                  busy={busy !== null}
                  onChooseMode={(m) => {
                    if (m === "paused") {
                      setConfirm({
                        title: "Pause autonomous work?",
                        body: "Nothing new will start. Active missions finish and checkpoint; paused work resumes when you choose another mode.",
                        confirmLabel: "Pause Brain",
                        run: () => applyMode(m),
                      });
                    } else void applyMode(m);
                  }}
                  onRecover={recover}
                  onRefresh={() => {
                    refresh(true);
                    void loadGolden();
                    toast("Refreshing connection.");
                  }}
                  onReconnect={() => go("/settings/devices")}
                />
              </div>
            ) : null}
          </div>
        )}
      </div>

      {/* persistent transport dock */}
      <div className="min-w-0 border-t border-border bg-bg px-4 py-3">
        <div className="flex items-center gap-2">
          {/* While healthy work runs, the dock offers no Resume/Play: the
              primary control is the individual mission's own. */}
          {executing.length === 0 ? (
            <TransportButton
              label={resumable ? "Resume" : "Play"}
              title={resumable ? "Resume eligible work" : "Nothing to resume right now"}
              onClick={() => void resumeOne(resumable ?? undefined)}
              disabled={busy !== null || !resumable}
              tone={resumable ? "primary" : "idle"}
            >
              <Icon name="play" size={16} />
            </TransportButton>
          ) : null}
          <TransportButton
            label={paused ? "Paused" : "Pause"}
            title={paused ? "Autonomy paused — choose a mode to resume" : "Pause autonomous work (missions finish and checkpoint)"}
            onClick={() =>
              setConfirm({
                title: "Pause autonomous work?",
                body: "Nothing new will start. Active missions finish and checkpoint; paused work resumes when you choose another mode.",
                confirmLabel: "Pause Brain",
                run: () => applyMode("paused"),
              })
            }
            disabled={busy !== null || paused}
            pressed={paused}
          >
            <Icon name="pause" size={16} />
          </TransportButton>
          <TransportButton
            label="Stop"
            title={stoppable ? `Stop “${stoppable.label}”` : "Nothing running to stop"}
            onClick={() => stopOne(stoppable ?? undefined)}
            disabled={busy !== null || !stoppable}
            tone="danger"
          >
            <Icon name="stop" size={16} />
          </TransportButton>
        </div>
        <p className="mt-2 whitespace-nowrap font-mono text-[10px] text-muted">
          {executing.length} gen · {waiting.length} wait · {todayCount} done
        </p>
      </div>

      <ConfirmDialog
        open={confirm !== null}
        title={confirm?.title ?? ""}
        body={confirm?.body ?? ""}
        confirmLabel={confirm?.confirmLabel ?? "Confirm"}
        onClose={() => setConfirm(null)}
        onConfirm={() => {
          const run = confirm?.run;
          setConfirm(null);
          if (run) void run();
        }}
      />
    </div>
  );
}

/* ------------------------------------------------------------ rail + sheet */

export function ContextRail() {
  // Script-first: the Activity rail stays collapsed so Scripts / Today keep
  // maximum width. Creators who open it once keep that preference.
  const [pref, setPref] = useState<"auto" | "open" | "closed">("closed");
  const [customW, setCustomW] = useState<number | null>(null);
  const drag = useRef<{ startX: number; startW: number } | null>(null);

  useEffect(() => {
    try {
      const v = localStorage.getItem("clipdesk.rail");
      setPref(v === "open" || v === "closed" || v === "auto" ? v : "closed");
      const w = Number(localStorage.getItem("clipdesk.rail.w"));
      if (Number.isFinite(w) && w >= 280 && w <= 520) setCustomW(w);
    } catch {
      /* storage unavailable */
    }
  }, []);

  // Tell the floating assistant launcher how far left to sit so it never
  // covers the rail's transport dock.
  useEffect(() => {
    const xl = window.matchMedia("(min-width: 1280px)");
    const apply = () => {
      const open = pref === "open" || (pref === "auto" && xl.matches);
      // The rail always occupies its strip (52px) even when the body is
      // collapsed; the floating assistant launcher is positioned from this, so
      // it must not sit on top of the strip or the content's right edge.
      const w = open ? customW ?? 320 : 52;
      document.documentElement.style.setProperty("--rail-w", `${w}px`);
    };
    apply();
    xl.addEventListener("change", apply);
    return () => {
      xl.removeEventListener("change", apply);
      document.documentElement.style.removeProperty("--rail-w");
    };
  }, [pref, customW]);

  const set = (v: "auto" | "open" | "closed") => {
    setPref(v);
    try {
      localStorage.setItem("clipdesk.rail", v);
    } catch {
      /* ignore */
    }
  };

  const onDown = (e: PointerEvent) => {
    drag.current = { startX: e.clientX, startW: customW ?? 320 };
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
  };
  const onMove = (e: PointerEvent) => {
    if (!drag.current) return;
    const next = Math.round(Math.max(280, Math.min(520, drag.current.startW - (e.clientX - drag.current.startX))));
    setCustomW(next);
  };
  const onUp = () => {
    if (drag.current && customW) {
      try {
        localStorage.setItem("clipdesk.rail.w", String(customW));
      } catch {
        /* ignore */
      }
    }
    drag.current = null;
  };

  // `auto`: collapsed strip below xl, full body from xl up. The body and the
  // strip are never both displayed, so there is no nested scroll container.
  const bodyDisplay = pref === "open" ? "flex" : pref === "closed" ? "hidden" : "hidden xl:flex";
  const stripDisplay = pref === "closed" ? "flex" : pref === "open" ? "hidden" : "flex xl:hidden";
  const widthCls = pref === "auto" && customW == null ? "w-[52px] xl:w-[320px]" : "";
  const widthStyle =
    pref !== "auto" || customW != null
      ? ({ width: customW ?? (pref === "open" ? 320 : 52), minWidth: customW ?? undefined, maxWidth: customW ?? undefined } as CSSProperties)
      : undefined;

  return (
    <aside
      aria-label="Activity remote"
      style={widthStyle}
      className={`sticky top-0 hidden h-[100dvh] shrink-0 self-start border-l border-border bg-bg motion-safe:transition-[width] motion-safe:duration-2 motion-safe:ease-out lg:block ${widthCls}`}
    >
      <div className={`h-full min-h-0 w-full min-w-0 ${bodyDisplay}`}>
        <div className="relative flex h-full min-h-0 w-full min-w-0 flex-col">
          <RemoteBody onCollapse={() => set("closed")} />
          <div
            role="separator"
            aria-orientation="vertical"
            aria-label="Resize activity panel"
            aria-valuemin={280}
            aria-valuemax={520}
            aria-valuenow={customW ?? 320}
            tabIndex={0}
            title="Drag or use arrow keys to resize"
            onPointerDown={onDown}
            onPointerMove={onMove}
            onPointerUp={onUp}
            onKeyDown={(e) => {
              const cur = customW ?? 320;
              let next: number | null = null;
              if (e.key === "ArrowLeft" || e.key === "ArrowDown") next = Math.max(280, cur - 16);
              else if (e.key === "ArrowRight" || e.key === "ArrowUp") next = Math.min(520, cur + 16);
              else if (e.key === "Home") next = 280;
              else if (e.key === "End") next = 520;
              if (next == null) return;
              e.preventDefault();
              setCustomW(next);
              try {
                localStorage.setItem("clipdesk.rail.w", String(next));
              } catch {
                /* ignore */
              }
            }}
            className="absolute left-0 top-0 h-full w-1.5 cursor-col-resize touch-none"
          />
        </div>
      </div>
      <button
        type="button"
        onClick={() => set("open")}
        aria-label="Show activity panel"
        className={`h-full w-full flex-col items-center gap-4 py-4 text-muted transition hover:bg-surface-2 hover:text-text ${stripDisplay}`}
      >
        <span aria-hidden className="text-sm">«</span>
        <span aria-hidden className="font-mono text-[0.72rem] uppercase tracking-[0.14em] [writing-mode:vertical-rl]">
          Activity
        </span>
      </button>
    </aside>
  );
}

/** Small screens: the same remote as a bottom sheet, opened from the topbar. */
export function ActivityButton() {
  const [open, setOpen] = useState(false);
  const stats = useChromeStats();
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label={`Activity. ${stats.working ? `${stats.running} generating` : "Idle"}`}
        className="inline-flex min-h-[2.75rem] items-center gap-2 rounded-full bg-surface px-3 py-1.5 text-xs ring-surface transition hover:bg-surface-2"
      >
        <LiveDot tone={stats.working ? "accent" : stats.needsYou ? "danger" : "muted"} label={stats.working ? "Working" : "Idle"} />
        <span className="hidden text-muted sm:inline">Activity</span>
        {stats.needsYou ? <span className="font-mono text-[10px] text-danger">{stats.needsYou}</span> : null}
      </button>
      {open ? (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Activity">
          <div className="absolute inset-0 bg-black/50" onClick={() => setOpen(false)} />
          <div className="absolute inset-x-0 bottom-0 flex max-h-[88dvh] flex-col overflow-hidden rounded-t-sheet border-t border-border bg-bg">
            <div className="mx-auto mt-2 h-1 w-10 rounded-full bg-border" aria-hidden />
            <div className="flex items-center justify-between px-4 py-2">
              <span className="text-sm font-semibold">Activity</span>
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close activity"
                className="rounded-full border border-border p-2 text-muted transition hover:text-text"
              >
                <Icon name="close" size={14} />
              </button>
            </div>
            <div className="min-h-0 flex-1">
              <RemoteBody onNavigate={() => setOpen(false)} />
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}
