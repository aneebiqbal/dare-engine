"use client";

/**
 * Dashboard priorities (round 4, agent H): today's best opportunities for one
 * channel at a time (E's TodaysOpportunities, mounted as delivered), and the
 * scripts ready to record. The rest of the dashboard sits in History.
 */

import Link from "next/link";
import { useEffect, useState } from "react";
import type { DashboardChannel } from "@/lib/dashboard-api";
import type { BoardCard } from "@/lib/research-api";
import { Skeleton } from "./ui";
import { TodaysOpportunities } from "./todays-opportunities";
import { ChannelAvatar } from "./dashboard-sections";

const KEY = "clipdesk.dashboard.channel";

/** A channel switcher over E's opportunity slate. Remembers the last channel in this browser. */
export function OpportunitiesForChannel({
  channels,
  onResearch,
}: {
  channels: DashboardChannel[];
  onResearch?: () => void;
}) {
  const [cid, setCid] = useState<string>(channels[0]?.id ?? "");
  useEffect(() => {
    try {
      const saved = localStorage.getItem(KEY);
      if (saved && channels.some((c) => c.id === saved)) setCid(saved);
    } catch {
      /* storage unavailable: the first channel */
    }
  }, [channels]);
  const current = channels.find((c) => c.id === cid) ?? channels[0];
  if (!current) return null;
  const pick = (id: string) => {
    setCid(id);
    try {
      localStorage.setItem(KEY, id);
    } catch {
      /* this page only */
    }
  };
  return (
    <div className="card flex min-w-0 flex-col gap-4 p-4 sm:p-6">
      {channels.length > 1 ? (
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Opportunities for channel">
          {channels.map((c) => {
            const on = c.id === current.id;
            return (
              <button
                key={c.id}
                type="button"
                aria-pressed={on}
                onClick={() => pick(c.id)}
                className={`inline-flex min-h-9 items-center gap-2 rounded-full py-1 pl-1 pr-3.5 text-[13px] transition ${
                  on ? "bg-text font-medium text-bg" : "text-muted shadow-[inset_0_0_0_1px_var(--border)] hover:text-text"
                }`}
              >
                <ChannelAvatar channel={c} size={24} />
                <span className="max-w-[12rem] truncate">{c.name}</span>
              </button>
            );
          })}
        </div>
      ) : null}
      <TodaysOpportunities
        key={current.id}
        channelId={current.id}
        compact
        onResearch={() => onResearch?.()}
      />
      <Link href={`/channels/${current.id}#ideas`} className="self-start text-small text-accent hover:underline">
        Pick from {current.name}&apos;s ideas
      </Link>
    </div>
  );
}

/** Scripts whose recording can start now: the production board's "ready" lane. */
export function ReadyToRecord({
  cards,
  loading,
  error,
}: {
  cards: BoardCard[] | null;
  loading: boolean;
  error: string | null;
}) {
  const ready = (cards ?? []).filter((c) => c.lane === "ready" || c.production_status === "ready_to_record").slice(0, 5);
  return (
    <section className="card flex min-w-0 flex-col gap-3 p-4 sm:p-5" aria-labelledby="dash-ready">
      <div className="flex items-baseline justify-between gap-3">
        <h2 id="dash-ready" className="title-card">
          Ready to record {ready.length ? <span className="font-mono text-xs font-normal text-muted">{ready.length}</span> : null}
        </h2>
        <Link href="/production" className="text-small text-muted hover:text-text">
          Production board
        </Link>
      </div>
      {loading && !cards ? (
        <Skeleton className="h-16" />
      ) : error && !cards ? (
        <p className="text-sm text-muted" role="status">
          The production board did not load ({error}).
        </p>
      ) : ready.length === 0 ? (
        <p className="text-sm text-muted">No script is ready to record. Pick an idea on a channel and get its script ready.</p>
      ) : (
        <ul className="flex flex-col divide-y divide-border">
          {ready.map((c) => (
            <li key={c.id} className="flex items-center gap-3 py-2.5">
              <div className="flex min-w-0 flex-1 flex-col">
                <span className="truncate text-sm font-medium">{c.title}</span>
                {c.channel_name ? <span className="truncate text-xs text-muted">{c.channel_name}</span> : null}
              </div>
              <Link
                href={`/production/teleprompter/${c.id}`}
                className="inline-flex min-h-9 shrink-0 items-center rounded-md bg-accent px-3.5 text-small font-medium text-accent-ink hover:bg-accent-strong"
              >
                Record<span className="sr-only"> {c.title}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
