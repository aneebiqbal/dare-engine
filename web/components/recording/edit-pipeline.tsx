"use client";

/**
 * Editing pipeline for the recorded takes: one button queues the assembly in
 * the media worker (import → analyse → transcribe → align → decide →
 * captions → Shorts → preview → render → export) and this panel shows each
 * stage, the decisions, the preview and the downloads. Publishing to a
 * platform is not built here: ClipDesk never posts on the creator's behalf.
 */
import { useCallback, useEffect, useState } from "react";
import { errorMessage } from "@/lib/research-api";
import { Badge, Button, Card, Notice } from "../ui";
import { fmtSeconds, recordingApi, type Assembly, type Workspace } from "./recording-api";

const STAGES = ["import", "analyse", "transcribe", "align", "captions", "render", "preview", "export"];

export function EditPipeline({ ws }: { ws: Workspace }) {
  const [assembly, setAssembly] = useState<Assembly | null>(null);
  const [stale, setStale] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const id = ws.idea_id;

  const load = useCallback(async () => {
    try {
      const out = await recordingApi.edit(id);
      setAssembly(out.assembly);
      setStale(out.stale);
    } catch (e) {
      setError(errorMessage(e, "Could not load the edit"));
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  const active = assembly?.state === "queued" || assembly?.state === "running";
  useEffect(() => {
    if (!active) return;
    const t = window.setInterval(() => void load(), 3000);
    return () => window.clearInterval(t);
  }, [active, load]);

  const start = async () => {
    setStarting(true);
    setError(null);
    try {
      setAssembly(await recordingApi.startEdit(id));
      setStale(false);
    } catch (e) {
      setError(errorMessage(e, "Could not start the edit"));
    } finally {
      setStarting(false);
    }
  };

  const result = assembly?.result ?? null;
  const decisions = result?.decisions;
  const warnings = (result?.alignment ?? []).filter((a) => a.mismatch || a.low);

  return (
    <Card className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold">First cut from your takes</h2>
          <p className="mt-1 max-w-prose text-xs text-muted">
            Transcribes every take, matches it to the saved scene it belongs to, trims to the speech, places B-roll
            slots, sound cues and captions from the script, finds Shorts and renders a preview and a 1080p export. It
            runs on this machine. Nothing is posted anywhere.
          </p>
        </div>
        <Button size="sm" onClick={start} disabled={starting || active || ws.progress.takes === 0}>
          {active ? "Assembling…" : assembly ? "Assemble again" : "Assemble first cut"}
        </Button>
      </div>
      {ws.progress.takes === 0 ? <Notice>Attach at least one take to assemble a cut.</Notice> : null}
      {error ? <Notice tone="warn">{error}</Notice> : null}
      {stale ? (
        <Notice tone="warn">
          This cut was assembled from script v{assembly?.script_version}; the script is now v{ws.script_version}.
          Assemble again to follow the current version.
        </Notice>
      ) : null}

      {assembly ? (
        <ol className="flex flex-wrap gap-1.5" aria-label="Pipeline stages">
          {STAGES.map((s) => {
            const done = assembly.state === "done" || (result?.stage_seconds && s in result.stage_seconds);
            const current = active && assembly.stage === s;
            return (
              <li key={s}>
                <Badge tone={current ? "accent" : done ? "success" : "muted"}>
                  {current ? "▸ " : done ? "✓ " : ""}
                  {s}
                  {result?.stage_seconds?.[s] !== undefined ? ` ${result.stage_seconds[s]}s` : ""}
                </Badge>
              </li>
            );
          })}
        </ol>
      ) : null}
      {assembly?.state === "failed" ? <Notice tone="warn">The edit failed: {assembly.error}</Notice> : null}
      {assembly?.state === "queued" ? (
        <p className="text-xs text-muted">Queued for the media worker. It starts when the worker is free.</p>
      ) : null}

      {assembly?.state === "done" && decisions ? (
        <div className="flex flex-col gap-4">
          <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            {assembly.files.preview ? (
              <video
                controls
                preload="metadata"
                src={recordingApi.fileUrl(assembly.files.preview)}
                className="aspect-video w-full rounded-md bg-black"
                aria-label="Preview of the assembled cut"
              />
            ) : null}
            <div className="flex flex-col gap-2 text-sm">
              <p>
                <span className="font-semibold">{fmtSeconds(decisions.runtime_s)}</span>{" "}
                <span className="text-muted">
                  assembled from {decisions.cuts.length} scene{decisions.cuts.length === 1 ? "" : "s"} · planned{" "}
                  {fmtSeconds(ws.progress.planned_seconds)} · {result?.export.width}×{result?.export.height}
                </span>
              </p>
              {decisions.missing_scenes.length ? (
                <p className="text-xs text-danger">
                  No usable take for scene{decisions.missing_scenes.length === 1 ? "" : "s"}{" "}
                  {decisions.missing_scenes.join(", ")}: the cut skips {decisions.missing_scenes.length === 1 ? "it" : "them"}.
                </p>
              ) : null}
              <p className="text-xs text-muted">
                Captions: {result?.captions.segments} lines from the transcript
                {result?.captions.burned_into_preview ? ", burned into the preview" : ""}; the export stays clean with an
                SRT beside it.
              </p>
              <div className="flex flex-wrap gap-2 pt-1">
                {assembly.files.export ? (
                  <a className="rounded-md bg-accent px-3 py-2 text-sm font-medium text-accent-ink" href={recordingApi.fileUrl(assembly.files.export)}>
                    Download export (MP4)
                  </a>
                ) : null}
                {assembly.files.captions ? (
                  <a className="rounded-md px-3 py-2 text-sm ring-surface hover:bg-surface-2" href={recordingApi.fileUrl(assembly.files.captions)}>
                    Captions (SRT)
                  </a>
                ) : null}
                {assembly.files.decisions ? (
                  <a className="rounded-md px-3 py-2 text-sm ring-surface hover:bg-surface-2" href={recordingApi.fileUrl(assembly.files.decisions)}>
                    Edit decisions (JSON)
                  </a>
                ) : null}
              </div>
            </div>
          </div>

          {warnings.length ? (
            <Notice tone="warn">
              {warnings.map((w) => (
                <span key={w.take_id} className="block">
                  {w.filename ?? "A take"} on scene {w.scene_n}:{" "}
                  {w.mismatch
                    ? `sounds like scene ${w.best_scene} (${Math.round(w.best_score * 100)}% match vs ${Math.round(w.score * 100)}%).`
                    : `only ${Math.round(w.score * 100)}% of the scene's lines were heard.`}
                </span>
              ))}
            </Notice>
          ) : null}

          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-left text-sm">
              <caption className="folio mb-2 text-left">Cut list</caption>
              <thead className="text-xs text-muted">
                <tr>
                  <th className="py-1 pe-3 font-normal">Scene</th>
                  <th className="py-1 pe-3 font-normal">Take</th>
                  <th className="py-1 pe-3 font-normal">In → out</th>
                  <th className="py-1 pe-3 font-normal">Timeline</th>
                  <th className="py-1 font-normal">Script match</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {decisions.cuts.map((c) => (
                  <tr key={c.scene_n}>
                    <td className="py-1.5 pe-3" dir="auto">
                      {c.scene_n}. {c.purpose}
                    </td>
                    <td className="max-w-[12rem] truncate py-1.5 pe-3 text-muted">{c.filename}</td>
                    <td className="py-1.5 pe-3 font-mono text-xs">
                      {c.in_s.toFixed(2)}s → {c.out_s.toFixed(2)}s
                    </td>
                    <td className="py-1.5 pe-3 font-mono text-xs">
                      {fmtSeconds(c.timeline_start_s)}–{fmtSeconds(c.timeline_end_s)}
                    </td>
                    <td className="py-1.5 font-mono text-xs">{Math.round(c.alignment * 100)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="grid gap-4 md:grid-cols-3">
            <div>
              <h3 className="folio mb-1">B-roll slots</h3>
              <ul className="flex flex-col gap-1 text-xs">
                {decisions.broll_slots.length ? (
                  decisions.broll_slots.map((b) => (
                    <li key={`${b.scene_n}-${b.item}`} dir="auto">
                      <span className="font-mono text-muted">{fmtSeconds(b.at_s)}</span> {b.item}
                    </li>
                  ))
                ) : (
                  <li className="text-muted">None in the script.</li>
                )}
              </ul>
            </div>
            <div>
              <h3 className="folio mb-1">Sound cues</h3>
              <ul className="flex flex-col gap-1 text-xs">
                {decisions.sound_cues.length ? (
                  decisions.sound_cues.map((s) => (
                    <li key={`${s.scene_n}-${s.cue}`} dir="auto">
                      <span className="font-mono text-muted">{fmtSeconds(s.at_s)}</span> {s.cue}
                    </li>
                  ))
                ) : (
                  <li className="text-muted">None in the script.</li>
                )}
              </ul>
            </div>
            <div>
              <h3 className="folio mb-1">Shorts candidates</h3>
              <ul className="flex flex-col gap-1.5 text-xs">
                {(result?.shorts ?? []).map((s, i) => (
                  <li key={`${s.source}-${i}`} dir="auto">
                    <span className="font-mono text-muted">
                      {s.start_s !== null && s.end_s !== null ? `${fmtSeconds(s.start_s)}–${fmtSeconds(s.end_s)}` : "—"}
                    </span>{" "}
                    {s.source === "script" ? (
                      <>
                        <span className="font-medium">{s.title}</span> <span className="text-muted">(saved Short)</span>
                        {!s.placed ? <span className="text-danger"> · {s.note}</span> : null}
                      </>
                    ) : (
                      <span className="text-muted">“{(s.text ?? "").slice(0, 90)}…”</span>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          </div>
          <details className="text-xs text-muted">
            <summary className="cursor-pointer">What is real in this pipeline</summary>
            <ul className="mt-2 flex flex-col gap-0.5">
              {Object.entries(result?.steps ?? {}).map(([k, v]) => (
                <li key={k}>
                  <span className="font-mono">{k}</span>: {v}
                </li>
              ))}
            </ul>
          </details>
        </div>
      ) : null}
    </Card>
  );
}
