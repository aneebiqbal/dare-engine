"use client";

/**
 * Mission 027 — the recording studio.
 *
 * The owner's feedback: the old recording screen was a project-management
 * checklist with large instructional cards. This is the opposite: the
 * demonstration (or the camera) is the dominant surface, the guidance is one
 * line, and the capture controls are compact and real.
 *
 * Starting a recording starts an actual capture. Stopping produces real media
 * or an honest failure. A checked instruction is never a completed recording.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { executionApi, type IdeaRecording } from "@/lib/execution-api";
import { productionApi } from "@/components/production-api";
import { Button, Card, Skeleton, Status, useToast } from "@/components/ui";

type Shot = { beat: string; show: string; action: string; complete: string; seconds: number };

const FALLBACK: Shot[] = [
  { beat: "The demonstration", show: "The demonstration on screen.", action: "Show the before state, then stop.", complete: "The before state is readable.", seconds: 6 },
  { beat: "The action", show: "The control and the first change.", action: "Press the control once, slowly.", complete: "The first change is visible.", seconds: 8 },
  { beat: "The payoff", show: "The result.", action: "Show the result and hold it.", complete: "The result is readable.", seconds: 8 },
];

export function RecordingStudio({ ideaId }: { ideaId: string }) {
  const toast = useToast();
  const [preview, setPreview] = useState<string | null>(null);
  const [unapproved, setUnapproved] = useState(false);
  const [shots, setShots] = useState<Shot[]>(FALLBACK);
  const [index, setIndex] = useState(0);
  const [recording, setRecording] = useState<MediaRecorder | null>(null);
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [paused, setPaused] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [marks, setMarks] = useState<{ at: number; kind: string }[]>([]);
  const [saved, setSaved] = useState<IdeaRecording | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const chunks = useRef<Blob[]>([]);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const load = useCallback(async () => {
    try {
      const status = await executionApi.workshopStatus(ideaId);
      if (status.current?.html) {
        // The approved demonstration is the canvas. A blob URL keeps the
        // sandboxed preview out of the page's own styles.
        const blob = new Blob([status.current.html], { type: "text/html" });
        setPreview(URL.createObjectURL(blob));
      } else if (status.versions[0]?.preview_path) {
        // No approved version yet: show the latest prepared one, clearly
        // labelled, so the creator can still see what they are about to record.
        setPreview(status.versions[0].preview_path);
        setUnapproved(true);
      }
      const plan = await productionApi.plan(ideaId).catch(() => null);
      const scenes = plan?.scenes ?? [];
      if (scenes.length) {
        setShots(scenes.map((s, i) => ({
          beat: s.beat || `Shot ${i + 1}`,
          show: s.show || s.visual || "",
          action: s.action || "Show the demonstration, then stop.",
          complete: s.on_screen || s.camera || "",
          seconds: s.duration_seconds ?? 8,
        })));
      }
    } catch {
      /* the fallback shots are honest */
    }
  }, [ideaId]);

  useEffect(() => {
    void load();
  }, [load]);

  const stop = useCallback(() => {
    if (recording) recording.stop();
    stream?.getTracks().forEach((t) => t.stop());
    if (timer.current) clearInterval(timer.current);
    setRecording(null);
    setStream(null);
    setPaused(false);
  }, [recording, stream]);

  const upload = async (blob: Blob, filename: string) => {
    setBusy("upload");
    try {
      const savedRec = await executionApi.uploadRecording(ideaId, blob, filename, "capture");
      if (marks.length && savedRec?.id) {
        await executionApi.saveRecordingMarks(savedRec.id, marks).catch(() => null);
      }
      setSaved(savedRec);
      toast("Recording saved to this idea.", "success");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not save the recording", "danger");
    } finally {
      setBusy(null);
    }
  };

  const begin = async (mode: "screen" | "camera") => {
    try {
      const media = mode === "screen"
        ? await navigator.mediaDevices.getDisplayMedia({ video: true, audio: true })
        : await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
      const recorder = new MediaRecorder(media);
      chunks.current = [];
      recorder.ondataavailable = (e) => e.data.size && chunks.current.push(e.data);
      recorder.onstop = () => {
        media.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunks.current, { type: recorder.mimeType || "video/webm" });
        void upload(blob, `capture-${mode}.${blob.type.includes("webm") ? "webm" : "mp4"}`);
      };
      recorder.start();
      setRecording(recorder);
      setStream(media);
      timer.current = setInterval(() => setElapsed((n) => n + 1), 1000);
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not start recording", "danger");
    }
  };

  const pause = () => {
    recording?.pause();
    if (timer.current) clearInterval(timer.current);
    setPaused(true);
  };
  const resume = () => {
    recording?.resume();
    timer.current = setInterval(() => setElapsed((n) => n + 1), 1000);
    setPaused(false);
  };
  const mark = (kind: string) => {
    setMarks((prev) => [...prev, { at: elapsed, kind }]);
    toast(`${kind} marked at ${elapsed}s.`, undefined);
  };

  const shot = shots[Math.min(index, shots.length - 1)];
  const progress = shots.length ? Math.round(((index + 1) / shots.length) * 100) : 0;

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
      {/* The demonstration is the canvas. */}
      <Card className="overflow-hidden p-0">
        <div className="flex items-center justify-between gap-3 border-b border-border px-4 py-2.5">
          <div className="min-w-0">
            <p className="folio">Shot {index + 1} of {shots.length}</p>
            <p className="truncate text-sm font-medium">{shot.beat}</p>
          </div>
          <Status kind={recording ? (paused ? "paused" : "live") : "muted"}>
            {recording ? (paused ? `Paused · ${elapsed}s` : `Recording · ${elapsed}s`) : unapproved ? "Not approved" : "Ready"}
          </Status>
        </div>
        <div className="relative bg-bg">
          {preview ? (
            // eslint-disable-next-line @next/next/no-img-element
            <iframe src={preview} title="Demonstration" className="h-[58vh] min-h-[360px] w-full" sandbox="allow-scripts" />
          ) : (
            <div className="flex h-[58vh] min-h-[360px] items-center justify-center text-xs text-muted">
              No approved demonstration yet. Approve one in the Workshop, or record the camera.
            </div>
          )}
        </div>
        <div className="border-t border-border px-4 py-3">
          <p className="text-sm text-text">{shot.action || "Show the demonstration, then stop."}</p>
          <p className="mt-1 text-xs text-muted">{shot.show || shot.complete}</p>
        </div>
      </Card>

      {/* Compact, real controls. The whole panel is a drop target: a creator
          with footage already on disk should not have to hunt for a picker. */}
      <div className="flex flex-col gap-3">
      <div
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          const f = e.dataTransfer.files?.[0];
          if (f) void upload(f, f.name);
        }}
        className={dragging ? "rounded-md ring-1 ring-hi" : undefined}
      >
      <Card>
          <p className="folio">Capture</p>
          <div className="mt-3 flex flex-col gap-2">
            {!recording ? (
              <>
                <Button size="sm" onClick={() => void begin("screen")}>Record screen</Button>
                <Button size="sm" variant="outline" onClick={() => void begin("camera")}>Record camera</Button>
                <Button size="sm" variant="ghost" onClick={() => fileRef.current?.click()}>Import a file</Button>
                <input ref={fileRef} type="file" accept="video/*,audio/*" className="hidden"
                       onChange={(e) => {
                         const f = e.target.files?.[0];
                         if (f) void upload(f, f.name);
                       }} />
                <p className="text-[0.68rem] text-muted">
                  {busy === "upload" ? "Importing…" : "Drag a video or audio file onto this panel, or import one."}
                </p>
              </>
            ) : (
              <>
                <Button size="sm" variant={paused ? "primary" : "outline"} onClick={paused ? resume : pause}>
                  {paused ? "Resume" : "Pause"}
                </Button>
                <Button size="sm" variant="ghost" onClick={() => mark("interesting")}>Interesting moment</Button>
                <Button size="sm" variant="ghost" onClick={() => mark("camera")}>Camera focus</Button>
                <Button size="sm" variant="danger" onClick={stop}>Stop · {elapsed}s</Button>
              </>
            )}
          </div>
          {marks.length ? (
            <p className="mt-2 text-[0.68rem] text-muted">
              {marks.length} marked: {marks.map((m) => `${m.at}s ${m.kind}`).join(" · ")}
            </p>
          ) : null}
        </Card>
      </div>

        <Card>
          <div className="flex items-center justify-between">
            <p className="folio">Shots</p>
            <span className="text-[0.68rem] text-muted">{progress}%</span>
          </div>
          <ol className="mt-2 flex flex-col gap-1">
            {shots.map((s, i) => (
              <li key={i}>
                <button
                  type="button"
                  onClick={() => setIndex(i)}
                  className={`flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-xs transition-colors ${
                    i === index ? "bg-surface-2 text-text" : "text-muted hover:bg-surface-2"
                  }`}
                >
                  <span className="font-mono text-[0.65rem]">{String(i + 1).padStart(2, "0")}</span>
                  <span className="min-w-0 flex-1 truncate">{s.beat}</span>
                </button>
              </li>
            ))}
          </ol>
        </Card>

        {saved ? (
          <Card>
            <p className="folio">Saved</p>
            <p className="mt-1 truncate text-xs text-text">{saved.filename}</p>
            <p className="text-[0.68rem] text-muted">
              {saved.duration_seconds ? `${saved.duration_seconds.toFixed(1)}s` : ""}
              {marks.length ? ` · ${marks.length} marked` : ""}
            </p>
            <div className="mt-2">
              <Button size="sm" variant="outline" onClick={() => { setSaved(null); setElapsed(0); setMarks([]); }}>
                Record another
              </Button>
            </div>
          </Card>
        ) : null}
      </div>
    </div>
  );
}