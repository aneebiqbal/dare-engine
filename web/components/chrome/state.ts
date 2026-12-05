"use client";

import { useActivityFeed } from "@/components/activity-provider";
import { effectiveStatus } from "@/lib/dashboard-api";

/** The live numbers the chrome shows: what is happening and what wants you. */
export function useChromeStats() {
  const feed = useActivityFeed();
  const snap = feed?.snap ?? null;
  const active = snap?.active ?? [];
  const running = active.filter((a) => effectiveStatus(a) === "running").length;
  const blockers = (snap?.actions ?? []).filter((a) => a.severity === "blocker").length;
  const warnings = (snap?.actions ?? []).filter((a) => a.severity === "warning").length;
  return {
    running,
    queued: active.length - running,
    activeTotal: active.length,
    working: running > 0,
    readyIdeas: (snap?.ideas ?? []).filter((i) => i.display_status === "ready_to_review").length,
    blockers,
    warnings,
    needsYou: blockers + warnings,
    researchLive: active.some((a) => a.source === "research_run" || a.source === "deepen"),
    productionLive: active.some((a) => a.source === "job"),
    channels: snap?.channels ?? null,
  };
}
