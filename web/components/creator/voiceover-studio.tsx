"use client";

/**
 * The voice-over studio (Mission 017 §17–§18).
 *
 * One short line at a time, against the real clip: the line is shown, the
 * creator records it in the browser (or imports an externally recorded file),
 * previews it, retakes it, and the render places it at that clip's timeline
 * offset. Nothing is recorded in one take and nothing is synthesized here.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { executionApi, type Voiceover } from "@/lib/execution-api";
import { draftApi, type DraftItem } from "@/lib/draft-api";
import { Button, Card, Notice, Skeleton, useToast } from "@/components/ui";

export function VoiceoverStudio({ ideaId }: { ideaId: string }) {
  const toast = useToast();
  const [items, setItems] = useState<DraftItem[] | null>(null);
  const [voiceovers, setVoiceovers] = useState<Voiceover[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const chunks = useRef<Blob[]>([]);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const pendingIndex = useRef<number>(0);

  const load = useCallback(async () => {
    try {
      const [status, vo] = await Promise.all([
        draftApi.status(ideaId).catch(() => null),
        executionApi.voiceovers(ideaId).catch(() => null),
      ]);
      setItems(status?.plan.items ?? []);
      setVoiceovers(vo?.voiceovers ?? []);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the narration");
    }
  }, [ideaId]);

  useEffect(() => {
    void load();
  }, [load]);

  const stop = useCallback(() => {
    recorder.current?.stop();
    stream.current?.getTracks().forEach((t) => t.stop());
    recorder.current = null;
    stream.current = null;
  }, []);

  const start = async (itemIndex: number) => {
    setBusy(`mic:${itemIndex}`);
    try {
      const media = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(media);
      chunks.current = [];
      rec.ondataavailable = (e) => e.data.size && chunks.current.push(e.data);
      rec.onstop = () => {
        media.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunks.current, { type: rec.mimeType || "audio/webm" });
        void save(itemIndex, blob, "mic");
      };
      rec.start();
      recorder.current = rec;
      stream.current = media;
      toast("Recording this line. Press Stop when it is done.", undefined);
    } catch (e) {
      toast(e instanceof Error ? e.message : "Microphone unavailable", "danger");
      setBusy(null);
    }
  };

  const save = async (itemIndex: number, blob: Blob, source: "mic" | "import") => {
    const text = items?.find((i) => i.index === itemIndex)?.narration
      || items?.find((i) => i.index === itemIndex)?.caption || "";
    try {
      await executionApi.recordVoiceover(ideaId, blob, itemIndex, text, source);
      toast("Line saved to this clip.", "success");
      await load();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not save that line", "danger");
    } finally {
      setBusy(null);
    }
  };

  const onFile = async (file: File | undefined) => {
    if (!file) return;
    await save(pendingIndex.current, file, "import");
  };

  const remove = async (voiceover: Voiceover) => {
    setBusy(`del:${voiceover.id}`);
    try {
      await executionApi.deleteVoiceover(voiceover.id);
      await load();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not remove that line", "danger");
    } finally {
      setBusy(null);
    }
  };

  if (error && !items) return <Notice tone="warn">{error}</Notice>;
  if (!items) return <Skeleton className="h-64" />;

  const byIndex = new Map(voiceovers.map((v) => [v.item_index, v]));

  return (
    <Card>
      <h2 className="text-sm font-semibold">Narrate</h2>
      <p className="mt-1 text-xs text-muted">
        One short line per clip. Record it here against the footage, or import audio you
        recorded elsewhere. The render places each line at its clip and ducks the source audio.
      </p>
      <ul className="mt-4 flex flex-col divide-y divide-border">
        {items.length === 0 ? (
          <li className="py-3 text-xs text-muted">
            No clips in the plan yet. Create a draft plan on the Edit tab first; then record one line per clip here.
          </li>
        ) : items.map((item) => {
          const vo = byIndex.get(item.index);
          const line = item.narration || item.caption || `Clip ${item.index}`;
          return (
            <li key={item.index} className="flex flex-wrap items-center gap-3 py-3">
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[0.9375rem]">{line}</span>
                <span className="mt-0.5 block font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                  Clip {item.index} · {item.source_start.toFixed(1)}s–{item.source_end.toFixed(1)}s
                </span>
              </span>
              {vo ? (
                <>
                  <audio controls preload="none" src={vo.audio_url} className="h-9 w-44" />
                  <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                    {vo.duration_seconds.toFixed(1)}s · {vo.source}
                  </span>
                </>
              ) : null}
              <div className="flex flex-wrap items-center gap-2">
                <Button variant="ghost" size="sm" disabled={busy !== null}
                        onClick={() => (recorder.current ? stop() : void start(item.index))}>
                  {busy === `mic:${item.index}` ? "Stop" : vo ? "Retake" : "Record"}
                </Button>
                <Button variant="ghost" size="sm" disabled={busy !== null}
                        onClick={() => { pendingIndex.current = item.index; fileRef.current?.click(); }}>
                  Import
                </Button>
                {vo ? (
                  <Button variant="ghost" size="sm" disabled={busy !== null}
                          onClick={() => void remove(vo)}>
                    Remove
                  </Button>
                ) : null}
              </div>
            </li>
          );
        })}
      </ul>
      <input ref={fileRef} type="file" accept="audio/*" className="hidden"
             onChange={(e) => void onFile(e.target.files?.[0])} />
    </Card>
  );
}
