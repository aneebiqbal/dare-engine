"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { executionApi, type ActionPlan, type Filmability } from "@/lib/execution-api";
import { productionApi, type LineAlternative, type PlanScene, type RecordingPlan } from "@/components/production-api";
import { RecordingCapture } from "@/components/creator/recording-capture";
import { Button, Notice, Skeleton, Status, useToast } from "@/components/ui";

/**
 * The guided recording session (Mission 013 §15–§17): one shot at a time.
 *
 * It shows only the current shot, one short speaking line at a time, what should
 * appear on screen, what to do, how long it takes and what counts as complete.
 * No app chrome, no analytics, no fake camera controls. Marks persist through
 * the existing checklist, so a refresh resumes on the same shot.
 */

type Variant = "exact" | "simpler" | "points" | "improv" | "none";

const VARIANTS: { id: Variant; label: string }[] = [
  { id: "exact", label: "Exact line" },
  { id: "simpler", label: "Simpler" },
  { id: "points", label: "Talking points" },
  { id: "improv", label: "Say it your way" },
  { id: "none", label: "No narration" },
];

function lineText(line: LineAlternative, variant: Variant): string {
  if (variant === "none") return "";
  const value = line[variant];
  return value || line.exact;
}

export function RecordCoach({ ideaId }: { ideaId: string }) {
  const toast = useToast();
  const [plan, setPlan] = useState<RecordingPlan | null>(null);
  const [film, setFilm] = useState<Filmability | null>(null);
  const [index, setIndex] = useState(0);
  const [lineIndex, setLineIndex] = useState(0);
  const [variant, setVariant] = useState<Variant>("exact");
  const [practice, setPractice] = useState(true);
  const [showHow, setShowHow] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const next = await productionApi.plan(ideaId);
      setPlan(next);
      setError(null);
      setIndex((cur) => {
        if (cur >= 0 && cur < next.scenes.length && !next.scenes[cur].recorded) return cur;
        const firstOpen = next.scenes.findIndex((s) => !s.recorded);
        return firstOpen >= 0 ? firstOpen : 0;
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : "The plan did not load.");
    }
  }, [ideaId]);

  useEffect(() => {
    void load();
    executionApi.filmability(ideaId).then((r) => setFilm(r.filmability)).catch(() => {});
  }, [ideaId, load]);

  // While the script is still being written, follow it like the teleprompter.
  useEffect(() => {
    if (plan?.script_state !== "generating") return;
    const id = setInterval(() => void load(), 2000);
    return () => clearInterval(id);
  }, [plan?.script_state, load]);

  const scenes = plan?.scenes ?? [];
  const scene: PlanScene | null = scenes[index] ?? null;
  const altLines = scene?.alternatives?.lines ?? [];
  const spoken = useMemo(() => {
    if (!scene) return [];
    if (altLines.length > 0) return altLines;
    return scene.narration.split("\n").filter(Boolean).map((text: string) => ({
      exact: text,
      simpler: text,
      points: "",
      improv: text,
      none: "",
      default: "exact",
      language: plan?.language ?? "en",
      translated: null,
    }));
  }, [scene, altLines, plan?.language]);

  const current: LineAlternative | null = spoken[lineIndex] ?? null;
  const recorded = plan?.progress.scenes_recorded ?? 0;
  const total = plan?.progress.scenes_total ?? scenes.length;
  const approach = plan?.recording_profile?.approach ?? null;
  const faceAvoid = plan?.recording_profile?.face_camera === "avoid"
    || plan?.preferences?.face_camera === "avoid";

  const markRecorded = async () => {
    if (!scene) return;
    setBusy("recorded");
    try {
      const next = await productionApi.setChecklist(ideaId, { [scene.key]: true });
      setPlan(next);
      const nextScenes = next.scenes;
      const nextOpen = nextScenes.findIndex((s) => !s.recorded);
      if (nextOpen >= 0) {
        setIndex(nextOpen);
        setLineIndex(0);
      } else {
        toast("Every shot is marked. Open the project to cut it.", "success");
      }
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not save that shot", "danger");
    } finally {
      setBusy(null);
    }
  };

  const chooseApproach = async (id: string) => {
    setBusy("approach");
    try {
      const next = await executionApi.approach(ideaId, id, { face_camera: id === "A" ? "required" : "avoid" });
      setPlan((prev) => (prev ? { ...prev, recording_profile: next.recording_profile } : prev));
      toast("Capture approach saved. Nothing was regenerated.", "success");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not save the approach", "danger");
    } finally {
      setBusy(null);
    }
  };

  const skipFace = async () => {
    setBusy("face");
    try {
      const next = await executionApi.approach(ideaId, approach ?? "B", { face_camera: "avoid" });
      setPlan((prev) => (prev ? { ...prev, recording_profile: next.recording_profile } : prev));
      toast("No face camera. The plan stays the same.", "success");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not save that", "danger");
    } finally {
      setBusy(null);
    }
  };

  const continueToNext = () => {
    if (index < scenes.length - 1) {
      setIndex((i) => i + 1);
      setLineIndex(0);
    }
  };

  if (error && !plan) {
    return (
      <div className="flex min-h-[100dvh] items-center justify-center p-6">
        <Notice tone="warn">The recording plan could not load: {error}</Notice>
      </div>
    );
  }
  if (!plan) {
    return (
      <div className="flex min-h-[100dvh] flex-col gap-4 p-6" role="status" aria-busy="true">
        <Skeleton className="h-40" />
        <Skeleton className="h-72" />
      </div>
    );
  }

  if (scenes.length === 0) {
    const planData: ActionPlan | null = film?.plan ?? null;
    return (
      <div className="flex min-h-[100dvh] items-center justify-center p-6">
        <div className="flex w-full max-w-2xl flex-col gap-6 rounded-[20px] border border-border bg-surface p-8">
          <h1 className="app-h1">Before the first shot</h1>
          <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
            This video has no script yet, so there is no shot to record. The create-first plan is the
            place to start: do the activity, capture it, then write the narration from what happened.
          </p>
          {planData ? (
            <dl className="flex flex-col gap-4 border-y border-border py-5">
              <div>
                <dt className="folio">Objective</dt>
                <dd className="mt-1 text-[0.9375rem]">{planData.objective}</dd>
              </div>
              <div>
                <dt className="folio">Do this</dt>
                <dd className="mt-1 text-[0.9375rem]">{planData.build_or_try}</dd>
              </div>
              <div>
                <dt className="folio">Capture</dt>
                <dd className="mt-1 text-[0.9375rem]">{planData.capture.join(" ")}</dd>
              </div>
              {planData.implementation_prompt ? (
                <div>
                  <dt className="folio">Build prompt</dt>
                  <dd className="mt-1 whitespace-pre-wrap rounded-[10px] bg-surface-2 p-3 font-mono text-[0.8125rem] leading-[1.5]">
                    {planData.implementation_prompt}
                  </dd>
                </div>
              ) : null}
            </dl>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <Link href={`/research/ideas/${ideaId}`}>
              <Button variant="primary" size="lg">Open the idea</Button>
            </Link>
            <Link href="/scripts">
              <Button variant="ghost" size="lg">Scripts</Button>
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const variants = VARIANTS;

  return (
    <div className="min-h-[100dvh] bg-bg px-4 py-6 sm:px-8 sm:py-10">
      <div className="mx-auto flex w-full max-w-3xl flex-col gap-6">
        <header className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-col gap-1">
            <span className="folio">Shot {index + 1} of {total}</span>
            <h1 className="app-h2">
              {/^[0-9]+$/.test(scene.beat.trim()) || scene.beat.trim().length < 2
                ? `Shot ${index + 1}`
                : scene.beat}
            </h1>
          </div>
          <div className="flex items-center gap-2">
            <Status kind={scene.recorded ? "done" : "live"}>
              {scene.recorded ? "Recorded" : `${recorded}/${total} recorded`}
            </Status>
            {practice ? <Status kind="experimental">Practice</Status> : null}
          </div>
        </header>

        <Progress value={recorded} max={Math.max(1, total)} />

        <section className="flex flex-col gap-5 rounded-[20px] border border-border bg-surface p-6 sm:p-8">
          <div className="flex flex-wrap items-center gap-2">
            {variants.map((v) => (
              <button
                key={v.id}
                type="button"
                onClick={() => setVariant(v.id)}
                className={`min-h-[2.75rem] rounded-full border-[1.5px] px-3.5 text-[0.8125rem] font-[560] transition-colors duration-1 ${
                  variant === v.id
                    ? "border-text bg-text text-bg"
                    : "border-text bg-transparent text-text hover:bg-surface-2"
                }`}
              >
                {v.label}
              </button>
            ))}
          </div>

          <div className="flex min-h-[9rem] items-center justify-center rounded-[14px] bg-surface-2 px-6 py-8 text-center">
            {current ? (
              lineText(current, variant) ? (
                <p className="max-w-[34ch] font-[family-name:var(--font-bricolage)] text-[clamp(1.35rem,3vw,2rem)] font-semibold leading-[1.12] tracking-[-0.02em]">
                  {lineText(current, variant)}
                </p>
              ) : (
                <p className="max-w-[34ch] text-[0.9375rem] leading-[1.55] text-muted">
                  No narration here — just do the action on screen.
                </p>
              )
            ) : (
              <p className="text-[0.9375rem] text-muted">This shot has no spoken line.</p>
            )}
          </div>

          {spoken.length > 1 ? (
            <div className="flex items-center justify-center gap-2">
              <Button
                variant="ghost"
                size="sm"
                disabled={lineIndex === 0}
                onClick={() => setLineIndex((i) => Math.max(0, i - 1))}
              >
                Previous line
              </Button>
              <span className="folio">{lineIndex + 1}/{spoken.length}</span>
              <Button
                variant="ghost"
                size="sm"
                disabled={lineIndex >= spoken.length - 1}
                onClick={() => setLineIndex((i) => Math.min(spoken.length - 1, i + 1))}
              >
                Next line
              </Button>
            </div>
          ) : null}

          <dl className="grid grid-cols-1 gap-4 border-t border-border pt-5 sm:grid-cols-3">
            <div>
              <dt className="folio">Show</dt>
              <dd className="mt-1 text-[0.9375rem] leading-[1.5]">{scene.show || scene.visual}</dd>
            </div>
            <div>
              <dt className="folio">Do</dt>
              <dd className="mt-1 text-[0.9375rem] leading-[1.5]">{scene.action}</dd>
            </div>
            <div>
              <dt className="folio">Counts as complete</dt>
              <dd className="mt-1 text-[0.9375rem] leading-[1.5]">
                {scene.duration_seconds ? `About ${scene.duration_seconds}s. ` : ""}
                {scene.purpose}
              </dd>
            </div>
          </dl>

          {scene.on_screen ? (
            <p className="text-[0.8125rem] text-muted">
              <span className="folio mr-1.5">Reference</span>
              <span dir="auto">{scene.on_screen}</span>
            </p>
          ) : null}

          <div className="flex flex-wrap items-center gap-2">
            {practice ? (
              <Button variant="primary" size="lg" onClick={() => setPractice(false)}>
                I&apos;m ready
              </Button>
            ) : (
              <Button variant="primary" size="lg" disabled={busy !== null} onClick={() => void markRecorded()}>
                {busy === "recorded" ? "Saving…" : scene.recorded ? "Record again" : "Mark recorded"}
              </Button>
            )}
            <Button variant="outline" size="lg" onClick={() => setVariant("simpler")}>
              Make this easier
            </Button>
            <Button variant="ghost" size="lg" disabled={busy !== null} onClick={() => void skipFace()}>
              Skip face camera
            </Button>
            <Button variant="ghost" size="lg" disabled={busy !== null} onClick={() => void chooseApproach("B")}>
              Use voiceover
            </Button>
            <Button variant="ghost" size="lg" onClick={() => setShowHow((v) => !v)}>
              {showHow ? "Hide how" : "Show me how"}
            </Button>
            {!practice ? (
              <Button variant="ghost" size="lg" onClick={() => setPractice(true)}>
                Back to practice
              </Button>
            ) : null}
          </div>
        </section>

        {showHow ? (
          <section className="flex flex-col gap-4 rounded-[20px] border border-border bg-surface p-6">
            <h2 className="app-h2">How to capture it</h2>
            <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Fact label="Camera">{scene.camera}</Fact>
              <Fact label="On screen">{scene.on_screen || scene.visual}</Fact>
              <Fact label="B-roll">{scene.broll}</Fact>
              <Fact label="Sound">{scene.sound}</Fact>
              <Fact label="Edit">{scene.editing}</Fact>
              <Fact label="Transition">{scene.transition}</Fact>
            </dl>
          </section>
        ) : null}

        <section className="flex flex-col gap-4 rounded-[20px] border border-border bg-surface p-6">
          <h2 className="app-h2">Capture approach</h2>
          <p className="max-w-[62ch] text-[0.8125rem] leading-[1.5] text-muted">
            {faceAvoid
              ? "You asked not to show your face. Approaches below need no face."
              : "Switch any time; the idea is not regenerated."}
          </p>
          <div className="flex flex-wrap gap-2">
            {(plan.approaches ?? []).map((a) => (
              <button
                key={a.id}
                type="button"
                disabled={busy !== null || (!a.works && a.id !== "D")}
                onClick={() => void chooseApproach(a.id)}
                title={a.tradeoff}
                className={`min-h-[2.75rem] rounded-full border-[1.5px] px-3.5 text-[0.8125rem] font-[560] transition-colors duration-1 disabled:opacity-40 ${
                  approach === a.id
                    ? "border-text bg-hi text-hi-ink"
                    : "border-text bg-transparent text-text hover:bg-surface-2"
                }`}
              >
                {a.id} · {a.label}
              </button>
            ))}
          </div>
          {approach ? (
            <p className="text-[0.8125rem] text-muted">
              Saved: {plan.approaches?.find((a) => a.id === approach)?.label}
            </p>
          ) : null}
        </section>

        {index < scenes.length - 1 ? (
          <div className="flex justify-end">
            <Button variant="outline" size="lg" onClick={continueToNext}>
              Continue
            </Button>
          </div>
        ) : null}

        <RecordingCapture ideaId={ideaId} />

        <p className="text-center text-[0.8125rem] text-muted">
          <Link href={`/production/teleprompter/${ideaId}`} className="font-medium text-text underline underline-offset-4">
            Open the full teleprompter
          </Link>
          {" · "}
          <Link href={`/research/ideas/${ideaId}`} className="font-medium text-text underline underline-offset-4">
            Idea page
          </Link>
        </p>
      </div>
    </div>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="folio">{label}</dt>
      <dd className="mt-1 text-[0.9375rem] leading-[1.5]">{children}</dd>
    </div>
  );
}

function Progress({ value, max }: { value: number; max: number }) {
  const pct = Math.max(0, Math.min(100, Math.round((value / max) * 100)));
  return (
    <div
      className="h-1.5 w-full overflow-hidden rounded-full bg-surface-2"
      role="progressbar"
      aria-valuenow={value}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-label="Shots recorded"
    >
      <div className="h-full rounded-full bg-hi transition-[width] duration-2 ease-out" style={{ width: `${pct}%` }} />
    </div>
  );
}
