"use client";

/**
 * Real capture for one idea (Mission 015, Priority 2).
 *
 * Record the screen or camera in the browser, or import a file. The recording is
 * stored, attached to the idea and kept in history, so retakes and interrupted
 * sessions survive a refresh. "Understand" runs the real transcription and
 * moment detection and shows narration built only from the words actually said.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { executionApi, type IdeaRecording, type UnderstandJob } from "@/lib/execution-api";
import { Button, Card, Notice, Skeleton, Status, useToast } from "@/components/ui";

export function RecordingCapture({ ideaId, onUnderstood }: { ideaId: string; onUnderstood?: () => void }) {
  const toast = useToast();
  const [state, setState] = useState<{ current_id: string | null; recordings: IdeaRecording[] } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [recording, setRecording] = useState<MediaRecorder | null>(null);
  const [stream, setStream] = useState<MediaStream | null>(null);
  const chunks = useRef<Blob[]>([]);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [detail, setDetail] = useState<UnderstandJob | null>(null);

  const load = useCallback(async () => {
    try {
      const next = await executionApi.recordings(ideaId);
      setState({ current_id: next.current_id, recordings: next.recordings });
    } catch {
      setState((prev) => prev ?? { current_id: null, recordings: [] });
    }
  }, [ideaId]);

  useEffect(() => {
    void load();
  }, [load]);

  const stop = useCallback(() => {
    if (recording) recording.stop();
    stream?.getTracks().forEach((t) => t.stop());
    setRecording(null);
    setStream(null);
  }, [recording, stream]);

  const startCapture = async (mode: "screen" | "camera") => {
    setBusy(mode);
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
        void upload(blob, `capture-${mode}.${blob.type.includes("webm") ? "webm" : "mp4"}`, "capture");
      };
      recorder.start();
      setRecording(recorder);
      setStream(media);
      toast("Recording. Press Stop when the shot is done.", undefined);
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not start recording", "danger");
      setBusy(null);
    }
  };

  const upload = async (blob: Blob, filename: string, kind: string) => {
    try {
      await executionApi.uploadRecording(ideaId, blob, filename, kind);
      toast("Recording saved to this idea.", "success");
      await load();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not save the recording", "danger");
    } finally {
      setBusy(null);
    }
  };

  const onFile = async (file: File | undefined) => {
    if (!file) return;
    setBusy("import");
    await upload(file, file.name, "import");
  };

  const understand = async (id: string, regenerate = false) => {
    setBusy(`understand:${id}`);
    try {
      await executionApi.understand(id, regenerate);
      const deadline = Date.now() + 15 * 60 * 1000;
      let delay = 1200;
      while (Date.now() < deadline) {
        await new Promise((r) => setTimeout(r, delay));
        const next = await executionApi.understandState(id);
        setDetail(next);
        const st = next.job?.state;
        if (st === "done" || st === "failed" || st === undefined) break;
        delay = Math.min(delay * 1.5, 8000);
      }
      onUnderstood?.();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not understand that recording", "danger");
    } finally {
      setBusy(null);
    }
  };

  const current = state?.recordings.find((r) => r.id === state.current_id) ?? state?.recordings[0];

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">Recording</h2>
          <p className="mt-1 text-xs text-muted">
            Capture the demonstration here, or import footage you recorded. It is saved to this idea and kept if you retake.
          </p>
        </div>
        {current ? <Status kind="done">Recording attached</Status> : <Status kind="planned">No recording yet</Status>}
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        {!recording ? (
          <>
            <Button variant="primary" size="sm" disabled={busy !== null} onClick={() => void startCapture("screen")}>
              {busy === "screen" ? "Starting…" : "Record screen"}
            </Button>
            <Button variant="outline" size="sm" disabled={busy !== null} onClick={() => void startCapture("camera")}>
              {busy === "camera" ? "Starting…" : "Record camera"}
            </Button>
          </>
        ) : (
          <Button variant="danger" size="sm" onClick={stop}>
            Stop recording
          </Button>
        )}
        <Button variant="ghost" size="sm" disabled={busy !== null} onClick={() => fileRef.current?.click()}>
          {busy === "import" ? "Importing…" : "Import a file"}
        </Button>
        <input
          ref={fileRef}
          type="file"
          accept="video/*,audio/*"
          className="hidden"
          onChange={(e) => void onFile(e.target.files?.[0])}
        />
      </div>

      {current ? (
        <div className="mt-4 flex flex-wrap items-center gap-3 rounded-[var(--radius-md)] bg-surface-2 p-3">
          <video
            src={`/api/execution/recordings/${current.id}/file`}
            controls
            className="h-28 w-48 rounded-[var(--radius)] bg-black object-contain"
          />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium">{current.filename ?? "Recording"}</p>
            <p className="text-xs text-muted">
              {current.duration_seconds ? `${current.duration_seconds.toFixed(1)}s · ` : ""}
              {current.width ? `${current.width}×${current.height} · ` : ""}
              {current.kind}
            </p>
            <div className="mt-2 flex flex-wrap gap-2">
              <Button variant="ghost" size="sm" disabled={busy !== null} onClick={() => void understand(current.id)}>
                {busy === `understand:${current.id}` ? "Analysing…" : "Understand this recording"}
              </Button>
              {detail?.job && detail.job.state !== "done" ? (
                <Button variant="ghost" size="sm" disabled={busy !== null} onClick={() => void understand(current.id, true)}>
                  Redo
                </Button>
              ) : null}
            </div>
            {detail?.job && detail.job.state !== "done" ? (
              <p className="mt-2 text-xs text-muted">
                {detail.job.state === "failed"
                  ? `Processing failed: ${detail.job.error ?? "unknown error"}`
                  : `Processing on your device… ${detail.job.stage ?? detail.job.state}`}
              </p>
            ) : null}
          </div>
        </div>
      ) : (
        <p className="mt-3 text-xs text-muted">
          Nothing attached yet. A recording is required before a draft can be assembled.
        </p>
      )}

      {detail ? (
        <div className="mt-4 flex flex-col gap-3 border-t border-border pt-4">
          <div>
            <h3 className="folio">What was actually said</h3>
            {detail.grounded_lines.length ? (
              <ol className="mt-1.5 flex flex-col gap-1">
                {detail.grounded_lines.map((line, i) => (
                  <li key={i} dir="auto" className="text-[0.9375rem]">• {line}</li>
                ))}
              </ol>
            ) : (
              <p className="mt-1 text-xs text-muted">No speech was detected in this recording.</p>
            )}
          </div>
          {detail.moments && detail.moments.length ? (
            <div>
              <h3 className="folio">Detected moments</h3>
              <ul className="mt-1.5 flex flex-col gap-1 text-xs text-muted">
                {detail.moments.slice(0, 6).map((m, i) => (
                  <li key={i}>
                    {m.start.toFixed(1)}s–{m.end.toFixed(1)}s · {m.reasons.join(", ") || "selected"}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      ) : null}

      {state && state.recordings.length > 1 ? (
        <div className="mt-4 border-t border-border pt-3">
          <h3 className="folio">History</h3>
          <ul className="mt-1 flex flex-col gap-1 text-xs text-muted">
            {state.recordings.slice(1, 6).map((r) => (
              <li key={r.id}>
                {r.created_at ? new Date(r.created_at).toLocaleString() : ""} · {r.kind} ·{" "}
                {r.duration_seconds ? `${r.duration_seconds.toFixed(1)}s` : ""}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </Card>
  );
}
