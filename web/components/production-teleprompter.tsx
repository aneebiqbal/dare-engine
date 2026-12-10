"use client";

/**
 * Full-screen teleprompter for an idea's current script version.
 *
 * Two modes over the same recording plan (GET /production/ideas/{id}/plan):
 *  - Scroll: the whole script scrolls past a reading line, with a marker at
 *    every beat.
 *  - Scenes: one beat at a time with its visual/recording note and shots, and
 *    a "mark scene recorded" tick that is saved to the idea's checklist.
 *
 * Keys: Space play/pause · ↑/↓ speed · ←/→ previous/next beat · +/− text size
 * · M mirror · N notes · J just the line · S switch mode · R mark scene recorded
 * · F full screen · Home back to the start. Respects prefers-reduced-motion
 * (starts in scene mode, never animates on its own) and holds a screen wake
 * lock while open.
 */
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { errorMessage } from "@/lib/research-api";
import { fmtTime, productionApi, type PlanScene, type RecordingPlan } from "./production-api";
import { ScriptSession } from "./script-session";

type Mode = "scroll" | "scenes";
type Settings = {
  speed: number;
  size: number;
  mirror: boolean;
  notes: boolean;
  mode: Mode;
  simplify: boolean;
};

const SETTINGS_KEY = "clipdesk.teleprompter.v1";
const NOTES_KEY = "clipdesk.teleprompter.notes.v1";
const DEFAULTS: Settings = {
  speed: 5,
  size: 56,
  mirror: false,
  notes: true,
  mode: "scenes",
  simplify: false,
};
const SPEED_MIN = 1;
const SPEED_MAX = 20;
const SIZE_MIN = 28;
const SIZE_MAX = 128;
/** Reading line, as a fraction of the viewport height. */
const READ_LINE = 0.36;

function clamp(n: number, lo: number, hi: number) {
  return Math.min(hi, Math.max(lo, n));
}

/** px per second for a speed level; scales with the text size so a level
 *  reads at roughly the same words per minute at any size. */
function pxPerSecond(speed: number, size: number) {
  return speed * size * 0.11;
}

function loadSettings(): Settings {
  if (typeof window === "undefined") return DEFAULTS;
  try {
    const raw = window.localStorage.getItem(SETTINGS_KEY);
    if (!raw) {
      // The narration is the point. On a phone the shot notes would take half
      // the screen, so they start off and are one tap away.
      return { ...DEFAULTS, notes: window.innerWidth >= 1024 };
    }
    const s = JSON.parse(raw) as Partial<Settings>;
    return {
      speed: clamp(Number(s.speed) || DEFAULTS.speed, SPEED_MIN, SPEED_MAX),
      size: clamp(Number(s.size) || DEFAULTS.size, SIZE_MIN, SIZE_MAX),
      mirror: !!s.mirror,
      notes: s.notes !== false,
      mode: s.mode === "scroll" ? "scroll" : "scenes",
      simplify: !!s.simplify,
    };
  } catch {
    return DEFAULTS;
  }
}

function usePrefersReducedMotion() {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => setReduced(mq.matches);
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);
  return reduced;
}

type WakeState = "on" | "unsupported" | "denied" | "off";

/** Keep the screen awake while the teleprompter is open and visible. */
function useWakeLock(active: boolean): WakeState {
  const [state, setState] = useState<WakeState>("off");
  useEffect(() => {
    if (!active) return;
    type Sentinel = { release: () => Promise<void>; addEventListener: (t: string, f: () => void) => void };
    const nav = navigator as Navigator & { wakeLock?: { request: (t: "screen") => Promise<Sentinel> } };
    if (!nav.wakeLock) {
      setState("unsupported");
      return;
    }
    let sentinel: Sentinel | null = null;
    let cancelled = false;
    const acquire = async () => {
      if (document.visibilityState !== "visible") return;
      try {
        sentinel = await nav.wakeLock!.request("screen");
        if (cancelled) {
          void sentinel.release();
          return;
        }
        setState("on");
        sentinel.addEventListener("release", () => {
          if (!cancelled) setState("off");
        });
      } catch {
        setState("denied");
      }
    };
    void acquire();
    const onVisible = () => {
      if (document.visibilityState === "visible") void acquire();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      cancelled = true;
      document.removeEventListener("visibilitychange", onVisible);
      if (sentinel) void sentinel.release().catch(() => undefined);
    };
  }, [active]);
  return state;
}

