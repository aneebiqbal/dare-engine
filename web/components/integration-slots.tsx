"use client";

/**
 * Mount points for components other workstreams are building in parallel.
 *
 * Each slot names the file and export it expects and the props it passes. While
 * the file does not exist the slot renders a small, clearly labelled
 * "pending integration" marker — never placeholder data, never a dead button.
 * To wire one up: import the component here and return it from the slot.
 *
 *   TodaysOpportunitiesSlot  ← todays-opportunities.tsx  TodaysOpportunities  (E)
 *   ExecutionSummarySlot     ← execution-center.tsx      ExecutionCenter      (B)
 *   HardwareMonitorSlot      ← hardware-monitor.tsx      HardwareMonitor      (B)
 *   TopicSuggestionsSlot     ← topic-suggestions.tsx     TopicSuggestions     (C)
 *   ChannelHealthSlot        ← channel-health*.tsx       ChannelHealth        (D)
 *   ChannelStrategySlot      ← channel-strategy*.tsx     ChannelStrategy      (D)
 */

import type { ReactNode } from "react";

export function PendingSlot({
  name,
  file,
  owner,
  children,
}: {
  name: string;
  file: string;
  owner: string;
  /** Real content shown meanwhile (an existing, working panel), if any. */
  children?: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-3" data-pending-integration={file}>
      <p className="flex flex-wrap items-center gap-2 rounded-md border border-dashed border-border px-3 py-2 text-[11px] text-muted">
        <span className="folio">Pending integration</span>
        <span>
          {name} — <code className="font-mono">{file}</code> ({owner})
        </span>
      </p>
      {children}
    </div>
  );
}

/** What to create today: 5–6 ranked opportunities. `channelId` narrows to one channel. */
export function TodaysOpportunitiesSlot({ channelId, fallback }: { channelId?: string; fallback?: ReactNode }) {
  void channelId;
  return (
    <PendingSlot name="Today's opportunities" file="todays-opportunities.tsx" owner="workstream E">
      {fallback}
    </PendingSlot>
  );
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
  void channelId;
  void compact;
  return (
    <PendingSlot name="Execution summary" file="execution-center.tsx" owner="workstream B">
      {fallback}
    </PendingSlot>
  );
}

/** Live CPU / GPU / memory graphs of the connected computer. */
export function HardwareMonitorSlot({ compact }: { compact?: boolean }) {
  void compact;
  return <PendingSlot name="Hardware monitor" file="hardware-monitor.tsx" owner="workstream B" />;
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
  void channelId;
  void onAdded;
  return (
    <PendingSlot name="Topic suggestions" file="topic-suggestions.tsx" owner="workstream C">
      {fallback}
    </PendingSlot>
  );
}

/** Channel health: measured performance and what it means. */
export function ChannelHealthSlot({ channelId, fallback }: { channelId: string; fallback?: ReactNode }) {
  void channelId;
  return (
    <PendingSlot name="Channel health" file="channel-health.tsx" owner="workstream D">
      {fallback}
    </PendingSlot>
  );
}

/** Channel strategy and profile, with guided setup; `onSaved` re-reads the channel. */
export function ChannelStrategySlot({
  channelId,
  onSaved,
  fallback,
}: {
  channelId: string;
  onSaved?: () => void;
  fallback?: ReactNode;
}) {
  void channelId;
  void onSaved;
  return (
    <PendingSlot name="Channel strategy" file="channel-strategy.tsx" owner="workstream D">
      {fallback}
    </PendingSlot>
  );
}
