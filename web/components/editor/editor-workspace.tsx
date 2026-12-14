"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { Badge, Button, Status, useToast } from "@/components/ui";
import { Icon } from "@/components/icons";
import { executionApi } from "@/lib/execution-api";
import { draftApi, recordingFileUrl } from "@/lib/draft-api";
import { errorMessage } from "@/lib/research-api";
import { useEditor } from "./use-editor";
import { VideoCanvas, type PlayerHandle } from "./video-canvas";
import { Timeline } from "./timeline";
import { Inspector } from "./inspector";
import { DirectorPanel } from "./director-panel";
import { AudioPanel } from "./audio-panel";
import { GraphicsPanel } from "./graphics-panel";
import { TreatmentPanel } from "./treatment-panel";
import { PermissionsPanel } from "./permissions-panel";
import type { EditorItem, EditorPlan, EditingCommand, Selection } from "./types";

type Tab = "edit" | "treat" | "style" | "graphics" | "audio" | "director" | "permissions";

const TOOLS: { id: Tab; label: string; icon: string }[] = [
  { id: "edit", label: "Select", icon: "arrow" },
  { id: "treat", label: "Treat", icon: "film" },
  { id: "style", label: "Style", icon: "spark" },
  { id: "graphics", label: "Graphics", icon: "layers" },
  { id: "audio", label: "Audio", icon: "radio" },
  { id: "director", label: "Director", icon: "target" },
  { id: "permissions", label: "Permissions", icon: "gear" },
];

/** The default webcam overlay; an existing block wins field by field. */
function webcamDefaults(plan: EditorPlan): NonNullable<EditorPlan["webcam"]> {
  return {
    version: 1,
    recording_id: plan.webcam?.recording_id ?? null,
    source_start: 0,
    source_end: plan.planned_duration_seconds || 0,
    timeline_start: 0,
    offset: 0,
    x: 0.82,
    y: 0.82,
    size: 0.22,
    shape: "circle",
    crop: 1,
    mirror: true,
    margin: 0.04,
    visible: true,
    ...(plan.webcam ?? {}),
  };
}

function formatTime(seconds: number): string {
  const s = Math.max(0, seconds);
  const m = Math.floor(s / 60);
  const rest = s - m * 60;
  return `${String(m).padStart(2, "0")}:${rest.toFixed(2).padStart(5, "0")}`;
}

/**
 * The professional editing workspace. Rendered full-viewport by
 * `/studio/[ideaId]/edit`, where the app shell steps aside.
 */
