"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  draftApi,
  type DraftPlan,
  type DraftStatus,
} from "@/lib/draft-api";
import { errorMessage } from "@/lib/research-api";
import { executionApi, type CursorTelemetry, type RecordingDetail, type Voiceover, type WorkshopStatus } from "@/lib/execution-api";
import type { EditorItem, EditorPlan, EditingCommand } from "./types";

export type EditorLoad =
  | { phase: "loading" }
  | { phase: "error"; message: string }
  | {
      phase: "ready";
      plan: EditorPlan;
      recording: RecordingDetail | null;
      recordings: { id: string; filename: string | null; duration_seconds: number; kind: string }[];
      voiceovers: Voiceover[];
      cursorTelemetry: CursorTelemetry | null;
      workshop: WorkshopStatus | null;
      draftState: string | null;
      draftError: string | null;
      historyCount: number;
      lastReason: string | null;
    };

function asPlan(raw: DraftPlan & Record<string, unknown>): EditorPlan {
  const camera = (raw.camera as EditorPlan["camera"]) ?? { regions: [] };
  const items = Array.isArray(raw.items)
    ? raw.items.map((item) => ({
        speed: 1,
        timeline_start: 0,
        timeline_end: 0,
        ...(item as Record<string, unknown>),
      }) as EditorItem)
    : [];
  return {
    ...(raw as unknown as EditorPlan),
    items,
    camera: { ...camera, regions: Array.isArray(camera?.regions) ? camera.regions : [] },
    style: (raw.style as EditorPlan["style"]) ?? null,
    cursor: (raw.cursor as EditorPlan["cursor"]) ?? null,
    graphics: (raw.graphics as EditorPlan["graphics"]) ?? null,
    marks: Array.isArray(raw.marks) ? raw.marks : [],
  };
}

export function useEditor(ideaId: string) {
  const [load, setLoad] = useState<EditorLoad>({ phase: "loading" });
  const [plan, setPlan] = useState<EditorPlan | null>(null);
  const [busy, setBusy] = useState(false);
  const snapshot = useRef<EditorPlan | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [status, rec, vo, ws] = await Promise.all([
        draftApi.status(ideaId),
        executionApi.recordings(ideaId).catch(() => null),
        executionApi.voiceovers(ideaId).catch(() => null),
        executionApi.workshopStatus(ideaId).catch(() => null),
      ]);
      const st = status as DraftStatus;
      let detail: RecordingDetail | null = null;
      const recordings = (rec?.recordings ?? []).map((r) => ({
        id: r.id, filename: r.filename, duration_seconds: r.duration_seconds, kind: r.kind,
      }));
      const currentId = rec?.current_id ?? st.plan.source?.recording_id ?? recordings[0]?.id ?? null;
      if (currentId) {
        detail = await executionApi.recordingDetail(currentId).catch(() => null);
      }
      let historyCount = 0;
      let lastReason: string | null = null;
      try {
        const history = await draftApi.history(ideaId);
        historyCount = history.history.length;
        lastReason = history.history[0]?.reason ?? null;
      } catch {
        historyCount = 0;
        lastReason = null;
      }
      const nextPlan = asPlan(st.plan);
      const cursorRecordingId = nextPlan.cursor?.recording_id ?? currentId;
      let cursorTelemetry: CursorTelemetry | null = null;
      if (cursorRecordingId) {
        cursorTelemetry = (await executionApi.recordingCursor(cursorRecordingId)
          .catch(() => null))?.cursor ?? null;
      }
      setPlan(nextPlan);
      snapshot.current = nextPlan;
      setLoad({
        phase: "ready",
        plan: nextPlan,
        recording: detail,
        recordings,
        voiceovers: vo?.voiceovers ?? [],
        cursorTelemetry,
        workshop: ws,
        draftState: st.draft?.state ?? null,
        draftError: st.draft?.error ?? null,
        historyCount,
        lastReason,
      });
    } catch (e) {
      setLoad({ phase: "error", message: errorMessage(e, "The studio could not be loaded.") });
    }
  }, [ideaId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  /** Send validated commands; the server's plan is authoritative. */
  const commit = useCallback(
    async (commands: EditingCommand[]): Promise<boolean> => {
      if (!plan || commands.length === 0) return false;
      setBusy(true);
      try {
        const res = await draftApi.edit(ideaId, commands, plan.revision ?? 0);
        const next = asPlan(res.plan);
        setPlan(next);
        snapshot.current = next;
        return true;
      } catch (e) {
        // Keep the last good plan; the caller shows the reason.
        setPlan(snapshot.current);
        return false;
      } finally {
        setBusy(false);
      }
    },
    [ideaId, plan],
  );

  const preview = useCallback((next: EditorPlan | null) => {
    setPlan(next);
  }, []);

  /** Adopt a server-authoritative plan (Director apply, undo, reload). */
  const adopt = useCallback((next: EditorPlan) => {
    setPlan(next);
    snapshot.current = next;
  }, []);

  const undo = useCallback(async () => {
    setBusy(true);
    try {
      await draftApi.undo(ideaId);
      await loadAll();
      return true;
    } catch {
      return false;
    } finally {
      setBusy(false);
    }
  }, [ideaId, loadAll]);

  /** Reapply the plan an undo put aside (the server gates this). */
  const redo = useCallback(async () => {
    setBusy(true);
    try {
      await draftApi.redo(ideaId);
      await loadAll();
      return true;
    } catch {
      return false;
    } finally {
      setBusy(false);
    }
  }, [ideaId, loadAll]);

  const render = useCallback(async () => {
    if (!plan) return false;
    setBusy(true);
    try {
      await draftApi.create(ideaId, plan as unknown as DraftPlan);
      await loadAll();
      return true;
    } catch (e) {
      return false;
    } finally {
      setBusy(false);
    }
  }, [ideaId, loadAll, plan]);

  const reload = useCallback(async () => {
    await loadAll();
  }, [loadAll]);

  const duration = plan?.planned_duration_seconds ?? 0;
  const ready = load.phase === "ready" && plan !== null;

  return useMemo(
    () => ({
      load, plan, busy, ready, duration, commit, preview, adopt,
      undo, redo, render, reload,
      cursorTelemetry: load.phase === "ready" ? load.cursorTelemetry : null,
    }),
    [load, plan, busy, ready, duration, commit, preview, adopt,
     undo, redo, render, reload],
  );
}
