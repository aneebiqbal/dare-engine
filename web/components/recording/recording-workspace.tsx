"use client";

/**
 * Scene-by-scene recording workspace (round 4 contract #6).
 *
 * Reads GET /me/scripts/{id}/recording — the saved script version's scenes
 * plus the stored progress (status, notes, takes) — and writes through POST
 * /me/scripts/{id}/recording and the take upload. "Before you start" ticks
 * are the production checklist (POST /production/ideas/{id}/checklist), so
 * the board, the plan and this page share one set of ticks.
 *
 * Keys: ← / → previous / next scene · R mark recorded.
 */
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { errorMessage } from "@/lib/research-api";
import { Badge, Card, Notice, Progress, Skeleton } from "../ui";
import { productionApi, type PlanItem, type RecordingPlan } from "../production-api";
import { EditPipeline } from "./edit-pipeline";
import { ScenePanel } from "./scene-panel";
import { fmtSeconds, recordingApi, type Workspace } from "./recording-api";

const STATUS_DOT = {
  todo: "bg-border",
  recorded: "bg-[var(--success,#2e7d50)]",
  skipped: "bg-[var(--warn,#b0781e)]",
} as const;

function isTyping(target: EventTarget | null) {
  const el = target as HTMLElement | null;
  if (!el) return false;
  return el.tagName === "TEXTAREA" || el.tagName === "INPUT" || el.tagName === "SELECT" || el.isContentEditable;
}

function Prep({ plan, busy, onToggle }: { plan: RecordingPlan | null; busy: string | null; onToggle: (i: PlanItem) => void }) {
  const items = useMemo(() => {
    const sec = plan?.sections.find((s) => s.id === "prepare");
    return sec?.items ?? [];
  }, [plan]);
  if (!plan) return <Skeleton className="h-24" />;
  if (!items.length) return <p className="text-sm text-muted">No preparation is saved for this script.</p>;
  const done = items.filter((i) => i.done).length;
  return (
    <div className="flex flex-col gap-1">
      <p className="font-mono text-xs text-muted">
        {done}/{items.length} ready
      </p>
      {items.map((item) => (
        <label key={item.key} className="flex cursor-pointer items-start gap-2.5 py-1 text-sm">
          <input
            type="checkbox"
            className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--accent)]"
            checked={item.done}
            disabled={busy === item.key}
            onChange={() => onToggle(item)}
          />
          <span dir="auto" className={item.done ? "text-muted line-through decoration-border" : ""}>
            {item.text}
          </span>
        </label>
      ))}
    </div>
  );
}

function Exports({ ws }: { ws: Workspace }) {
  const link = "rounded-md px-3 py-2 text-sm ring-surface hover:bg-surface-2";
  return (
    <Card>
      <h2 className="text-sm font-semibold">Exports · script v{ws.script_version}</h2>
      <p className="mt-1 text-xs text-muted">
        Printed from the saved version exactly as it is stored. Exporting never rewrites anything.
        {!ws.approved ? " This version is not approved yet, so the PDFs carry a draft banner." : ""}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <a className="rounded-md bg-accent px-3 py-2 text-sm font-medium text-accent-ink" href={recordingApi.pdfUrl(ws.idea_id, "book")} target="_blank" rel="noreferrer">
          Production book (PDF)
        </a>
        <a className={link} href={recordingApi.pdfUrl(ws.idea_id, "recording")} target="_blank" rel="noreferrer">
          Recording script (PDF)
        </a>
        <a className={link} href={recordingApi.pdfUrl(ws.idea_id, "editing")} target="_blank" rel="noreferrer">
          Editing handoff (PDF)
        </a>
        <a className={link} href={recordingApi.publishingUrl(ws.idea_id, "txt")}>
          Publishing package (text)
        </a>
      </div>
      <p className="mt-2 text-xs text-muted">
        The publishing package holds the title, description, chapters, tags and Shorts from the saved script. You post
        it yourself; ClipDesk does not publish to any platform.
      </p>
    </Card>
  );
}