export function EditorWorkspace({ ideaId }: { ideaId: string }) {
  const editor = useEditor(ideaId);
  const toast = useToast();
  const playerRef = useRef<PlayerHandle | null>(null);
  const [selection, setSelection] = useState<Selection>(null);
  const [tab, setTab] = useState<Tab>("edit");
  const [advanced, setAdvanced] = useState(true);
  const [captionsOn, setCaptionsOn] = useState(true);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const [volume, setVolume] = useState(0.9);
  const [muted, setMuted] = useState(false);
  const [rate, setRate] = useState(1);
  const [compare, setCompare] = useState(false);
  const [cinema, setCinema] = useState(false);
  const [inspectorOpen, setInspectorOpen] = useState(true);
  const [inspectorWidth, setInspectorWidth] = useState(320);
  const [timelineHeight, setTimelineHeight] = useState(198);
  const [pxPerSec, setPxPerSec] = useState(80);
  const [rendering, setRendering] = useState(false);
  const [savedAt, setSavedAt] = useState<string | null>(null);
  const [isNarrow, setIsNarrow] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const lastUiTick = useRef(0);

  // Phones get a drawer inspector rather than a permanent column that starves
  // the canvas (skill Part 7 AG / Part 10 AU).
  useEffect(() => {
    const mq = window.matchMedia("(max-width: 1023px)");
    const apply = () => {
      setIsNarrow(mq.matches);
      if (mq.matches) setInspectorOpen(false);
    };
    apply();
    mq.addEventListener("change", apply);
    return () => mq.removeEventListener("change", apply);
  }, []);

  const load = editor.load;
  const plan = editor.plan;

  useEffect(() => {
    if (load.phase === "ready") setSavedAt(new Date().toLocaleTimeString());
  }, [load]);

  const onTick = useCallback((t: number) => {
    const now = performance.now();
    if (now - lastUiTick.current > 100 || t === 0) {
      lastUiTick.current = now;
      setTime(t);
    }
  }, []);

  const getPlayhead = useCallback(() => playerRef.current?.time() ?? 0, []);

  const sourceUrl = useCallback(
    (item: EditorItem): string | null => {
      if (load.phase !== "ready") return null;
      const recordings = load.recordings;
      const id = (item as EditorItem & { source_id?: string | null }).source_id
        ? (item as EditorItem & { source_id?: string | null }).source_id!
        : load.recording?.id ?? recordings[0]?.id;
      return id ? recordingFileUrl(id) : null;
    },
    [load],
  );

  const commit = useCallback(
    async (commands: EditingCommand[]) => {
      const ok = await editor.commit(commands);
      if (!ok) toast("That change was rejected by the server. The plan was not changed.", "danger");
      else setSavedAt(new Date().toLocaleTimeString());
      return ok;
    },
    [editor, toast],
  );

  // Keyboard transport and edits.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (!target) return;
      if (target.tagName === "INPUT" || target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" || target.isContentEditable) return;
      if (target.closest('button, [role="button"], a[href]')) return;
      const p = playerRef.current;
      if (!p) return;
      if (e.key === " ") {
        e.preventDefault();
        p.toggle();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        p.seek(p.time() - (e.shiftKey ? 5 : 1));
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        p.seek(p.time() + (e.shiftKey ? 5 : 1));
      } else if (e.key === "Home") {
        p.seek(0);
      } else if (e.key === "End") {
        p.seek(p.duration());
      } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "z" && !e.shiftKey) {
        e.preventDefault();
        void editor.undo().then((ok) => ok && toast("Undone. The previous plan is restored.", "success"));
      } else if ((e.metaKey || e.ctrlKey) && (e.key.toLowerCase() === "y" ||
                 (e.key.toLowerCase() === "z" && e.shiftKey))) {
        e.preventDefault();
        void editor.redo().then((ok) => ok && toast("Redone.", "success"));
      } else if (e.key.toLowerCase() === "s" && !e.metaKey && !e.ctrlKey) {
        if (selection?.kind === "clip") {
          void commit([{ op: "split_clip", index: selection.index, at: p.time() }]);
        }
      } else if (e.key.toLowerCase() === "f" && !e.metaKey && !e.ctrlKey) {
        fitTimeline();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [editor, selection, commit, toast]);

  const duration = useMemo(() => {
    let total = 0;
    for (const item of plan?.items ?? []) {
      total += (item.source_end - item.source_start) / (item.speed || 1);
    }
    return total;
  }, [plan]);

  const timelineWrapRef = useRef<HTMLDivElement>(null);
  const fitTimeline = useCallback(() => {
    const el = timelineWrapRef.current;
    const width = Math.max(240, (el ? el.clientWidth - 92 : 900));
    setPxPerSec(Math.max(6, Math.min(400, width / Math.max(1, duration))));
  }, [duration]);

  const exportVideo = async () => {
    setRendering(true);
    try {
      const ok = await editor.render();
      if (ok) toast("Export rendered. The MP4 is ready to play and download.", "success");
      else toast("The export could not be rendered.", "danger");
    } finally {
      setRendering(false);
    }
  };

  const importFile = async (file: File | undefined) => {
    if (!file) return;
    try {
      await executionApi.uploadRecording(ideaId, file, file.name, "import");
      toast("Recording imported into this project.", "success");
      await editor.reload();
    } catch (e) {
      toast(errorMessage(e, "The file could not be imported."), "danger");
    }
  };

  if (load.phase === "loading") {
    return <div className="flex h-[100dvh] items-center justify-center bg-bg text-sm text-muted">Loading the studio…</div>;
  }
  if (load.phase === "error") {
    return (
      <div className="flex h-[100dvh] flex-col items-center justify-center gap-3 bg-bg text-danger">
        <p>{load.message}</p>
        <Link href="/studio" className="text-sm text-muted underline">Back to Studio</Link>
      </div>
    );
  }
  if (!plan) return null;

  const draftReady = load.draftState === "ready";
  const draftFailed = load.draftState === "failed";
  const redoAvailable = load.lastReason === "undo";
  const transcript = Boolean(load.recording?.transcript);

  return (
    <div className="flex h-[100dvh] flex-col overflow-hidden bg-bg text-text">
      {/* Top toolbar */}
      <header className="flex h-12 shrink-0 items-center gap-2 border-b border-border bg-surface px-3">
        <Link
          href={`/studio/${ideaId}`}
          className="flex min-h-[2.25rem] items-center gap-1.5 rounded-full px-2 text-xs font-medium text-muted hover:text-text"
        >
          <Icon name="arrow" size={13} className="rotate-180" />
          Project
        </Link>
        <div className="hidden min-w-0 sm:block">
          <h1 className="truncate text-sm font-semibold leading-tight">{plan.title ?? "Untitled recording"}</h1>
          <p className="font-mono text-[0.72rem] uppercase tracking-[0.1em] text-muted">
            {savedAt ? `Saved ${savedAt}` : "Not saved yet"}
          </p>
        </div>

        <div className="flex-1" />

        <button
          type="button"
          onClick={() => void editor.undo().then((ok) => ok && toast("Undone.", "success"))}
          disabled={editor.busy || load.historyCount < 2}
          title={load.historyCount < 2 ? "No earlier plan yet" : "Undo"}
          aria-label="Undo"
          className="hidden h-9 w-9 items-center justify-center rounded-full text-muted ring-1 ring-transparent hover:text-text disabled:opacity-40 sm:flex"
        >
          <Icon name="undo" size={15} />
        </button>
        <button
          type="button"
          onClick={() => void editor.redo().then((ok) => ok && toast("Redone.", "success"))}
          disabled={editor.busy || !redoAvailable}
          title={redoAvailable ? "Redo" : "Nothing to redo"}
          aria-label="Redo"
          className="hidden h-9 w-9 items-center justify-center rounded-full text-muted ring-1 ring-transparent hover:text-text disabled:opacity-40 sm:flex"
        >
          <Icon name="redo" size={15} />
        </button>
        <span className="mx-1 h-5 w-px bg-border" />
        <Button variant="ghost" size="sm" onClick={() => fileRef.current?.click()}>
          Import
        </Button>
        <input ref={fileRef} type="file" accept="video/*,audio/*" className="hidden" onChange={(e) => void importFile(e.target.files?.[0])} />
        <button
          type="button"
          onClick={() => setCaptionsOn((v) => !v)}
          aria-pressed={captionsOn}
          className={`hidden min-h-[2.25rem] rounded-full px-3 text-xs font-medium ring-1 transition-colors sm:block ${
            captionsOn ? "bg-surface-2 text-text ring-border" : "text-muted ring-transparent hover:text-text"
          }`}
        >
          Captions
        </button>
        <div className="hidden items-center rounded-full bg-surface-2 p-0.5 ring-1 ring-border md:flex" role="group" aria-label="Editing mode">
          {([["simple", false], ["pro", true]] as const).map(([label, value]) => (
            <button
              key={label}
              type="button"
              aria-pressed={advanced === value}
              onClick={() => setAdvanced(value)}
              className={`min-h-[2rem] rounded-full px-3 text-[0.72rem] font-medium capitalize ${
                advanced === value ? "bg-surface text-text ring-1 ring-border" : "text-muted"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={() => setCinema((v) => !v)}
          aria-pressed={cinema}
          title="Focus playback (hide panels)"
          className={`flex h-8 w-8 items-center justify-center rounded-full ring-1 ring-transparent hover:text-text ${cinema ? "text-text" : "text-muted"}`}
        >
          <Icon name="layout" size={14} />
        </button>
        <Button variant="primary" size="sm" onClick={() => void exportVideo()} disabled={rendering || editor.busy}>
          {rendering ? "Rendering…" : draftReady ? "Render again" : "Export"}
        </Button>
      </header>

      {/* State line */}
      <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-0 border-b border-border bg-surface px-3 py-0.5 text-[0.68rem] text-muted">
        <Status kind={draftFailed ? "failed" : draftReady ? "done" : "planned"}>
          {draftFailed ? "Render failed" : draftReady ? "Export ready" : rendering ? "Rendering" : "Not rendered"}
        </Status>
        {draftFailed && load.draftError ? (
          <span className="text-danger" title={load.draftError}>{load.draftError.slice(0, 120)}</span>
        ) : null}
        {load.recording ? (
          <span className="font-mono">
            {load.recording.width ? `${load.recording.width}×${load.recording.height}` : ""} · {load.recording.duration_seconds?.toFixed(1)}s source
          </span>
        ) : (
          <span>No recording attached</span>
        )}
        {transcript ? <Badge tone="success">Transcript ready</Badge> : <Badge tone="needs">No transcript</Badge>}
      </div>

      <div className="flex min-h-0 flex-1">
        {/* Tool strip */}
        <nav aria-label="Editing tools" className="flex w-12 shrink-0 flex-col items-center gap-1 border-r border-border bg-surface py-2">
          {TOOLS.map((tool) => (
            <button
              key={tool.id}
              type="button"
              title={tool.label}
              aria-label={tool.label}
              aria-pressed={tab === tool.id}
              onClick={() => {
                setTab(tool.id);
                setInspectorOpen(true);
              }}
              className={`flex h-10 w-10 items-center justify-center rounded-md transition-colors ${
                tab === tool.id && inspectorOpen
                  ? "bg-surface-2 text-text ring-1 ring-border"
                  : "text-muted hover:text-text"
              }`}
            >
              <Icon name={tool.icon} size={15} />
            </button>
          ))}
        </nav>

        {/* Canvas column */}
        <div className="flex min-w-0 flex-1 flex-col bg-black">
          <div className="relative min-h-0 flex-1">
            <VideoCanvas
              ref={playerRef}
              plan={plan}
              cursorTelemetry={editor.cursorTelemetry}
              onWebcamMove={(x, y) =>
                editor.preview({
                  ...plan,
                  webcam: { ...webcamDefaults(plan), x, y },
                })
              }
              onWebcamCommit={(x, y) =>
                void commit([{ op: "set_webcam", webcam: { ...webcamDefaults(plan), x, y } }])
              }
              sourceUrl={sourceUrl}
              selection={selection}
              onSelect={setSelection}
              onFocusTransient={(id, x, y) => {
                editor.preview({
                  ...plan,
                  camera: {
                    ...plan.camera,
                    regions: plan.camera.regions.map((r) =>
                      r.id === id ? { ...r, focus_x: x, focus_y: y } : r),
                  },
                });
              }}
              onFocusCommit={(id, x, y) => {
                void commit([{ op: "modify_zoom", id, focus_x: x, focus_y: y }]);
              }}
              captionsOn={captionsOn}
              volume={volume}
              muted={muted}
              onVolume={setVolume}
              onToggleMute={() => setMuted((m) => !m)}
              onTick={onTick}
              time={time}
              onPlayingChange={setPlaying}
              fallbackAspect={
                load.recording?.width && load.recording?.height
                  ? load.recording.width / load.recording.height
                  : 16 / 9
              }
              compareUrl={compare && draftReady ? draftApi.url(ideaId) : null}
            />
            <div
              data-testid="preview-clock"
              className="pointer-events-none absolute left-3 top-3 rounded-full bg-black/60 px-3 py-1 font-mono text-[0.72rem] text-white"
            >
              {formatTime(time)} <span className="text-white/50">/</span> {formatTime(duration)}
              {playing ? <span className="ml-2 text-hi">playing</span> : null}
            </div>
            {!draftReady ? (
              <button
                type="button"
                onClick={() => void setCompare(false)}
                aria-label="Compare is available after an export"
                className="hidden"
              />
            ) : null}
          </div>

          {/* Transport */}
          <div className="flex h-12 shrink-0 items-center gap-2 border-t border-border bg-surface px-3">
            <span className="font-mono text-xs text-muted">{formatTime(time)}</span>
            <button
              type="button"
              onClick={() => playerRef.current?.seek(time - 5)}
              aria-label="Back 5 seconds"
              className="flex h-9 w-9 items-center justify-center rounded-full text-muted hover:text-text"
            >
              <Icon name="skipBack" size={15} />
            </button>
            <button
              type="button"
              onClick={() => playerRef.current?.toggle()}
              aria-label={playing ? "Pause" : "Play"}
              className="flex h-10 w-10 items-center justify-center rounded-full bg-surface-2 text-text ring-1 ring-border transition-transform hover:bg-surface-3 active:scale-95"
            >
              <Icon name={playing ? "pause" : "play"} size={15} />
            </button>
            <button
              type="button"
              onClick={() => playerRef.current?.seek(time + 5)}
              aria-label="Forward 5 seconds"
              className="flex h-9 w-9 items-center justify-center rounded-full text-muted hover:text-text"
            >
              <Icon name="skipForward" size={15} />
            </button>
            <span className="font-mono text-xs text-muted">{formatTime(duration)}</span>
            <div className="flex-1" />
            <label className="hidden items-center gap-1.5 text-[0.72rem] text-muted sm:flex">
              Speed
              <select
                value={rate}
                onChange={(e) => {
                  const next = Number(e.target.value);
                  setRate(next);
                  playerRef.current?.setRate(next);
                }}
                className="min-h-[2rem] rounded-md border border-border bg-surface-2 px-2 text-xs text-text"
              >
                {[0.5, 1, 1.5, 2].map((r) => (
                  <option key={r} value={r}>{r}×</option>
                ))}
              </select>
            </label>
            <button
              type="button"
              onClick={() => setCompare((v) => !v)}
              disabled={!draftReady}
              aria-pressed={compare}
              title={draftReady ? "Compare preview with the last export" : "Render an export first"}
              className={`hidden min-h-[2.25rem] rounded-full px-3 text-xs font-medium ring-1 transition-colors disabled:opacity-40 sm:block ${
                compare ? "bg-surface-2 text-text ring-border" : "text-muted ring-transparent hover:text-text"
              }`}
            >
              Compare
            </button>
            <button
              type="button"
              onClick={() => setInspectorOpen((v) => !v)}
              aria-pressed={inspectorOpen}
              title="Toggle inspector"
              className="flex h-9 w-9 items-center justify-center rounded-full text-muted hover:text-text"
            >
              <Icon name="layout" size={14} />
            </button>
          </div>
        </div>

        {/* Inspector */}
        {isNarrow && inspectorOpen && !cinema ? (
          <button
            type="button"
            aria-label="Close inspector"
            onClick={() => setInspectorOpen(false)}
            className="fixed inset-0 z-30 bg-black/50"
          />
        ) : null}
        {inspectorOpen && !cinema && !isNarrow ? (
          <>
            <div
              role="separator"
              aria-orientation="vertical"
              onPointerDown={(e) => {
                (e.target as HTMLElement).setPointerCapture(e.pointerId);
                const startX = e.clientX;
                const startW = inspectorWidth;
                const move = (ev: PointerEvent) =>
                  setInspectorWidth(Math.min(460, Math.max(240, startW - (ev.clientX - startX))));
                const up = () => {
                  window.removeEventListener("pointermove", move);
                  window.removeEventListener("pointerup", up);
                };
                window.addEventListener("pointermove", move);
                window.addEventListener("pointerup", up);
              }}
              className="w-1 shrink-0 cursor-col-resize bg-border hover:bg-muted"
            />
            <aside className="flex shrink-0 flex-col overflow-hidden border-l border-border bg-surface" style={{ width: inspectorWidth }}>
              <div className="flex shrink-0 flex-wrap gap-1 border-b border-border p-2" role="tablist" aria-label="Inspector">
                {TOOLS.map((t) => (
                  <button
                    key={t.id}
                    role="tab"
                    aria-selected={tab === t.id}
                    onClick={() => setTab(t.id)}
                    className={`flex min-h-[2rem] items-center gap-1.5 rounded-full px-2.5 text-[0.72rem] font-medium transition-colors ${
                      tab === t.id ? "bg-surface-2 text-text ring-1 ring-border" : "text-muted hover:text-text"
                    }`}
                  >
                    <Icon name={t.icon} size={12} />
                    {t.label}
                  </button>
                ))}
              </div>
              <div className="min-h-0 flex-1 overflow-y-auto">
                {tab === "edit" || tab === "style" ? (
                  <Inspector
                    plan={plan}
                    selection={selection}
                    advanced={advanced}
                    busy={editor.busy}
                    captionsOn={captionsOn}
                    forceStyle={tab === "style"}
                    cursorRecordingId={load.recording?.id ?? null}
                    cursorTelemetryCount={editor.cursorTelemetry?.samples.length ?? 0}
                    onToggleCaptions={setCaptionsOn}
                    onCommit={commit}
                    onPreviewPlan={editor.preview}
                    getPlayhead={getPlayhead}
                  />
                ) : null}
                {tab === "treat" ? (
                  <TreatmentPanel
                    ideaId={ideaId}
                    plan={plan}
                    getPlayhead={getPlayhead}
                    busy={editor.busy}
                    onCommit={commit}
                    onApplied={editor.reload}
                  />
                ) : null}
                {tab === "graphics" ? (
                  <GraphicsPanel
                    plan={plan}
                    getPlayhead={getPlayhead}
                    busy={editor.busy}
                    onCommit={commit}
                  />
                ) : null}
                {tab === "audio" ? (
                  <AudioPanel ideaId={ideaId} plan={plan} voiceovers={load.voiceovers} onReload={editor.reload} />
                ) : null}
                {tab === "director" ? (
                  <DirectorPanel
                    ideaId={ideaId}
                    plan={plan}
                    getPlayhead={getPlayhead}
                    busy={editor.busy}
                    onApplyPlan={editor.adopt}
                    onCommit={commit}
                    onApplied={editor.reload}
                  />
                ) : null}
                {tab === "permissions" ? <PermissionsPanel /> : null}
              </div>
            </aside>
          </>
        ) : null}
        {isNarrow && inspectorOpen && !cinema ? (
          <aside className="fixed inset-x-0 bottom-0 z-40 flex max-h-[70dvh] flex-col overflow-hidden rounded-t-sheet border border-border bg-surface shadow-float">
            <div className="flex shrink-0 flex-wrap gap-1 border-b border-border p-2" role="tablist" aria-label="Inspector">
              {TOOLS.map((t) => (
                <button
                  key={t.id}
                  role="tab"
                  aria-selected={tab === t.id}
                  onClick={() => setTab(t.id)}
                  className={`flex min-h-[2rem] items-center gap-1.5 rounded-full px-2.5 text-[0.72rem] font-medium ${
                    tab === t.id ? "bg-surface-2 text-text ring-1 ring-border" : "text-muted"
                  }`}
                >
                  <Icon name={t.icon} size={12} />
                  {t.label}
                </button>
              ))}
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto">
              {tab === "edit" || tab === "style" ? (
                <Inspector
                  plan={plan}
                  selection={selection}
                  advanced={advanced}
                  busy={editor.busy}
                  captionsOn={captionsOn}
                  forceStyle={tab === "style"}
                  cursorRecordingId={load.recording?.id ?? null}
                  cursorTelemetryCount={editor.cursorTelemetry?.samples.length ?? 0}
                  onToggleCaptions={setCaptionsOn}
                  onCommit={commit}
                  onPreviewPlan={editor.preview}
                  getPlayhead={getPlayhead}
                />
              ) : null}
              {tab === "graphics" ? (
                <GraphicsPanel
                  plan={plan}
                  getPlayhead={getPlayhead}
                  busy={editor.busy}
                  onCommit={commit}
                />
              ) : null}
              {tab === "audio" ? (
                <AudioPanel ideaId={ideaId} plan={plan} voiceovers={load.voiceovers} onReload={editor.reload} />
              ) : null}
              {tab === "director" ? (
                <DirectorPanel
                  ideaId={ideaId}
                  plan={plan}
                  getPlayhead={getPlayhead}
                  busy={editor.busy}
                  onApplyPlan={editor.adopt}
                  onCommit={commit}
                  onApplied={editor.reload}
                />
              ) : null}
              {tab === "permissions" ? <PermissionsPanel /> : null}
            </div>
          </aside>
        ) : null}
      </div>

      {/* Timeline */}
      {!cinema ? (
        <div ref={timelineWrapRef} className="shrink-0 border-t border-border bg-surface" style={{ height: timelineHeight }}>
          <div
            role="separator"
            aria-orientation="horizontal"
            onPointerDown={(e) => {
              (e.target as HTMLElement).setPointerCapture(e.pointerId);
              const startY = e.clientY;
              const startH = timelineHeight;
              const move = (ev: PointerEvent) =>
                setTimelineHeight(Math.min(360, Math.max(96, startH + (ev.clientY - startY))));
              const up = () => {
                window.removeEventListener("pointermove", move);
                window.removeEventListener("pointerup", up);
              };
              window.addEventListener("pointermove", move);
              window.addEventListener("pointerup", up);
            }}
            className="h-1.5 cursor-row-resize w-full hover:bg-muted"
          />
          <div className="h-full pb-0">
            <Timeline
              plan={plan}
              player={playerRef}
              selection={selection}
              advanced={advanced}
              sourceUrl={sourceUrl}
              recordingId={load.recording?.id ?? null}
              sourceDuration={load.recording?.duration_seconds || 0}
              voiceoverCount={load.voiceovers.length}
              cursorSamples={editor.cursorTelemetry?.samples ?? []}
              onFit={fitTimeline}
              onSelect={(sel) => {
                setSelection(sel);
                if (sel) setTab("edit");
              }}
              onCommit={commit}
              onPreviewPlan={editor.preview}
              pxPerSec={pxPerSec}
              onZoomScale={(d) => setPxPerSec((v) => Math.min(400, Math.max(8, v * (d > 0 ? 1.25 : 0.8))))}
            />
          </div>
        </div>
      ) : null}

      {draftReady ? (
        <div className="flex shrink-0 items-center justify-between gap-2 border-t border-border bg-surface px-3 py-1.5">
          <span className="text-xs text-muted">The rendered MP4 reflects the current plan.</span>
          <a
            href={draftApi.url(ideaId)}
            className="inline-flex min-h-[2.25rem] items-center gap-2 rounded-full bg-hi px-4 text-xs font-medium text-hi-ink transition-transform active:scale-[0.97]"
          >
            <Icon name="download" size={13} />
            Download MP4
          </a>
        </div>
      ) : null}
    </div>
  );
}
