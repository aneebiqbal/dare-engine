"use client";

import Link from "next/link";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { ago, channelApi, errorText, type Interest } from "@/lib/channel-api";
import { LIVE_STATES, workspaceApi, type Investigation, type InvestigationTopic, type Workspace } from "@/lib/workspace-api";
import { Badge, Button, Input, Select, Skeleton, useToast } from "./ui";
import { Chip } from "./channel-chip";
import { RunControls } from "./run-controls";
import { RunEventTimeline, SourcesSummary } from "./dashboard-sections";
import { Facts, Panel, Quiet, runLabel, runTone } from "./channel-overview";

const PAGE = 6;

const STATE_META: Record<Investigation["state"], { label: string; tone: "accent" | "success" | "needs" | "danger" | "muted" }> = {
  running: { label: "Running", tone: "accent" },
  done: { label: "Done", tone: "success" },
  partial: { label: "Needs attention", tone: "needs" },
  failed: { label: "Failed", tone: "danger" },
  stopped: { label: "Stopped", tone: "muted" },
};

const KIND_LABEL: Record<Investigation["kind"], string> = {
  daily: "Daily",
  batch: "Together",
  single: "Topic",
};

const OUTCOME_LABEL: Record<string, string> = {
  COMPLETE: "Complete",
  PARTIAL: "Partial",
  EXPLORATORY: "Exploratory",
  NO_QUALIFIED_OPPORTUNITY: "No qualified idea",
  PROVIDER_UNAVAILABLE: "Provider unavailable",
  BUDGET_EXHAUSTED: "Budget exhausted",
};

function outcomeLabel(outcome: string | null | undefined): string | null {
  if (!outcome) return null;
  return OUTCOME_LABEL[outcome] || outcome.replace(/_/g, " ").toLowerCase();
}

type Filter = "running" | "attention" | "done" | "all";
const FILTERS: { id: Filter; label: string }[] = [
  { id: "running", label: "Working now" },
  { id: "attention", label: "Needs attention" },
  { id: "done", label: "Done" },
  { id: "all", label: "All" },
];

function matches(g: Investigation, f: Filter, q: string): boolean {
  if (f === "running" && g.state !== "running") return false;
  if (f === "attention" && !(g.state === "failed" || g.state === "partial")) return false;
  if (f === "done" && g.state !== "done") return false;
  if (!q) return true;
  const needle = q.toLowerCase();
  return g.label.toLowerCase().includes(needle) || g.topics.some((t) => t.label.toLowerCase().includes(needle));
}

/* -------------------------------------------------------------- one topic */

