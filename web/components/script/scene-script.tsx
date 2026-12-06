"use client";

// Scene-by-scene script view (round 4, contract #5). What the creator SAYS
// is shown as short spoken lines, visually separate from how the scene is
// PRODUCED (show, action, camera, b-roll, edit, sound, humor, transition).
// Scenes that wait for a real result show the placeholder the creator fills
// after recording. Per-scene "Rewrite lines" / "Simplify directions" store a
// new version (old versions are kept); the critic is advisory.
//
// Mount: <SceneScript ideaId={id} onChanged={reload} /> (H mounts it).

import { useCallback, useEffect, useRef, useState } from "react";
import { Badge, Button, Card, Input, Notice } from "../ui";
import {
  sceneApi,
  sceneErrorMessage,
  type CritiqueResult,
  type HonestyFix,
  type Scene,
  type SceneClaim,
  type SceneStudioRun,
  type SceneView,
} from "./scene-api";

const POLL_MS = 2000;

function clock(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

const DIRECTION_FIELDS: { key: keyof Scene; label: string }[] = [
  { key: "show", label: "Show" },
  { key: "action", label: "Do" },
  { key: "camera", label: "Camera" },
  { key: "edit", label: "Edit" },
  { key: "sound_cue", label: "Sound" },
  { key: "humor_cue", label: "Humor" },
  { key: "transition", label: "Transition" },
];

const CLAIM_LABEL: Record<string, string> = {
  SUPPORTED: "supported",
  PARTIALLY_SUPPORTED: "partly supported",
  UNSUPPORTED: "unsupported",
  DISPUTED: "disputed",
  CREATOR_VERIFICATION_REQUIRED: "needs your check",
};

export type SceneScriptProps = {
  ideaId: string;
  /** Called after a scene edit stored a new version. */
  onChanged?: () => void;
  /** Hide the edit buttons (e.g. a read-only recording view). */
  readOnly?: boolean;
  /** Only render these scene indexes (0-based), e.g. the one being recorded. */
  onlyScenes?: number[];
};

export function SceneScript({ ideaId, onChanged, readOnly = false, onlyScenes }: SceneScriptProps) {
  const [view, setView] = useState<SceneView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [critique, setCritique] = useState<CritiqueResult | null>(null);
  const lastState = useRef<string | null>(null);

  const load = useCallback(async () => {
    try {
      const v = await sceneApi.view(ideaId);
      setView(v);
      setError(null);
      const run = v.studio;
      const key = run ? `${run.action}:${run.state}:${run.finished_at ?? ""}` : null;
      if (run && run.state !== "running" && lastState.current && lastState.current !== key) {
        if (run.action === "critique_script" && run.state === "done" && run.result) {
          setCritique(run.result as unknown as CritiqueResult);
        }
        if (run.state === "done" && run.action !== "critique_script") onChanged?.();
      }
      lastState.current = key;
    } catch (e) {
      setError(sceneErrorMessage(e, "Could not load the scenes"));
    }
  }, [ideaId, onChanged]);

  useEffect(() => {
    void load();
  }, [load]);

  const running = view?.studio?.state === "running";
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => void load(), POLL_MS);
    return () => clearInterval(t);
  }, [running, load]);

  const start = useCallback(
    async (key: string, call: () => Promise<unknown>) => {
      setBusy(key);
      try {
        await call();
        lastState.current = "started";
        await load();
      } catch (e) {
        setError(sceneErrorMessage(e, "Could not start the action"));
      } finally {
        setBusy(null);
      }
    },
    [load],
  );

  if (error && !view) {
    return (
      <Notice tone="warn">
        {error}{" "}
        <button type="button" className="underline" onClick={() => void load()}>
          Retry
        </button>
      </Notice>
    );
  }
  if (!view) {
    return (
      <div className="h-24 animate-pulse rounded-md bg-surface-2" role="status" aria-busy="true" aria-label="Loading scenes" />
    );
  }

  const scenes = view.scenes.filter((_, i) => !onlyScenes || onlyScenes.includes(i));
  const totalSeconds = view.scenes.reduce((sum, s) => sum + (s.duration_s || 0), 0);
  const failed = view.quality.checks.filter((c) => !c.ok);
  const run = view.studio;

  return (
    <section className="flex flex-col gap-4" aria-label="Scene-by-scene script">
      <Card>
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-base font-semibold text-text">Scene-by-scene script</h3>
          <Badge tone={view.quality.passed ? "success" : "needs"}>quality {view.quality.score}</Badge>
          <Badge>
            {view.scenes.length} scenes · {clock(totalSeconds)}
          </Badge>
          {view.quality.stats.result_scenes ? (
            <Badge tone="needs">{view.quality.stats.result_scenes} wait for your result</Badge>
          ) : null}
          {!readOnly ? (
            <Button
              size="sm"
              variant="ghost"
              className="ml-auto"
              disabled={running || busy !== null}
              onClick={() => void start("critic", () => sceneApi.critique(ideaId))}
            >
              Run script critic
            </Button>
          ) : null}
        </div>
        {failed.length ? (
          <ul className="mt-3 flex flex-col gap-1 text-sm text-muted">
            {failed.map((c) => (
              <li key={c.id}>
                <span className={c.blocking ? "text-danger" : "text-needs"}>{c.label}:</span> {c.detail}
                {c.scenes.length ? <span className="text-muted"> (scene {c.scenes.join(", ")})</span> : null}
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-2 text-sm text-muted">Every check passed: short lines, complete scenes, no essay phrases.</p>
        )}
        {view.derived ? (
          <p className="mt-2 text-xs text-muted">
            This script was written before scenes existed: the scenes are derived from its beats and have no production
            directions yet. Simplify or rewrite a scene to store it as a scene.
          </p>
        ) : null}
      </Card>

      {run ? <RunBanner run={run} /> : null}
      {error ? <Notice tone="warn">{error}</Notice> : null}
      {critique ? <CritiquePanel critique={critique} onClose={() => setCritique(null)} /> : null}
      {view.honesty_fixes.length ? <HonestyFixes fixes={view.honesty_fixes} /> : null}

      <ol className="flex flex-col gap-4">
        {scenes.map((scene) => {
          const index = view.scenes.indexOf(scene);
          const claims = view.claims_by_scene[String(scene.n)] ?? [];
          return (
            <SceneCard
              key={scene.n}
              scene={scene}
              claims={claims}
              readOnly={readOnly}
              disabled={running || busy !== null}
              busyKey={busy}
              onRewrite={(instruction) =>
                void start(`rewrite:${index}`, () => sceneApi.rewriteScene(ideaId, index, instruction))
              }
              onSimplify={() => void start(`simplify:${index}`, () => sceneApi.simplifyScene(ideaId, index))}
            />
          );
        })}
      </ol>
    </section>
  );
}

function RunBanner({ run }: { run: SceneStudioRun }) {
  if (run.state === "running") {
    return (
      <Notice>
        {run.label} is running
        {typeof run.params?.scene_index === "number" ? ` on scene ${run.params.scene_index + 1}` : ""}
        {typeof run.seconds_left === "number" ? ` (${run.seconds_left}s left)` : ""}. A new version is stored when it
        finishes; nothing changes until then.
      </Notice>
    );
  }
  if (run.state === "failed") {
    return (
      <Notice tone="warn">
        {run.label} failed: {run.error}
      </Notice>
    );
  }
  return null;
}

function HonestyFixes({ fixes }: { fixes: HonestyFix[] }) {
  const [open, setOpen] = useState(false);
  return (
    <Card className="ring-1 ring-needs/40">
      <button type="button" className="text-left text-sm text-text" onClick={() => setOpen((o) => !o)}>
        <Badge tone="needs">honesty</Badge>{" "}
        {fixes.length} line(s) the writer invented were taken out (results, reactions, interviews or personal stories
        you haven&apos;t supplied). {open ? "Hide" : "Show"}
      </button>
      {open ? (
        <ul className="mt-3 flex flex-col gap-2 text-sm">
          {fixes.map((f, i) => (
            <li key={i} className="text-muted">
              Scene {f.scene}: <s>{f.line}</s> <span className="text-xs">({f.reason}</span>
              <span className="text-xs">
                {f.action === "moved_to_result_placeholder" ? "; this scene now waits for your real result)" : ")"}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}

function CritiquePanel({ critique, onClose }: { critique: CritiqueResult; onClose: () => void }) {
  return (
    <Card>
      <div className="flex items-center gap-2">
        <Badge tone="accent">critic</Badge>
        <span className="text-sm text-muted">advisory: nothing was changed</span>
        <Button size="sm" variant="ghost" className="ml-auto" onClick={onClose}>
          Close
        </Button>
      </div>
      <p className="mt-2 text-sm text-text">{critique.overall}</p>
      <p className="mt-1 text-xs text-muted">
        Promise kept in the opening: {critique.promise_kept === null ? "not judged" : critique.promise_kept ? "yes" : "no"}
        {" · "}Satisfying payoff:{" "}
        {critique.payoff_satisfying === null ? "not judged" : critique.payoff_satisfying ? "yes" : "no"}
      </p>
      <ul className="mt-2 flex flex-col gap-1 text-sm">
        {critique.scenes.map((s) => (
          <li key={s.n}>
            <span className="font-mono text-xs text-muted">scene {s.n} · {s.naturalness}/5</span>{" "}
            {s.problem ? <span className="text-text">{s.problem}</span> : null}
            {s.fix ? <span className="text-muted"> → {s.fix}</span> : null}
          </li>
        ))}
      </ul>
    </Card>
  );
}

function SceneCard({
  scene,
  claims,
  readOnly,
  disabled,
  busyKey,
  onRewrite,
  onSimplify,
}: {
  scene: Scene;
  claims: SceneClaim[];
  readOnly: boolean;
  disabled: boolean;
  busyKey: string | null;
  onRewrite: (instruction?: string) => void;
  onSimplify: () => void;
}) {
  const [asking, setAsking] = useState(false);
  const [instruction, setInstruction] = useState("");
  const flagged = claims.filter((c) => c.blocking);
  const directions = DIRECTION_FIELDS.filter((f) => String(scene[f.key] ?? "").trim());

  return (
    <li>
      <Card className={scene.depends_on_real_result ? "ring-1 ring-needs/50" : ""}>
        <header className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-xs text-muted">Scene {scene.n}</span>
          <span className="text-sm font-semibold text-text">{scene.label}</span>
          <span className="font-mono text-xs text-muted">{clock(scene.duration_s)}</span>
          {scene.depends_on_real_result ? <Badge tone="needs">waits for your result</Badge> : null}
          {flagged.length ? <Badge tone="danger">{flagged.length} claim(s) to fix</Badge> : null}
          {scene.edited_in_beat_editor ? <Badge>edited</Badge> : null}
        </header>
        {scene.point ? <p className="mt-1 text-xs text-muted">{scene.point}</p> : null}

        <div className="mt-3 grid gap-4 md:grid-cols-[3fr_2fr]">
          <div>
            <p className="folio mb-2 block text-accent">Say</p>
            <ol className="flex flex-col gap-1.5">
              {scene.say.map((line, i) => (
                <li key={i} className="rounded-sm bg-surface-2 px-3 py-1.5 text-[15px] leading-snug text-text">
                  {line}
                </li>
              ))}
            </ol>
            {scene.depends_on_real_result ? (
              <div className="mt-2 rounded-sm border border-dashed border-needs bg-needs-soft px-3 py-2 text-sm text-needs">
                {scene.result_placeholder || "After recording: say what actually happened."}
              </div>
            ) : null}
          </div>
          <div className="border-t border-border pt-3 md:border-l md:border-t-0 md:pl-4 md:pt-0">
            <p className="folio mb-2 block text-muted">Produce</p>
            <dl className="grid grid-cols-[5.5rem_1fr] gap-x-2 gap-y-1 text-sm">
              {directions.map((f) => (
                <div key={f.key} className="contents">
                  <dt className="text-xs uppercase tracking-wide text-muted">{f.label}</dt>
                  <dd className="text-text">{String(scene[f.key])}</dd>
                </div>
              ))}
              {scene.broll.length ? (
                <div className="contents">
                  <dt className="text-xs uppercase tracking-wide text-muted">B-roll</dt>
                  <dd className="text-text">{scene.broll.join(" · ")}</dd>
                </div>
              ) : null}
            </dl>
            {!directions.length && !scene.broll.length ? (
              <p className="text-sm text-muted">No production directions yet.</p>
            ) : null}
          </div>
        </div>

        {claims.length ? (
          <ul className="mt-3 flex flex-col gap-1 text-sm">
            {claims.map((c, i) => (
              <li key={c.id ?? i} className={c.blocking ? "text-danger" : "text-muted"}>
                <Badge tone={c.blocking ? "danger" : c.status === "SUPPORTED" ? "success" : "muted"}>
                  {CLAIM_LABEL[c.status ?? ""] ?? c.status}
                </Badge>{" "}
                {c.sentence}
                {c.blocking && c.correction ? <span className="block text-xs text-muted">{c.correction}</span> : null}
              </li>
            ))}
          </ul>
        ) : null}

        {!readOnly ? (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={disabled}
              onClick={() => (asking ? onRewrite(instruction.trim() || undefined) : setAsking(true))}
            >
              {busyKey === `rewrite:${scene.n - 1}` ? "Starting…" : asking ? "Rewrite now" : "Rewrite lines"}
            </Button>
            <Button size="sm" variant="ghost" disabled={disabled} onClick={onSimplify}>
              {busyKey === `simplify:${scene.n - 1}` ? "Starting…" : "Simplify directions"}
            </Button>
            {asking ? (
              <Input
                aria-label={`Instruction for scene ${scene.n}`}
                placeholder="Optional: funnier, shorter, less technical…"
                value={instruction}
                maxLength={300}
                onChange={(e) => setInstruction(e.target.value)}
                className="min-w-[14rem] flex-1"
              />
            ) : null}
          </div>
        ) : null}
      </Card>
    </li>
  );
}
