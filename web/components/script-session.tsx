"use client";

import { useEffect, useRef, useState } from "react";
import { LiveDot } from "./work";

/**
 * One continuous script-writing session.
 *
 * A regeneration is a durable `script_write` mission that makes a series of
 * device calls (outline, narration, treatment, production package). Only the
 * child device job streams text, and the child changes as the mission moves
 * forward. This component follows the parent, keeps every section already
 * generated, and renders the model's creative content — never raw JSON as the
 * primary view.
 */

export type ScriptSessionStatus = {
  script_state?: string | null;
  script_job_id?: string | null;
  script_parent_id?: string | null;
  script_progress?: { outline?: unknown; beats?: unknown } | null;
  script_error?: string | null;
};

type LiveJob = {
  id: string;
  state: string;
  stage: string | null;
  task: string | null;
  inference?: boolean;
  model: string | null;
  error: string | null;
  queue_ahead: number | null;
  live: {
    text: string | null;
    tokens: number | null;
    elapsed_ms: number | null;
    first_token_ms: number | null;
    tokens_per_second: number | null;
    model: string | null;
    phase: string;
  } | null;
};

type Beat = {
  key: string;
  beat: string;
  point: string;
  narration: string;
  visual: string;
  duration: number | null;
};

type Scene = {
  n: number;
  purpose: string;
  narration: string;
  show: string;
  camera: string;
  broll: string;
  editing: string;
  sound: string;
  transition: string;
};

type Creative = {
  hook: string;
  angle: string;
  whyNow: string;
  audience: string;
  payoff: string;
  tone: string;
  premise: string;
  viewerPromise: string;
  creativeDirection: string;
  effort: string;
  thumbnail: string;
  titles: string[];
  description: string;
  beats: Beat[];
  scenes: Scene[];
  shots: string[];
  broll: string[];
};

const EMPTY: Creative = {
  hook: "", angle: "", whyNow: "", audience: "", payoff: "", tone: "",
  premise: "", viewerPromise: "", creativeDirection: "", effort: "",
  thumbnail: "", titles: [], description: "", beats: [], scenes: [],
  shots: [], broll: [],
};

const TASK_LABEL: Record<string, string> = {
  video_script: "Writing the outline",
  video_script_part: "Writing the spoken narration",
  story_treatment: "Directing the treatment",
  production_package: "Filling the production package",
  production_package_fill: "Filling the production package",
  script_write: "Writing the script",
};

const POLL_MS = 1500;

function seconds(ms: number | null | undefined): string | null {
  if (ms == null) return null;
  const s = ms / 1000;
  return s < 60 ? `${s.toFixed(s < 10 ? 1 : 0)}s` : `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`;
}

const str = (v: unknown): string => (typeof v === "string" ? v.trim() : "");
const list = (v: unknown): string[] =>
  Array.isArray(v) ? v.map((x) => str(x)).filter(Boolean) : [];

/** A leading number identifies a beat across calls ("4. The necessity…" -> "4"). */
function beatKey(name: unknown): string {
  const m = String(name ?? "").match(/^\s*(\d+)/);
  return m ? m[1] : String(name ?? "").trim().toLowerCase();
}

const nums = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

/** The longest balanced `{...}` prefix, so a half-written reply still parses. */
function extractJson(text: string): Record<string, unknown> | null {
  const trimmed = (text ?? "").trim();
  if (!trimmed) return null;
  try {
    const direct = JSON.parse(trimmed);
    return direct && typeof direct === "object" ? direct : null;
  } catch {
    /* fall through to a balanced-prefix scan */
  }
  const start = trimmed.indexOf("{");
  if (start < 0) return null;
  let depth = 0;
  let inStr = false;
  let esc = false;
  for (let i = start; i < trimmed.length; i += 1) {
    const ch = trimmed[i];
    if (inStr) {
      if (esc) esc = false;
      else if (ch === "\\") esc = true;
      else if (ch === '"') inStr = false;
      continue;
    }
    if (ch === '"') inStr = true;
    else if (ch === "{") depth += 1;
    else if (ch === "}") {
      depth -= 1;
      if (depth === 0) {
        try {
          const cut = JSON.parse(trimmed.slice(start, i + 1));
          return cut && typeof cut === "object" ? cut : null;
        } catch {
          return null;
        }
      }
    }
  }
  return null;
}

