"use client";

import { useEffect, useState } from "react";
import { pipelinesApi, relativeTime, type AdminPipelines } from "@/lib/dashboard-api";
import { EmptyRow, InlineError, Rows, useNow } from "./dashboard-sections";
import { Badge, Skeleton } from "./ui";
import { LiveDot, Section } from "./work";

const ACTIVE = new Set(["queued", "running", "waiting"]);
const TONE: Record<string, "accent" | "success" | "needs" | "danger" | "muted"> = {
  queued: "muted",
  running: "accent",
  waiting: "needs",
  done: "success",
  partial: "needs",
  failed: "danger",
  cancelled: "muted",
};

/**
 * Daily pipelines, batch research requests and channel audits across every
 * user, from `GET /admin/ui/pipelines`. Read-only: a pipeline's child runs
 * are acted on in "Research runs" above; channel names only, no user identity.
 */
export function AdminPipelinesSection() {
  const now = useNow(true, 15_000);
  const [data, setData] = useState<AdminPipelines | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [kick, setKick] = useState(0);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const tick = async () => {
      try {
        const next = await pipelinesApi.admin();
        if (stopped) return;
        setData(next);
        setError(null);
        const live = next.daily.some((d) => ACTIVE.has(d.state)) || next.audits.length > 0;
        timer = setTimeout(tick, document.hidden ? 120_000 : live ? 10_000 : 60_000);
      } catch (e) {
        if (!stopped) setError(e instanceof Error ? e.message : "Could not load pipelines");
      }
    };
    void tick();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [kick]);

  const counts = data?.daily_counts ?? {};
  const live = (data?.daily ?? []).some((d) => ACTIVE.has(d.state));

  return (
    <>
      <Section
        title="Daily pipelines (48 h)"
        count={data?.daily.length || undefined}
        live={live}
        action={
          data && Object.keys(counts).length ? (
            <span className="font-mono text-[11px] text-muted">
              {Object.entries(counts)
                .map(([k, n]) => `${n} ${k}`)
                .join(" · ")}
            </span>
          ) : undefined
        }
      >
        {error && !data ? <InlineError message={`Pipelines did not load: ${error}`} onRetry={() => setKick((k) => k + 1)} /> : null}
        {!data && !error ? (
          <Skeleton className="h-16" />
        ) : data && !data.migrated ? (
          <EmptyRow>The daily-pipeline migration (0070) is not applied on this server.</EmptyRow>
        ) : data && data.daily.length === 0 ? (
          <EmptyRow>No daily pipeline ran in the last 48 hours.</EmptyRow>
        ) : data ? (
          <Rows>
            {data.daily.map((d) => (
              <li key={d.id} className="flex flex-col gap-0.5 px-4 py-2.5">
                <div className="flex items-center gap-2">
                  {ACTIVE.has(d.state) ? <LiveDot tone="accent" label="running" /> : null}
                  <span className="min-w-0 flex-1 truncate text-sm font-medium">{d.channel_name ?? "Channel"}</span>
                  <Badge tone={TONE[d.state] ?? "muted"}>{d.state}</Badge>
                </div>
                <p className="text-xs text-muted">
                  {[
                    d.trigger,
                    d.stage ? `stage ${d.stage}` : null,
                    `${d.runs} topic run${d.runs === 1 ? "" : "s"}${d.live_runs ? ` (${d.live_runs} live)` : ""}`,
                    d.ideas != null ? `${d.ideas} selected${d.ideas < 3 ? " (fewer than three)" : ""}` : null,
                    d.cancel_requested && ACTIVE.has(d.state) ? "stopping" : null,
                    relativeTime(d.finished_at ?? d.created_at, now),
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
                {d.detail ? <p className="truncate text-xs text-muted">{d.detail}</p> : null}
                {d.error ? <p className="break-words text-xs text-danger">{d.error}</p> : null}
              </li>
            ))}
          </Rows>
        ) : null}
      </Section>

      <Section title="Batch research requests (48 h)" count={data?.batches.length || undefined}>
        {!data ? null : data.batches.length === 0 ? (
          <EmptyRow>No “Research selected / all / again” request in the last 48 hours.</EmptyRow>
        ) : (
          <Rows>
            {data.batches.map((b, i) => (
              <li key={`${b.at}:${i}`} className="flex items-center gap-2 px-4 py-2 text-xs">
                <span className="min-w-0 flex-1 truncate text-sm">{b.channel_name ?? "Channel"}</span>
                <span className="text-muted">
                  {[
                    b.again ? "again" : b.all ? "all" : "selected",
                    b.requested != null ? `${b.requested} requested` : null,
                    b.started != null ? `${b.started} started` : null,
                    b.mode,
                    relativeTime(b.at, now),
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
              </li>
            ))}
          </Rows>
        )}
      </Section>

      {data && data.audits.length > 0 ? (
        <Section title="Channel audits in flight" count={data.audits.length} live>
          <Rows>
            {data.audits.map((a) => (
              <li key={a.channel_id} className="flex items-center gap-2 px-4 py-2 text-xs">
                <span className="min-w-0 flex-1 truncate text-sm">{a.channel_name ?? "Channel"}</span>
                <span className="text-muted">
                  {[a.state, a.stage, a.trigger, relativeTime(a.started_at, now)].filter(Boolean).join(" · ")}
                </span>
              </li>
            ))}
          </Rows>
          <p className="text-xs text-muted">
            The owner cancels an audit on the channel&apos;s Strategy tab; a stuck audit job is listed under Job queue
            with its own actions.
          </p>
        </Section>
      ) : null}
    </>
  );
}