function TopicRow({ t, channelId, onChanged }: { t: InvestigationTopic; channelId: string; onChanged: () => void }) {
  const toast = useToast();
  const [open, setOpen] = useState<null | "evidence" | "events">(null);
  const live = LIVE_STATES.has(t.status);
  const again = t.interest_id
    ? async () => {
        const res = await channelApi.researchBatch(channelId, { interest_ids: [t.interest_id!], again: true });
        const r = res.runs[0];
        toast(r?.run_id && !r.duplicate ? `Researching ${t.label} again` : r?.reason || "Nothing new was started", r?.run_id && !r.duplicate ? "success" : undefined);
        onChanged();
      }
    : undefined;
  const toggle = (what: "evidence" | "events") => setOpen((v) => (v === what ? null : what));
  // A stored "done" with nothing useful is attention, not a green success badge
  // (Agent H: investigation card already remaps; the topic row must match).
  const emptyFinished =
    !live
    && !t.ideas
    && (t.no_new
      || t.outcome === "NO_QUALIFIED_OPPORTUNITY"
      || t.outcome === "PROVIDER_UNAVAILABLE"
      || t.outcome === "BUDGET_EXHAUSTED"
      || t.status === "partially_completed"
      || t.status === "budget_exhausted");
  const reused = !live && (t.evidence_reused ?? 0) > 0;
  const badgeTone = emptyFinished ? "needs" : reused ? "needs" : runTone(t.status);
  const badgeLabel = reused
    ? (t.ideas ? "Reused evidence" : "Reused, no new ideas")
    : emptyFinished
      ? outcomeLabel(t.outcome) || (t.status === "budget_exhausted" ? runLabel(t.status) : "No new ideas")
      : runLabel(t.status);
  return (
    <li className="flex flex-col gap-1.5 py-2.5 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-2">
        <span className="min-w-0 flex-1 truncate text-sm font-medium">{t.label}</span>
        <Badge tone={badgeTone}>{badgeLabel}</Badge>
      </div>
      <Facts
        parts={[
          live && t.stage ? t.stage : null,
          !live && t.outcome ? outcomeLabel(t.outcome) : null,
          t.evidence != null ? `${t.evidence} evidence` : null,
          t.evidence_reused ? `${t.evidence_reused} reused` : null,
          t.ideas
            ? `${t.ideas} idea${t.ideas === 1 ? "" : "s"}`
            : !live && (t.no_new || t.outcome === "NO_QUALIFIED_OPPORTUNITY")
              ? "no qualified ideas"
              : null,
          t.attempts.length > 1 ? `${t.attempts.length} attempts` : null,
          ago(t.finished_at || t.created_at),
        ]}
      />
      {t.error && t.status === "failed" ? <p className="break-words text-xs text-danger">{t.error}</p> : null}
      {live && t.detail ? <p className="text-xs text-muted">{t.detail}</p> : null}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <RunControls runId={t.run_id} status={t.status} label={t.label} onChanged={onChanged} onAgain={again} />
        <button type="button" aria-expanded={open === "evidence"} onClick={() => toggle("evidence")} className="text-xs text-muted hover:text-text">
          {open === "evidence" ? "Hide evidence" : "Evidence"}
        </button>
        <button type="button" aria-expanded={open === "events"} onClick={() => toggle("events")} className="text-xs text-muted hover:text-text">
          {open === "events" ? "Hide events" : "Events"}
        </button>
      </div>
      {open === "evidence" ? (
        <div className="rounded-md bg-surface-2/60 px-3 py-2">
          {t.sources ? <SourcesSummary sources={t.sources} /> : <p className="text-xs text-muted">This run recorded no source details.</p>}
          {t.attempts.length > 1 ? (
            <ul className="mt-2 flex flex-col gap-0.5 border-t border-border pt-2 text-[11px] text-muted">
              {t.attempts.map((a, n) => (
                <li key={a.run_id}>
                  Attempt {t.attempts.length - n}: {runLabel(a.status)} · {ago(a.created_at)}
                  {a.error ? ` · ${a.error}` : ""}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
      {open === "events" ? (
        <div className="rounded-md bg-surface-2/60 px-3 py-2">
          <RunEventTimeline runId={t.run_id} executing={live} />
          <p className="text-[11px] text-muted">The latest recorded events of this run. Older runs may have none.</p>
        </div>
      ) : null}
    </li>
  );
}

/* ------------------------------------------------------- one investigation */

function InvestigationCard({
  g,
  channelId,
  open,
  onToggle,
  onChanged,
  onOpenReport,
}: {
  g: Investigation;
  channelId: string;
  open: boolean;
  onToggle: () => void;
  onChanged: () => void;
  onOpenReport: () => void;
}) {
  const meta = STATE_META[g.state];
  const c = g.counts;
  const bodyId = `inv-${g.id.replace(/[^a-z0-9]/gi, "")}`;
  return (
    <li className="rounded-md bg-surface ring-surface">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={bodyId}
        onClick={onToggle}
        className="flex w-full flex-col gap-1.5 px-4 py-3 text-left transition hover:bg-surface-2/50"
      >
        <span className="flex w-full flex-wrap items-center gap-2">
          <span className="rounded-sm bg-surface-2 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.12em] text-muted">
            {KIND_LABEL[g.kind]}
          </span>
          <span className="min-w-0 flex-1 truncate text-sm font-semibold">{g.label}</span>
          <Badge tone={meta.tone}>{meta.label}</Badge>
          <span aria-hidden className={`text-muted transition ${open ? "rotate-90" : ""}`}>›</span>
        </span>
        <Facts
          parts={[
            c.topics ? `${c.topics} topic${c.topics === 1 ? "" : "s"}` : g.kind === "daily" ? "no new topic runs" : null,
            c.running ? `${c.running} running` : null,
            c.failed ? <span className="text-danger">{c.failed} failed</span> : null,
            `${c.ideas} idea${c.ideas === 1 ? "" : "s"}`,
            c.evidence != null ? `${c.evidence} evidence` : null,
            g.picked != null ? `${g.picked} picked` : null,
            g.reused ? `${g.reused} reused from earlier today` : null,
            c.retries ? `${c.retries} retr${c.retries === 1 ? "y" : "ies"}` : null,
            ago(g.finished_at || g.created_at),
          ]}
        />
      </button>
      {open ? (
        <div id={bodyId} className="flex flex-col gap-2 border-t border-border px-4 py-3">
          {g.kind === "daily" ? (
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
              <span>
                Pipeline {runLabel(g.daily_state || g.state)}
                {g.daily_stage && LIVE_STATES.has(g.daily_state || "") ? ` · ${g.daily_stage}` : ""}
              </span>
              <button type="button" className="text-accent hover:underline" onClick={onOpenReport}>
                Open the report
              </button>
            </div>
          ) : null}
          {g.error ? <p className="text-xs text-danger">{g.error}</p> : null}
          {g.topics.length ? (
            <ul className="flex flex-col divide-y divide-border">
              {g.topics.map((t) => (
                <TopicRow key={t.run_id} t={t} channelId={channelId} onChanged={onChanged} />
              ))}
            </ul>
          ) : (
            <p className="text-xs text-muted">No topic run of its own: every topic was skipped or reused.</p>
          )}
        </div>
      ) : null}
    </li>
  );
}

/* ---------------------------------------------------- precise single topic */

function PreciseResearch({ channelId, onStarted }: { channelId: string; onStarted: () => void }) {
  const toast = useToast();
  const [items, setItems] = useState<Interest[] | null>(null);
  const [topic, setTopic] = useState("");
  const [focus, setFocus] = useState("");
  const [again, setAgain] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    channelApi
      .interests(channelId)
      .then((r) => {
        const active = (r.items || []).filter((i) => i.status === "active");
        setItems(active);
        setTopic((t) => t || active[0]?.id || "");
      })
      .catch(() => setItems([]));
  }, [channelId]);

  async function start(e: React.FormEvent) {
    e.preventDefault();
    if (!topic) return;
    setBusy(true);
    setNote(null);
    try {
      const res = await channelApi.researchBatch(channelId, { interest_ids: [topic], again });
      const r = res.runs[0];
      if (!r?.run_id) {
        setNote(r?.reason ? `Not started: ${r.reason}` : "Not started.");
      } else if (r.duplicate) {
        setNote(
          `${r.reason && /today/.test(r.reason) ? "Already researched today — tick “Even if researched today” for a new pass." : "Already being researched."}`,
        );
      } else {
        if (focus.trim()) {
          try {
            await workspaceApi.instruct(r.run_id, focus.trim());
          } catch (err) {
            toast(errorText(err, "The focus could not be added"), "danger");
          }
        }
        toast(res.waiting_for_worker ? "Queued — waiting for your computer" : "Research started", "success");
        setFocus("");
        onStarted();
      }
    } catch (err) {
      setNote(errorText(err, "Could not start research"));
    } finally {
      setBusy(false);
    }
  }

  if (items !== null && items.length === 0) {
    return <Quiet>Add a topic on the Topics tab to research it here.</Quiet>;
  }
  return (
    <form onSubmit={start} className="flex flex-col gap-2">
      <div className="grid gap-2 md:grid-cols-[minmax(0,14rem)_minmax(0,1fr)_auto]">
        {items === null ? (
          <Skeleton className="h-10" />
        ) : (
          <Select aria-label="Topic to research" value={topic} onChange={(e) => setTopic(e.target.value)}>
            {items.map((i) => (
              <option key={i.id} value={i.id}>
                {i.label}
              </option>
            ))}
          </Select>
        )}
        <Input
          aria-label="Focus for this run (optional)"
          placeholder="Focus (optional), e.g. “only 2026 data, compare with 2008”"
          value={focus}
          maxLength={400}
          onChange={(e) => setFocus(e.target.value)}
        />
        <Button type="submit" size="sm" disabled={busy || !topic}>
          {busy ? "Starting…" : "Research this topic"}
        </Button>
      </div>
      <label className="flex items-center gap-2 text-xs text-muted">
        <input type="checkbox" className="h-3.5 w-3.5 accent-[var(--accent)]" checked={again} onChange={(e) => setAgain(e.target.checked)} />
        Even if researched today (a new pass)
      </label>
      {note ? (
        <p className="text-xs text-needs" role="status">
          {note}
        </p>
      ) : null}
    </form>
  );
}

/* --------------------------------------------------------------- the tab */

/**
 * Research organised by investigation — a daily discovery, topics started
 * together, or one topic — each with its topic runs (retries folded in),
 * expandable evidence and events. Paged; never one endless list of runs.
 */
export function ChannelResearchTab({
  channelId,
  data,
  reload,
  daily,
  dailyOpen,
  onDailyOpen,
}: {
  channelId: string;
  data: Workspace | null;
  reload: (fresh?: boolean) => Promise<void>;
  /** The daily discovery panel (report, settings): shown on demand. */
  daily: ReactNode;
  dailyOpen: boolean;
  onDailyOpen: (open: boolean) => void;
}) {
  // Default to live work so finished runs do not bury what is queued/running.
  const [filter, setFilter] = useState<Filter>("running");
  const [q, setQ] = useState("");
  const [shown, setShown] = useState(PAGE);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const all = useMemo(() => data?.investigations ?? [], [data]);
  const list = useMemo(() => all.filter((g) => matches(g, filter, q.trim())), [all, filter, q]);
  const counts = useMemo(
    () => ({
      running: all.filter((g) => g.state === "running").length,
      attention: all.filter((g) => g.state === "failed" || g.state === "partial").length,
      done: all.filter((g) => g.state === "done").length,
    }),
    [all],
  );

  // Running investigations start expanded.
  useEffect(() => {
    const live = all.filter((g) => g.state === "running").map((g) => g.id);
    if (live.length) setOpen((prev) => new Set([...prev, ...live]));
  }, [all]);

  const toggle = (id: string) =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const changed = () => void reload(true);

  return (
    <div className="flex flex-col gap-4">
      <Panel eyebrow="Precise research" title="Research one topic">
        <PreciseResearch channelId={channelId} onStarted={changed} />
      </Panel>

      <Panel
        eyebrow="Daily"
        title="Daily discovery"
        action={
          <Button size="sm" variant="ghost" aria-expanded={dailyOpen} onClick={() => onDailyOpen(!dailyOpen)}>
            {dailyOpen ? "Hide report and schedule" : "Report and schedule"}
          </Button>
        }
      >
        {dailyOpen ? daily : <Quiet>Each day the channel picks its best opportunities from its topics. Open the report for picks, verdicts and the schedule.</Quiet>}
      </Panel>

      <section className="flex flex-col gap-3" aria-labelledby="investigations-title">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="investigations-title" className="text-base font-semibold">
            Investigations <span className="font-mono text-xs font-normal text-muted">{all.length}</span>
          </h2>
          <Input
            aria-label="Search topics"
            placeholder="Search topics"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setShown(PAGE);
            }}
            className="!w-56 !py-1.5 !text-xs"
          />
        </div>
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Investigation filter">
          {FILTERS.map((f) => (
            <Chip
              key={f.id}
              selected={filter === f.id}
              onClick={() => {
                setFilter(f.id);
                setShown(PAGE);
              }}
            >
              {f.label}
              {f.id === "running" && counts.running ? ` (${counts.running})` : ""}
              {f.id === "attention" && counts.attention ? ` (${counts.attention})` : ""}
            </Chip>
          ))}
        </div>
        {!data ? (
          <Skeleton className="h-40" />
        ) : list.length === 0 ? (
          <Quiet>
            {all.length === 0
              ? "No research has run for this channel yet."
              : filter === "running"
                ? counts.done || counts.attention
                  ? (
                    <>
                      Nothing is running or queued.{" "}
                      {counts.attention ? (
                        <button type="button" className="text-accent underline underline-offset-2" onClick={() => setFilter("attention")}>
                          {counts.attention} need attention
                        </button>
                      ) : null}
                      {counts.attention && counts.done ? " · " : null}
                      {counts.done ? (
                        <button type="button" className="text-accent underline underline-offset-2" onClick={() => setFilter("done")}>
                          {counts.done} done
                        </button>
                      ) : null}
                      .
                    </>
                  )
                  : "Nothing is running or queued."
                : "Nothing matches this filter."}
          </Quiet>
        ) : (
          <>
            <ul className="flex flex-col gap-2">
              {list.slice(0, shown).map((g) => (
                <InvestigationCard
                  key={g.id}
                  g={g}
                  channelId={channelId}
                  open={open.has(g.id)}
                  onToggle={() => toggle(g.id)}
                  onChanged={changed}
                  onOpenReport={() => onDailyOpen(true)}
                />
              ))}
            </ul>
            <div className="flex items-center gap-3">
              {list.length > shown ? (
                <Button size="sm" variant="outline" onClick={() => setShown((n) => n + PAGE)}>
                  Show {Math.min(PAGE, list.length - shown)} more
                </Button>
              ) : null}
              <span className="text-xs text-muted">
                Showing {Math.min(shown, list.length)} of {list.length}
                {list.length !== all.length ? ` (${all.length} in all)` : ""}. The last 80 runs are grouped here;{" "}
                <Link href={`/research?channel=${channelId}`} className="text-accent underline underline-offset-2">
                  all ideas
                </Link>
                .
              </span>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