/** Merge one parsed reply into the accumulated creative content. Idempotent. */
function mergeCreative(acc: Creative, obj: Record<string, unknown> | null): Creative {
  if (!obj) return acc;
  const pick = (key: keyof Creative, value: unknown) => {
    const s = str(value);
    if (s) (acc[key] as string) = s;
  };
  ["hook", "angle", "whyNow", "audience", "payoff", "tone", "premise",
   "viewerPromise", "creativeDirection", "effort", "thumbnail", "description"]
    .forEach((k) => pick(k as keyof Creative, obj[k]));
  acc.hook = str(obj.hook) || acc.hook;
  acc.creativeDirection = str(obj.creative_direction) || acc.creativeDirection;
  acc.whyNow = str(obj.why_now) || acc.whyNow;
  acc.viewerPromise = str(obj.viewer_promise) || acc.viewerPromise;
  acc.titles = list(obj.alternative_titles).length ? list(obj.alternative_titles) : acc.titles;

  const byKey = new Map(acc.beats.map((b) => [b.key, b]));
  for (const raw of Array.isArray(obj.beats) ? obj.beats : []) {
    if (!raw || typeof raw !== "object") continue;
    const b = raw as Record<string, unknown>;
    const key = beatKey(b.beat || b.number);
    let beat = byKey.get(key);
    if (!beat) {
      beat = { key, beat: "", point: "", narration: "", visual: "", duration: null };
      byKey.set(key, beat);
      acc.beats.push(beat);
    }
    beat.beat = str(b.beat) || beat.beat;
    beat.point = str(b.point) || str(b.purpose) || beat.point;
    beat.visual = str(b.visual) || str(b.show) || beat.visual;
    beat.duration = nums(b.duration_seconds) ?? beat.duration;
    const sentences = list(b.sentences);
    const narration = sentences.length ? sentences.join("\n") : str(b.narration);
    // A repair only ever replaces a beat with a longer one; keep that rule here.
    if (narration && narration.length > beat.narration.length) beat.narration = narration;
  }

  const sceneMap = new Map(acc.scenes.map((s) => [s.n, s]));
  for (const raw of Array.isArray(obj.scenes) ? obj.scenes : []) {
    if (!raw || typeof raw !== "object") continue;
    const s = raw as Record<string, unknown>;
    const n = typeof s.number === "number" ? s.number : sceneMap.size + 1;
    let scene = sceneMap.get(n);
    if (!scene) {
      scene = { n, purpose: "", narration: "", show: "", camera: "", broll: "", editing: "", sound: "", transition: "" };
      sceneMap.set(n, scene);
      acc.scenes.push(scene);
    }
    scene.purpose = str(s.purpose) || scene.purpose;
    scene.show = str(s.show) || scene.show;
    scene.camera = str(s.camera) || scene.camera;
    scene.broll = str(s.broll) || scene.broll;
    scene.editing = str(s.editing) || scene.editing;
    scene.sound = str(s.sound) || scene.sound;
    scene.transition = str(s.transition) || scene.transition;
    const narration = str(s.narration);
    if (narration && narration.length > scene.narration.length) scene.narration = narration;
  }

  const shots = list(obj.shot_list);
  if (shots.length) acc.shots = shots;
  const broll = list(obj.broll_requirements);
  if (broll.length) acc.broll = broll;
  return acc;
}

const mergeProgress = (acc: Creative, progress: ScriptSessionStatus["script_progress"]): Creative => {
  if (!progress) return acc;
  acc = mergeCreative(acc, progress.outline as Record<string, unknown> | null);
  const beats = Array.isArray(progress.beats) ? progress.beats : [];
  const synthetic = { beats };
  return mergeCreative(acc, synthetic);
};

async function fetchLive(jobId: string, signal: AbortSignal): Promise<LiveJob | null> {
  const res = await fetch(`/api/me/jobs/${encodeURIComponent(jobId)}/live`, { cache: "no-store", signal });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as LiveJob;
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-1.5 border-b border-border pb-3 last:border-0">
      <h4 className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">{title}</h4>
      {children}
    </section>
  );
}

/**
 * Follow one script mission across every child job and render the creative
 * content as it lands. `poll` is the surface's own status read, so no second
 * scheduler is introduced.
 */
