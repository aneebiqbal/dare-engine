"use client";

import { useCallback, useEffect, useState } from "react";
import { AutonomousControls } from "@/components/autonomous-controls";
import { Block, Figure, Figures, Go, Ledger, LedgerRow, PageHead, Split, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { Button, Mark, Skeleton, Status } from "@/components/ui";
import { api } from "@/lib/api";
import { humanize, type OpsJob, type OpsRun } from "@/lib/dashboard-api";
import { errorMessage } from "@/lib/research-api";
import { FLAG_TEXT, OpsActionButton, ago, jobKind, runKind, runTitle, useCommand, useOpsAction } from "./command-center";

type GoldenTime = Awaited<ReturnType<typeof api.goldenTime>>;

function useGoldenTime() {
  const [state, setState] = useState<GoldenTime | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      setState(await api.goldenTime());
      setError(null);
    } catch (exc) {
      setError(errorMessage(exc, "Could not read the scheduler."));
    }
  }, []);
  useEffect(() => {
    void load();
    const id = setInterval(() => void load(), 30_000);
    return () => clearInterval(id);
  }, [load]);
  return { state, error, load };
}

/** Queued and running jobs grouped by who they belong to, most loaded first. */
function groupJobs(jobs: OpsJob[]) {
  const groups = new Map<string, OpsJob[]>();
  for (const j of jobs) {
    const key = j.owner ?? "Platform";
    groups.set(key, [...(groups.get(key) ?? []), j]);
  }
  return [...groups.entries()].sort((a, b) => b[1].length - a[1].length);
}

