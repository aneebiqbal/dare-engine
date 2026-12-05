"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Block, Figure, Figures, Go, Ledger, LedgerRow, PageHead, Split, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { Button, Mark, Skeleton, Status, useToast, type StatusKind } from "@/components/ui";
import { commandApi, duration, percent, type CommandData } from "@/lib/admin-command-api";
import {
  adminOpsApi,
  humanize,
  relativeTime,
  type AdminOps,
  type OpsAction,
  type OpsJob,
  type OpsRun,
} from "@/lib/dashboard-api";
import { errorMessage } from "@/lib/research-api";

const POLL_MS = 15_000;

/* ------------------------------------------------------------ shared data */

/**
 * The command center's two reads, polled together. `ops` is the live queue and
 * its issues; `command` is the measured output. Either may fail on its own.
 */
export function useCommand(pollMs = POLL_MS) {
  const [ops, setOps] = useState<AdminOps | null>(null);
  const [command, setCommand] = useState<CommandData | null>(null);
  const [opsError, setOpsError] = useState<string | null>(null);
  const [commandError, setCommandError] = useState<string | null>(null);
  const alive = useRef(true);

  const reload = useCallback(async () => {
    const [a, b] = await Promise.allSettled([adminOpsApi.load(), commandApi.load()]);
    if (!alive.current) return;
    if (a.status === "fulfilled") {
      setOps(a.value);
      setOpsError(null);
    } else setOpsError(errorMessage(a.reason, "Could not load operations."));
    if (b.status === "fulfilled") {
      setCommand(b.value);
      setCommandError(null);
    } else setCommandError(errorMessage(b.reason, "Could not load the platform numbers."));
  }, []);

  useEffect(() => {
    alive.current = true;
    void reload();
    const id = setInterval(() => {
      if (document.visibilityState === "visible") void reload();
    }, pollMs);
    return () => {
      alive.current = false;
      clearInterval(id);
    };
  }, [reload, pollMs]);

  return { ops, command, opsError, commandError, reload };
}

/** Runs a server-listed row action and reloads. Returns the id that is busy. */
export function useOpsAction(reload: () => Promise<void> | void) {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const run = useCallback(
    async (key: string, action: OpsAction) => {
      setBusy(key);
      try {
        await adminOpsApi.act(action);
        toast(`${action.label}: done`, "success");
        await reload();
      } catch (exc) {
        toast(errorMessage(exc, `${action.label} failed.`), "danger");
      } finally {
        setBusy(null);
      }
    },
    [reload, toast],
  );
  return { busy, run };
}

/** Two-step button: every action that stops or redoes work is confirmed. */
export function OpsActionButton({
  action,
  busy,
  onRun,
  context,
}: {
  action: OpsAction;
  busy: boolean;
  onRun: () => void;
  context: string;
}) {
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!armed) return;
    const t = setTimeout(() => setArmed(false), 4000);
    return () => clearTimeout(t);
  }, [armed]);
  const destructive = action.id === "cancel";
  return (
    <Button
      variant={armed ? (destructive ? "danger" : "secondary") : "ghost"}
      size="sm"
      disabled={busy}
      aria-label={armed ? `Confirm: ${action.label.toLowerCase()} ${context}` : `${action.label} ${context}`}
      onClick={() => {
        if (!armed) return setArmed(true);
        setArmed(false);
        onRun();
      }}
    >
      {busy ? "Working…" : armed ? `Confirm ${action.label.toLowerCase()}` : action.label}
    </Button>
  );
}

export const FLAG_TEXT: Record<string, string> = {
  lease_expired: "Lease expired",
  silent: "Silent",
  waiting_long: "Waiting too long",
  no_worker: "No capable device",
};

export function runKind(status: string): StatusKind {
  if (status === "running") return "running";
  if (status === "waiting") return "queued";
  if (status === "paused") return "paused";
  if (status === "done") return "done";
  return "failed";
}

export function jobKind(job: Pick<OpsJob, "state" | "flags">): StatusKind {
  if (job.state === "failed") return "failed";
  if (job.flags.length > 0) return "preview";
  return job.state === "running" ? "running" : "queued";
}