function isTyping(target: EventTarget | null) {
  const el = target as HTMLElement | null;
  if (!el) return false;
  const tag = el.tagName;
  return tag === "TEXTAREA" || tag === "SELECT" || (tag === "INPUT" && (el as HTMLInputElement).type !== "range") || el.isContentEditable;
}

/* ------------------------------------------------------------ controls */

function Ctl({
  label,
  onClick,
  pressed,
  children,
  title,
}: {
  label: string;
  onClick: () => void;
  pressed?: boolean;
  children: React.ReactNode;
  title?: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      aria-pressed={pressed}
      title={title ?? label}
      className={`min-h-[2.75rem] min-w-[2.75rem] rounded-full border px-3.5 py-1.5 text-sm font-medium transition-colors duration-1 ease-out ${
        pressed ? "border-text bg-text text-bg" : "border-border bg-surface text-text hover:border-text"
      }`}
    >
      {children}
    </button>
  );
}

/* ---------------------------------------------------------- the script */

function BeatBlock({
  scene,
  size,
  notes,
  current,
}: {
  scene: PlanScene;
  size: number;
  notes: boolean;
  current: boolean;
}) {
  return (
    <section data-scene={scene.index} className="pb-[0.9em]" style={{ fontSize: size }}>
      <div
        className={`mb-[0.35em] flex flex-wrap items-baseline gap-x-4 border-t pt-[0.3em] font-mono uppercase tracking-wider ${
          current ? "border-coral-ink text-coral-ink dark:border-coral dark:text-coral" : "border-border text-muted"
        }`}
        style={{ fontSize: Math.max(14, size * 0.28) }}
      >
        <span>
          Beat {scene.index} · <bdi>{scene.beat}</bdi>
        </span>
        <span className="tabular-nums">
          {fmtTime(scene.start_seconds)}
          {scene.duration_seconds ? `–${fmtTime(scene.start_seconds + scene.duration_seconds)}` : ""}
        </span>
        {scene.recorded ? <span className="text-success">✓ recorded</span> : null}
      </div>
      <p dir="auto" className="whitespace-pre-line font-medium leading-[1.4] text-text">
        {scene.narration || "—"}
      </p>
      {notes && scene.visual ? (
        <p
          dir="auto"
          className="mt-[0.4em] border-l-4 border-coral-ink/70 dark:border-coral/70 pl-3 leading-snug text-text"
          style={{ fontSize: Math.max(14, size * 0.36) }}
        >
          <span className="mr-2 font-mono text-[0.8em] uppercase tracking-wider text-muted">Visual</span>
          {scene.visual}
        </p>
      ) : null}
    </section>
  );
}

/* ------------------------------------------------------------ the page */