export function RecordingWorkspace({ ideaId }: { ideaId: string }) {
  const [ws, setWs] = useState<Workspace | null>(null);
  const [plan, setPlan] = useState<RecordingPlan | null>(null);
  const [current, setCurrent] = useState<number | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [w, p] = await Promise.all([recordingApi.workspace(ideaId), productionApi.plan(ideaId).catch(() => null)]);
      setWs(w);
      setPlan(p);
      setCurrent((c) => (c !== null && w.scenes.some((s) => s.n === c) ? c : w.current_scene));
      setError(null);
    } catch (e) {
      setError(errorMessage(e, "Could not load the recording workspace"));
    }
  }, [ideaId]);

  useEffect(() => {
    void load();
  }, [load]);

  const scenes = ws?.scenes ?? [];
  const idx = Math.max(0, scenes.findIndex((s) => s.n === current));
  const scene = scenes[idx] ?? null;

  const go = useCallback(
    (delta: number) => {
      if (!scenes.length) return;
      const next = scenes[Math.min(scenes.length - 1, Math.max(0, idx + delta))];
      setCurrent(next.n);
      setMessage(null);
    },
    [scenes, idx],
  );

  const act = useCallback(
    async (action: "mark_recorded" | "mark_todo" | "skip" | "note" | "select_take", extra: { note?: string; take_id?: string } = {}) => {
      if (!scene) return;
      setBusy(action);
      setMessage(null);
      try {
        const next = await recordingApi.act(ideaId, scene.n, action, extra);
        setWs(next);
        setError(null);
        if (action === "mark_recorded" || action === "skip") {
          // Move on to the next scene still to record, if there is one.
          const after = next.scenes.find((s) => s.n > scene.n && s.progress.status === "todo");
          if (after) setCurrent(after.n);
        }
        productionApi.plan(ideaId).then(setPlan).catch(() => undefined);
      } catch (e) {
        setError(errorMessage(e, "Could not save"));
      } finally {
        setBusy(null);
      }
    },
    [ideaId, scene],
  );

  const upload = useCallback(
    async (file: File, note?: string) => {
      if (!scene) return;
      setBusy("upload");
      setMessage(null);
      try {
        const out = await recordingApi.uploadTake(ideaId, scene.n, file, note);
        setMessage(`Take attached to scene ${scene.n} (${fmtSeconds(out.duration_seconds)}). Mark the scene recorded when you are happy with it.`);
        setWs(await recordingApi.workspace(ideaId));
        setError(null);
      } catch (e) {
        setError(errorMessage(e, "Could not attach the recording"));
      } finally {
        setBusy(null);
      }
    },
    [ideaId, scene],
  );

  const sceneAction = useCallback(
    async (kind: "rewrite" | "simplify") => {
      if (!scene || !ws) return;
      setBusy(kind);
      setMessage(null);
      try {
        const out = await recordingApi.sceneAction(ideaId, scene.n, kind);
        if (!out.available) {
          setMessage(out.reason);
        } else {
          await load();
          setMessage(
            `Scene ${scene.n} was ${kind === "rewrite" ? "rewritten" : "simplified"} as a new script version. Earlier versions are kept in the idea's history.`,
          );
        }
      } catch (e) {
        setError(errorMessage(e, `Could not ${kind} the scene`));
      } finally {
        setBusy(null);
      }
    },
    [ideaId, scene, ws, load],
  );

  const togglePrep = useCallback(
    async (item: PlanItem) => {
      setBusy(item.key);
      try {
        setPlan(await productionApi.setChecklist(ideaId, { [item.key]: !item.done }));
      } catch (e) {
        setError(errorMessage(e, "Could not save the checklist"));
      } finally {
        setBusy(null);
      }
    },
    [ideaId],
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e.target) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "ArrowRight") go(1);
      else if (e.key === "ArrowLeft") go(-1);
      else if ((e.key === "r" || e.key === "R") && scene && scene.progress.status !== "recorded" && !busy) void act("mark_recorded");
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go, act, scene, busy]);

  if (!ws) {
    return error ? <Notice tone="warn">{error}</Notice> : <Skeleton className="h-96" />;
  }

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <p className="font-mono text-xs uppercase tracking-[0.14em] text-muted">
              Recording · script v{ws.script_version}
              {ws.channel_name ? ` · ${ws.channel_name}` : ""}
            </p>
            <h1 dir="auto" className="mt-1 text-2xl font-semibold leading-tight">
              {ws.title}
            </h1>
            {ws.premise ? (
              <p dir="auto" className="mt-1 max-w-3xl text-sm text-muted">
                {ws.premise}
              </p>
            ) : null}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {ws.approved ? <Badge tone="success">Approved version</Badge> : <Badge tone="needs">Draft version</Badge>}
            <Link href={`/production/teleprompter/${ws.idea_id}`} className="rounded-md px-3 py-2 text-sm ring-surface hover:bg-surface-2">
              Full teleprompter
            </Link>
          </div>
        </div>
        <div className="mt-4 flex flex-col gap-2">
          <Progress value={ws.progress.percent} label="Scenes done" />
          <p className="font-mono text-xs text-muted" data-testid="progress">
            {ws.progress.done}/{ws.progress.total} scenes done ({ws.progress.recorded} recorded, {ws.progress.skipped} skipped)
            · {ws.progress.takes} take{ws.progress.takes === 1 ? "" : "s"} · {fmtSeconds(ws.progress.recorded_seconds)} of{" "}
            {fmtSeconds(ws.progress.planned_seconds)} planned
            {ws.progress.stale ? ` · ${ws.progress.stale} to redo after script changes` : ""}
          </p>
        </div>
        {ws.source === "narrative" ? (
          <p className="mt-3 text-xs text-muted">
            This script was saved before scene directions existed, so each beat is shown as a scene: what to say and
            what to show come from the beat; camera, sound and edit notes are blank.
          </p>
        ) : null}
      </Card>

      {error ? <Notice tone="warn">{error}</Notice> : null}
      {message ? <Notice>{message}</Notice> : null}

      {!scenes.length ? (
        <Notice tone="warn">This idea has no saved script scenes yet. Write the script first.</Notice>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[18rem_minmax(0,1fr)]">
          <aside className="flex flex-col gap-4">
            <Card>
              <h2 className="mb-2 text-sm font-semibold">Scenes</h2>
              <ol className="flex flex-col gap-0.5">
                {scenes.map((s) => (
                  <li key={s.n}>
                    <button
                      type="button"
                      onClick={() => setCurrent(s.n)}
                      aria-current={s.n === scene?.n ? "step" : undefined}
                      className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm ${
                        s.n === scene?.n ? "bg-surface-2 font-medium" : "hover:bg-surface-2"
                      }`}
                    >
                      <span className={`h-2 w-2 shrink-0 rounded-full ${STATUS_DOT[s.progress.status]}`} aria-hidden />
                      <span className="font-mono text-xs text-muted">{s.n}</span>
                      <span dir="auto" className="min-w-0 flex-1 truncate">
                        {s.purpose}
                      </span>
                      <span className="sr-only">{s.progress.status}</span>
                      {s.progress.takes.length ? (
                        <span className="font-mono text-[10px] text-muted">{s.progress.takes.length}×</span>
                      ) : null}
                    </button>
                  </li>
                ))}
              </ol>
            </Card>
            <Card>
              <h2 className="mb-2 text-sm font-semibold">Before you start</h2>
              <Prep plan={plan} busy={busy} onToggle={togglePrep} />
              {ws.prepare.required_resources.length ? (
                <div className="mt-3">
                  <h3 className="folio mb-1">This concept needs</h3>
                  <ul className="flex flex-col gap-1 text-sm">
                    {ws.prepare.required_resources.map((r) => (
                      <li key={r} dir="auto">
                        {r}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </Card>
          </aside>
          <div className="flex min-w-0 flex-col gap-4">
            {scene ? (
              <ScenePanel
                key={`${scene.n}-${ws.script_version}`}
                ws={ws}
                scene={scene}
                busy={busy}
                onAct={act}
                onUpload={upload}
                onSceneAction={sceneAction}
                onPrev={() => go(-1)}
                onNext={() => go(1)}
              />
            ) : null}
            <EditPipeline ws={ws} />
            <Exports ws={ws} />
          </div>
        </div>
      )}
    </div>
  );
}
