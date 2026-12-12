"use client";

/**
 * Scene-by-scene recording plan + production checklist for one idea.
 *
 * Derived on the server from the stored script (beats → scenes, visual notes
 * and the shot list → shots, B-roll, demo requirements, recording prep). Only
 * the ticks are stored, in the idea's checklist, through
 * POST /production/ideas/{id}/checklist (an atomic merge, so the teleprompter
 * and this page never overwrite each other).
 */
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { errorMessage } from "@/lib/research-api";
import { Badge, Card, Notice, Progress, Skeleton } from "./ui";
import { fmtTime, productionApi, type PlanItem, type RecordingPlan } from "./production-api";
import { InventionPanel } from "./creator/invention-panel";

function Tick({
  item,
  busy,
  onToggle,
  children,
}: {
  item: PlanItem;
  busy: boolean;
  onToggle: (item: PlanItem) => void;
  children?: React.ReactNode;
}) {
  return (
    <label className="flex cursor-pointer items-start gap-2.5 py-1.5 text-sm">
      <input
        type="checkbox"
        className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--accent)]"
        checked={item.done}
        disabled={busy}
        onChange={() => onToggle(item)}
      />
      <span dir="auto" className={item.done ? "text-muted line-through decoration-border" : "text-text"}>
        {children ?? item.text}
      </span>
    </label>
  );
}

