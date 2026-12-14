"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import {
  tauriInvoke,
  type CaptureDevices,
  type CaptureMark,
  type CaptureResult,
  type CaptureSource,
  type PermissionState,
  type Region,
} from "@/lib/tauri";
import { Button, Card, Dialog, Input, Notice, Select, Status } from "../ui";

/**
 * The native recording toolbar (Mission 019 §4–§7).
 *
 * Every state is real: the sources and permissions come from the macOS helper,
 * the elapsed time and marks come from the live capture session, and the file
 * is written by FFmpeg inside the app's recordings directory. In a browser the
 * bar says so instead of pretending.
 */

type Phase = "idle" | "countdown" | "recording" | "paused" | "importing" | "done";

const SHORTCUTS: [string, string][] = [
  ["R", "start"],
  ["Space", "pause"],
  ["M", "moment"],
  ["F", "focus"],
  ["S", "stop"],
];

function formatTime(total: number): string {
  const s = Math.max(0, Math.floor(total));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}

export function RecordingBar({
  onImported,
}: {
  onImported?: (info: { id: string; filename: string }) => void;
}) {
  const invoke = tauriInvoke();
  const [sources, setSources] = useState<CaptureSource[]>([]);
  const [devices, setDevices] = useState<CaptureDevices>({ video: [], audio: [] });
  const [perms, setPerms] = useState<PermissionState | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [countdown, setCountdown] = useState(3);
  const [seconds, setSeconds] = useState(0);
  const [marks, setMarks] = useState<CaptureMark[]>([]);
  const [videoId, setVideoId] = useState("");
  const [audioId, setAudioId] = useState("");
  const [micOn, setMicOn] = useState(true);
  const [webcamOn, setWebcamOn] = useState(false);
  const [regionOn, setRegionOn] = useState(false);
  const [region, setRegion] = useState<Region>({ x: 0, y: 0, width: 1280, height: 720 });
  const [regionOpen, setRegionOpen] = useState(false);
  const [result, setResult] = useState<CaptureResult | null>(null);
  const [importedId, setImportedId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [importing, setImporting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const camera = devices.video.find((d) => /camera|face ?time/i.test(d.name)) ?? null;
  const mainSource = sources.find((s) => s.main) ?? sources[0] ?? null;

  const load = useCallback(async () => {
    if (!invoke) return;
    try {
      const [dev, src, perm] = await Promise.all([
        invoke("capture_devices") as Promise<CaptureDevices | null>,
        invoke("capture_sources") as Promise<CaptureSource[] | null>,
        invoke("capture_permissions") as Promise<PermissionState | null>,
      ]);
      if (dev) {
        setDevices(dev);
        setVideoId((cur) => cur || dev.video[0]?.id || "");
        setAudioId((cur) => cur || dev.audio[0]?.id || "");
      }
      if (src) {
        setSources(src);
        const ref = src.find((s) => s.main) ?? src[0];
        if (ref) {
          const w = Math.round(ref.pixels_wide * 0.8);
          const h = Math.round(ref.pixels_high * 0.8);
          setRegion({
            x: Math.round((ref.pixels_wide - w) / 2),
            y: Math.round((ref.pixels_high - h) / 2),
            width: w,
            height: h,
          });
        }
      }
      if (perm) setPerms(perm);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not read the capture devices.");
    }
  }, [invoke]);

  useEffect(() => {
    void load();
  }, [load]);

  const run = useCallback(
    async (cmd: string, args?: Record<string, unknown>) => {
      if (!invoke) return null;
      try {
        return await invoke(cmd, args);
      } catch (e) {
        setError(e instanceof Error ? e.message : `Could not run ${cmd}.`);
        return null;
      }
    },
    [invoke],
  );

  const begin = useCallback(async () => {
    setError(null);
    const device = `${videoId}:${micOn ? audioId : ""}`;
    const args: Record<string, unknown> = { device };
    if (regionOn) args.region = region;
    if (webcamOn && camera) args.webcam = `${camera.id}:`;
    const out = await run("capture_start", args);
    if (out) {
      setSeconds(0);
      setMarks([]);
      setResult(null);
      setImportedId(null);
      setPhase("recording");
    } else {
      setPhase("idle");
    }
  }, [videoId, micOn, audioId, regionOn, region, webcamOn, camera, run]);

  // Countdown, then the real capture starts.
  useEffect(() => {
    if (phase !== "countdown") return;
    if (countdown <= 0) {
      void begin();
      return;
    }
    const t = setTimeout(() => setCountdown((c) => c - 1), 800);
    return () => clearTimeout(t);
  }, [phase, countdown, begin]);

  // Live elapsed time and marks from the session.
  useEffect(() => {
    if (phase !== "recording" && phase !== "paused") return;
    const t = setInterval(async () => {
      const state = (await run("capture_state")) as { seconds?: number; marks?: CaptureMark[] } | null;
      if (state) {
        setSeconds(state.seconds ?? 0);
        setMarks(state.marks ?? []);
      }
    }, 500);
    return () => clearInterval(t);
  }, [phase, run]);

  const start = () => {
    if (perms && perms.screen_recording === false) {
      setError("Screen Recording is off. Grant it in System Settings → Privacy & Security, then try again.");
      return;
    }
    setCountdown(3);
    setPhase("countdown");
  };

  const stop = async () => {
    setBusy(true);
    const res = (await run("capture_stop")) as CaptureResult | null;
    setBusy(false);
    if (res) {
      setResult(res);
      setSeconds(res.seconds);
      setMarks(res.marks ?? []);
      setPhase("done");
    } else {
      setPhase("idle");
    }
  };

  const cancel = async () => {
    setBusy(true);
    await run("capture_stop");
    setBusy(false);
    setPhase("idle");
    setResult(null);
    setMarks([]);
  };

  const pause = async () => {
    await run("capture_pause");
    setPhase("paused");
  };

  const resume = async () => {
    await run("capture_resume");
    setPhase("recording");
  };

  const mark = async (kind: string) => {
    const out = (await run("capture_mark", { kind })) as CaptureMark | null;
    if (out) setMarks((m) => [...m, out]);
  };

  const importRecording = async () => {
    if (!result) return;
    setImporting(true);
    setBusy(true);
    setError(null);
    try {
      const b64 = (await run("read_file_b64", { path: result.path })) as string | null;
      if (!b64) throw new Error("The recording could not be read back.");
      const bin = atob(b64);
      const bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
      const name = result.path.split("/").pop() ?? "recording.mp4";
      const res = await api.studioUpload(new File([bytes], name, { type: "video/mp4" }));
      setImportedId(res.recording_id);
      onImported?.({ id: res.recording_id, filename: name });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not import the recording.");
    } finally {
      setBusy(false);
      setImporting(false);
    }
  };

  // Keyboard shortcuts. Never fires while the creator is typing.
  useEffect(() => {
    if (!invoke) return;
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      if (el && ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName)) return;
      if (phase === "idle" || phase === "done") {
        if (e.key.toLowerCase() === "r") {
          e.preventDefault();
          start();
        }
        return;
      }
      if (phase !== "recording" && phase !== "paused") return;
      if (e.code === "Space") {
        e.preventDefault();
        if (phase === "paused") void resume();
        else void pause();
      } else if (e.key.toLowerCase() === "m") {
        e.preventDefault();
        void mark("moment");
      } else if (e.key.toLowerCase() === "f") {
        e.preventDefault();
        void mark("focus");
      } else if (e.key.toLowerCase() === "s") {
        e.preventDefault();
        void stop();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [invoke, phase, start, resume, pause, mark, stop]);

  if (!invoke) {
    return (
      <Card>
        <h2 className="app-h3">Record</h2>
        <p className="mt-2 text-sm text-muted">
          Screen recording runs in the Clipdesk desktop app. Import a video below to edit it here.
        </p>
      </Card>
    );
  }

  const recording = phase === "recording" || phase === "paused";

  return (
    <Card className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <h2 className="app-h3">Record</h2>
          {phase === "idle" || phase === "done" ? (
            <Status kind="muted">Idle</Status>
          ) : phase === "countdown" ? (
            <Status kind="queued">Starting</Status>
          ) : phase === "paused" ? (
            <Status kind="paused">Paused</Status>
          ) : (
            <Status kind="running">Recording</Status>
          )}
        </div>
        <span className="font-mono text-2xl tabular-nums tracking-tight" aria-live="off">
          {formatTime(seconds)}
        </span>
      </div>

      {error ? <Notice tone="warn">{error}</Notice> : null}

      {phase === "done" && result ? (
        <div className="flex flex-col gap-3 rounded-[14px] border border-border bg-surface-2 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p className="text-sm font-medium">{result.path.split("/").pop()}</p>
              <p className="text-xs text-muted">
                {formatTime(result.seconds)} · {result.marks.length} mark
                {result.marks.length === 1 ? "" : "s"}
                {result.webcam_path ? " · webcam saved" : ""}
              </p>
            </div>
            <Status kind="done">Saved on this Mac</Status>
          </div>
          {importedId ? (
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" size="sm" onClick={() => window.open("/admin/studio", "_self")}>
                Open in Studio
              </Button>
              <Button variant="ghost" size="sm" onClick={start}>
                Record again
              </Button>
            </div>
          ) : (
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" size="sm" disabled={busy} onClick={importRecording}>
                {importing ? "Importing…" : "Import to Studio"}
              </Button>
              <Button variant="ghost" size="sm" onClick={start}>
                Record again
              </Button>
            </div>
          )}
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="flex flex-col gap-2">
              <span className="folio">Screen or camera</span>
              <Select value={videoId} onChange={(e) => setVideoId(e.target.value)} disabled={recording}>
                {devices.video.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
                {devices.video.length === 0 ? <option value="">No device found</option> : null}
              </Select>
            </label>
            <label className="flex flex-col gap-2">
              <span className="folio">Microphone</span>
              <Select
                value={audioId}
                onChange={(e) => setAudioId(e.target.value)}
                disabled={recording || !micOn}
              >
                {devices.audio.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
                {devices.audio.length === 0 ? <option value="">No microphone found</option> : null}
              </Select>
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Toggle label="Microphone" on={micOn} disabled={recording} onClick={() => setMicOn((v) => !v)} />
            <Toggle
              label="Webcam"
              on={webcamOn}
              disabled={recording || !camera}
              hint={camera ? undefined : "No camera found"}
              onClick={() => setWebcamOn((v) => !v)}
            />
            <Toggle
              label="Region"
              on={regionOn}
              disabled={recording}
              hint={regionOn ? "Edit" : undefined}
              onClick={() => {
                if (regionOn) setRegionOpen(true);
                else setRegionOn(true);
              }}
            />
            <Toggle label="System audio" on={false} disabled hint="Not captured by the helper" onClick={() => {}} />
          </div>

          {regionOn ? (
            <p className="text-xs text-muted">
              Region {region.width}×{region.height} at {region.x},{region.y} pixels.{" "}
              <button
                type="button"
                className="underline underline-offset-2"
                onClick={() => setRegionOpen(true)}
              >
                Adjust
              </button>
            </p>
          ) : null}

          {marks.length ? (
            <p className="text-xs text-muted" aria-live="polite">
              {marks.length} mark{marks.length === 1 ? "" : "s"}:{" "}
              {marks
                .slice(-4)
                .map((m) => `${formatTime(m.t)} ${m.kind}`)
                .join(" · ")}
            </p>
          ) : null}

          <div className="flex flex-wrap items-center gap-2">
            {phase === "idle" ? (
              <Button variant="primary" size="lg" onClick={start}>
                Start recording
              </Button>
            ) : phase === "countdown" ? (
              <Button variant="primary" size="lg" disabled>
                Starting in {countdown}
              </Button>
            ) : (
              <>
                {phase === "paused" ? (
                  <Button variant="primary" size="lg" onClick={resume}>
                    Resume
                  </Button>
                ) : (
                  <Button variant="outline" size="lg" onClick={pause}>
                    Pause
                  </Button>
                )}
                <Button variant="ghost" size="lg" onClick={() => void mark("moment")}>
                  Mark moment
                </Button>
                <Button variant="ghost" size="lg" onClick={() => void mark("focus")}>
                  Mark focus
                </Button>
                <Button variant="danger" size="lg" disabled={busy} onClick={stop}>
                  Stop
                </Button>
                <Button variant="ghost" size="lg" disabled={busy} onClick={cancel}>
                  Cancel
                </Button>
              </>
            )}
          </div>

          <p className="text-xs text-muted">
            {SHORTCUTS.map(([key, label]) => `${key} ${label}`).join("  ·  ")}
          </p>
        </>
      )}

      <Dialog open={regionOpen} onClose={() => setRegionOpen(false)} title="Recording region">
        <p className="mb-4 text-sm text-muted">
          Pixels on the selected display. The default is a centred 80% frame.
        </p>
        <div className="grid grid-cols-2 gap-3">
          <label className="flex flex-col gap-2">
            <span className="folio">X</span>
            <Input
              type="number"
              value={region.x}
              onChange={(e) => setRegion((r) => ({ ...r, x: Number(e.target.value) }))}
            />
          </label>
          <label className="flex flex-col gap-2">
            <span className="folio">Y</span>
            <Input
              type="number"
              value={region.y}
              onChange={(e) => setRegion((r) => ({ ...r, y: Number(e.target.value) }))}
            />
          </label>
          <label className="flex flex-col gap-2">
            <span className="folio">Width</span>
            <Input
              type="number"
              min={1}
              value={region.width}
              onChange={(e) => setRegion((r) => ({ ...r, width: Number(e.target.value) }))}
            />
          </label>
          <label className="flex flex-col gap-2">
            <span className="folio">Height</span>
            <Input
              type="number"
              min={1}
              value={region.height}
              onChange={(e) => setRegion((r) => ({ ...r, height: Number(e.target.value) }))}
            />
          </label>
        </div>
        <div className="mt-5 flex justify-end gap-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              if (mainSource) {
                const w = Math.round(mainSource.pixels_wide * 0.8);
                const h = Math.round(mainSource.pixels_high * 0.8);
                setRegion({
                  x: Math.round((mainSource.pixels_wide - w) / 2),
                  y: Math.round((mainSource.pixels_high - h) / 2),
                  width: w,
                  height: h,
                });
              }
            }}
          >
            Centre 80%
          </Button>
          <Button variant="primary" size="sm" onClick={() => setRegionOpen(false)}>
            Done
          </Button>
        </div>
      </Dialog>
    </Card>
  );
}

function Toggle({
  label,
  on,
  onClick,
  disabled = false,
  hint,
}: {
  label: string;
  on: boolean;
  onClick: () => void;
  disabled?: boolean;
  hint?: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      title={hint}
      aria-pressed={on}
      className={`inline-flex min-h-[2.75rem] items-center gap-2 rounded-full border-[1.5px] px-3.5 text-[0.8125rem] font-[560] transition-colors duration-1 disabled:opacity-40 ${
        on ? "border-text bg-hi text-hi-ink" : "border-text bg-transparent text-text hover:bg-surface-2"
      }`}
    >
      <span aria-hidden className={`h-1.5 w-1.5 rounded-full ${on ? "bg-hi-ink" : "bg-muted"}`} />
      {label}
    </button>
  );
}
