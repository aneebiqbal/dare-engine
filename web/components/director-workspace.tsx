"use client";

/**
 * The Director: one video, seven real stages, from the stored script and
 * production package.
 *
 * Every stage reads the same server records the teleprompter and the PDF read
 * (`GET /production/ideas/{id}/plan`, the idea, the package), so the guidance
 * cannot drift from what is actually stored. Nothing here invents a shot,
 * a prop or a percentage: an unmet gate or an unrecorded scene is shown as
 * missing, not filled in.
 */
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, type VideoIdea } from "@/lib/api";
import { errorMessage } from "@/lib/research-api";
import { Badge, Button, Card, Notice, PageState, Skeleton, Status, useToast } from "@/components/ui";
import { Block, Go, Ledger, LedgerRow } from "@/components/dash/kit";
import { fmtTime, productionApi, type PlanItem, type RecordingPlan } from "@/components/production-api";
import { ProductionPackage } from "@/components/production-package";

const STAGES = [
  { id: "understand", label: "Understand", hint: "What this video is and why it works" },
  { id: "prepare", label: "Prepare", hint: "What you need before you record" },
  { id: "shots", label: "Shots", hint: "The shot list, scene by scene" },
  { id: "record", label: "Record", hint: "What to say, do and show in each scene" },
  { id: "review", label: "Review", hint: "What is missing before you cut" },
  { id: "edit", label: "Edit", hint: "Assembly order, B-roll, sound and pacing" },
  { id: "publish", label: "Publish", hint: "Titles, thumbnail, description, checklist" },
] as const;
type Stage = (typeof STAGES)[number]["id"];

const STAGE_INDEX: Record<Stage, number> = {
  understand: 0,
  prepare: 1,
  shots: 2,
  record: 3,
  review: 4,
  edit: 5,
  publish: 6,
};

function Tick({ item, busy, onToggle }: { item: PlanItem; busy: boolean; onToggle: (i: PlanItem) => void }) {
  return (
    <label className="flex min-h-[2.75rem] cursor-pointer items-start gap-2.5 py-1.5 text-sm">
      <input
        type="checkbox"
        className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--accent)]"
        checked={item.done}
        disabled={busy}
        onChange={() => onToggle(item)}
      />
      <span dir="auto" className={item.done ? "text-muted line-through decoration-border" : "text-text"}>
        {item.text}
      </span>
    </label>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <span className="folio">{label}</span>
      <span className="text-[0.9375rem] leading-[1.5]">{children}</span>
    </div>
  );
}

