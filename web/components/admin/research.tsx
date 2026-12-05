"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Block, Figure, Figures, Ledger, LedgerRow, PageHead, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { Button, Dialog, Mark, Select, Skeleton, Status, useToast, type StatusKind } from "@/components/ui";
import { commandApi, duration, percent, type CommandChannel, type CommandData } from "@/lib/admin-command-api";
import { api } from "@/lib/api";
import { adminOpsApi, humanize, relativeTime, type AdminOps } from "@/lib/dashboard-api";
import type { TopicRun } from "@/lib/types";

const ACTIVE = new Set(["running", "waiting"]);
const RESUMABLE = new Set(["paused", "failed", "interrupted", "budget_exhausted"]);
const KIND: Record<string, StatusKind> = {
  running: "running",
  waiting: "queued",
  paused: "paused",
  done: "done",
  failed: "failed",
  interrupted: "failed",
  budget_exhausted: "failed",
  cancelled: "paused",
};
const LABEL: Record<string, string> = {
  waiting: "Waiting",
  budget_exhausted: "Out of budget",
};

type Filter = "all" | "active" | "stopped" | "done";
const FILTERS: [Filter, string][] = [
  ["all", "All"],
  ["active", "Active"],
  ["stopped", "Stopped"],
  ["done", "Finished"],
];

const SOURCE_KIND = (status: string): StatusKind =>
  /^(ok|ready|available|configured|healthy|connected)$/i.test(status)
    ? "live"
    : /fail|error|down|invalid|exhaust/i.test(status)
      ? "failed"
      : "planned";

