"use client";

import { useEffect, useRef, useState } from "react";
import { executionApi, type Voiceover } from "@/lib/execution-api";
import { Button, Notice, Select, Status } from "@/components/ui";
import { Icon } from "@/components/icons";
import type { EditorPlan } from "./types";

type Props = {
  ideaId: string;
  plan: EditorPlan;
  voiceovers: Voiceover[];
  onReload: () => void;
};

/** Mission 017's voice-over studio, exposed as a compact editor lane. */
export function AudioPanel({ ideaId, plan, voiceovers, onReload }: Props) {
  const [itemIndex, setItemIndex] = useState(plan.items[0]?.index ?? 1);
  const [text, setText] = useState("");
  const [recording, setRecording] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [playing, setPlaying] = useState<string | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    if (!recording && audioRef.current) {
      audioRef.current.pause();
      setPlaying(null);
    }
  }, [voiceovers, recording]);

  const toggleRecording = () => {
    if (recording) {
      recorder.current?.stop();
      setRecording(false);
      return;
    }
    void navigator.mediaDevices
      .getUserMedia({ audio: true })
      .then((media) => {
        const rec = new MediaRecorder(media);
        chunks.current = [];
        rec.ondataavailable = (e) => e.data.size && chunks.current.push(e.data);
        rec.onstop = async () => {
          media.getTracks().forEach((t) => t.stop());
          const blob = new Blob(chunks.current, { type: rec.mimeType || "audio/webm" });
          if (blob.size < 1000) {
            setError("That take was empty.");
            return;
          }
          setBusy(true);
          try {
            await executionApi.recordVoiceover(ideaId, blob, itemIndex, text, "mic");
            await onReload();
          } catch (e) {
            setError(e instanceof Error ? e.message : "The take could not be saved.");
          } finally {
            setBusy(false);
          }
        };
        rec.start();
        recorder.current = rec;
        setRecording(true);
      })
      .catch(() => setError("Microphone access is needed to record a take."));
  };

  const play = (v: Voiceover) => {
    if (playing === v.id) {
      audioRef.current?.pause();
      setPlaying(null);
      return;
    }
    const el = new Audio(v.audio_url);
    audioRef.current = el;
    el.onended = () => setPlaying(null);
    void el.play();
    setPlaying(v.id);
  };

  const remove = async (id: string) => {
    try {
      await executionApi.deleteVoiceover(id);
      await onReload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The take could not be removed.");
    }
  };

  const importTake = async (file: File) => {
    setBusy(true);
    try {
      await executionApi.recordVoiceover(
        ideaId, file, itemIndex, text || file.name.replace(/\.[^.]+$/, ""), "import");
      await onReload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That file could not be imported.");
    } finally {
      setBusy(false);
    }
  };

  const updateTake = async (
    v: Voiceover,
    patch: Partial<Pick<Voiceover, "preferred" | "offset_seconds" | "volume">>,
  ) => {
    try {
      await executionApi.updateVoiceover(v.id, patch);
      await onReload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The take could not be updated.");
    }
  };

  return (
    <div className="flex flex-col gap-4 p-4">
      <div>
        <h3 className="app-h3">Audio and narration</h3>
        <p className="mt-1 text-xs leading-relaxed text-muted">
          Takes are mixed into the export at each clip&apos;s timeline position, with ducking under
          the source audio.
        </p>
      </div>

      <div className="flex flex-col gap-3 rounded-[10px] border border-border p-3">
        <span className="folio">New take</span>
        <Select value={itemIndex} onChange={(e) => setItemIndex(Number(e.target.value))} aria-label="Clip for this line">
          {plan.items.map((i) => (
            <option key={i.index} value={i.index}>
              Clip {String(i.index).padStart(2, "0")} · {i.scene}
            </option>
          ))}
        </Select>
        <input
          type="text"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="The line to narrate"
          aria-label="Narration line"
          className="min-h-[2.75rem] rounded-[10px] border border-border bg-surface-2 px-3 py-2 text-sm text-text placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-text"
        />
        <div className="flex items-center gap-2">
          <Button variant={recording ? "danger" : "outline"} size="sm" onClick={toggleRecording} disabled={busy}>
            {recording ? "Stop take" : "Record take"}
          </Button>
          <label className="inline-flex min-h-[2.25rem] cursor-pointer items-center rounded-full px-3 text-xs font-medium text-muted ring-1 ring-border transition-colors hover:text-text">
            <input
              type="file"
              accept="audio/*"
              className="hidden"
              disabled={busy}
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) void importTake(file);
                e.target.value = "";
              }}
            />
            Import audio
          </label>
        </div>
      </div>

      {error ? <Notice tone="warn">{error}</Notice> : null}

      <div className="flex flex-col gap-2">
        <span className="folio">Takes · {voiceovers.length}</span>
        {voiceovers.length === 0 ? (
          <p className="text-xs text-muted">No takes yet. Record one per clip.</p>
        ) : (
          voiceovers.map((v) => (
            <div key={v.id} className="flex flex-col gap-2 rounded-md border border-border p-2">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => play(v)}
                  aria-label={playing === v.id ? "Pause take" : "Play take"}
                  className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-surface-2 text-text hover:bg-surface-3"
                >
                  <Icon name={playing === v.id ? "pause" : "play"} size={14} />
                </button>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-medium">
                    Clip {v.item_index} · {v.source}
                  </p>
                  <p className="truncate text-xs text-muted">{v.text}</p>
                </div>
                <Status kind="done">{v.duration_seconds.toFixed(1)}s</Status>
                <button
                  type="button"
                  onClick={() => void updateTake(v, { preferred: !v.preferred })}
                  aria-pressed={v.preferred}
                  aria-label="Prefer this take"
                  className={"flex h-8 w-8 items-center justify-center rounded-md ring-1 transition-colors " +
                    (v.preferred
                      ? "bg-surface-2 text-text ring-border"
                      : "text-muted ring-transparent hover:text-text")}
                >
                  <Icon name="check" size={12} className={v.preferred ? "" : "opacity-40"} />
                </button>
                <button
                  type="button"
                  onClick={() => void remove(v.id)}
                  aria-label="Delete take"
                  className="flex h-8 w-8 items-center justify-center rounded-md text-muted hover:text-danger"
                >
                  <Icon name="close" size={13} />
                </button>
              </div>
              <label className="flex items-center gap-2 text-[0.72rem] text-muted">
                <span className="w-12 shrink-0">Offset</span>
                <input
                  key={`o-${v.id}-${v.offset_seconds}`}
                  type="range"
                  min={0}
                  max={3}
                  step={0.05}
                  defaultValue={v.offset_seconds}
                  onPointerUp={(e) => void updateTake(
                    v, { offset_seconds: Number((e.target as HTMLInputElement).value) })}
                  aria-label="Take offset"
                />
                <span className="w-10 shrink-0 text-right font-mono">
                  {v.offset_seconds.toFixed(2)}s
                </span>
              </label>
              <label className="flex items-center gap-2 text-[0.72rem] text-muted">
                <span className="w-12 shrink-0">Level</span>
                <input
                  key={`v-${v.id}-${v.volume}`}
                  type="range"
                  min={0.2}
                  max={1.5}
                  step={0.05}
                  defaultValue={v.volume}
                  onPointerUp={(e) => void updateTake(
                    v, { volume: Number((e.target as HTMLInputElement).value) })}
                  aria-label="Take level"
                />
                <span className="w-10 shrink-0 text-right font-mono">
                  {Math.round(v.volume * 100)}%
                </span>
              </label>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