function Guided({
  plan,
  ideaId,
  onGo,
}: {
  plan: RecordingPlan;
  ideaId: string;
  onGo: (stage: Stage) => void;
}) {
  const recorded = plan.scenes.filter((s) => s.recorded).length;
  const totalScenes = plan.scenes.length;
  const prepLeft = plan.sections
    .filter((s) => s.id !== "scenes")
    .flatMap((s) => s.items)
    .filter((i) => !i.done).length;
  const shotsLeft = plan.shots.filter((s) => !s.done).length;
  const gatesOpen = plan.gates.filter((g) => !g.ok).length;

  const tasks = [
    {
      id: "understand" as Stage,
      label: "Understand the idea",
      detail: "Read the hook, the premise and what the viewer gets.",
      status: "Start here",
      kind: "start" as const,
    },
    {
      id: "prepare" as Stage,
      label: "Prepare the essentials",
      detail: prepLeft ? `${prepLeft} thing${prepLeft === 1 ? "" : "s"} still to prepare.` : "Everything is ready.",
      status: prepLeft ? `${prepLeft} left` : "Done",
      kind: prepLeft ? ("do" as const) : ("done" as const),
    },
    {
      id: "record" as Stage,
      label: "Capture the first shot",
      detail: totalScenes
        ? `${recorded}/${totalScenes} scenes recorded. One shot at a time, no face needed if you do not want it.`
        : "No scenes are stored yet.",
      status: totalScenes ? `${recorded}/${totalScenes}` : "No script",
      kind: totalScenes && recorded < totalScenes ? ("record" as const) : ("done" as const),
    },
    {
      id: "review" as Stage,
      label: "Check what is missing",
      detail: gatesOpen ? `${gatesOpen} gate${gatesOpen === 1 ? "" : "s"} still open.` : "All gates are clear.",
      status: gatesOpen ? `${gatesOpen} open` : "Clear",
      kind: gatesOpen ? ("do" as const) : ("done" as const),
    },
    {
      id: "edit" as Stage,
      label: "Assemble the cut",
      detail:
        shotsLeft > 0
          ? `${shotsLeft} shot${shotsLeft === 1 ? "" : "s"} still to cover before you cut.`
          : "Follow the clip list; cut on the action, end on the result.",
      status: shotsLeft ? `${shotsLeft} shots left` : "Ready",
      kind: "do" as const,
    },
    {
      id: "publish" as Stage,
      label: "Finish and publish",
      detail: "Titles, thumbnail, description and the checklist.",
      status: "Last step",
      kind: "do" as const,
    },
  ];

  return (
    <div className="flex flex-col gap-4">
      {tasks.map((task, i) => (
        <section
          key={task.id}
          className="flex flex-col gap-3 rounded-[20px] border border-border bg-surface p-5 sm:flex-row sm:items-center sm:justify-between sm:p-6"
        >
          <div className="flex min-w-0 items-start gap-4">
            <span className="folio mt-0.5">{String(i + 1).padStart(2, "0")}</span>
            <div className="flex min-w-0 flex-col gap-1">
              <h2 className="app-h3">{task.label}</h2>
              <p className="max-w-[62ch] text-[0.8125rem] leading-[1.5] text-muted">{task.detail}</p>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <Status kind={task.kind === "done" ? "done" : task.kind === "record" ? "live" : "preview"}>
              {task.status}
            </Status>
            {task.kind === "record" ? (
              <Go href={`/record/${ideaId}`} variant="primary">
                Open the coach
              </Go>
            ) : (
              <Button size="sm" variant={task.kind === "start" || task.kind === "do" ? "outline" : "ghost"} onClick={() => onGo(task.id)}>
                {task.kind === "done" ? "Review" : "Do this"}
              </Button>
            )}
          </div>
        </section>
      ))}
    </div>
  );
}