export function ProductionPlan({ ideaId }: { ideaId: string }) {
  const [plan, setPlan] = useState<RecordingPlan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setPlan(await productionApi.plan(ideaId));
      setError(null);
    } catch (e) {
      setError(errorMessage(e, "Could not load the recording plan"));
    }
  }, [ideaId]);

  useEffect(() => {
    void load();
    // The teleprompter may tick scenes in another tab; pick that up on return.
    const onVisible = () => document.visibilityState === "visible" && void load();
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [load]);

  const toggle = useCallback(
    async (item: PlanItem) => {
      if (!plan) return;
      setBusy(item.key);
      try {
        setPlan(await productionApi.setChecklist(ideaId, { [item.key]: !item.done }));
        setError(null);
      } catch (e) {
        setError(errorMessage(e, "Could not save the checklist"));
      } finally {
        setBusy(null);
      }
    },
    [ideaId, plan],
  );

  if (!plan) {
    return error ? <Notice tone="warn">{error}</Notice> : <Skeleton className="h-64" />;
  }

  const pct = plan.progress.total ? Math.round((plan.progress.done / plan.progress.total) * 100) : 0;
  const sections = plan.sections.filter((s) => s.id !== "scenes" && s.items.length);

  return (
    <div className="flex flex-col gap-4">
      {error ? <Notice tone="warn">{error}</Notice> : null}

      <Card>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex min-w-0 flex-col gap-1">
            <h2 className="text-sm font-semibold">Recording plan · script v{plan.script_version}</h2>
            <p className="text-xs text-muted">
              {plan.scenes.length} scenes · planned {fmtTime(plan.planned_seconds)} · {plan.progress.scenes_recorded}/
              {plan.progress.scenes_total} scenes recorded · {plan.progress.done}/{plan.progress.total} checklist items
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Link
              href={`/production/teleprompter/${ideaId}`}
              className="rounded-full bg-hi px-3 py-2 text-sm font-medium text-hi-ink hover:shadow-[4px_4px_0_0_var(--text)]"
            >
              Open teleprompter
            </Link>
            <a
              href={api.pdfUrl(ideaId)}
              target="_blank"
              rel="noreferrer"
              className="rounded-md px-3 py-2 text-sm ring-surface hover:bg-surface-2"
            >
              Dossier PDF
            </a>
          </div>
        </div>
        <div className="mt-3">
          <Progress value={pct} label="Production checklist" />
        </div>
        <ul className="mt-3 flex flex-wrap gap-2" aria-label="Gates">
          {plan.gates.map((g) => (
            <li key={g.id} title={g.detail ?? undefined}>
              <Badge tone={g.ok ? "success" : "needs"}>
                {g.ok ? "✓" : "•"} {g.label}
              </Badge>
            </li>
          ))}
        </ul>
        {plan.gates.some((g) => !g.ok) ? (
          <ul className="mt-2 flex flex-col gap-0.5 text-xs text-muted">
            {plan.gates
              .filter((g) => !g.ok && g.detail)
              .map((g) => (
                <li key={g.id}>{g.detail}</li>
              ))}
          </ul>
        ) : null}
      </Card>

      <Card>
        <h2 className="mb-2 text-sm font-semibold">Scenes</h2>
        {plan.scenes.length === 0 ? (
          <p className="text-sm text-muted">No script beats are stored for this idea yet.</p>
        ) : (
          <ol className="flex flex-col divide-y divide-border">
            {plan.scenes.map((s) => (
              <li key={s.key} className="grid gap-2 py-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
                <div className="min-w-0">
                  <Tick item={{ key: s.key, text: s.beat, done: s.recorded }} busy={busy === s.key} onToggle={toggle}>
                    <span className="font-medium">
                      {s.index}. <bdi>{s.beat}</bdi>
                    </span>{" "}
                    <span className="font-mono text-xs text-muted">
                      {fmtTime(s.start_seconds)}
                      {s.duration_seconds ? ` · ${s.duration_seconds}s` : ""} · {s.words} words
                    </span>
                  </Tick>
                  {s.purpose ? (
                    <p dir="auto" className="pl-6 text-xs text-muted">
                      {s.purpose}
                    </p>
                  ) : null}
                  <p dir="auto" className="line-clamp-3 whitespace-pre-line pl-6 text-sm">
                    {s.narration}
                  </p>
                  <Link
                    href={`/production/teleprompter/${ideaId}?scene=${s.index}`}
                    className="mt-1 inline-block pl-6 text-xs font-medium text-accent hover:underline"
                  >
                    Record this scene
                  </Link>
                </div>
                <div className="min-w-0 pl-6 text-xs md:pl-0">
                  <p dir="auto">
                    <span className="folio mr-1.5">Show</span>
                    {s.show || s.visual || <span className="text-muted">no picture</span>}
                  </p>
                  {s.action ? (
                    <p dir="auto" className="mt-1">
                      <span className="folio mr-1.5">Action</span>
                      {s.action}
                    </p>
                  ) : null}
                  {s.shots.length ? (
                    <p className="mt-1 text-muted">
                      <span className="folio mr-1.5">Shots</span>
                      {s.shots.map((x) => x.text).join(" · ")}
                    </p>
                  ) : null}
                  {s.shorts.length ? (
                    <p className="mt-1 text-muted">
                      <span className="folio mr-1.5">Short</span>
                      {s.shorts.join(" · ")}
                    </p>
                  ) : null}
                </div>
              </li>
            ))}
          </ol>
        )}
      </Card>

      {plan.assembly && plan.assembly.clips.length > 0 ? (
        <Card>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold">Cut list · beginner assembly</h2>
              <p className="mt-1 text-xs text-muted">
                Follow these in order in DaVinci Resolve. Each row is one clip: which section to keep,
                what to say over it, and what appears on screen.
              </p>
            </div>
            <Badge tone={plan.assembly.draft.available ? "success" : "needs"}>
              {plan.assembly.draft.available ? "Draft can be assembled" : "No footage yet"}
            </Badge>
          </div>
          {!plan.assembly.draft.available ? (
            <p className="mt-2 text-xs text-muted">{plan.assembly.draft.reason}</p>
          ) : null}
          <ol className="mt-3 flex flex-col divide-y divide-border">
            {plan.assembly.clips.map((c) => (
              <li key={c.clip} className="grid gap-2 py-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
                <div className="min-w-0">
                  <p className="text-sm font-medium">
                    {c.clip}. {c.source}{" "}
                    <span className="font-mono text-xs font-normal text-muted">
                      {c.duration_seconds ? `${c.duration_seconds}s` : ""}
                    </span>
                  </p>
                  <p className="mt-0.5 text-xs text-muted">{c.keep}</p>
                  <p className="mt-1 text-xs">
                    <span className="folio mr-1.5">Cut</span>
                    {c.essential_cut}
                  </p>
                </div>
                <div className="min-w-0 text-xs">
                  <p dir="auto">
                    <span className="folio mr-1.5">Say</span>
                    {c.spoken_line || <span className="text-muted">no narration</span>}
                  </p>
                  <p dir="auto" className="mt-1">
                    <span className="folio mr-1.5">Screen</span>
                    {c.visual_action || <span className="text-muted">the demo</span>}
                  </p>
                  {c.caption ? (
                    <p className="mt-1 text-muted">
                      <span className="folio mr-1.5">Caption</span>
                      {c.caption}
                    </p>
                  ) : null}
                </div>
              </li>
            ))}
          </ol>
          <ul className="mt-3 flex flex-col gap-1 border-t border-border pt-3 text-xs text-muted">
            {plan.assembly.instructions.map((line, i) => (
              <li key={i} className="flex gap-2">
                <span className="folio">{i + 1}.</span>
                <span>{line}</span>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      <InventionPanel ideaId={ideaId} />

      <div className="grid gap-4 lg:grid-cols-2">
        {sections.map((sec) => (
          <Card key={sec.id}>
            <h2 className="mb-1 text-sm font-semibold">
              {sec.label}{" "}
              <span className="font-mono text-xs font-normal text-muted">
                {sec.items.filter((i) => i.done).length}/{sec.items.length}
              </span>
            </h2>
            <div className="flex flex-col">
              {sec.items.map((item) => (
                <Tick key={item.key} item={item} busy={busy === item.key} onToggle={toggle}>
                  {item.text}
                  {sec.id === "shots" ? (
                    <span className="ml-1.5 text-xs text-muted">
                      {item.scene ? `· scene ${item.scene}` : "· any scene"}
                    </span>
                  ) : null}
                </Tick>
              ))}
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
