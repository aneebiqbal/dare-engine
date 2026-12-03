"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ago,
  channelApi,
  errorText,
  forgetBatch,
  storedBatches,
  type ChannelMemory,
  type ChannelRun,
  type MemoryRecord,
  type StoredBatch,
} from "@/lib/channel-api";
import { Badge, Notice, Skeleton, useToast } from "./ui";
import { LiveDot, Section } from "./work";
import { LIVE_RUN, RunControls } from "./run-controls";

/* ---------------------------------------------------------------- batches */

const DONE = new Set(["done", "partially_completed", "completed", "budget_exhausted"]);

/** Re-read remembered batches whenever one is added or dismissed (any tab). */
export function useStoredBatches(channelId?: string): StoredBatch[] {
  const [items, setItems] = useState<StoredBatch[]>([]);
  useEffect(() => {
    const read = () => setItems(storedBatches(channelId));
    read();
    window.addEventListener("clipdesk:batches", read);
    window.addEventListener("storage", read);
    return () => {
      window.removeEventListener("clipdesk:batches", read);
      window.removeEventListener("storage", read);
    };
  }, [channelId]);
  return items;
}

function evidenceOf(run: ChannelRun | undefined): number | null {
  const n = Number((run?.counters as Record<string, unknown> | undefined)?.evidence);
  if (Number.isFinite(n)) return n;
  const sc = run?.source_counts;
  if (sc && Object.keys(sc).length) return Object.values(sc).reduce((a, b) => a + (Number(b) || 0), 0);
  return null;
}

/**
 * Each "Research selected / all / again" request as a parent with its child
 * topic runs: live status, stage, evidence and ideas from the channel's run
 * list, and per-child Pause / Resume / Cancel / Retry / Guide.
 */
