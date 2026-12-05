"use client";

import { useEffect, useState } from "react";
import { Block, Figure, Figures, Go, Ledger, LedgerRow, PageHead, Split, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { Button, Mark, Skeleton } from "@/components/ui";
import { duration, percent } from "@/lib/admin-command-api";
import { api } from "@/lib/api";
import { humanize } from "@/lib/dashboard-api";
import { errorMessage } from "@/lib/research-api";
import type { AiUsage } from "@/lib/types";
import { ago, useCommand } from "./command-center";

/** Per hour over the last 24 hours; an em dash when nothing was produced. */
const perHour = (n: number) => (n > 0 ? (n / 24).toFixed(n < 24 ? 2 : 1) : "—");

function AiCalls() {
  const [items, setItems] = useState<AiUsage[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = () =>
    api
      .adminAiUsage()
      .then((r) => {
        setItems(r.items);
        setError(null);
      })
      .catch((exc) => setError(errorMessage(exc, "Could not load AI calls.")));
  useEffect(() => {
    void load();
  }, []);
  if (error) return <InlineError message={error} onRetry={() => void load()} />;
  if (!items) return <Skeleton className="h-32" />;
  if (items.length === 0) return <Unavailable>No AI call has been recorded yet.</Unavailable>;
  const fallbacks = items.filter((u) => u.fallback).length;
  return (
    <>
      <p className="text-[0.8125rem] leading-[1.5] text-muted">
        The {items.length} most recent calls. {fallbacks === 0 ? "None used a fallback." : `${fallbacks} used a fallback.`}
      </p>
      <Ledger label="Recent AI calls">
        {items.slice(0, 10).map((u) => (
          <LedgerRow
            key={u.id}
            title={<span className="font-mono text-[0.8125rem]">{u.model}</span>}
            detail={`${humanize(u.kind)} · ${(u.prompt_tokens + u.completion_tokens).toLocaleString()} tokens · ${(u.latency_ms / 1000).toFixed(1)} s`}
            meta={ago(u.created_at)}
          />
        ))}
      </Ledger>
    </>
  );
}

export function AdminAnalytics() {
  const { ops, command: c, opsError, commandError, reload } = useCommand(60_000);
  const window = c ? `last ${c.window_days} days` : "last 7 days";
  const providers = ops?.budgets.providers ?? [];

  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="Reliability and analytics"
        title={
          <>
            How <Mark>reliably</Mark> the Brain delivers
          </>
        }
        lede={`Counted from the database over the ${window}. A dash means it has not been measured yet, not that it is zero.`}
        actions={
          <Button variant="ghost" size="sm" onClick={() => void reload()}>
            Refresh
          </Button>
        }
      />

      {commandError ? <InlineError message={commandError} onRetry={() => void reload()} /> : null}
      {opsError ? <InlineError message={opsError} onRetry={() => void reload()} /> : null}
      {!c && !commandError ? (
        <div className="flex flex-col gap-3" role="status" aria-busy="true" aria-label="Loading analytics">
          <Skeleton className="h-28" />
          <Skeleton className="h-48" />
        </div>
      ) : null}

      {c ? (
        <>
          <Figures>
            <Figure
              size="lg"
              label="Research success"
              value={percent(c.research.rate)}
              hint={`${c.research.succeeded} finished, ${c.research.failed} stopped · ${window}`}
            />
            <Figure
              size="lg"
              label="Time to first idea"
              value={duration(c.first_idea.median_seconds)}
              hint={`Median of ${c.first_idea.measured} run${c.first_idea.measured === 1 ? "" : "s"} · ${window}`}
            />
            <Figure label="Ideas per hour" value={perHour(c.output.ideas_24h)} hint={`${c.output.ideas_24h} ideas · last 24 h`} />
            <Figure
              label="Scripts per hour"
              value={perHour(c.output.scripts_24h)}
              hint={`${c.output.scripts_24h} scripts · last 24 h`}
            />
            <Figure
              label="Recovered runs"
              value={c.recovery.resumed > 0 ? `${c.recovery.recovered}/${c.recovery.resumed}` : "—"}
              hint={c.recovery.resumed > 0 ? `Resumed runs that finished · ${window}` : `No run was resumed · ${window}`}
            />
          </Figures>

          <Split
            main={
              <>
                <Block index={`Why runs stop · ${window}`} title="Repeated failure causes">
                  {c.failure_causes.length === 0 ? (
                    <p className="text-[0.9375rem] leading-[1.55] text-muted">No research run recorded a failure.</p>
                  ) : (
                    <Ledger label="Failure causes">
                      {c.failure_causes.map((f) => (
                        <LedgerRow
                          key={f.key}
                          title={f.cause}
                          meta={`${f.count} run${f.count === 1 ? "" : "s"}`}
                          actions={<Go href="/admin/brain#failures">Retry in Brain operations</Go>}
                        />
                      ))}
                    </Ledger>
                  )}
                </Block>

                <Block index={`Queue to done · ${window}`} title="Completion time by job">
                  {c.job_times.length === 0 ? (
                    <Unavailable>No job finished in this window.</Unavailable>
                  ) : (
                    <Ledger label="Job completion times">
                      {c.job_times.map((j) => (
                        <LedgerRow
                          key={j.kind}
                          title={humanize(j.kind)}
                          detail={`${j.done} finished`}
                          meta={`median ${duration(j.median_seconds)}`}
                        />
                      ))}
                    </Ledger>
                  )}
                </Block>

                <Block index="Model calls" title="AI usage">
                  <AiCalls />
                </Block>
              </>
            }
            side={
              <>
                <Block index={`Under load · ${window}`} title="Model throughput" aside={<Go href="/admin/models?tab=speed">Speed</Go>}>
                  {c.models.length === 0 ? (
                    <Unavailable>No model call was recorded in this window.</Unavailable>
                  ) : (
                    <Ledger label="Model throughput">
                      {c.models.map((m) => (
                        <LedgerRow
                          key={m.model}
                          title={<span className="font-mono text-[0.8125rem]">{m.model}</span>}
                          detail={`${m.calls} call${m.calls === 1 ? "" : "s"}${m.errors ? ` · ${m.errors} failed` : ""}`}
                          meta={m.tokens_per_second == null ? "—" : `${m.tokens_per_second} tok/s`}
                        />
                      ))}
                    </Ledger>
                  )}
                </Block>

                <Block index="Queue health · now" title="Queue" aside={<Go href="/admin/brain">Open</Go>}>
                  {ops ? (
                    <dl className="flex flex-col divide-y divide-border border-y border-border">
                      {(
                        [
                          ["Running", ops.jobs.running, ""],
                          ["Queued", ops.jobs.queued, ""],
                          ["Stalled", ops.jobs.stuck, ops.jobs.stuck > 0 ? "text-needs" : ""],
                          ["Failed, last 24 h", ops.jobs.failed_recent, ops.jobs.failed_recent > 0 ? "text-danger" : ""],
                        ] as const
                      ).map(([label, n, tone]) => (
                        <div key={label} className="flex items-baseline justify-between gap-4 py-2.5">
                          <dt className="text-[0.8125rem] text-muted">{label}</dt>
                          <dd className={`font-mono text-[0.9375rem] ${tone || "text-text"}`}>{n}</dd>
                        </div>
                      ))}
                    </dl>
                  ) : (
                    <Skeleton className="h-20" />
                  )}
                </Block>

                <Block index="Providers · today and 7 days" title="Provider usage" aside={<Go href="/admin/tools">Tools</Go>}>
                  {providers.length === 0 ? (
                    <Unavailable>No research provider has been called in the last 7 days.</Unavailable>
                  ) : (
                    <Ledger label="Provider usage">
                      {providers.map((p) => (
                        <LedgerRow
                          key={p.provider}
                          title={humanize(p.provider)}
                          detail={`${p.requests_7d} requests in 7 days${p.daily_cap != null ? ` · daily cap ${p.daily_cap}` : ""}`}
                          meta={`${p.requests_today} today`}
                        />
                      ))}
                    </Ledger>
                  )}
                  {ops && ops.budgets.socialcrawl.failed_24h > 0 ? (
                    <p className="text-[0.8125rem] text-danger">
                      {ops.budgets.socialcrawl.failed_24h} SocialCrawl request
                      {ops.budgets.socialcrawl.failed_24h === 1 ? "" : "s"} failed in the last 24 hours.
                    </p>
                  ) : null}
                </Block>

                <Block index="Audit" title="Recent admin activity" aside={<Go href="/admin/system?tab=audit">Full log</Go>}>
                  {c.audit.length === 0 ? (
                    <Unavailable>No audited action has been recorded.</Unavailable>
                  ) : (
                    <Ledger label="Recent audit entries">
                      {c.audit.slice(0, 5).map((a, i) => (
                        <LedgerRow
                          key={`${a.at}-${i}`}
                          title={<span className="font-mono text-[0.8125rem]">{a.action}</span>}
                          detail={a.actor ?? "System"}
                          meta={ago(a.at)}
                        />
                      ))}
                    </Ledger>
                  )}
                </Block>

                <Block index="Storage and system" title="System health">
                  <Unavailable>
                    Storage and host health are reported on the setup page; they are not summarised here yet.
                  </Unavailable>
                  <Go href="/admin/system">System settings</Go>
                </Block>
              </>
            }
          />
        </>
      ) : null}
    </div>
  );
}
