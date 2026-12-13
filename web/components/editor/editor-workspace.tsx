"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { Badge, Button, Skeleton, Status, useToast } from "@/components/ui";
import { Icon } from "@/components/icons";
import { executionApi, type IdeaRecording } from "@/lib/execution-api";
import { draftApi, recordingFileUrl } from "@/lib/draft-api";
import { useEditor } from "./use-editor";
import { VideoCanvas, type PlayerHandle } from "./video-canvas";
import { Timeline } from "./timeline";
import { Inspector } from "./inspector";
import { DirectorPanel } from "./director-panel";
import { AudioPanel } from "./audio-panel";
import { PermissionsPanel } from "./permissions-panel";
import type { EditorPlan, EditorItem, EditingCommand, Selection } from "./types";

type Tab = "edit" | "style" | "audio" | "director" | "permissions";

const TABS: { id: Tab; label: string; icon: string }[] = [
  { id: "edit", label: "Edit", icon: "film" },
  { id: "style", label: "Style", icon: "spark" },
  { id: "audio", label: "Audio", icon: "radio" },
  { id: "director", label: "Director", icon: "target" },
  { id: "permissions", label: "Permissions", icon: "gear" },
];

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
  const [compare, setCompare] = useState(false);
  const [inspectorOpen, setInspectorOpen] = useState(true);
  const [isNarrow, setIsNarrow] = useState(false);

  // Below the shell's `lg` breakpoint the inspector is a sheet, never a
  // permanent column that starves the canvas (skill Part 7 AG).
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
  const [pxPerSec, setPxPerSec] = useState(80);
  const [rendering, setRendering] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const lastUiTick = useRef(0);

  const load = editor.load;
  const plan = editor.plan;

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
      const recordings = load.recordings as IdeaRecording[];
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
      // A focused button already owns Space/Enter and arrows; handling them here
      // too toggles playback twice or moves a selection while playing.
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
      } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        void editor.undo().then((ok) => ok && toast("Undone. The previous plan is restored.", "success"));
      } else if (e.key.toLowerCase() === "s" && !e.metaKey && !e.ctrlKey) {
        if (selection?.kind === "clip") {
          void commit([{ op: "split_clip", index: selection.index, at: p.time() }]);
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [editor, selection, commit, toast]);

  const exportVideo = async () => {
    setRendering(true);
    try {
      const ok = await editor.render();
      if (ok) toast("Export rendered. The MP4 is ready to play and download.", "success");
      else toast("The export could not be rendered. Check the recording and try again.", "danger");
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
      toast(e instanceof Error ? e.message : "The file could not be imported.", "danger");
    }
  };

  const sourceAspect =
    load.phase === "ready" && load.recording?.width && load.recording?.height
      ? load.recording.width / load.recording.height
      : 16 / 9;

  // Sum the played clip lengths here rather than trusting a stored total that
  // may predate a speed change.
  const duration = useMemo(() => {
    let total = 0;
    for (const item of plan?.items ?? []) {
      total += (item.source_end - item.source_start) / (item.speed || 1);
    }
    return total;
  }, [plan]);
  const draftReady = load.phase === "ready" && load.draftState === "ready";
  const nextAction = useMemo(() => {
    if (load.phase !== "ready") return "Loading the studio…";
    if (!load.recording) return "Import a recording to begin.";
    if (!plan?.items.length) return "This plan has no clips yet.";
    if (!(load.recording as { transcript?: unknown }).transcript)
      return "Understand the footage so captions reflect what was said.";
    if (draftReady) return "Export ready — review the MP4 and ship it.";
    return "Trim, zoom and style the cut, then export.";
  }, [load, plan, draftReady]);

  if (load.phase === "loading") return <Skeleton className="h-[32rem]" />;
  if (load.phase === "error")
    return (
      <div className="flex h-64 items-center justify-center text-sm text-danger">{load.message}</div>
    );
  if (!plan) return null;

  return (
    <div className="flex h-[calc(100dvh-9rem)] min-h-[32rem] flex-col gap-2">
      {/* Toolbar */}
      <div className="flex shrink-0 flex-wrap items-center gap-2 rounded-[10px] border border-border bg-surface px-3 py-2">
        <Link
          href="/studio"
          className="flex min-h-[2.75rem] items-center gap-2 rounded-full px-2 text-sm font-medium text-muted hover:text-text"
        >
          <Icon name="arrow" size={14} className="rotate-180" />
          <span className="hidden sm:inline">Studio</span>
        </Link>
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-sm font-semibold">
            {plan.title ?? "Creative Studio"}
          </h1>
          <p className="hidden truncate text-xs text-muted sm:block">{nextAction}</p>
        </div>

        <div className="flex items-center rounded-full bg-surface-2 p-1 ring-1 ring-border" role="group" aria-label="Editing mode">
          {(["beginner", "advanced"] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              onClick={() => setAdvanced(mode === "advanced")}
              aria-pressed={advanced === (mode === "advanced")}
              className={`min-h-[2.25rem] rounded-full px-3 text-xs font-medium capitalize transition-colors ${
                advanced === (mode === "advanced") ? "bg-surface text-text ring-1 ring-border" : "text-muted"
              }`}
            >
              {mode}
            </button>
          ))}
        </div>

        <Button variant="ghost" size="sm" onClick={() => fileRef.current?.click()}>
          Import
        </Button>
        <input ref={fileRef} type="file" accept="video/*,audio/*" className="hidden" onChange={(e) => void importFile(e.target.files?.[0])} />

        <button
          type="button"
          onClick={() => setCaptionsOn((v) => !v)}
          aria-pressed={captionsOn}
          className={`min-h-[2.5rem] rounded-full px-3 text-xs font-medium ring-1 transition-colors ${
            captionsOn ? "bg-surface text-text ring-border" : "text-muted ring-transparent hover:text-text"
          }`}
        >
          Preview captions
        </button>
        <button
          type="button"
          onClick={() => setCompare((v) => !v)}
          aria-pressed={compare}
          disabled={!draftReady}
          title={draftReady ? "Compare preview with the last export" : "Render an export first"}
          className={`min-h-[2.5rem] rounded-full px-3 text-xs font-medium ring-1 transition-colors disabled:opacity-40 ${
            compare ? "bg-surface text-text ring-border" : "text-muted ring-transparent hover:text-text"
          }`}
        >
          Compare
        </button>
        <button
          type="button"
          onClick={() => void editor.undo().then((ok) => ok && toast("Undone. The previous plan is restored.", "success"))}
          disabled={editor.busy || load.historyCount < 2}
          title={load.historyCount < 2 ? "No earlier plan yet" : "Undo the last edit"}
          className="flex min-h-[2.5rem] items-center gap-1.5 rounded-full px-3 text-xs font-medium text-muted ring-1 ring-transparent hover:text-text disabled:opacity-40"
        >
          <Icon name="refresh" size={13} className="-scale-x-100" />
          Undo
        </button>
        <button
          type="button"
          onClick={() => setInspectorOpen((v) => !v)}
          aria-pressed={inspectorOpen}
          aria-label="Toggle inspector"
          className="flex min-h-[2.5rem] w-[2.5rem] items-center justify-center rounded-full text-muted ring-1 ring-transparent hover:text-text"
        >
          <Icon name="layout" size={14} />
        </button>
        <Button variant="primary" size="sm" onClick={() => void exportVideo()} disabled={rendering || editor.busy}>
          {rendering ? "Rendering…" : draftReady ? "Render again" : "Export MP4"}
        </Button>
      </div>

      {/* Real project state, one honest line */}
      <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 px-1 text-xs text-muted">
        <Status kind={draftReady ? "done" : load.draftState === "failed" ? "failed" : "planned"}>
          {draftReady
            ? "Export ready"
            : rendering
              ? "Rendering"
              : load.draftState === "failed"
                ? "Render failed"
                : "Not rendered"}
        </Status>
        {load.draftState === "failed" && load.draftError ? (
          <span className="text-danger" title={load.draftError}>
            {load.draftError.slice(0, 160)}
          </span>
        ) : null}
        {load.recording ? (
          <span className="font-mono">
            {load.recording.width ? `${load.recording.width}×${load.recording.height}` : ""} ·{" "}
            {load.recording.duration_seconds?.toFixed(1)}s source
          </span>
        ) : (
          <span>No recording attached</span>
        )}
        <span className="font-mono">{duration.toFixed(2)}s timeline</span>
        {(load.recording as { transcript?: unknown } | null)?.transcript ? (
          <Badge tone="success">Transcript ready</Badge>
        ) : (
          <Badge tone="needs">No transcript</Badge>
        )}
      </div>

      <div className="flex min-h-0 flex-1 gap-2">
        {/* Canvas + timeline */}
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <div className="relative min-h-0 flex-1 overflow-hidden rounded-[10px] border border-border bg-black">
            <VideoCanvas
              ref={playerRef}
              plan={plan}
              sourceUrl={sourceUrl}
              selection={selection}
              onSelect={setSelection}
              onFocusTransient={(id, x, y) => {
                editor.preview({
                  ...plan,
                  camera: {
                    ...plan.camera,
                    regions: plan.camera.regions.map((r) =>
                      r.id === id ? { ...r, focus_x: x, focus_y: y } : r,
                    ),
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
              onPlayingChange={setPlaying}
              fallbackAspect={sourceAspect}
              compareUrl={compare && draftReady ? draftApi.url(ideaId) : null}
            />
            <div
              data-testid="preview-clock"
              className="pointer-events-none absolute left-3 top-3 flex items-center gap-2 rounded-full bg-black/60 px-3 py-1 font-mono text-[0.72rem] text-white"
            >
              <span>{time.toFixed(2)}s</span>
              <span className="text-white/50">/</span>
              <span>{duration.toFixed(2)}s</span>
              {playing ? <span className="text-hi">playing</span> : null}
            </div>
          </div>

          <div className="h-36 shrink-0 overflow-hidden rounded-[10px] border border-border md:h-40">
            <Timeline
              plan={plan}
              player={playerRef}
              selection={selection}
              advanced={advanced}
              onSelect={(sel) => {
                setSelection(sel);
                if (sel) setTab("edit");
              }}
              onCommit={commit}
              onPreviewPlan={editor.preview}
              pxPerSec={pxPerSec}
              onZoomScale={(d) => setPxPerSec((v) => Math.min(400, Math.max(24, v * (d > 0 ? 1.25 : 0.8))))}
            />
          </div>
        </div>

        {/* Inspector */}
        {inspectorOpen && isNarrow ? (
          <button
            type="button"
            aria-label="Close inspector"
            onClick={() => setInspectorOpen(false)}
            className="fixed inset-0 z-30 bg-black/50 lg:hidden"
          />
        ) : null}
        {inspectorOpen ? (
          <aside className="fixed inset-x-0 bottom-0 z-40 flex max-h-[72dvh] flex-col overflow-hidden rounded-t-sheet border border-border bg-surface shadow-float lg:static lg:z-auto lg:max-h-none lg:w-[19rem] lg:shrink-0 lg:rounded-[10px] xl:w-[21rem]">
            <div className="flex shrink-0 flex-wrap gap-1 border-b border-border p-2" role="tablist" aria-label="Inspector">
              {TABS.map((t) => (
                <button
                  key={t.id}
                  role="tab"
                  aria-selected={tab === t.id}
                  onClick={() => setTab(t.id)}
                  className={`flex min-h-[2.25rem] items-center gap-1.5 rounded-full px-2.5 text-[0.72rem] font-medium transition-colors ${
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
                  onToggleCaptions={setCaptionsOn}
                  onCommit={commit}
                  onPreviewPlan={editor.preview}
                  getPlayhead={getPlayhead}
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

      {draftReady ? (
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 rounded-[10px] border border-border bg-surface px-3 py-2">
          <span className="text-xs text-muted">The rendered MP4 reflects the current plan.</span>
          <a
            href={draftApi.url(ideaId)}
            className="inline-flex min-h-[2.5rem] items-center gap-2 rounded-full bg-hi px-4 text-xs font-medium text-hi-ink transition-transform hover:shadow-[4px_4px_0_0_var(--text)] active:scale-[0.97]"
          >
            <Icon name="download" size={13} />
            Download MP4
          </a>
        </div>
      ) : null}
    </div>
  );
}
