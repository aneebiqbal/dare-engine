"use client";

import { useCallback, useEffect, useState } from "react";
import { channelApi, type ChannelPersonasView } from "@/lib/channel-api";
import type { Preferences } from "@/lib/execution-api";
import { Button, Card, Notice, Skeleton, useToast } from "@/components/ui";

/**
 * Practical recording preferences (Mission 013 §5–§6), stored in the active
 * persona under ``recording``. They shape scripts, the daily pick and the
 * recording coach. They are this channel's instructions, not global rules.
 */

const DEFAULTS: Preferences = {
  mode: "standard",
  comfortable_speaking_seconds: 20,
  camera_confidence: "medium",
  face_camera: "optional",
  voiceover_comfort: "medium",
  screen_record_comfort: "high",
  improvisation_comfort: "low",
  available_recording_minutes: 30,
  equipment: [],
  editing_experience: "some",
  language: "en",
  speaking_style: "conversational",
  preferred_video_length: "30-60s",
  max_preparation_minutes: 20,
};

const CHOICES: { key: keyof Preferences; label: string; options: string[] }[] = [
  { key: "mode", label: "Recording mode", options: ["beginner", "standard", "advanced"] },
  { key: "face_camera", label: "Face camera", options: ["required", "optional", "avoid"] },
  { key: "camera_confidence", label: "Camera confidence", options: ["low", "medium", "high"] },
  { key: "voiceover_comfort", label: "Voiceover comfort", options: ["low", "medium", "high"] },
  { key: "screen_record_comfort", label: "Screen-recording comfort", options: ["low", "medium", "high"] },
  { key: "improvisation_comfort", label: "Improvisation comfort", options: ["low", "medium", "high"] },
  { key: "editing_experience", label: "Editing experience", options: ["none", "some", "experienced"] },
  { key: "language", label: "Narration language", options: ["en", "ur", "mixed"] },
];

const LENGTHS = ["15-30s", "30-60s", "1-3min", "3-6min", "6-10min"];

export function RecordingPreferences({ channelId }: { channelId: string }) {
  const toast = useToast();
  const [view, setView] = useState<ChannelPersonasView | null>(null);
  const [prefs, setPrefs] = useState<Preferences>(DEFAULTS);
  const [equipment, setEquipment] = useState("");
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await channelApi.personas(channelId);
      setView(res);
      const active = res.items.find((p) => p.id === res.active_persona_id) ?? res.items[0];
      const raw = (active?.persona?.recording ?? {}) as Partial<Preferences>;
      setPrefs({ ...DEFAULTS, ...raw, equipment: raw.equipment ?? [] });
      setEquipment((raw.equipment ?? []).join(", "));
    } catch {
      toast("Could not load the recording preferences.", "danger");
    } finally {
      setLoaded(true);
    }
  }, [channelId, toast]);

  useEffect(() => {
    void load();
  }, [load]);

  const save = async () => {
    if (!view) return;
    const active = view.items.find((p) => p.id === view.active_persona_id) ?? view.items[0];
    if (!active) {
      toast("No persona yet. Save the persona first.", "danger");
      return;
    }
    setBusy(true);
    try {
      const next: Preferences = {
        ...prefs,
        equipment: equipment.split(",").map((s) => s.trim()).filter(Boolean),
      };
      const persona = { ...(active.persona ?? {}), recording: next };
      await channelApi.updatePersona(channelId, active.id, { persona });
      setPrefs(next);
      toast("Recording preferences saved to this channel's persona.", "success");
      await load();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not save", "danger");
    } finally {
      setBusy(false);
    }
  };

  if (!loaded) return <Skeleton className="h-48" />;
  if (!view) return <Notice tone="warn">Personas could not be loaded.</Notice>;

  return (
    <Card className="flex flex-col gap-5 p-5">
      <div className="flex flex-col gap-1">
        <h2 className="app-h3">Recording preferences</h2>
        <p className="max-w-[68ch] text-[0.8125rem] leading-[1.5] text-muted">
          What you can actually do in front of a camera. Scripts, the daily pick and the recording
          coach read these. Beginner mode keeps videos short, simple and screen-first, with no face
          and no memorising.
        </p>
      </div>

      {prefs.mode === "beginner" ? (
        <Notice tone="info">
          Beginner mode is on: speaking lines stay short, the target video length is capped, and the
          daily pick prefers ideas you can film without showing your face.
        </Notice>
      ) : null}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {CHOICES.map((choice) => (
          <label key={choice.key} className="flex flex-col gap-1.5">
            <span className="folio">{choice.label}</span>
            <select
              className="min-h-[2.75rem] rounded-[10px] border border-border bg-surface-2 px-3 text-[0.9375rem]"
              value={String(prefs[choice.key])}
              onChange={(e) => setPrefs((prev) => ({ ...prev, [choice.key]: e.target.value }))}
            >
              {choice.options.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          </label>
        ))}

        <label className="flex flex-col gap-1.5">
          <span className="folio">Comfortable speaking (seconds)</span>
          <input
            type="number"
            min={5}
            max={120}
            className="min-h-[2.75rem] rounded-[10px] border border-border bg-surface-2 px-3 text-[0.9375rem]"
            value={prefs.comfortable_speaking_seconds}
            onChange={(e) =>
              setPrefs((prev) => ({
                ...prev,
                comfortable_speaking_seconds: Math.max(5, Math.min(120, Number(e.target.value) || 0)),
              }))
            }
          />
        </label>

        <label className="flex flex-col gap-1.5">
          <span className="folio">Available recording time (minutes)</span>
          <input
            type="number"
            min={5}
            max={240}
            className="min-h-[2.75rem] rounded-[10px] border border-border bg-surface-2 px-3 text-[0.9375rem]"
            value={prefs.available_recording_minutes}
            onChange={(e) =>
              setPrefs((prev) => ({
                ...prev,
                available_recording_minutes: Math.max(5, Math.min(240, Number(e.target.value) || 0)),
              }))
            }
          />
        </label>

        <label className="flex flex-col gap-1.5">
          <span className="folio">Max preparation (minutes)</span>
          <input
            type="number"
            min={0}
            max={180}
            className="min-h-[2.75rem] rounded-[10px] border border-border bg-surface-2 px-3 text-[0.9375rem]"
            value={prefs.max_preparation_minutes}
            onChange={(e) =>
              setPrefs((prev) => ({
                ...prev,
                max_preparation_minutes: Math.max(0, Math.min(180, Number(e.target.value) || 0)),
              }))
            }
          />
        </label>

        <label className="flex flex-col gap-1.5">
          <span className="folio">Preferred video length</span>
          <select
            className="min-h-[2.75rem] rounded-[10px] border border-border bg-surface-2 px-3 text-[0.9375rem]"
            value={prefs.preferred_video_length}
            onChange={(e) => setPrefs((prev) => ({ ...prev, preferred_video_length: e.target.value }))}
          >
            {LENGTHS.map((len) => (
              <option key={len} value={len}>
                {len}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-1.5 sm:col-span-2 lg:col-span-3">
          <span className="folio">Equipment you already have (comma separated)</span>
          <input
            className="min-h-[2.75rem] rounded-[10px] border border-border bg-surface-2 px-3 text-[0.9375rem]"
            value={equipment}
            onChange={(e) => setEquipment(e.target.value)}
            placeholder="Apple Silicon Mac, existing camera, screen recording"
          />
        </label>
      </div>

      <div className="flex justify-end">
        <Button variant="primary" size="lg" disabled={busy} onClick={() => void save()}>
          {busy ? "Saving…" : "Save preferences"}
        </Button>
      </div>
    </Card>
  );
}