export function BrainOps() {
  const { ops, opsError, reload } = useCommand();
  const { busy, run } = useOpsAction(reload);
  const golden = useGoldenTime();

  const jobs = ops?.jobs.items ?? [];
  const live = jobs.filter((j) => j.state === "queued" || j.state === "running");
  const stalled = live.filter((j) => j.flags.length > 0);
  const failedJobs = jobs.filter((j) => j.state === "failed");
  const active = ops?.research.active ?? [];
  const failedRuns = ops?.research.failed ?? [];
  const g = golden.state;
  const queuedByClass = (g?.queued ?? []).filter((q) => q.queued > 0);
  const admitted = new Set((g?.admitted ?? []).map((a) => a.class));

  const runRow = (r: OpsRun) => (
    <LedgerRow
      key={r.id}
      lead={<Status kind={runKind(r.status)}>{humanize(r.status)}</Status>}
      title={runTitle(r)}
      href={r.href ?? undefined}
      detail={
        r.error ??
        [r.owner, r.stage ? humanize(r.stage) : null, r.detail, `${r.ideas} idea${r.ideas === 1 ? "" : "s"} saved`]
          .filter(Boolean)
          .join(" · ")
      }
      meta={ago(r.created_at)}
      actions={r.actions.map((a) => (
        <OpsActionButton
          key={a.id}
          action={a}
          context={runTitle(r)}
          busy={busy === `run:${r.id}:${a.id}`}
          onRun={() => void run(`run:${r.id}:${a.id}`, a)}
        />
      ))}
    />
  );

  const jobRow = (j: OpsJob) => (
    <LedgerRow
      key={j.id}
      lead={
        <Status kind={jobKind(j)}>
          {j.state === "failed" ? "Failed" : j.flags.length ? (FLAG_TEXT[j.flags[0]] ?? "Stalled") : humanize(j.state)}
        </Status>
      }
      title={humanize(j.kind)}
      detail={
        j.error ??
        [
          j.owner,
          j.stage ? humanize(j.stage) : null,
          j.device ? `on ${j.device}` : null,
          j.attempts ? `attempt ${j.attempts}` : null,
          ...j.flags.slice(1).map((f) => FLAG_TEXT[f] ?? humanize(f)),
        ]
          .filter(Boolean)
          .join(" · ")
      }
      meta={ago(j.updated_at ?? j.created_at)}
      actions={j.actions.map((a) => (
        <OpsActionButton
          key={a.id}
          action={a}
          context={humanize(j.kind)}
          busy={busy === `job:${j.id}:${a.id}`}
          onRun={() => void run(`job:${j.id}:${a.id}`, a)}
        />
      ))}
    />
  );

  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="Brain operations"
        title={
          <>
            What the Brain is <Mark>doing</Mark>
          </>
        }
        lede="Missions, the queue, stalled work and failures you can retry, read from the scheduler and the job table. Pause, stop and resume for your own live work stay in the Activity panel."
        actions={
          <Button variant="ghost" size="sm" onClick={() => void Promise.all([reload(), golden.load()])}>
            Refresh
          </Button>
        }
      />

      {opsError ? <InlineError message={opsError} onRetry={() => void reload()} /> : null}

      {!ops && !opsError ? (
        <div className="flex flex-col gap-3" role="status" aria-busy="true" aria-label="Loading Brain operations">
          <Skeleton className="h-24" />
          <Skeleton className="h-48" />
        </div>
      ) : null}

      {ops ? (
        <>
          <Figures>
            <Figure label="Active missions" value={active.length} />
            <Figure label="Running" value={ops.jobs.running} />
            <Figure label="Queued" value={ops.jobs.queued} />
            <Figure label="Stalled" value={ops.jobs.stuck} tone={ops.jobs.stuck > 0 ? "needs" : "plain"} />
            <Figure
              label="Failed, 24 h"
              value={ops.jobs.failed_recent}
              tone={ops.jobs.failed_recent > 0 ? "danger" : "plain"}
            />
          </Figures>

          <Split
            main={
              <>
                <Block index="Now" title="Active missions">
                  {active.length === 0 ? (
                    <p className="text-[0.9375rem] leading-[1.55] text-muted">
                      No research mission is running, waiting or paused.
                    </p>
                  ) : (
                    <Ledger label="Active missions">{active.map(runRow)}</Ledger>
                  )}
                </Block>

                <Block index="Queue" title="Queued and running, by creator">
                  {live.length === 0 ? (
                    <p className="text-[0.9375rem] leading-[1.55] text-muted">The queue is empty.</p>
                  ) : (
                    <div className="flex flex-col gap-8">
                      {groupJobs(live).map(([owner, rows]) => (
                        <div key={owner} className="flex flex-col gap-2">
                          <h3 className="app-h3">
                            {owner} <span className="font-mono text-sm font-normal text-muted">({rows.length})</span>
                          </h3>
                          <Ledger label={`Jobs for ${owner}`}>{rows.map(jobRow)}</Ledger>
                        </div>
                      ))}
                    </div>
                  )}
                  {stalled.length > 0 ? (
                    <p className="text-[0.8125rem] leading-[1.5] text-muted">
                      {stalled.length} of these {stalled.length === 1 ? "is" : "are"} stalled: a lease that expired, a job
                      that has gone silent for {Math.round((ops.thresholds.silent_running_seconds ?? 600) / 60)} minutes,
                      or a wait longer than {Math.round((ops.thresholds.stuck_queued_seconds ?? 900) / 60)} minutes.
                    </p>
                  ) : null}
                </Block>

                <Block id="failures" index="Recovery" title="Retryable failures">
                  {failedRuns.length === 0 && failedJobs.length === 0 ? (
                    <p className="text-[0.9375rem] leading-[1.55] text-muted">
                      Nothing failed in the last {ops.thresholds.failed_window_hours ?? 24} hours, and no research run
                      stopped early this week.
                    </p>
                  ) : (
                    <Ledger label="Failures">
                      {failedRuns.map(runRow)}
                      {failedJobs.map(jobRow)}
                    </Ledger>
                  )}
                  <p className="text-[0.8125rem] leading-[1.5] text-muted">
                    Retries are bounded by the queue. A row with no button has no safe action from here.
                  </p>
                </Block>
              </>
            }
            side={
              <>
                <Block index="Scheduler" title="What the Brain does next">
                  {golden.error ? (
                    <InlineError message={golden.error} onRetry={() => void golden.load()} />
                  ) : !g ? (
                    <Skeleton className="h-28" />
                  ) : (
                    <>
                      <p className="text-[0.9375rem] leading-[1.55] text-text">
                        Mode <span className="font-mono">{g.mode}</span>.{" "}
                        {g.mode === "paused"
                          ? "Nothing new starts; active work finishes and checkpoints."
                          : queuedByClass.length === 0
                            ? "Nothing is queued, so the next thing to run is whatever a creator asks for."
                            : "Queued work starts in this order as resources allow."}
                      </p>
                      {queuedByClass.length > 0 ? (
                        <Ledger label="Queued by priority class">
                          {queuedByClass.map((q) => (
                            <LedgerRow
                              key={q.class}
                              title={q.label}
                              detail={admitted.has(q.class) ? "Admitted in this mode" : "Held: not admitted in this mode"}
                              meta={`${q.queued} queued`}
                            />
                          ))}
                        </Ledger>
                      ) : null}
                      {g.blockers.length > 0 ? (
                        <ul className="flex flex-col gap-1 rounded-[14px] bg-danger-soft px-4 py-3 text-[0.8125rem] text-danger">
                          {g.blockers.map((b) => (
                            <li key={b}>{b}</li>
                          ))}
                        </ul>
                      ) : null}
                      <p className="text-[0.8125rem] leading-[1.5] text-muted">
                        {g.last_defer
                          ? `Last resource deferral ${ago(new Date(g.last_defer.at * 1000).toISOString())}: ${g.last_defer.reason}`
                          : "No resource deferral has been recorded since the API started."}
                      </p>
                    </>
                  )}
                </Block>

                <div className="border-t-[1.5px] border-text pt-5">
                  <AutonomousControls />
                </div>

                <Block index="Scheduled" title="Scheduled research">
                  <Unavailable>
                    Daily research is scheduled per channel by its owner. A platform-wide schedule view is not built;
                    open a channel to see or change its schedule.
                  </Unavailable>
                  <Go href="/admin/channels">Channels</Go>
                </Block>
              </>
            }
          />
        </>
      ) : null}
    </div>
  );
}
