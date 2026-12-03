"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ago, errorText } from "@/lib/channel-api";
import { sourceReason } from "@/lib/dashboard-api";
import { workspaceApi, type ChannelOperations, type Diagnostic, type ProviderHealth } from "@/lib/workspace-api";
import { Badge, Button, Skeleton, useToast } from "./ui";
import { LiveDot } from "./work";
import { RuntimePanel } from "./dashboard-runtime";
import { ExecutionSummarySlot, HardwareMonitorSlot } from "./integration-slots";
import { Facts, Panel, Quiet } from "./channel-overview";

const PROVIDER_META: Record<ProviderHealth["status"], { label: string; tone: "success" | "needs" | "danger" | "muted" }> = {
  ok: { label: "Working", tone: "success" },
  degraded: { label: "Some failures", tone: "needs" },
  failing: { label: "Failing", tone: "danger" },
  skipped: { label: "Skipped", tone: "muted" },
  missing_credentials: { label: "No key", tone: "muted" },
};

function duration(s: number | null): string | null {
  if (s == null) return null;
  if (s < 90) return `${s} s`;
  if (s < 5400) return `${Math.round(s / 60)} min`;
  return `${Math.round(s / 360) / 10} h`;
}

function DiagnosticRow({ d, onRetry, busy }: { d: Diagnostic; onRetry: (key: string, ids: string[]) => void; busy: string | null }) {
  const ids = d.fix?.run_ids ?? [];
  return (
    <li className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-start">
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={d.severity === "blocker" ? "danger" : "needs"}>{d.severity === "blocker" ? "Blocked" : "Check"}</Badge>
          <span className="text-sm font-medium">{d.title}</span>
        </div>
        {d.detail ? <p className="break-words text-xs text-muted">{d.detail}</p> : null}
      </div>
      <div className="flex shrink-0 flex-wrap gap-2">
        {d.fix?.href ? (
          <Link href={d.fix.href} className="inline-flex items-center rounded-md bg-surface px-3 py-1.5 text-xs font-medium ring-surface hover:bg-surface-2">
            {d.fix.label}
          </Link>
        ) : null}
        {ids.length ? (
          <Button size="sm" className="!px-3 !py-1.5 !text-xs" disabled={!!busy} onClick={() => onRetry(d.id, ids)}>
            {busy === d.id ? "Retrying…" : ids.length > 1 ? `Retry ${ids.length} runs` : "Retry the run"}
          </Button>
        ) : null}
      </div>
    </li>
  );
}

/**
 * The channel's machinery, with what to do when it is not working: the
 * computer and its models, the research queue, how runs have been ending, and
 * each research source's recent record.
 */