export function BatchList({
  channelId,
  runs,
  onChanged,
}: {
  channelId: string;
  runs: ChannelRun[] | null;
  onChanged: () => void;
}) {
  const toast = useToast();
  const batches = useStoredBatches(channelId);
  const byId = useMemo(() => new Map((runs ?? []).map((r) => [r.id, r])), [runs]);
  if (batches.length === 0) return null;

  async function again(interestId: string) {
    const res = await channelApi.researchBatch(channelId, { interest_ids: [interestId], again: true });
    const r = res.runs[0];
    toast(r?.run_id && !r.duplicate ? "Researching again" : r?.reason || "Nothing new was started", r?.run_id && !r.duplicate ? "success" : undefined);
  }

  return (
    <Section title="Batches" count={batches.length}>
      <div className="flex flex-col gap-3">
        {batches.map((b) => {
          const children = b.runs.map((c) => ({ c, run: c.run_id ? byId.get(c.run_id) : undefined }));
          const status = (x: (typeof children)[number]) => x.run?.status ?? (x.c.run_id ? x.c.status : "not_started");
          const live = children.filter((x) => LIVE_RUN.has(status(x))).length;
          const done = children.filter((x) => DONE.has(status(x))).length;
          const failed = children.filter((x) => ["failed", "interrupted", "cancelled"].includes(status(x))).length;
          const started = b.runs.filter((r) => r.run_id && !r.duplicate).length;
          const reused = b.runs.filter((r) => r.duplicate).length;
          const skipped = b.runs.filter((r) => !r.run_id).length;
          return (
            <div key={b.id} className="rounded-md bg-surface ring-surface flex flex-col gap-2 p-4">
              <div className="flex flex-wrap items-center gap-2">
                {live ? <LiveDot tone="accent" label="running" /> : null}
                <span className="text-sm font-semibold">
                  {b.again ? "Research again" : b.scope === "all" ? "Research all" : "Research selected"}
                </span>
                <span className="text-xs text-muted">
                  {[
                    `${b.runs.length} topic${b.runs.length === 1 ? "" : "s"}`,
                    started ? `${started} started` : null,
                    reused ? `${reused} reused` : null,
                    skipped ? `${skipped} not started` : null,
                    ago(b.at),
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
                <Badge tone={live ? "accent" : failed ? "needs" : "success"}>
                  {live ? `${live} running` : failed ? `${done} done · ${failed} stopped` : `${done} done`}
                </Badge>
                {!live ? (
                  <button type="button" className="ml-auto text-xs text-muted hover:text-text" onClick={() => forgetBatch(b.id)}>
                    Dismiss
                  </button>
                ) : null}
              </div>
              <ul className="flex flex-col">
                {children.map(({ c, run }) => {
                  const st = run?.status ?? (c.run_id ? c.status : "not_started");
                  const ev = evidenceOf(run);
                  const isLive = LIVE_RUN.has(st);
                  return (
                    <li key={`${c.interest_id}:${c.run_id ?? "none"}`} className="flex flex-col gap-1 border-t border-border py-2 first:border-t-0">
                      <div className="flex flex-wrap items-center gap-2 text-sm">
                        <span aria-hidden className="text-border">↳</span>
                        <span className="font-medium">{c.label}</span>
                        <Badge tone={isLive ? "accent" : st === "failed" ? "danger" : DONE.has(st) ? "success" : "muted"}>
                          {st === "waiting" ? "waiting for your computer" : st.replace(/_/g, " ")}
                        </Badge>
                        <span className="ml-auto font-mono text-[11px] text-muted">
                          {[
                            isLive && run?.stage ? run.stage : null,
                            ev != null ? `${ev} evidence` : null,
                            run?.ideas_count != null ? `${run.ideas_count} ideas` : null,
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </span>
                      </div>
                      {c.reason ? <p className="pl-5 text-xs text-muted">{c.reason}</p> : null}
                      {run?.detail && isLive ? <p className="pl-5 text-xs text-muted">{run.detail}</p> : null}
                      {c.run_id && !run ? (
                        <p className="pl-5 text-xs text-muted">Not in this channel&apos;s 20 most recent runs.</p>
                      ) : null}
                      {c.run_id ? (
                        <div className="pl-4">
                          <RunControls
                            runId={c.run_id}
                            status={st}
                            label={c.label}
                            onChanged={onChanged}
                            onAgain={() => again(c.interest_id)}
                          />
                        </div>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            </div>
          );
        })}
      </div>
    </Section>
  );
}

/* ----------------------------------------------------------------- memory */

const KIND_LABEL: Record<string, string> = {
  finding: "Research findings",
  rejected_idea: "Rejected ideas",
  feedback: "Creator feedback",
  outcome: "Production outcomes",
};
const TASKS: { id: "audit" | "ideation" | "topic" | "selection"; label: string }[] = [
  { id: "audit", label: "Channel audit" },
  { id: "ideation", label: "Idea writing" },
  { id: "selection", label: "Selection" },
];

function MemoryLine({ r }: { r: MemoryRecord }) {
  // Idea-sourced records carry the idea id, sometimes with a ":suffix".
  const ideaId = r.source_id ? r.source_id.split(":")[0] : null;
  const href =
    ideaId && (r.source_type === "video_idea" || r.source_type === "production_feedback")
      ? `/research/ideas/${ideaId}`
      : null;
  const text = r.line || r.subject || "—";
  return (
    <li className="flex flex-col gap-0.5 border-t border-border py-1.5 text-xs first:border-t-0">
      <span className="text-text">{href ? <Link href={href} className="hover:text-accent">{text}</Link> : text}</span>
      <span className="font-mono text-[11px] text-muted">
        {[r.provenance, r.source_type?.replace(/_/g, " "), ago(r.observed_at)].filter(Boolean).join(" · ")}
      </span>
    </li>
  );
}

/**
 * What the channel has accumulated: findings of finished research, ideas the
 * creator rejected (with why), feedback and production outcomes — dated and
 * sourced, and the exact slice a task is given (`GET …/memory`).
 */
export function ChannelMemoryPanel({ channelId }: { channelId: string }) {
  const [task, setTask] = useState<(typeof TASKS)[number]["id"]>("audit");
  const [data, setData] = useState<ChannelMemory | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await channelApi.memory(channelId, task));
      setError(null);
    } catch (e) {
      setError(errorText(e, "Could not load the channel memory"));
    }
  }, [channelId, task]);

  useEffect(() => {
    void load();
  }, [load]);

  const counts = data?.summary.counts ?? {};
  const total = Object.values(counts).reduce((a, b) => a + (Number(b) || 0), 0);

  return (
    <div className="rounded-md bg-surface ring-surface flex flex-col gap-4 p-5">
      <div className="flex flex-col gap-1">
        <h2 className="text-base font-semibold">Channel memory</h2>
        <p className="text-xs text-muted">
          What this channel has learned over the last {data?.summary.window_days ?? 180} days. Every record is dated and
          says where it came from. Your rejections are binding: research never proposes a repeat.
        </p>
      </div>
      {error ? <Notice tone="warn">{error}</Notice> : null}
      {data && !data.migrated ? <Notice tone="warn">The channel-memory migration is not applied on this server yet.</Notice> : null}
      {!data && !error ? <Skeleton className="h-24" /> : null}
      {data ? (
        <>
          <div className="flex flex-wrap gap-2">
            {Object.keys(KIND_LABEL).map((k) => (
              <span key={k} className="rounded-sm bg-surface-2 px-2 py-1 text-xs">
                {KIND_LABEL[k]} <span className="font-mono text-muted">{counts[k] ?? 0}</span>
              </span>
            ))}
          </div>
          {total === 0 ? (
            <p className="text-sm text-muted">
              Nothing learned yet. Memory fills as research finishes and as you approve, reject or produce ideas.
            </p>
          ) : (
            <div className="grid gap-4 md:grid-cols-2">
              {Object.keys(KIND_LABEL).map((k) => {
                const rows = data.summary.latest[k] ?? [];
                if (!rows.length) return null;
                return (
                  <section key={k} className="flex flex-col gap-1">
                    <h3 className="folio">{KIND_LABEL[k]}</h3>
                    <ul className="flex flex-col">
                      {rows.map((r, i) => (
                        <MemoryLine key={`${k}:${i}`} r={r} />
                      ))}
                    </ul>
                  </section>
                );
              })}
            </div>
          )}
          <section className="flex flex-col gap-2 border-t border-border pt-3">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold">What the next task sees</h3>
              <div className="flex gap-1" role="group" aria-label="Task">
                {TASKS.map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    aria-pressed={task === t.id}
                    onClick={() => setTask(t.id)}
                    className={`rounded-sm px-2 py-1 text-xs ${task === t.id ? "bg-accent-soft text-accent" : "bg-surface-2 text-muted hover:text-text"}`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
            </div>
            {data.slice.text ? (
              <pre className="max-h-60 overflow-auto whitespace-pre-wrap rounded-md bg-surface-2 p-3 font-mono text-[11.5px] leading-relaxed">
                {data.slice.text}
              </pre>
            ) : data.slice.items.length ? (
              <ul className="flex flex-col">
                {data.slice.items.map((r, i) => (
                  <MemoryLine key={i} r={r} />
                ))}
              </ul>
            ) : (
              <p className="text-xs text-muted">Nothing from memory is added to this task yet.</p>
            )}
          </section>
        </>
      ) : null}
    </div>
  );
}