export const ago = (iso: string | null | undefined) => relativeTime(iso) ?? "—";

export function runTitle(r: OpsRun): string {
  return `${r.channel ?? "Unassigned channel"} · ${humanize(r.mode) || "research"}`;
}

/* ---------------------------------------------------------------- overview */

function severityKind(s: string): StatusKind {
  return s === "blocker" ? "failed" : "preview";
}

function KeyValue({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-2.5">
      <dt className="min-w-0 text-[0.8125rem] text-muted">{label}</dt>
      <dd className="shrink-0 text-right font-mono text-[0.8125rem] text-text">{children}</dd>
    </div>
  );
}

export function CommandCenter() {
  const { ops, command, opsError, commandError, reload } = useCommand();
  const { busy, run } = useOpsAction(reload);

  const issues = ops?.issues ?? [];
  const blockers = issues.filter((i) => i.severity === "blocker").length;
  const healthy = ops != null && issues.length === 0;

  const title = !ops ? (
    <>Is the platform healthy?</>
  ) : healthy ? (
    <>
      The platform is <Mark>healthy</Mark>
    </>
  ) : (
    <>
      <Mark>{issues.length}</Mark> {issues.length === 1 ? "thing needs" : "things need"} you
    </>
  );

  const lede = !ops
    ? "Reading the queue, the devices and what the Brain produced."
    : healthy
      ? "No blockers or warnings. Devices, queue and research sources are reporting normally."
      : `${blockers} blocker${blockers === 1 ? "" : "s"} and ${issues.length - blockers} warning${
          issues.length - blockers === 1 ? "" : "s"
        }, most urgent first. Live work and pause, stop and resume are in the Activity panel.`;

  // Rows the admin can act on right here: stopped runs and stalled or failed jobs.
  const actionable: { key: string; title: string; detail: string; kind: StatusKind; label: string; actions: OpsAction[] }[] = [];
  for (const r of [...(ops?.research.failed ?? [])].slice(0, 4)) {
    if (r.actions.length === 0) continue;
    actionable.push({
      key: `run:${r.id}`,
      title: runTitle(r),
      detail: r.error ?? r.detail ?? "Stopped before finishing.",
      kind: runKind(r.status),
      label: humanize(r.status),
      actions: r.actions,
    });
  }
  for (const j of (ops?.jobs.items ?? []).filter((x) => x.state === "failed" || x.flags.length > 0).slice(0, 4)) {
    if (j.actions.length === 0) continue;
    actionable.push({
      key: `job:${j.id}`,
      title: `${humanize(j.kind)}${j.owner ? ` · ${j.owner}` : ""}`,
      detail: j.error ?? j.flags.map((f) => FLAG_TEXT[f] ?? humanize(f)).join(", "),
      kind: jobKind(j),
      label: j.state === "failed" ? "Failed" : (FLAG_TEXT[j.flags[0]] ?? "Stalled"),
      actions: j.actions,
    });
  }

  const c = command;
  const devices = ops?.workers.devices ?? [];
  const models = Array.from(new Set(devices.flatMap((d) => d.models))).sort();
  const loaded = new Set(devices.flatMap((d) => d.loaded));
  const allSources = ops?.integrations.sources ?? [];
  // Sources that are simply not set up are counted, not listed: the list is for what works or is broken.
  const sources = allSources.filter((x) => x.status !== "unavailable");
  const notSetUp = allSources.length - sources.length;
  const keys = (ops?.integrations.keys ?? []).filter((k) => k.configured || k.status === "invalid");

  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="Command center"
        title={title}
        lede={lede}
        actions={
          <>
            {ops?.generated_at ? (
              <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                Updated {ago(ops.generated_at)}
              </span>
            ) : null}
            <Button variant="ghost" size="sm" onClick={() => void reload()}>
              Refresh
            </Button>
          </>
        }
      />

      {opsError ? <InlineError message={opsError} onRetry={() => void reload()} /> : null}
      {commandError ? <InlineError message={commandError} onRetry={() => void reload()} /> : null}

      {!ops && !opsError ? (
        <div className="flex flex-col gap-3" role="status" aria-busy="true" aria-label="Loading the command center">
          <Skeleton className="h-28" />
          <Skeleton className="h-40" />
        </div>
      ) : null}

      {ops || c ? (
        <Block index="Right now" title="The platform in numbers" rule={false}>
          <Figures>
            <Figure
              label="Active creators"
              value={c ? `${c.creators.active_7d}/${c.creators.total}` : "—"}
              hint="Signed in, last 7 days"
              href="/admin/creators"
            />
            <Figure
              label="Channels"
              value={c ? c.channels.total : "—"}
              hint={c ? `${c.channels.with_persona} with a persona` : undefined}
              href="/admin/channels"
            />
            <Figure
              label="Devices online"
              value={ops ? `${ops.workers.online}/${ops.workers.total}` : "—"}
              tone={ops && ops.workers.online === 0 ? "danger" : "plain"}
              hint={ops && ops.workers.online === 0 ? "Local AI cannot run" : "Paired computers"}
              href="/admin/models?tab=devices"
            />
            <Figure
              label="Running"
              value={ops ? ops.jobs.running : "—"}
              hint={ops ? `${ops.jobs.queued} queued` : undefined}
              href="/admin/brain"
            />
            <Figure
              label="Failed, 24 h"
              value={ops ? ops.jobs.failed_recent : "—"}
              tone={ops && ops.jobs.failed_recent > 0 ? "danger" : "plain"}
              hint={ops && ops.jobs.stuck > 0 ? `${ops.jobs.stuck} stalled` : "Jobs"}
              href="/admin/brain#failures"
            />
            <Figure
              label="Research success"
              value={c ? percent(c.research.rate) : "—"}
              hint={c ? `${c.research.succeeded} of ${c.research.finished} runs, 7 days` : undefined}
              href="/admin/analytics"
            />
            <Figure
              label="Ideas today"
              value={c ? c.output.ideas_today : "—"}
              hint={c ? `${c.output.ideas_7d} in 7 days` : undefined}
              href="/admin/content"
            />
            <Figure
              label="Scripts today"
              value={c ? c.output.scripts_today : "—"}
              hint={c ? `${c.output.scripts_7d} in 7 days` : undefined}
              href="/admin/content"
            />
            <Figure
              label="First idea"
              value={c ? duration(c.first_idea.median_seconds) : "—"}
              hint={c ? `Median of ${c.first_idea.measured} runs` : undefined}
              href="/admin/analytics"
            />
          </Figures>
        </Block>
      ) : null}

      {ops ? (
        <Split
          main={
            <>
              <Block
                index="What needs intervention"
                title={healthy ? "Nothing needs you" : "Needs intervention"}
                aside={<Go href="/admin/brain">Brain operations</Go>}
              >
                {healthy ? (
                  <p className="text-[0.9375rem] leading-[1.55] text-muted">
                    No blockers or warnings were found in the queue, the devices, the keys or the research sources.
                  </p>
                ) : (
                  <Ledger label="Issues">
                    {issues.map((i) => (
                      <LedgerRow
                        key={i.id}
                        lead={<Status kind={severityKind(i.severity)}>{i.severity === "blocker" ? "Blocker" : "Warning"}</Status>}
                        title={i.title}
                        detail={i.detail}
                        actions={i.href ? <Go href={i.href}>Open</Go> : undefined}
                      />
                    ))}
                  </Ledger>
                )}
              </Block>

              {actionable.length > 0 ? (
                <Block index="Fix from here" title="Stopped work you can restart">
                  <Ledger label="Stopped work">
                    {actionable.map((row) => (
                      <LedgerRow
                        key={row.key}
                        lead={<Status kind={row.kind}>{row.label}</Status>}
                        title={row.title}
                        detail={row.detail}
                        actions={row.actions.map((a) => (
                          <OpsActionButton
                            key={a.id}
                            action={a}
                            context={row.title}
                            busy={busy === `${row.key}:${a.id}`}
                            onRun={() => void run(`${row.key}:${a.id}`, a)}
                          />
                        ))}
                      />
                    ))}
                  </Ledger>
                </Block>
              ) : null}

              <Block index="Are creators getting useful results" title="Output, last 7 days">
                {c ? (
                  <>
                    <Figures>
                      <Figure label="Ideas" value={c.output.ideas_7d} />
                      <Figure label="Scripts ready" value={c.output.scripts_7d} />
                      <Figure
                        label="Scripts failed"
                        value={c.output.scripts_failed_7d}
                        tone={c.output.scripts_failed_7d > 0 ? "needs" : "plain"}
                      />
                    </Figures>
                    {c.failure_causes.length > 0 ? (
                      <Ledger label="Why research runs stopped">
                        {c.failure_causes.map((f) => (
                          <LedgerRow
                            key={f.key}
                            title={f.cause}
                            meta={`${f.count} run${f.count === 1 ? "" : "s"}`}
                            actions={<Go href="/admin/brain#failures">Review</Go>}
                          />
                        ))}
                      </Ledger>
                    ) : (
                      <p className="text-[0.8125rem] text-muted">No research run recorded a failure in the last 7 days.</p>
                    )}
                  </>
                ) : (
                  <Skeleton className="h-24" />
                )}
              </Block>
            </>
          }
          side={
            <>
              <Block index="Agents and devices" title="Who is working" aside={<Go href="/admin/models?tab=devices">Devices</Go>}>
                {devices.length === 0 ? (
                  <Unavailable>No computer is paired. Research and scripts that need local AI wait until one connects.</Unavailable>
                ) : (
                  <Ledger label="Devices">
                    {devices.slice(0, 6).map((d) => (
                      <LedgerRow
                        key={d.id}
                        title={d.name}
                        detail={
                          d.job?.kind
                            ? `${humanize(d.job.kind)}${d.job.stage ? ` · ${humanize(d.job.stage)}` : ""}`
                            : `${d.owner ?? "No owner"} · seen ${ago(d.last_seen_at)}`
                        }
                        meta={
                          <Status kind={d.status === "online" ? (d.job ? "running" : "done") : "paused"}>
                            {d.status === "online" ? (d.job ? "Working" : "Online") : humanize(d.status)}
                          </Status>
                        }
                      />
                    ))}
                  </Ledger>
                )}
              </Block>

              <Block index="Models" title="Available models" aside={<Go href="/admin/models">Manage</Go>}>
                {models.length === 0 ? (
                  <Unavailable>No online device has reported its models yet.</Unavailable>
                ) : (
                  <ul className="flex flex-wrap gap-2" aria-label="Models reported by devices">
                    {models.map((m) => (
                      <li
                        key={m}
                        className="rounded-full border border-border bg-surface px-3 py-1.5 font-mono text-[0.72rem] text-text"
                      >
                        {m}
                        {loaded.has(m) ? <span className="text-muted"> · loaded</span> : null}
                      </li>
                    ))}
                  </ul>
                )}
              </Block>

              <Block index="Providers" title="Source health" aside={<Go href="/admin/tools">Tools</Go>}>
                {allSources.length === 0 && keys.length === 0 ? (
                  <Unavailable>No research source or provider key has reported a status.</Unavailable>
                ) : (
                  <dl className="flex flex-col divide-y divide-border border-y border-border">
                    {sources.map((s) => (
                      <KeyValue key={`s:${s.id}`} label={s.label}>
                        {humanize(s.status)}
                      </KeyValue>
                    ))}
                    {keys.map((k) => (
                      <KeyValue key={`k:${k.name}`} label={`${k.label} key`}>
                        {humanize(k.status)}
                      </KeyValue>
                    ))}
                  </dl>
                )}
                {notSetUp > 0 ? (
                  <p className="text-[0.8125rem] leading-[1.5] text-muted">
                    {notSetUp} more source{notSetUp === 1 ? " is" : "s are"} not set up. Add keys or enable them in Tools.
                  </p>
                ) : null}
                {ops.integrations.errors.length > 0 ? (
                  <p className="text-[0.8125rem] text-danger">{ops.integrations.errors.join(" ")}</p>
                ) : null}
              </Block>
            </>
          }
        />
      ) : null}
    </div>
  );
}
