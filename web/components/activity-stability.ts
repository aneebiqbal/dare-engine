import type { ActivityItem, ActionItem, IdeaSummary, RecentItem, WorkerSummary } from "@/lib/dashboard-api";

/**
 * Pure helpers that keep the Activity feed visually stable while the Brain
 * works. Kept free of React so unit tests can pin the flicker regressions.
 */

export type ActivitySnapshot = {
  active: ActivityItem[];
  worker: WorkerSummary | null;
  recent: RecentItem[];
  ideas: IdeaSummary[];
  actions: ActionItem[];
  channels: number | null;
  cursor: string | null;
};

/** Stable fingerprint so identical polls do not rebuild the React tree. */
export function snapshotKey(snap: ActivitySnapshot): string {
  const active = snap.active
    .map((a) => {
      const p = a.progress;
      const prog = p ? `${p.done}/${p.total}:${p.label ?? ""}` : "";
      return `${a.id}:${a.status}:${a.stage ?? ""}:${a.detail ?? ""}:${prog}`;
    })
    .join("|");
  const ideas = snap.ideas
    .map((i) => `${i.id}:${i.display_status ?? i.status}:${i.script_state ?? ""}`)
    .join("|");
  const actions = snap.actions.map((a) => `${a.id}:${a.severity}`).join("|");
  const recent = snap.recent.map((r) => `${r.id}:${r.status}`).join("|");
  const worker = snap.worker
    ? `${snap.worker.online ? 1 : 0}:${snap.worker.device_name ?? ""}`
    : "";
  return `${snap.cursor ?? ""}#${snap.channels ?? ""}#${worker}#${active}#${ideas}#${actions}#${recent}`;
}

/**
 * A model-call row that drops out of one poll and is back in the next was the
 * "indicator appears and vanishes" flicker: between two calls of a run a call
 * is briefly neither the run's child nor a standalone job. Such a row is kept
 * for LINGER_MS after it was last seen; a research run is never lingered.
 */
export const LINGER_MS = 6_000;
const lastSeen = new Map<string, number>();

export function withLinger(prev: ActivityItem[], next: ActivityItem[], now = Date.now()): ActivityItem[] {
  const ids = new Set(next.map((a) => a.id));
  for (const a of next) lastSeen.set(a.id, now);
  const kept = prev.filter((a) => {
    if (ids.has(a.id) || a.source !== "job") return false;
    const seen = lastSeen.get(a.id);
    return seen != null && now - seen < LINGER_MS;
  });
  for (const [id, at] of lastSeen) if (now - at > 10 * LINGER_MS) lastSeen.delete(id);
  return kept.length ? [...next, ...kept] : next;
}

/** Test helper: clear linger memory between cases. */
export function resetLingerMemory(): void {
  lastSeen.clear();
}
