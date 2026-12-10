"use client";

import { useActivityFeed } from "@/components/activity-provider";
import { effectiveStatus } from "@/lib/dashboard-api";

/** The live numbers the chrome shows: what is happening and what wants you. */
export function useChromeStats() {
  const feed = useActivityFeed();
  const snap = feed?.snap ?? null;
  const active = snap?.active ?? [];
  const running = active.filter((a) => effectiveStatus(a) === "running").length;
  const blockers = (snap?.actions ?? []).filter((a) => a.severity === "blocker");
  const warnings = (snap?.actions ?? []).filter((a) => a.severity === "warning");
  const waiting = active.filter((a) => effectiveStatus(a) === "waiting_for_worker").length;
  const w = snap?.worker;
  const stats = {
    running,
    queued: active.length - running,
    activeTotal: active.length,
    working: running > 0,
    waiting,
    readyIdeas: (snap?.ideas ?? []).filter((i) => i.display_status === "ready_to_review").length,
    readyScripts: (snap?.ideas ?? []).filter((i) => i.has_script && i.script_state === "ready").length,
    blockers: blockers.length,
    warnings: warnings.length,
    // Count the underlying items, not the grouped action rows: four failed
    // scripts are four things needing you, whether or not they share a cause.
    needsYou: [...blockers, ...warnings].reduce((n, a) => n + (a.count ?? 1), 0),
    researchLive: active.some((a) => a.source === "research_run" || a.source === "deepen"),
    productionLive: active.some((a) => a.source === "job"),
    channels: snap?.channels ?? null,
  };

  // The single most useful next thing, derived from state the server sent.
  // Creative work leads; the worker connection is a fallback, so the bar never
  // contradicts a page whose hero already names the real next action. The label
  // names the action, never a bare count (skill v6 §AH).
  const firstAction = [...blockers, ...warnings][0];
  const ACTION_LABEL: Record<string, string> = {
    claims_need_verification: "Review the claims",
    script_awaiting_approval: "Approve the script",
    recording_missing: "Record the next scene",
    stopped_runs: "Resume the runs",
    script_failed: "Recover the scripts",
    research_failed: "Recover the research",
    worker_offline: "Check your device",
    waiting_for_worker: "Check your device",
  };
  let next: { label: string; href: string; tone: "needs" | "accent" | "quiet" };
  if (firstAction) {
    next = {
      label: ACTION_LABEL[firstAction.kind ?? ""] ?? "See what needs you",
      href: firstAction.href ?? "/",
      tone: "needs",
    };
  } else if (stats.readyScripts > 0) {
    next = {
      label: `${stats.readyScripts} script${stats.readyScripts === 1 ? "" : "s"} ready to record`,
      href: "/scripts",
      tone: "accent",
    };
  } else if (stats.readyIdeas > 0) {
    next = {
      label: `Review ${stats.readyIdeas} idea${stats.readyIdeas === 1 ? "" : "s"}`,
      href: "/research",
      tone: "accent",
    };
  } else if (running > 0) {
    next = { label: "Watch it work", href: "/", tone: "quiet" };
  } else if (w?.paired === false) {
    next = { label: "Connect your computer", href: "/settings/devices", tone: "needs" };
  } else if (w?.online === false && waiting > 0) {
    next = { label: "Start your worker", href: "/settings/devices", tone: "needs" };
  } else if (waiting > 0) {
    next = { label: "Waiting for your computer", href: "/settings/devices", tone: "quiet" };
  } else {
    next = { label: "Run research", href: "/research", tone: "accent" };
  }

  return { ...stats, next, paired: w?.paired ?? null, online: w?.online ?? null };
}