export function DirectorWorkspace({ ideaId }: { ideaId: string }) {
  const toast = useToast();
  const [idea, setIdea] = useState<VideoIdea | null>(null);
  const [plan, setPlan] = useState<RecordingPlan | null>(null);
  const [stage, setStage] = useState<Stage>("understand");
  const [mode, setMode] = useState<"guided" | "stages">("guided");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [i, p] = await Promise.all([api.idea(ideaId), productionApi.plan(ideaId)]);
      setIdea(i);
      setPlan(p);
      setError(null);
    } catch (e) {
      setError(errorMessage(e, "Could not load this video's production plan"));
    } finally {
      setLoading(false);
    }
  }, [ideaId]);

  useEffect(() => {
    void load();
    const onVisible = () => document.visibilityState === "visible" && void load();
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [load]);

  // A deep link may name the stage: /director/{id}#record
  useEffect(() => {
    function apply() {
      const want = window.location.hash.replace(/^#/, "").toLowerCase();
      const hit = STAGES.find((s) => s.id === want);
      if (hit) setStage(hit.id);
    }
    apply();
    window.addEventListener("hashchange", apply);
    return () => window.removeEventListener("hashchange", apply);
  }, []);

  const toggle = useCallback(
    async (item: { key: string; done: boolean }) => {
      if (!plan) return;
      setBusy(item.key);
      try {
        setPlan(await productionApi.setChecklist(ideaId, { [item.key]: !item.done }));
      } catch (e) {
        toast(errorMessage(e, "Could not save the checklist"), "danger");
      } finally {
        setBusy(null);
      }
    },
    [ideaId, plan, toast],
  );

  const derived = useMemo(() => {
    if (!plan) return null;
    const unrecorded = plan.scenes.filter((s) => !s.recorded);
    const openGates = plan.gates.filter((g) => !g.ok);
    const missingShots = plan.shots.filter((s) => !s.done);
    const missingPrep = plan.prep.filter((s) => !s.done).length + plan.setup.filter((s) => !s.done).length;
    // The first stage with real, unfinished work is the next action.
    const next: Stage = unrecorded.length
      ? "record"
      : openGates.length
        ? "review"
        : missingShots.length
          ? "shots"
          : missingPrep
            ? "prepare"
            : "publish";
    return { unrecorded, openGates, missingShots, missingPrep, next };
  }, [plan]);

  if (loading) return <Skeleton className="h-40" />;

  if (!idea || !plan || !derived) {
    return (
      <PageState loading={false} error={error ?? "Not found"} empty emptyTitle="No production plan">
        <span />
      </PageState>
    );
  }

  const active = STAGES.find((s) => s.id === stage) ?? STAGES[0];
  const pct = plan.progress.total ? Math.round((plan.progress.done / plan.progress.total) * 100) : 0;
  const concept = idea.concept;

  if (mode === "guided") {
    return (
      <div className="flex flex-col gap-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex min-w-0 flex-col gap-1">
            <p className="text-xs text-muted">
              <Link href="/production" className="inline-flex min-h-[2.75rem] items-center hover:text-accent">
                Production
              </Link>
              {" / "}
              <span>{idea.title}</span>
            </p>
            <h1 className="app-h1 break-words">{idea.title}</h1>
            <p className="text-sm text-muted">
              {fmtTime(plan.planned_seconds)} planned · script v{plan.script_version} ·{" "}
              {plan.progress.scenes_recorded}/{plan.progress.scenes_total} scenes recorded
            </p>
          </div>
          <Button size="sm" variant="outline" onClick={() => setMode("stages")}>
            Advanced stages
          </Button>
        </div>
        <Guided
          plan={plan}
          ideaId={ideaId}
          onGo={(next) => {
            setStage(next);
            setMode("stages");
          }}
        />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 flex-col gap-1">
          <p className="text-xs text-muted">
            <Link href="/production" className="inline-flex min-h-[2.75rem] items-center hover:text-accent">
              Production
            </Link>
            {" / "}
            <span>{idea.title}</span>
          </p>
          <h1 className="app-h1 break-words">{idea.title}</h1>
          <p className="text-sm text-muted">
            {idea.tier_label ? `${idea.tier_label} · ` : ""}
            {fmtTime(plan.planned_seconds)} planned · script v{plan.script_version}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="ghost" onClick={() => setMode("guided")}>
            Simple steps
          </Button>
          <Link
            href={`/production/teleprompter/${ideaId}`}
            className="inline-flex min-h-[2.75rem] items-center rounded-full border-[1.5px] border-text px-4 text-sm font-[560] transition hover:shadow-[0_0_0_4px_var(--hi)]"
          >
            Open teleprompter
          </Link>
          <Button
            size="sm"
            onClick={() => {
              if (derived.next !== stage) {
                setStage(derived.next);
                return;
              }
              // Already on the stage that has the work: take the creator to the
              // first unfinished item rather than re-selecting the same tab.
              const target = derived.unrecorded[0];
              document
                .getElementById(target ? `scene-${target.index}` : `stage-${stage}`)
                ?.scrollIntoView({ behavior: "smooth", block: "start" });
            }}
          >
            {derived.next === stage ? "Resume here" : `Next: ${STAGES[STAGE_INDEX[derived.next]].label}`}
          </Button>
        </div>
      </div>

      {error ? <Notice tone="warn">{error}</Notice> : null}

      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap gap-1 border-b border-border">
          {STAGES.map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => setStage(s.id)}
              aria-current={stage === s.id ? "page" : undefined}
              className={`-mb-px min-h-[2.75rem] border-b-2 px-3 py-2 text-sm transition-colors ${
                stage === s.id ? "border-accent font-medium text-text" : "border-transparent text-muted hover:text-text"
              }`}
            >
              {s.label}
            </button>
          ))}
        </div>
        <p className="text-[0.8125rem] text-muted">{active.hint}</p>
      </div>
      <span id={`stage-${stage}`} className="block scroll-mt-24" aria-hidden />

      {stage === "understand" ? (
        <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
          <Block index="01 · The video" title="What you are making" rule={false}>
            <div className="flex flex-col gap-5">
              <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55]">{idea.hook}</p>
              <div className="grid gap-5 sm:grid-cols-2">
                <Fact label="Audience promise">{idea.promise || idea.angle}</Fact>
                <Fact label="Why now">{idea.why_now}</Fact>
                <Fact label="Audience">{idea.audience}</Fact>
                <Fact label="Effort">{idea.production_effort ?? "—"}</Fact>
              </div>
              {concept?.premise ? (
                <Fact label="Premise">{concept.premise}</Fact>
              ) : null}
              {concept?.viewer_transformation ? (
                <Fact label="What the viewer gets">{concept.viewer_transformation}</Fact>
              ) : null}
              {concept?.demonstration ? <Fact label="What you show">{concept.demonstration}</Fact> : null}
              {concept?.visible_result ? <Fact label="The visible result">{concept.visible_result}</Fact> : null}
            </div>
          </Block>
          <Block index="02 · The shape" title="How it is built" rule={false}>
            <Ledger label="Scenes">
              {plan.scenes.map((s) => (
                <LedgerRow
                  key={s.key}
                  title={`${s.index}. ${s.beat}`}
                  detail={`${fmtTime(s.start_seconds)} · ${s.duration_seconds ?? 0}s · ${s.words} words`}
                />
              ))}
            </Ledger>
            <div className="flex flex-wrap gap-2">
              {plan.gates.map((g) => (
                <Badge key={g.id} tone={g.ok ? "success" : "needs"}>
                  {g.ok ? "✓" : "•"} {g.label}
                </Badge>
              ))}
            </div>
          </Block>
        </div>
      ) : null}

      {stage === "prepare" ? (
        <div className="grid items-start gap-4 lg:grid-cols-2">
          {plan.sections
            .filter((s) => s.id !== "scenes" && s.items.length)
            .map((sec) => (
              <Card key={sec.id}>
                <h2 className="mb-1 text-sm font-semibold">
                  {sec.label}{" "}
                  <span className="font-mono text-xs font-normal text-muted">
                    {sec.items.filter((i) => i.done).length}/{sec.items.length}
                  </span>
                </h2>
                <div className="flex flex-col">
                  {sec.items.map((item) => (
                    <Tick key={item.key} item={item} busy={busy === item.key} onToggle={toggle} />
                  ))}
                </div>
              </Card>
            ))}
          {plan.sections.filter((s) => s.id !== "scenes" && s.items.length).length === 0 ? (
            <Card>
              <p className="text-sm text-muted">
                No preparation checklist is stored for this script yet. The plan is built from the recording prep in
                the script; regenerate the script if it is missing.
              </p>
            </Card>
          ) : null}
        </div>
      ) : null}

      {stage === "shots" ? (
        <Card>
          <h2 className="mb-2 text-sm font-semibold">
            Shot list{" "}
            <span className="font-mono text-xs font-normal text-muted">
              {plan.shots.filter((s) => s.done).length}/{plan.shots.length} covered
            </span>
          </h2>
          {plan.shots.length === 0 ? (
            <p className="text-sm text-muted">No shots are stored for this script yet.</p>
          ) : (
            <ol className="flex flex-col divide-y divide-border">
              {plan.shots.map((s) => (
                <li key={s.key} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
                  <label className="flex min-h-[2.75rem] items-center">
                    <input
                      type="checkbox"
                      className="h-4 w-4 shrink-0 accent-[var(--accent)]"
                      checked={s.done}
                      disabled={busy === s.key}
                      onChange={() => void toggle(s)}
                      aria-label={`Shot: ${s.text}`}
                    />
                  </label>
                  <span className="min-w-[12rem] flex-1 text-[0.9375rem] leading-snug">{s.text}</span>
                  <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                    {s.scene ? `scene ${s.scene}` : "any scene"}
                  </span>
                </li>
              ))}
            </ol>
          )}
          {plan.broll.length ? (
            <div className="mt-4 border-t border-border pt-4">
              <span className="folio">B-roll to capture</span>
              <div className="mt-1 flex flex-col">
                {plan.broll.map((b) => (
                  <Tick key={b.key} item={b} busy={busy === b.key} onToggle={toggle} />
                ))}
              </div>
            </div>
          ) : null}
        </Card>
      ) : null}

      {stage === "record" ? (
        <div className="flex flex-col gap-4">
          <Card>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-col gap-1">
                <h2 className="text-sm font-semibold">Record the scenes</h2>
                <p className="text-xs text-muted">
                  {plan.progress.scenes_recorded}/{plan.progress.scenes_total} scenes recorded · {pct}% of the
                  checklist
                </p>
              </div>
              <Go href={`/production/teleprompter/${ideaId}`} variant="secondary">
                Open teleprompter
              </Go>
            </div>
          </Card>
          {plan.scenes.length === 0 ? (
            <Card>
              <p className="text-sm text-muted">No scenes are stored for this script yet.</p>
            </Card>
          ) : (
            <ol className="flex flex-col gap-4">
              {plan.scenes.map((s) => (
                <li
                  key={s.key}
                  id={`scene-${s.index}`}
                  className="flex scroll-mt-24 flex-col gap-4 rounded-[20px] border border-border bg-surface p-5 sm:p-6"
                >
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-baseline gap-3">
                      <span className="folio">Scene {s.index}</span>
                      <h3 className="app-h3">{s.beat}</h3>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                        {fmtTime(s.start_seconds)} · {s.duration_seconds ?? 0}s
                      </span>
                      <Status kind={s.recorded ? "done" : "queued"}>{s.recorded ? "Recorded" : "To record"}</Status>
                    </div>
                  </div>

                  <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
                    <div className="flex min-w-0 flex-col gap-4">
                      <div className="flex flex-col gap-1">
                        <span className="folio">What to say</span>
                        <p dir="auto" className="max-w-[62ch] text-[0.9375rem] leading-[1.55]">
                          {s.narration}
                        </p>
                      </div>
                      {s.action ? (
                        <div className="flex flex-col gap-1">
                          <span className="folio">What to do</span>
                          <p dir="auto" className="text-[0.9375rem] leading-[1.55]">{s.action}</p>
                        </div>
                      ) : null}
                      {s.show || s.visual ? (
                        <div className="flex flex-col gap-1">
                          <span className="folio">What to show</span>
                          <p dir="auto" className="text-[0.9375rem] leading-[1.55]">{s.show || s.visual}</p>
                        </div>
                      ) : null}
                    </div>
                    <div className="flex min-w-0 flex-col gap-3">
                      {s.camera ? (
                        <div className="flex flex-col gap-1">
                          <span className="folio">How to capture it</span>
                          <p dir="auto" className="text-[0.8125rem] leading-[1.5]">{s.camera}</p>
                        </div>
                      ) : null}
                      {s.on_screen ? (
                        <div className="flex flex-col gap-1">
                          <span className="folio">On screen</span>
                          <p dir="auto" className="text-[0.8125rem] leading-[1.5]">{s.on_screen}</p>
                        </div>
                      ) : null}
                      {s.shots.length ? (
                        <div className="flex flex-col gap-1">
                          <span className="folio">What you need</span>
                          <ul className="flex flex-col gap-0.5">
                            {s.shots.map((x) => (
                              <li key={x.key} className="text-[0.8125rem] leading-[1.5]">
                                {x.done ? "✓" : "•"} {x.text}
                              </li>
                            ))}
                          </ul>
                        </div>
                      ) : null}
                      <div className="flex flex-col gap-1">
                        <span className="folio">Counts as complete</span>
                        <p className="text-[0.8125rem] leading-[1.5] text-muted">
                          {s.recorded
                            ? "Recorded."
                            : "Narration delivered cleanly, with the listed shots and any required visual captured."}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-2 pt-1">
                        <Go href={`/production/teleprompter/${ideaId}?scene=${s.index}`}>Record this scene</Go>
                        <label className="flex min-h-[2.75rem] items-center">
                          <input
                            type="checkbox"
                            className="h-4 w-4 accent-[var(--accent)]"
                            checked={s.recorded}
                            disabled={busy === s.key}
                            onChange={() => void toggle({ key: s.key, done: s.recorded })}
                            aria-label={`Mark scene ${s.index} recorded`}
                          />
                        </label>
                      </div>
                    </div>
                  </div>
                </li>
              ))}
            </ol>
          )}
        </div>
      ) : null}

      {stage === "review" ? (
        <div className="grid items-start gap-4 lg:grid-cols-2">
          <Card>
            <h2 className="mb-2 text-sm font-semibold">Gates</h2>
            <ul className="flex flex-col gap-1">
              {plan.gates.map((g) => (
                <li key={g.id} className="flex items-start gap-2 text-sm">
                  <span aria-hidden className={g.ok ? "text-success" : "text-needs"}>
                    {g.ok ? "✓" : "•"}
                  </span>
                  <span className="min-w-0">
                    <span className="font-medium">{g.label}</span>
                    {g.detail ? <span className="block text-xs text-muted">{g.detail}</span> : null}
                  </span>
                </li>
              ))}
            </ul>
          </Card>
          <Card>
            <h2 className="mb-2 text-sm font-semibold">
              Still to record{" "}
              <span className="font-mono text-xs font-normal text-muted">{derived.unrecorded.length}</span>
            </h2>
            {derived.unrecorded.length === 0 ? (
              <p className="text-sm text-muted">Every scene is recorded.</p>
            ) : (
              <Ledger label="Missing scenes">
                {derived.unrecorded.map((s) => (
                  <LedgerRow
                    key={s.key}
                    title={`${s.index}. ${s.beat}`}
                    detail={`${s.duration_seconds ?? 0}s · ${s.words} words`}
                    actions={<Go href={`/production/teleprompter/${ideaId}?scene=${s.index}`}>Record</Go>}
                  />
                ))}
              </Ledger>
            )}
            {derived.missingShots.length ? (
              <p className="mt-3 text-xs text-muted">
                {derived.missingShots.length} shot{derived.missingShots.length === 1 ? "" : "s"} still to cover.
              </p>
            ) : null}
          </Card>
        </div>
      ) : null}

      {stage === "edit" ? (
        <div className="flex flex-col gap-4">
          <Card>
            <h2 className="mb-1 text-sm font-semibold">Assembly order</h2>
            <p className="text-xs text-muted">Scene order is the script order. Cut before the answer; reveal last.</p>
            <ol className="mt-2 flex flex-col divide-y divide-border">
              {plan.scenes.map((s) => (
                <li key={s.key} className="grid gap-1 py-3 sm:grid-cols-[minmax(0,12rem)_minmax(0,1fr)]">
                  <span className="text-[0.9375rem] font-medium">
                    {s.index}. {s.beat}
                  </span>
                  <div className="flex min-w-0 flex-col gap-0.5 text-[0.8125rem] leading-[1.5] text-muted">
                    {s.editing ? <span><span className="folio mr-1.5">Edit</span>{s.editing}</span> : null}
                    {s.broll ? <span><span className="folio mr-1.5">B-roll</span>{s.broll}</span> : null}
                    {s.sound ? <span><span className="folio mr-1.5">Sound</span>{s.sound}</span> : null}
                    {s.transition ? <span><span className="folio mr-1.5">Into</span>{s.transition}</span> : null}
                  </div>
                </li>
              ))}
            </ol>
          </Card>
          {plan.broll.length ? (
            <Card>
              <h2 className="mb-1 text-sm font-semibold">B-roll and graphics</h2>
              <div className="flex flex-col">
                {plan.broll.map((b) => (
                  <Tick key={b.key} item={b} busy={busy === b.key} onToggle={toggle} />
                ))}
              </div>
            </Card>
          ) : null}
          {plan.demo.length ? (
            <Card>
              <h2 className="mb-1 text-sm font-semibold">Screen recording</h2>
              <div className="flex flex-col">
                {plan.demo.map((d) => (
                  <Tick key={d.key} item={d} busy={busy === d.key} onToggle={toggle} />
                ))}
              </div>
            </Card>
          ) : null}
        </div>
      ) : null}

      {stage === "publish" ? (
        <div className="flex flex-col gap-4">
          <ProductionPackage ideaId={ideaId} />
        </div>
      ) : null}
    </div>
  );
}
