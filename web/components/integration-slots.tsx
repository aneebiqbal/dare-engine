"use client";

/**
 * Mount points for components other workstreams are building in parallel.
 *
 * Each slot names the file and export it mounts and the props it passes. Every
 * slot below is wired. Round-4 channel-view mounts live in channel-mounts.tsx
 * (map: docs/contracts/round4-H.md).
 *
 *   TodaysOpportunitiesSlot  ← todays-opportunities.tsx  TodaysOpportunities  (E)
 *   ExecutionSummarySlot     ← execution-center.tsx      ExecutionCenter      (B)
 *   HardwareMonitorSlot      ← hardware-monitor.tsx      HardwareMonitor      (B)
 *   TopicSuggestionsSlot     ← topic-suggestions.tsx     TopicSuggestions     (C)
 *   ChannelHealthSlot        ← channel-health*.tsx       ChannelHealth        (D)
 *   ChannelStrategySlot      ← channel-strategy*.tsx     ChannelStrategy      (D)
 */

import type { ReactNode } from "react";
// Workstream D (wired): channel health and strategy.
import { ChannelHealthPanel } from "./channel-health-panel";
import { ChannelStrategyPanel } from "./channel-strategy-panel";
// Workstreams B and C (wired by G once the files existed).
import { ExecutionCenter } from "./execution-center";
import { HardwareMonitor } from "./hardware-monitor";
import { TopicSuggestions } from "./topic-suggestions";
// Workstream E (wired in round 4 by H).
import { TodaysOpportunities } from "./todays-opportunities";

/** What to create today: E's ranked opportunities for one channel (wired in round 4).
 *  Without a channel (a cross-channel page) it shows `fallback`; the dashboard
 *  uses dashboard-priorities.tsx's channel switcher instead. */
export function TodaysOpportunitiesSlot({ channelId, fallback }: { channelId?: string; fallback?: ReactNode }) {
  return channelId ? <TodaysOpportunities channelId={channelId} compact /> : <>{fallback}</>;
}

/** What is running: the execution summary. `compact` for the rail and overview cards. */
export function ExecutionSummarySlot({
  channelId,
  compact,
  fallback,
}: {
  channelId?: string;
  compact?: boolean;
  fallback?: ReactNode;
}) {
  // Wired (workstream B). It lists every workflow of the user, not one channel's.
  void channelId;
  void fallback;
  if (!compact) return <ExecutionCenter />;
  // On the dashboards it answers "what is running": recent history only, in a
  // bounded, scrollable region so finished work never pushes the page down.
  return (
    <div className="max-h-[34rem] overflow-y-auto overscroll-contain pr-1" tabIndex={0} role="region" aria-label="Running work">
      <ExecutionCenter compact historyMinutes={30} />
    </div>
  );
}

/** Live CPU / GPU / memory graphs of the connected computer. */
export function HardwareMonitorSlot({ compact }: { compact?: boolean }) {
  // Wired (workstream B).
  return <HardwareMonitor compact={compact} />;
}

/** AI topic suggestions for a channel; `onAdded` re-reads the saved topics. */
export function TopicSuggestionsSlot({
  channelId,
  onAdded,
  fallback,
}: {
  channelId: string;
  onAdded?: () => void;
  fallback?: ReactNode;
}) {
  // Wired (workstream C).
  void fallback;
  return (
    <TopicSuggestions channelId={channelId} onResearchStarted={() => onAdded?.()} onInterestSaved={() => onAdded?.()} />
  );
}

/** Channel health: counts and ages of stored rows, with working next actions.
 *  Wired by workstream D (channel-health-panel.tsx). Its buttons switch tabs
 *  through location.hash, which channel-detail.tsx follows. */
export function ChannelHealthSlot({ channelId, fallback }: { channelId: string; fallback?: ReactNode }) {
  void fallback;
  return <ChannelHealthPanel channelId={channelId} />;
}

/** Channel strategy and profile, with guided setup; `onSaved` re-reads the channel.
 *  Wired by workstream D (channel-strategy-panel.tsx): questionnaire, then
 *  review/edit/approve. The previous panels (context, persona fields, reference
 *  channels) stay reachable below, collapsed. */
export function ChannelStrategySlot({
  channelId,
  onSaved,
  fallback,
}: {
  channelId: string;
  onSaved?: () => void;
  fallback?: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-4">
      <ChannelStrategyPanel channelId={channelId} onChanged={onSaved} />
      {fallback ? (
        <details className="rounded-md ring-1 ring-border" open>
          <summary className="cursor-pointer px-4 py-3 text-sm text-muted">
            Advanced: channel context, persona fields and reference channels
          </summary>
          <div className="p-4">{fallback}</div>
        </details>
      ) : null}
    </div>
  );
}