export function ChannelOperationsTab({ channelId, live }: { channelId: string; live: boolean }) {
  const toast = useToast();
  const [data, setData] = useState<ChannelOperations | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await workspaceApi.operations(channelId));
      setError(null);
    } catch (e) {
      setError(errorText(e, "Could not load operations"));
    }
  }, [channelId]);

  useEffect(() => {
    void load();
    const t = setInterval(() => {
      if (!document.hidden) void load();
    }, live ? 8_000 : 30_000);
    return () => clearInterval(t);
  }, [load, live]);

  async function retry(key: string, ids: string[]) {
    setBusy(key);
    let ok = 0;
    let last = "";
    for (const id of ids) {
      try {
        await workspaceApi.resumeRun(id);
        ok += 1;
      } catch (e) {
        last = errorText(e, "Could not retry");
      }
    }
    setBusy(null);
    toast(ok ? `Retrying ${ok} run${ok === 1 ? "" : "s"}` : `Nothing was retried: ${last}`, ok ? "success" : "danger");
    void load();
  }

  const providers = data?.providers ?? [];
  const working = providers.filter((p) => p.status === "ok" || p.status === "degraded" || p.status === "failing");
  const idle = providers.filter((p) => p.status === "skipped" || p.status === "missing_credentials");
  const ex = data?.execution;

  return (
    <div className="flex flex-col gap-4">
      {error ? (
        <p role="alert" className="rounded-md bg-danger-soft px-4 py-3 text-sm text-danger">
          {error}{" "}
          <button type="button" className="underline" onClick={() => void load()}>
            Retry
          </button>
        </p>
      ) : null}

      <Panel eyebrow="Diagnostics" title="What needs fixing" count={data?.diagnostics.length || undefined}>
        {!data ? (
          <Skeleton className="h-16" />
        ) : data.diagnostics.length === 0 ? (
          <p className="flex items-center gap-2 text-sm text-muted">
            <LiveDot tone="success" label="Healthy" /> Nothing is broken for this channel.
          </p>
        ) : (
          <ul className="flex flex-col divide-y divide-border">
            {data.diagnostics.map((d) => (
              <DiagnosticRow key={d.id} d={d} onRetry={(k, ids) => void retry(k, ids)} busy={busy} />
            ))}
          </ul>
        )}
      </Panel>

      <div className="grid gap-4 xl:grid-cols-2">
        <Panel eyebrow="Execution" title="How research is running" live={live}>
          {!ex ? (
            <Skeleton className="h-20" />
          ) : (
            <div className="flex flex-col gap-3">
              <dl className="grid grid-cols-3 gap-3">
                {[
                  ["Success", ex.success_rate == null ? "—" : `${Math.round(ex.success_rate * 100)}%`],
                  ["Finished", `${ex.succeeded}/${ex.finished}`],
                  ["Typical run", duration(ex.median_seconds) ?? "—"],
                ].map(([k, v]) => (
                  <div key={k} className="flex flex-col gap-0.5">
                    <dt className="folio">{k}</dt>
                    <dd className="font-mono text-lg tabular-nums">{v}</dd>
                  </div>
                ))}
              </dl>
              <p className="text-xs text-muted">Over the channel&apos;s last {ex.runs} research runs.</p>
              <Facts
                parts={[
                  data.queue.channel_live ? `${data.queue.channel_live} live for this channel` : "nothing live for this channel",
                  data.queue.channel_waiting ? `${data.queue.channel_waiting} waiting for your computer` : null,
                  data.queue.queued != null ? `${data.queue.queued} AI jobs queued` : null,
                  data.queue.running != null ? `${data.queue.running} running` : null,
                  data.queue.oldest_queued_at ? `oldest queued ${ago(data.queue.oldest_queued_at)}` : null,
                ]}
              />
              <ExecutionSummarySlot channelId={channelId} />
            </div>
          )}
        </Panel>
        <Panel eyebrow="Hardware" title="Your computer">
          <HardwareMonitorSlot />
          <RuntimePanel jobActive={live} />
        </Panel>
      </div>

      <Panel
        eyebrow="Providers"
        title="Research sources"
        count={providers.length || undefined}
        action={
          idle.length ? (
            <button type="button" className="text-xs text-muted hover:text-text" aria-expanded={showAll} onClick={() => setShowAll((v) => !v)}>
              {showAll ? "Hide unused sources" : `${idle.length} unused`}
            </button>
          ) : null
        }
      >
        {!data ? (
          <Skeleton className="h-24" />
        ) : providers.length === 0 ? (
          <Quiet>No research run recorded its sources yet.</Quiet>
        ) : (
          <ul className="flex flex-col divide-y divide-border">
            {[...working, ...(showAll ? idle : [])].map((p) => {
              const m = PROVIDER_META[p.status];
              return (
                <li key={p.source} className="flex flex-col gap-0.5 py-2 first:pt-0 last:pb-0">
                  <div className="flex items-center gap-2 text-sm">
                    <span className="min-w-0 flex-1 truncate font-medium">
                      {p.source.replace(/_/g, " ")}
                      {p.members ? <span className="ml-1.5 font-mono text-[11px] font-normal text-muted">{p.members} feeds</span> : null}
                    </span>
                    <Badge tone={m.tone}>{m.label}</Badge>
                  </div>
                  <Facts
                    parts={[
                      p.queried ? `queried in ${p.queried} run${p.queried === 1 ? "" : "s"}` : null,
                      p.evidence ? `${p.evidence} evidence` : null,
                      p.failures ? <span className="text-danger">{p.failures} failed</span> : null,
                      p.status === "missing_credentials" || p.status === "skipped" ? p.skip_reason : null,
                    ]}
                  />
                  {p.last_failure && p.failures ? <p className="break-words text-xs text-danger">{sourceReason(p.last_failure)}</p> : null}
                </li>
              );
            })}
            {!showAll && working.length === 0 ? (
              <li className="py-2 text-sm text-muted">No source returned evidence recently. Show the unused sources to see why.</li>
            ) : null}
          </ul>
        )}
      </Panel>
    </div>
  );
}