export function AdminResearch({ initialChannel }: { initialTab?: string; initialChannel?: string }) {
  const toast = useToast();
  const [channel, setChannel] = useState(initialChannel ?? "");
  const [filter, setFilter] = useState<Filter>("all");
  const [runs, setRuns] = useState<TopicRun[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [channels, setChannels] = useState<CommandChannel[]>([]);
  const [command, setCommand] = useState<CommandData | null>(null);
  const [ops, setOps] = useState<AdminOps | null>(null);
  const [sideError, setSideError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<TopicRun | null>(null);

  const loadRuns = useCallback(() => {
    setError(null);
    api
      .researchRuns(channel)
      .then((r) => setRuns(r.items ?? []))
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load research runs."));
  }, [channel]);
  useEffect(loadRuns, [loadRuns]);

  const loadSide = useCallback(() => {
    setSideError(null);
    void commandApi.channels().then((r) => setChannels(r.items ?? [])).catch(() => {});
    void commandApi.load().then(setCommand).catch(() => {});
    adminOpsApi
      .load()
      .then(setOps)
      .catch((e) => setSideError(e instanceof Error ? e.message : "Could not load source health."));
  }, []);
  useEffect(loadSide, [loadSide]);

  // Keep the list honest while something is running.
  const live = (runs ?? []).some((r) => ACTIVE.has(r.status));
  useEffect(() => {
    if (!live) return;
    const id = setInterval(loadRuns, 8000);
    return () => clearInterval(id);
  }, [live, loadRuns]);

  const pick = (id: string) => {
    setChannel(id);
    setRuns(null);
    const url = new URL(window.location.href);
    if (id) url.searchParams.set("channel", id);
    else url.searchParams.delete("channel");
    window.history.replaceState(null, "", url);
  };

  const names = useMemo(() => new Map(channels.map((c) => [c.id, c])), [channels]);
  const shown = (runs ?? []).filter((r) =>
    filter === "all"
      ? true
      : filter === "active"
        ? ACTIVE.has(r.status) || r.status === "paused"
        : filter === "done"
          ? r.status === "done"
          : RESUMABLE.has(r.status) && r.status !== "paused",
  );

  const resume = async (r: TopicRun) => {
    setBusy(r.id);
    try {
      await api.resumeResearchRun(r.id);
      toast("Run resumed from its last checkpoint", "success");
      loadRuns();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not resume the run.", "danger");
    } finally {
      setBusy(null);
    }
  };
  const cancel = async (r: TopicRun) => {
    setConfirm(null);
    setBusy(r.id);
    try {
      await api.cancelResearchRun(r.id);
      toast("Cancel requested. The run stops at its next checkpoint.", "success");
      loadRuns();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not cancel the run.", "danger");
    } finally {
      setBusy(null);
    }
  };

  const res = command?.research;
  const usage = ops?.budgets.providers ?? [];
  const sc = ops?.budgets.socialcrawl;

  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="Command center · Work"
        title={
          <>
            Research, run by <Mark>run</Mark>
          </>
        }
        lede="Every research run across the platform: what is working, what stopped and why, and what the sources had left to give."
      />

      {command && res ? (
        <Figures>
          <Figure
            label={`Success, ${command.window_days} days`}
            value={percent(res.rate)}
            hint={res.finished > 0 ? `${res.succeeded} of ${res.finished} finished runs` : "No finished runs yet"}
          />
          <Figure label="Stopped early" value={res.failed} tone={res.failed > 0 ? "needs" : "plain"} hint="Failed, interrupted or out of budget" />
          <Figure
            label="Time to first idea"
            value={duration(command.first_idea.median_seconds)}
            hint={
              command.first_idea.measured > 0
                ? `Median of ${command.first_idea.measured} run${command.first_idea.measured === 1 ? "" : "s"}`
                : "Not measured yet"
            }
          />
          <Figure
            label="Recovered"
            value={command.recovery.resumed > 0 ? `${command.recovery.recovered}/${command.recovery.resumed}` : "—"}
            hint="Resumed runs that then finished"
          />
        </Figures>
      ) : !command ? (
        <Skeleton className="h-24" />
      ) : null}

      <Block
        index="01 · Runs"
        title="Research runs"
        aside={
          <span role="status">
            {runs ? `${shown.length} of ${runs.length}` : "Loading"}
            {live ? " · refreshing" : ""}
          </span>
        }
      >
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex w-full flex-col gap-2 sm:w-72">
            <span className="folio">Channel</span>
            <Select value={channel} onChange={(e) => pick(e.target.value)}>
              <option value="">All channels</option>
              {channels.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                  {c.owner ? ` — ${c.owner}` : ""}
                </option>
              ))}
            </Select>
          </label>
          <div role="group" aria-label="Filter by state" className="flex flex-wrap gap-2">
            {FILTERS.map(([id, label]) => (
              <button
                key={id}
                type="button"
                aria-pressed={filter === id}
                onClick={() => setFilter(id)}
                className={`min-h-[2.75rem] rounded-full border px-4 text-[0.8125rem] font-medium transition-colors duration-1 ease-out ${
                  filter === id
                    ? "border-text bg-text text-bg"
                    : "border-border bg-transparent text-muted hover:border-text hover:text-text"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        {error ? (
          <InlineError message={error} onRetry={loadRuns} />
        ) : !runs ? (
          <Skeleton className="h-56" />
        ) : runs.length === 0 ? (
          <Unavailable>
            No research has run{channel ? " for this channel" : ""} yet. Runs start from a creator&apos;s desk or the
            daily schedule.
          </Unavailable>
        ) : shown.length === 0 ? (
          <Unavailable>No run matches this filter.</Unavailable>
        ) : (
          <Ledger label="Research runs">
            {shown.map((r) => {
              const ch = r.channel_id ? names.get(r.channel_id) : undefined;
              const stopping = !!r.cancel_requested && ACTIVE.has(r.status);
              return (
                <LedgerRow
                  key={r.id}
                  lead={<Status kind={KIND[r.status] ?? "paused"}>{LABEL[r.status] ?? humanize(r.status)}</Status>}
                  title={
                    <>
                      {ch?.name ?? (r.channel_id ? "Channel" : "Topic research")}
                      <span className="font-normal text-muted">
                        {ch?.owner ? ` · ${ch.owner}` : ""}
                        {r.mode ? ` · ${humanize(r.mode)}` : ""}
                      </span>
                    </>
                  }
                  detail={
                    r.error
                      ? r.error
                      : ACTIVE.has(r.status)
                        ? [r.stage ? humanize(r.stage) : null, r.detail].filter(Boolean).join(" · ") || "Working"
                        : r.status === "done"
                          ? `${r.ideas_count} ${r.ideas_count === 1 ? "idea" : "ideas"} saved`
                          : r.detail || "Stopped"
                  }
                  meta={relativeTime(r.created_at) ?? undefined}
                  actions={
                    <>
                      {RESUMABLE.has(r.status) ? (
                        <Button size="sm" variant="ghost" disabled={busy === r.id} onClick={() => void resume(r)}>
                          {busy === r.id ? "Resuming…" : "Resume"}
                        </Button>
                      ) : null}
                      {ACTIVE.has(r.status) ? (
                        <Button
                          size="sm"
                          variant="danger"
                          disabled={busy === r.id || stopping}
                          onClick={() => setConfirm(r)}
                        >
                          {stopping ? "Stopping…" : "Cancel"}
                        </Button>
                      ) : null}
                    </>
                  }
                />
              );
            })}
          </Ledger>
        )}
      </Block>

      <div className="grid items-start gap-12 2xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Block index="02 · Sources" title="Source health" aside={<Link href="/admin/tools" className="underline underline-offset-4 hover:text-text">Manage sources</Link>}>
          {sideError ? (
            <InlineError message={sideError} onRetry={loadSide} />
          ) : !ops ? (
            <Skeleton className="h-40" />
          ) : ops.integrations.sources.length === 0 ? (
            <Unavailable>The server reported no research sources.</Unavailable>
          ) : (
            <Ledger label="Research sources">
              {[...ops.integrations.sources]
                .sort((a, b) => Number(SOURCE_KIND(b.status) === "live") - Number(SOURCE_KIND(a.status) === "live"))
                .map((s) => (
                <LedgerRow
                  key={s.id}
                  title={s.label}
                  detail={s.reason ?? undefined}
                  actions={<Status kind={SOURCE_KIND(s.status)}>{humanize(s.status)}</Status>}
                />
              ))}
            </Ledger>
          )}
        </Block>

        <Block index="03 · Quota" title="Provider usage">
          {!ops ? (
            sideError ? null : <Skeleton className="h-40" />
          ) : (
            <>
              {usage.length === 0 ? (
                <Unavailable>No provider requests were recorded in the last 7 days.</Unavailable>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[22rem] border-collapse text-[0.8125rem]">
                    <thead>
                      <tr className="border-b border-border text-left">
                        <th className="folio py-2 pr-4 font-normal">Provider</th>
                        <th className="folio py-2 pr-4 text-right font-normal">Today</th>
                        <th className="folio py-2 pr-4 text-right font-normal">7 days</th>
                        <th className="folio py-2 text-right font-normal">Daily cap</th>
                      </tr>
                    </thead>
                    <tbody>
                      {usage.map((u) => (
                        <tr key={u.provider} className="border-b border-border">
                          <td className="py-3 pr-4 font-medium">{humanize(u.provider)}</td>
                          <td className="py-3 pr-4 text-right font-mono">{u.requests_today}</td>
                          <td className="py-3 pr-4 text-right font-mono">{u.requests_7d}</td>
                          <td className="py-3 text-right font-mono">{u.daily_cap ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {sc?.settings ? (
                <p className="text-[0.8125rem] leading-[1.5] text-muted">
                  SocialCrawl is {sc.settings.enabled ? "on" : "off"}: {sc.today.credits_used} of{" "}
                  {sc.settings.daily_budget ?? "—"} credits used today, {sc.settings.per_run_budget ?? "—"} per run
                  {sc.balance?.credits_remaining != null ? `, ${sc.balance.credits_remaining} remaining` : ""}.
                </p>
              ) : null}
              <p className="text-[0.8125rem] leading-[1.5] text-muted">
                Counts are requests this deployment made. A provider&apos;s own quota may differ; check it in that
                provider&apos;s console.
              </p>
            </>
          )}
        </Block>
      </div>

      <Dialog open={confirm !== null} onClose={() => setConfirm(null)} title="Cancel this research run?">
        <div className="flex flex-col gap-5">
          <p className="text-sm leading-[1.55] text-muted">
            The run stops at its next checkpoint. Ideas it has already saved are kept, and it can be resumed later.
          </p>
          <div className="flex flex-wrap justify-end gap-2">
            <Button size="sm" variant="ghost" onClick={() => setConfirm(null)}>
              Keep running
            </Button>
            <Button size="sm" variant="danger" onClick={() => confirm && void cancel(confirm)}>
              Cancel run
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