export function Teleprompter({ ideaId, initialScene }: { ideaId: string; initialScene?: number }) {
  const [plan, setPlan] = useState<RecordingPlan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [settings, setSettings] = useState<Settings>(DEFAULTS);
  const [playing, setPlaying] = useState(false);
  const [sceneIdx, setSceneIdx] = useState(0);
  const [sceneNotes, setSceneNotes] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [fullscreen, setFullscreen] = useState(false);
  const reduced = usePrefersReducedMotion();
  const wake = useWakeLock(plan !== null);
  const scroller = useRef<HTMLDivElement | null>(null);
  const pos = useRef(0);
  const loaded = useRef(false);

  // Settings: restore once, then persist. Reduced motion starts in scene mode.
  useEffect(() => {
    const s = loadSettings();
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    setSettings(reduce && !window.localStorage.getItem(SETTINGS_KEY) ? { ...s, mode: "scenes" } : s);
    loaded.current = true;
  }, []);
  useEffect(() => {
    if (loaded.current) window.localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
  }, [settings]);
  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(NOTES_KEY);
      if (raw) setSceneNotes(JSON.parse(raw) as Record<string, string>);
    } catch {
      /* a bad note cache is ignored */
    }
  }, []);

  useEffect(() => {
    let live = true;
    productionApi
      .plan(ideaId)
      .then((p) => {
        if (!live) return;
        setPlan(p);
        const fromUrl =
          initialScene && initialScene >= 1 && initialScene <= p.scenes.length ? initialScene - 1 : -1;
        const firstOpen = p.scenes.findIndex((s) => !s.recorded);
        setSceneIdx(fromUrl >= 0 ? fromUrl : firstOpen >= 0 ? firstOpen : 0);
      })
      .catch((e) => live && setError(errorMessage(e, "Could not load the script")));
    return () => {
      live = false;
    };
  }, [ideaId, initialScene]);

  // While the script is being written, re-read the plan so the finished scenes
  // appear without a manual refresh; ScriptSession shows the words as they land.
  const writing = plan?.script_state === "generating";
  const reloadPlan = useCallback(() => {
    productionApi
      .plan(ideaId)
      .then((p) => setPlan(p))
      .catch(() => {});
  }, [ideaId]);
  useEffect(() => {
    if (!writing) return;
    let alive = true;
    const id = setInterval(() => {
      productionApi
        .plan(ideaId)
        .then((p) => alive && setPlan(p))
        .catch(() => {});
    }, 2000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [writing, ideaId]);

  const scenes = plan?.scenes ?? [];
  const scene = scenes[sceneIdx] ?? null;
  const update = useCallback((patch: Partial<Settings>) => setSettings((s) => ({ ...s, ...patch })), []);

  // Auto-scroll: one rAF loop while playing. Never runs on its own under
  // reduced motion — the creator has to press play.
  useEffect(() => {
    const el = scroller.current;
    if (!playing || !el) return;
    let last = performance.now();
    let frame = 0;
    pos.current = el.scrollTop;
    const tick = (now: number) => {
      const dt = Math.min(0.1, (now - last) / 1000);
      last = now;
      pos.current += pxPerSecond(settings.speed, settings.size) * dt;
      el.scrollTop = pos.current;
      if (el.scrollTop + el.clientHeight >= el.scrollHeight - 1) {
        setPlaying(false);
        return;
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, settings.speed, settings.size, settings.mode, sceneIdx]);

  // Which beat is on the reading line (scroll mode).
  const [currentBeat, setCurrentBeat] = useState(1);
  const onScroll = useCallback(() => {
    const el = scroller.current;
    if (!el) return;
    if (!playing) pos.current = el.scrollTop;
    const line = el.scrollTop + el.clientHeight * READ_LINE;
    let found = 1;
    el.querySelectorAll<HTMLElement>("[data-scene]").forEach((node) => {
      if (node.offsetTop <= line) found = Number(node.dataset.scene);
    });
    setCurrentBeat(found);
  }, [playing]);

  const jumpToBeat = useCallback(
    (index: number) => {
      const el = scroller.current;
      if (!el) return;
      const node = el.querySelector<HTMLElement>(`[data-scene="${index}"]`);
      if (!node) return;
      const top = Math.max(0, node.offsetTop - el.clientHeight * READ_LINE + 8);
      el.scrollTo({ top, behavior: reduced || playing ? "auto" : "smooth" });
      pos.current = top;
    },
    [reduced, playing],
  );

  const goScene = useCallback(
    (delta: number) => {
      if (!scenes.length) return;
      if (settings.mode === "scenes") {
        setSceneIdx((i) => clamp(i + delta, 0, scenes.length - 1));
        if (scroller.current) scroller.current.scrollTop = 0;
        pos.current = 0;
      } else {
        jumpToBeat(clamp(currentBeat + delta, 1, scenes.length));
      }
    },
    [scenes.length, settings.mode, jumpToBeat, currentBeat],
  );

  const toggleRecorded = useCallback(
    async (target?: PlanScene | null) => {
      const s = target ?? (settings.mode === "scenes" ? scene : scenes[currentBeat - 1]);
      if (!s || saving) return;
      setSaving(true);
      try {
        const next = await productionApi.setChecklist(ideaId, { [s.key]: !s.recorded });
        setPlan(next);
        setStatus(!s.recorded ? `Scene ${s.index} marked recorded` : `Scene ${s.index} unmarked`);
      } catch (e) {
        setStatus(errorMessage(e, "Could not save"));
      } finally {
        setSaving(false);
      }
    },
    [ideaId, saving, scene, scenes, currentBeat, settings.mode],
  );

  const toggleFullscreen = useCallback(() => {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void document.documentElement.requestFullscreen?.().catch(() => undefined);
  }, []);
  useEffect(() => {
    const sync = () => setFullscreen(!!document.fullscreenElement);
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, []);

  // Keyboard control.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || isTyping(e.target)) return;
      const onButton = (e.target as HTMLElement | null)?.tagName === "BUTTON";
      switch (e.key) {
        case " ":
          if (onButton) return;
          e.preventDefault();
          setPlaying((p) => !p);
          break;
        case "ArrowUp":
          e.preventDefault();
          update({ speed: clamp(settings.speed + 1, SPEED_MIN, SPEED_MAX) });
          break;
        case "ArrowDown":
          e.preventDefault();
          update({ speed: clamp(settings.speed - 1, SPEED_MIN, SPEED_MAX) });
          break;
        case "ArrowRight":
        case "PageDown":
          e.preventDefault();
          goScene(1);
          break;
        case "ArrowLeft":
        case "PageUp":
          e.preventDefault();
          goScene(-1);
          break;
        case "+":
        case "=":
          update({ size: clamp(settings.size + 4, SIZE_MIN, SIZE_MAX) });
          break;
        case "-":
        case "_":
          update({ size: clamp(settings.size - 4, SIZE_MIN, SIZE_MAX) });
          break;
        case "m":
        case "M":
          update({ mirror: !settings.mirror });
          break;
        case "n":
        case "N":
          update({ notes: !settings.notes });
          break;
        case "j":
        case "J":
          update({ simplify: !settings.simplify });
          break;
        case "s":
        case "S":
          setPlaying(false);
          update({ mode: settings.mode === "scroll" ? "scenes" : "scroll" });
          break;
        case "r":
        case "R":
          void toggleRecorded();
          break;
        case "f":
        case "F":
          toggleFullscreen();
          break;
        case "Home":
          e.preventDefault();
          setPlaying(false);
          if (settings.mode === "scenes") setSceneIdx(0);
          if (scroller.current) scroller.current.scrollTop = 0;
          pos.current = 0;
          break;
        case "Escape":
          setPlaying(false);
          break;
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [settings, update, goScene, toggleRecorded, toggleFullscreen]);

  const recorded = scenes.filter((s) => s.recorded).length;
  const allRecorded = scenes.length > 0 && recorded === scenes.length;
  const mirrorStyle = settings.mirror ? { transform: "scaleX(-1)" } : undefined;
  const wakeText = useMemo(
    () =>
      ({
        on: "Screen stays on",
        unsupported: "This browser may let the screen sleep",
        denied: "Screen may sleep (wake lock refused)",
        off: "Screen may sleep",
      })[wake],
    [wake],
  );

  if (error) {
    return (
      <main className="flex min-h-screen flex-col items-center justify-center gap-4 bg-bg p-8 text-text">
        <p role="alert" className="text-lg">
          {error}
        </p>
        <Link href="/production" className="inline-flex min-h-[2.75rem] items-center rounded-full border-[1.5px] border-text px-4 text-sm font-[560] transition-colors duration-1 ease-out hover:bg-text hover:text-bg">
          Back to production
        </Link>
      </main>
    );
  }
  if (!plan) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-bg text-muted" aria-busy="true">
        Loading the script…
      </main>
    );
  }
  if (!scenes.length) {
    const writing = plan.script_state === "generating";
    const failed = plan.script_state === "failed";
    return (
      <main className="flex min-h-screen flex-col items-center justify-center gap-4 bg-bg p-8 text-center text-text">
        <span className="cd-index">Teleprompter</span>
        <h1 className="app-h2 max-w-[18ch]">
          {writing ? "Writing the script…" : failed ? "The script could not be written" : "Nothing to read yet"}
        </h1>
        <p className="max-w-[46ch] text-[0.9375rem] leading-[1.55] text-muted">
          {writing
            ? "Your Mac is writing this script now. The hook, scenes and spoken lines appear below as they are written, and each finished section stays on screen while the next one is generated."
            : failed
              ? "The last write did not produce a complete script. Retry it from the script studio."
              : "This idea has no script. Write it first, and it will be here scene by scene, ready to record."}
        </p>
        {failed && plan.script_error ? (
          <p className="max-w-[46ch] text-xs text-danger">{plan.script_error}</p>
        ) : null}
        {writing ? (
          <div className="w-full max-w-[68ch] text-left">
            <ScriptSession status={plan} onFinished={() => void reloadPlan()} />
          </div>
        ) : null}
        <Link
          href={`/research/ideas/${ideaId}?tab=script`}
          className="inline-flex min-h-[3.5rem] items-center rounded-full border-[1.5px] border-text bg-hi px-6 font-[560] text-hi-ink transition-shadow duration-1 ease-out hover:shadow-[4px_4px_0_0_var(--text)]"
        >
          {writing || failed ? "Open the script studio" : "Write the script"}
        </Link>
      </main>
    );
  }

  return (
    <main className="fixed inset-0 flex flex-col bg-bg text-text" aria-label="Teleprompter">
      <h1 className="sr-only">Teleprompter</h1>
      {/* control bar */}
      <div
        className={`flex flex-wrap items-center gap-2 border-b border-border bg-bg px-3 py-2 text-sm ${
          playing ? "opacity-40 hover:opacity-100 focus-within:opacity-100" : ""
        }`}
      >
        <Link href="/production" className="inline-flex min-h-[2.75rem] items-center rounded-full px-3 py-1.5 text-muted transition-colors duration-1 ease-out hover:bg-surface-2 hover:text-text">
          ← Production
        </Link>
        <span className="hidden min-w-0 max-w-[28ch] truncate text-muted md:inline" dir="auto" title={plan.title ?? ""}>
          {plan.title} · v{plan.script_version}
        </span>
        <span className="mx-1 h-5 w-px bg-border" aria-hidden />
        <div role="group" aria-label="Mode" className="flex gap-1">
          <Ctl label="Scroll mode" pressed={settings.mode === "scroll"} onClick={() => update({ mode: "scroll" })}>
            Scroll
          </Ctl>
          <Ctl
            label="Scenes: scene by scene mode"
            pressed={settings.mode === "scenes"}
            onClick={() => {
              setPlaying(false);
              update({ mode: "scenes" });
            }}
          >
            Scenes
          </Ctl>
        </div>
        <Ctl label={playing ? "Pause (Space)" : "Play (Space)"} onClick={() => setPlaying((p) => !p)} pressed={playing}>
          {playing ? "Pause" : "Play"}
        </Ctl>
        <div role="group" aria-label="Speed" className="flex items-center gap-1">
          <Ctl label="Slower (Arrow down)" onClick={() => update({ speed: clamp(settings.speed - 1, SPEED_MIN, SPEED_MAX) })}>
            −
          </Ctl>
          <span className="w-16 text-center tabular-nums" aria-live="polite">
            Speed {settings.speed}
          </span>
          <Ctl label="Faster (Arrow up)" onClick={() => update({ speed: clamp(settings.speed + 1, SPEED_MIN, SPEED_MAX) })}>
            +
          </Ctl>
        </div>
        <label className="flex items-center gap-2 text-text">
          <span className="text-xs uppercase tracking-wider text-muted">Size</span>
          <input
            type="range"
            min={SIZE_MIN}
            max={SIZE_MAX}
            step={4}
            value={settings.size}
            onChange={(e) => update({ size: Number(e.target.value) })}
            aria-label="Text size"
            className="h-11 w-28 accent-text"
          />
        </label>
        <Ctl label="Mirror text (M)" pressed={settings.mirror} onClick={() => update({ mirror: !settings.mirror })}>
          Mirror
        </Ctl>
        <Ctl label="Show visual notes (N)" pressed={settings.notes} onClick={() => update({ notes: !settings.notes })}>
          Notes
        </Ctl>
        <Ctl
          label="Just the line (J)"
          pressed={settings.simplify}
          onClick={() => update({ simplify: !settings.simplify })}
        >
          Just the line
        </Ctl>
        <Ctl label={fullscreen ? "Exit full screen (F)" : "Full screen (F)"} onClick={toggleFullscreen} pressed={fullscreen}>
          {fullscreen ? "Exit full" : "Full screen"}
        </Ctl>
        <span className="ml-auto flex items-center gap-3 text-xs text-muted">
          <span aria-live="polite">{status}</span>
          <span>
            {recorded}/{scenes.length} recorded
          </span>
          <span title="Screen wake lock">{wakeText}</span>
        </span>
      </div>

      {/* Phone recording transport: directly under the controls, above the
          narration, so mark/previous/next are never below the fold. */}
      {scene ? (
        <div className="flex items-stretch gap-2 border-b border-border bg-bg px-3 py-2 lg:hidden">
          <button
            type="button"
            onClick={() => goScene(-1)}
            disabled={sceneIdx === 0}
            className="min-h-[2.75rem] flex-1 rounded-full border border-border bg-surface px-3 py-2 text-sm transition-colors duration-1 ease-out hover:border-text disabled:opacity-40"
          >
            ← Previous
          </button>
          <button
            type="button"
            onClick={() => void toggleRecorded(scene)}
            disabled={saving}
            aria-pressed={scene.recorded}
            className={`min-h-[2.75rem] flex-[2] rounded-full border-[1.5px] border-text px-3 py-2 text-sm font-[560] transition-[transform,box-shadow] duration-1 ease-out active:scale-[0.97] disabled:opacity-50 ${
              scene.recorded ? "bg-text text-bg" : "bg-hi text-hi-ink hover:shadow-[4px_4px_0_0_var(--text)]"
            }`}
          >
            {saving ? "Saving…" : scene.recorded ? "✓ Recorded" : "Mark recorded"}
          </button>
          <button
            type="button"
            onClick={() => goScene(1)}
            disabled={sceneIdx >= scenes.length - 1}
            className="min-h-[2.75rem] flex-1 rounded-full border border-border bg-surface px-3 py-2 text-sm transition-colors duration-1 ease-out hover:border-text disabled:opacity-40"
          >
            Next →
          </button>
        </div>
      ) : null}

      {plan.experiment_status === "PROPOSED_EXPERIMENT" ? (
        <p className="border-b border-needs/40 bg-needs/10 px-4 py-2 text-sm text-text">
          PROPOSED_EXPERIMENT. This test has not been run. Say what you will do. Do not state a measured result.
        </p>
      ) : null}

      {settings.mode === "scroll" ? (
        <div className="relative min-h-0 flex-1">
          {/* reading line */}
          <div
            aria-hidden
            className="pointer-events-none absolute inset-x-0 z-10 border-y border-coral-ink/40 bg-coral-ink/10 dark:border-coral/40 dark:bg-coral/10"
            style={{ top: `calc(${READ_LINE * 100}% - 0.2em)`, height: "1.6em", fontSize: settings.size }}
          />
          <div
            ref={scroller}
            onScroll={onScroll}
            className="h-full overflow-y-auto px-[6vw]"
            tabIndex={0}
            aria-label="Script"
          >
            <div className="mx-auto max-w-[min(92vw,1400px)]" style={mirrorStyle}>
              <div style={{ height: `${READ_LINE * 100}vh` }} aria-hidden />
              {plan.hook ? (
                <p dir="auto" className="mb-[0.8em] leading-[1.4] text-text" style={{ fontSize: settings.size * 0.8 }}>
                  <span className="mr-3 font-mono text-[0.4em] uppercase tracking-wider text-coral-ink dark:text-coral">Hook</span>
                  {plan.hook}
                </p>
              ) : null}
              {scenes.map((s) => (
                <BeatBlock key={s.key} scene={s} size={settings.size} notes={settings.notes} current={s.index === currentBeat} />
              ))}
              <p className="py-[0.5em] text-center font-mono text-muted" style={{ fontSize: Math.max(14, settings.size * 0.3) }}>
                — end of script —
              </p>
              <div style={{ height: "70vh" }} aria-hidden />
            </div>
          </div>
        </div>
      ) : scene ? (
        <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
          <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto px-[5vw] py-8" tabIndex={0} aria-label={`Scene ${scene.index}`}>
            <div style={mirrorStyle}>
              <p className="mb-4 font-mono text-sm uppercase tracking-wider text-coral-ink dark:text-coral">
                Scene {scene.index} of {scenes.length} · <bdi>{scene.beat}</bdi> · {fmtTime(scene.start_seconds)}
                {scene.duration_seconds ? ` · ${scene.duration_seconds}s` : ""}
              </p>
              <p dir="auto" className="whitespace-pre-line font-medium leading-[1.4]" style={{ fontSize: settings.size }}>
                {scene.narration || "—"}
              </p>
              <div style={{ height: "40vh" }} aria-hidden />
            </div>
          </div>
          {/* The notes only take the screen when they are asked for; otherwise
              the narration keeps the whole instrument. */}
          {settings.notes && !settings.simplify ? (
          <aside
            className="flex max-h-[32vh] shrink-0 flex-col gap-4 overflow-y-auto border-t border-border bg-surface-2 p-5 lg:max-h-none lg:w-[360px] lg:border-l lg:border-t-0"
            aria-label="Recording note"
          >
            {settings.notes && !settings.simplify ? (
              <dl className="flex flex-col gap-3">
                {(
                  [
                    ["Purpose", scene.purpose],
                    ["Show", scene.show || scene.visual],
                    ["Action", scene.action],
                    ["Camera", scene.camera],
                    ["On screen", scene.on_screen],
                    ["B-roll", scene.broll],
                    ["Editing", scene.editing],
                    ["Sound / humor", scene.sound],
                    ["Transition", scene.transition],
                  ] as const
                )
                  .filter(([, value]) => value)
                  .map(([label, value]) => (
                    <div key={label}>
                      <dt className="mb-1 font-mono text-xs uppercase tracking-wider text-muted">{label}</dt>
                      <dd dir="auto" className="text-base leading-snug text-text">
                        {value}
                      </dd>
                    </div>
                  ))}
              </dl>
            ) : null}
            {settings.notes && !settings.simplify && scene.shots.length ? (
              <div>
                <h2 className="mb-1 font-mono text-xs uppercase tracking-wider text-muted">Shots</h2>
                <ul className="list-disc pl-5 text-sm text-text">
                  {scene.shots.map((s) => (
                    <li key={s.key} dir="auto">
                      {s.text}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            {settings.notes && !settings.simplify && scene.shorts.length ? (
              <div>
                <h2 className="mb-1 font-mono text-xs uppercase tracking-wider text-muted">Shorts from this beat</h2>
                <ul className="list-disc pl-5 text-sm text-text">
                  {scene.shorts.map((t) => (
                    <li key={t} dir="auto">
                      {t}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            {settings.notes ? (
              <label className="flex flex-col gap-1 text-xs text-muted">
                Your note
                <textarea
                  dir="auto"
                  value={sceneNotes[`${ideaId}:${scene.key}`] ?? ""}
                  onChange={(e) => {
                    const value = e.target.value;
                    const key = `${ideaId}:${scene.key}`;
                    setSceneNotes((prev) => {
                      const next = { ...prev, [key]: value };
                      window.localStorage.setItem(NOTES_KEY, JSON.stringify(next));
                      return next;
                    });
                  }}
                  rows={3}
                  className="resize-y rounded-[10px] border border-border bg-surface-2 px-3 py-2 text-sm text-text placeholder:text-muted"
                  placeholder="A reminder for this scene"
                />
              </label>
            ) : null}
            <p className="text-xs text-muted">
              {scene.words} words
              {scene.duration_seconds ? ` · planned ${scene.duration_seconds}s` : ""}
            </p>
            <button
              type="button"
              onClick={() => void toggleRecorded(scene)}
              disabled={saving}
              aria-pressed={scene.recorded}
              className={`hidden min-h-[3.5rem] rounded-full border-[1.5px] border-text px-6 text-base font-[560] transition-[transform,box-shadow] duration-1 ease-out active:scale-[0.97] disabled:opacity-50 lg:block ${
                scene.recorded ? "bg-text text-bg" : "bg-hi text-hi-ink hover:shadow-[4px_4px_0_0_var(--text)]"
              }`}
            >
              {saving ? "Saving…" : scene.recorded ? "✓ Scene recorded (R to undo)" : "Mark scene recorded (R)"}
            </button>
            <div className="hidden gap-2 lg:flex">
              <button
                type="button"
                onClick={() => goScene(-1)}
                disabled={sceneIdx === 0}
                className="min-h-[2.75rem] flex-1 rounded-full border border-border bg-surface px-3 py-2 text-sm transition-colors duration-1 ease-out hover:border-text disabled:opacity-40"
              >
                ← Previous
              </button>
              <button
                type="button"
                onClick={() => goScene(1)}
                disabled={sceneIdx >= scenes.length - 1}
                className="min-h-[2.75rem] flex-1 rounded-full border border-border bg-surface px-3 py-2 text-sm transition-colors duration-1 ease-out hover:border-text disabled:opacity-40"
              >
                Next →
              </button>
            </div>
            <ol className="flex flex-wrap gap-1.5" aria-label="Scenes">
              {scenes.map((s, i) => (
                <li key={s.key}>
                  <button
                    type="button"
                    onClick={() => setSceneIdx(i)}
                    aria-current={i === sceneIdx ? "step" : undefined}
                    title={`${s.index}. ${s.beat}${s.recorded ? " (recorded)" : ""}`}
                    className={`min-h-[2.75rem] min-w-[2.75rem] rounded-full px-2 font-mono text-xs tabular-nums ${
                      i === sceneIdx
                        ? "bg-text text-bg"
                        : s.recorded
                          ? "bg-success text-bg"
                          : "bg-surface-2 text-text hover:bg-surface-3"
                    }`}
                  >
                    {s.recorded ? "✓" : s.index}
                  </button>
                </li>
              ))}
            </ol>
            {allRecorded ? (
              <p className="rounded bg-success-soft dark:bg-success/30 p-3 text-sm text-text">
                Every scene is recorded. On the{" "}
                <Link href="/production" className="underline">
                  production board
                </Link>{" "}
                you can now move this card to “Recording & edit”.
              </p>
            ) : null}
          </aside>
          ) : null}
        </div>
      ) : null}

      <footer className="flex flex-wrap gap-x-4 gap-y-1 border-t border-border px-3 py-1.5 font-mono text-[11px] text-text/75">
        <span>Space play/pause</span>
        <span>↑↓ speed</span>
        <span>←→ beat</span>
        <span>+/− size</span>
        <span>M mirror</span>
        <span>N notes</span>
        <span>J just the line</span>
        <span>S mode</span>
        <span>R recorded</span>
        <span>F full screen</span>
        {reduced ? <span className="text-coral-ink dark:text-coral">Reduced motion: nothing moves until you press play</span> : null}
      </footer>
    </main>
  );
}
