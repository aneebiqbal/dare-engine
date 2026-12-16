"use client";

import { useEffect, useMemo, useState } from "react";
import { useActivityFeed } from "@/components/activity-provider";
import {
  BRAIN_META,
  brainStateFor,
  operationFor,
  progressLabel,
  titleFor,
  type BrainState,
} from "@/components/chrome/remote-model";
import type { ActivityItem, IdeaSummary } from "@/lib/dashboard-api";
import { BrainOrb, type OrbState } from "./orb";

/**
 * The canonical Brain presence: the orb plus the plain sentence that goes with
 * it. One source of truth (`brainStateFor`) feeds both, so the Dashboard, the
 * Brain page and the admin overview can never disagree.
 */

const MAP: Record<BrainState, OrbState> = {
  thinking: "thinking",
  researching: "researching",
  writing: "writing",
  verifying: "verifying",
  learning: "learning",
  waiting: "waiting",
  recovering: "recovering",
  sleeping: "sleeping",
  offline: "offline",
};

let _mode: string | null = null;
const _modeWaiters: ((mode: string | null) => void)[] = [];

/** The runtime's execution mode, fetched once per page. */
function useExecutionMode() {
  const [mode, setMode] = useState<string | null>(_mode);
  useEffect(() => {
    if (_mode) return;
    let alive = true;
    const done = (value: string | null) => {
      if (alive) setMode(value);
    };
    _modeWaiters.push(done);
    if (_modeWaiters.length === 1) {
      fetch("/api/healthz/runtime", { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : null))
        .then((data) => {
          _mode = data?.execution_mode ?? null;
          _modeWaiters.splice(0).forEach((fn) => fn(_mode));
        })
        .catch(() => {
          _modeWaiters.splice(0).forEach((fn) => fn(null));
        });
    }
    return () => {
      alive = false;
      const i = _modeWaiters.indexOf(done);
      if (i >= 0) _modeWaiters.splice(i, 1);
    };
  }, []);
  return mode;
}

export function useBrainOrb() {
  const feed = useActivityFeed();
  const snap = feed?.snap ?? null;
  const active = useMemo(() => snap?.active ?? [], [snap]);
  const ideas = useMemo(() => snap?.ideas ?? [], [snap]);
  const { state, item } = brainStateFor(active, snap?.worker ?? null);
  return { state: MAP[state], item, active, ideas, meta: BRAIN_META[state] };
}

export function BrainPresence({
  variant = "compact",
  className = "",
}: {
  variant?: "compact" | "detailed";
  className?: string;
}) {
  const { state, item, ideas, meta } = useBrainOrb();
  const mode = useExecutionMode();
  const detailed = variant === "detailed";
  const stage = item ? progressLabel(item) : null;
  const title = item ? titleFor(item, ideas as IdeaSummary[]) : null;

  return (
    <div
      className={`flex gap-5 ${
        detailed ? "flex-col items-start sm:flex-row sm:items-center" : "flex-row items-center"
      } ${className}`}
    >
      {/* A detailed orb is large on a desk and modest on a phone, and the text
          stacks under it so it can never be squeezed out of the card. */}
      <BrainOrb
        state={state}
        size={detailed ? "lg" : "sm"}
        className={detailed ? "h-40 w-40 shrink-0 sm:h-80 sm:w-80" : "shrink-0"}
      />
      <div className="flex min-w-0 flex-col gap-1.5">
        <span className="folio">Brain · {meta.label}</span>
        <p className="font-display text-[1.125rem] font-semibold leading-[1.15] tracking-[-0.02em]">
          {title ?? meta.detail}
        </p>
        {item ? (
          <p className="text-[0.8125rem] leading-[1.5] text-muted">
            {operationFor(item)}
            {stage ? ` · ${stage}` : ""}
            {item.channel_name ? ` · ${item.channel_name}` : ""}
          </p>
        ) : (
          <p className="text-[0.8125rem] leading-[1.5] text-muted">
            {state === "offline" || state === "failed"
              ? mode === "LOCAL_DIRECT"
                ? "The local model is ready. Pair a computer for remote jobs."
                : "Connect a computer to start work."
              : "Research, scripts and media jobs appear here the moment they start."}
          </p>
        )}
      </div>
    </div>
  );
}

export type { ActivityItem };