export function ScriptSession({
  status,
  onFinished,
}: {
  status: ScriptSessionStatus | null;
  onFinished?: (status: ScriptSessionStatus) => void;
}) {
  const [creative, setCreative] = useState<Creative>(EMPTY);
  const [child, setChild] = useState<LiveJob | null>(null);
  const [raw, setRaw] = useState("");
  const [saved, setSaved] = useState(false);
  const finished = useRef(false);
  const seeded = useRef<string | null>(null);
  const onFinishedRef = useRef(onFinished);
  onFinishedRef.current = onFinished;

  const generating = status?.script_state === "generating";

  /* Sections already persisted across a park or a failed attempt. */
  const progress = status?.script_progress ?? null;
  const progressKey =
    progress == null
      ? null
      : `${Boolean(progress.outline)}:${Array.isArray(progress.beats) ? progress.beats.length : 0}`;
  useEffect(() => {
    if (!progress || seeded.current === progressKey) return;
    seeded.current = progressKey;
    setCreative((prev) => mergeProgress({ ...prev, beats: [...prev.beats], scenes: [...prev.scenes] }, progress));
    setSaved(true);
  }, [progress, progressKey]);

  /* Completion belongs to the parent mission, never to one child finishing. */
  useEffect(() => {
    if (!status || status.script_state === "generating" || finished.current) return;
    finished.current = true;
    onFinishedRef.current?.(status);
  }, [status]);

  /* Reset the finish latch when a new generation starts so a later completion
     can announce again without remounting this component. */
  useEffect(() => {
    if (generating) finished.current = false;
  }, [generating]);

  /* The active child's live text. The accumulated content is never cleared, so
     a child change or a reconnect never blanks what is already generated. */
  const childId = status?.script_job_id ?? null;
  useEffect(() => {
    if (!childId || !generating) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const ctrl = new AbortController();
    const tick = async () => {
      try {
        const next = await fetchLive(childId, ctrl.signal);
        if (!live) return;
        if (next) {
          setChild(next);
          const text = next.live?.text ?? "";
          setRaw(text);
          if (text) {
            const parsed = extractJson(text);
            if (parsed) {
              setCreative((prev) => mergeCreative({ ...prev, beats: [...prev.beats], scenes: [...prev.scenes] }, parsed));
            }
          }
        }
      } catch {
        /* a dropped poll is retried; the content already shown stays */
      }
      if (live) timer = setTimeout(tick, POLL_MS);
    };
    void tick();
    return () => {
      live = false;
      ctrl.abort();
      if (timer) clearTimeout(timer);
    };
  }, [childId, generating]);

  const label = (child?.task && TASK_LABEL[child.task]) || "Writing the script";
  const state = status?.script_state;
  let phase: string;
  if (!status) phase = "Connecting…";
  else if (state !== "generating") phase = state === "ready" ? "Complete" : state === "failed" ? "Failed" : "Idle";
  else if (child?.state === "queued") {
    phase = child.queue_ahead
      ? `Waiting — ${child.queue_ahead} AI task${child.queue_ahead === 1 ? "" : "s"} ahead on your computer`
      : "Waiting for your computer to pick it up";
  } else if (child?.state === "failed") phase = child.error ?? "Failed";
  else if (!child?.live || child.live.phase === "waiting") phase = "Model is starting";
  else phase = "Writing";

  const facts = child?.live
    ? [
        child.live.model ?? child.model,
        child.live.tokens ? `${child.live.tokens} tokens` : null,
        child.live.tokens_per_second ? `${child.live.tokens_per_second} tok/s` : null,
        child.live.first_token_ms != null ? `first word after ${seconds(child.live.first_token_ms)}` : null,
        child.live.elapsed_ms != null ? `${seconds(child.live.elapsed_ms)} total` : null,
      ].filter(Boolean)
    : [];

  const spoken = creative.beats.filter((b) => b.narration);
  const partial = creative.beats.filter((b) => b.narration && b.narration.split(/\s+/).length < 12);

  return (
    <div className="flex flex-col gap-4" aria-live="polite">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
        {state === "generating" ? (
          <LiveDot tone={accentTone(phase)} label="live" />
        ) : (
          <LiveDot tone={state === "ready" ? "success" : state === "failed" ? "danger" : "muted"} label={state ?? "idle"} />
        )}
        <span className="font-medium text-text">{label}</span>
        <span className="text-muted">· {phase}</span>
        {saved ? <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">· saved sections</span> : null}
      </div>

      {status?.script_error && state !== "generating" ? (
        <p className="text-xs text-danger">{status.script_error}</p>
      ) : null}

      {creative.hook ? (
        <div className="flex flex-col gap-1">
          <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-accent">Hook</span>
          <p className="font-display text-[1.35rem] font-semibold leading-[1.1] tracking-[-0.02em] text-text">
            {creative.hook}
          </p>
        </div>
      ) : null}

      {[["Angle", creative.angle], ["Audience", creative.audience], ["Why now", creative.whyNow],
        ["Payoff", creative.payoff], ["Tone", creative.tone], ["Premise", creative.premise],
        ["Viewer promise", creative.viewerPromise], ["Creative direction", creative.creativeDirection]]
        .filter(([, v]) => Boolean(v))
        .map(([k, v]) => (
          <div key={k} className="flex flex-col gap-0.5">
            <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">{k}</span>
            <p className="text-[0.9375rem] leading-[1.5] text-text">{v}</p>
          </div>
        ))}

      {creative.beats.length ? (
        <Section title={`Scenes · ${spoken.length}/${creative.beats.length} spoken`}>
          <ol className="flex flex-col gap-3">
            {creative.beats.map((b) => (
              <li key={b.key} className="flex flex-col gap-1">
                <div className="flex flex-wrap items-baseline gap-x-2">
                  <span className="font-medium text-text">{b.beat || `Scene ${b.key}`}</span>
                  <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">
                    {b.narration
                      ? b.narration.split(/\s+/).length < 12 ? "partial narration" : "spoken"
                      : "outline"}
                  </span>
                  {b.duration != null ? <span className="font-mono text-[10px] text-muted">{b.duration}s</span> : null}
                </div>
                {b.point ? <p className="text-xs text-muted">{b.point}</p> : null}
                {b.narration ? (
                  <p className="text-[0.9375rem] leading-[1.55] text-text">{b.narration}</p>
                ) : null}
                {b.visual ? <p className="text-xs text-muted">Visual · {b.visual}</p> : null}
              </li>
            ))}
          </ol>
        </Section>
      ) : null}

      {creative.scenes.length ? (
        <Section title={`Treatment · ${creative.scenes.length} scenes`}>
          <ol className="flex flex-col gap-3">
            {creative.scenes.map((s) => (
              <li key={s.n} className="flex flex-col gap-1">
                <span className="font-medium text-text">Scene {s.n}</span>
                {s.purpose ? <p className="text-xs text-muted">{s.purpose}</p> : null}
                {s.narration ? <p className="text-[0.9375rem] leading-[1.55] text-text">{s.narration}</p> : null}
                {[["Show", s.show], ["Camera", s.camera], ["B-roll", s.broll], ["Editing", s.editing],
                  ["Sound", s.sound], ["Transition", s.transition]]
                  .filter(([, v]) => Boolean(v))
                  .map(([k, v]) => <p key={k} className="text-xs text-muted">{k} · {v}</p>)}
              </li>
            ))}
          </ol>
        </Section>
      ) : null}

      {creative.titles.length || creative.thumbnail || creative.description ? (
        <Section title="Production package">
          {creative.thumbnail ? <p className="text-xs text-muted">Thumbnail · {creative.thumbnail}</p> : null}
          {creative.titles.map((t) => <p key={t} className="text-[0.9375rem] text-text">{t}</p>)}
          {creative.description ? <p className="text-xs text-muted">{creative.description}</p> : null}
        </Section>
      ) : null}

      {creative.shots.length ? (
        <Section title={`Shots · ${creative.shots.length}`}>
          <ul className="flex flex-col gap-1">
            {creative.shots.map((s) => <li key={s} className="text-xs text-muted">{s}</li>)}
          </ul>
        </Section>
      ) : null}

      {!creative.hook && !creative.beats.length && !creative.scenes.length ? (
        <p className="text-xs text-muted">
          {state === "generating"
            ? "Nothing to read yet — the first section appears here as soon as the model starts."
            : "No script content yet."}
        </p>
      ) : null}

      <details className="flex flex-col gap-1 border-t border-border pt-2">
        <summary className="cursor-pointer font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
          Diagnostics {facts.length ? `· ${facts.join(" · ")}` : ""}
        </summary>
        {facts.length ? <p className="font-mono text-[11px] text-muted">{facts.join(" · ")}</p> : null}
        {raw ? (
          <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-md bg-surface-2 p-3 font-mono text-[11px] leading-relaxed text-muted">
            {raw}
          </pre>
        ) : null}
      </details>
    </div>
  );
}

function accentTone(phase: string): "accent" | "muted" {
  return phase === "Waiting for your computer to pick it up" || phase === "Model is starting"
    ? "muted"
    : "accent";
}
