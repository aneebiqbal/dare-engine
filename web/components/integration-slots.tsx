"use client";

/**
 * Mount points for components other workstreams are building in parallel.
 *
 * Each slot names the file and export it expects and the props it passes. While
 * a component is unwired the slot renders the fallback it is given — never
 * placeholder data, never a dead button. To wire one up: import the component
 * here and return it from the slot.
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
// Workstream E (wired): today's per-channel opportunity slate.
import { TodaysOpportunities } from "./todays-opportunities";

/** What to create today: 5-6 ranked opportunities. `channelId` narrows to one channel. */
export function TodaysOpportunitiesSlot({
  channelId,
  onResearch,
  fallback,
}: {
  channelId?: string;
  onResearch?: (runs: { id: string; run_id?: string; error?: string }[]) => void;
  fallback?: ReactNode;
}) {
  // Nothing to scope to (an admin looking at only other people's work): keep
  // the existing panel instead of rendering an empty per-channel one.
  if (!channelId) return <>{fallback}</>;
  return <TodaysOpportunities channelId={channelId} onResearch={onResearch} />;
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
