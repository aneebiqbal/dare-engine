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
        <Button variant={recording ? "danger" : "outline"} size="sm" onClick={toggleRecording} disabled={busy}>
          {recording ? "Stop take" : "Record take"}
        </Button>
      </div>

      {error ? <Notice tone="warn">{error}</Notice> : null}

      <div className="flex flex-col gap-2">
        <span className="folio">Takes · {voiceovers.length}</span>
        {voiceovers.length === 0 ? (
          <p className="text-xs text-muted">No takes yet. Record one per clip.</p>
        ) : (
          voiceovers.map((v) => (
            <div key={v.id} className="flex items-center gap-2 rounded-md border border-border p-2">
              <button
                type="button"
                onClick={() => play(v)}
                aria-label={playing === v.id ? "Pause take" : "Play take"}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-surface-2 text-text hover:bg-surface-3"
              >
                <Icon name={playing === v.id ? "pause" : "play"} size={14} />
              </button>
              <div className="min-w-0 flex-1">
                <p className="truncate text-xs font-medium">Clip {v.item_index}</p>
                <p className="truncate text-xs text-muted">{v.text}</p>
              </div>
              <Status kind="done">{v.duration_seconds.toFixed(1)}s</Status>
              <button
                type="button"
                onClick={() => void remove(v.id)}
                aria-label="Delete take"
                className="flex h-8 w-8 items-center justify-center rounded-md text-muted hover:text-danger"
              >
                <Icon name="close" size={13} />
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
