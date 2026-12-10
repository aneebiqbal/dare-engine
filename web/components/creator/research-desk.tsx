"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { channelApi, errorText, type Interest } from "@/lib/channel-api";
import { dashboardApi, humanize, relativeTime, type DashboardChannel } from "@/lib/dashboard-api";
import {
  errorMessage,
  researchApi,
  type ChannelResearchRun,
  type IdeaSummary,
  type ResearchSource,
} from "@/lib/research-api";
import { isActiveRun, runOutcome, runSourcesOf, runStageLabel, scriptFailuresOf } from "@/lib/research-live";
import { Button, Mark, Skeleton, Status, Textarea, useToast, type StatusKind } from "@/components/ui";
import { Block, Go, Ledger, LedgerRow, PageHead, Split, Unavailable } from "@/components/dash/kit";
import { InlineError, RunEventTimeline } from "@/components/dashboard-sections";
import { ChannelSwitch, useChannelChoice } from "./idea-parts";

/**
 * The research laboratory: describe a direction in plain language, approve the
 * plan, then watch real evidence arrive while the run executes.
 *
 * Everything here calls routes that already exist. The natural-language
 * composer becomes a real channel interest (`POST /me/channels/{id}/interests`)
 * and then a real run (`POST …/research/batch`), so the direction is stored,
 * reusable and visible on the channel page like any other topic.
 */

type Mode = "quick" | "daily" | "deep";

const MODES: { id: Mode; label: string; delivers: string; effort: string }[] = [
  {
    id: "quick",
    label: "Quick scan",
    delivers: "Evidence and angles only. No ideas are saved, so nothing has to be reviewed.",
    effort: "Fastest look. One pass over the sources.",
  },
  {
    id: "daily",
    label: "Standard pass",
    delivers: "Researched ideas, each with a complete script to read.",
    effort: "The usual pass. Minutes on your computer, not seconds.",
  },
  {
    id: "deep",
    label: "Deep dive",
    delivers: "More sources and more passes per topic, then ideas with scripts.",
    effort: "Slowest and most thorough. Runs while the mode admits it.",
  },
];

const RUN_KIND: Record<string, StatusKind> = {
  running: "running",
  waiting: "queued",
  waiting_for_worker: "queued",
  pending: "queued",
  queued: "queued",
  paused: "paused",
  done: "done",
  completed: "done",
  partially_completed: "experimental",
  budget_exhausted: "preview",
  interrupted: "failed",
  failed: "failed",
  cancelled: "paused",
  canceled: "paused",
};
const RESUMABLE = new Set(["paused", "failed", "interrupted", "budget_exhausted", "cancelled", "canceled"]);

const words = (s: string | null | undefined) => (s ?? "").replace(/_/g, " ").trim();
const runId = (r: ChannelResearchRun) => r.id ?? r.run_id ?? "";
const short = (s: string, n = 60) => (s.length > n ? `${s.slice(0, n - 1).trimEnd()}…` : s);

function duration(run: ChannelResearchRun): string | null {
  const a = run.created_at ? Date.parse(run.created_at) : NaN;
  const b = run.finished_at ? Date.parse(run.finished_at) : Date.now();
  if (Number.isNaN(a)) return null;
  const s = Math.max(0, Math.round((b - a) / 1000));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.round(s / 60)}m`;
  return `${(s / 3600).toFixed(1)}h`;
}

/** One source a run actually used, skipped or failed, in words. */
function SourceHealth({ run }: { run: ChannelResearchRun }) {
  const sources = runSourcesOf(run as unknown as Record<string, unknown>);
  if (!sources) {
    return <p className="text-[0.8125rem] leading-[1.5] text-muted">This run did not record per-source bookkeeping.</p>;
  }
  const skipped = sources.skipped.filter((s) => s.source !== "script");
  return (
    <div className="flex flex-col gap-2">
      <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">
        {sources.requests != null ? `${sources.requests} requests` : "requests —"} ·{" "}
        {sources.evidence != null ? `${sources.evidence} pieces of evidence` : "evidence —"}
        {sources.queried?.length ? ` · ${sources.queried.length} source${sources.queried.length === 1 ? "" : "s"} answered` : ""}
      </p>
      {sources.selected.length > 0 ? (
        <ul className="flex flex-wrap gap-1.5">
          {sources.selected.map((s) => (
            <li key={s} className="rounded-full border border-border px-2 py-1 font-mono text-[10px] uppercase tracking-[0.08em] text-muted">
              {humanize(s)}
            </li>
          ))}
        </ul>
      ) : null}
      {skipped.length > 0 ? (
        <ul className="flex flex-col gap-1">
          {skipped.slice(0, 4).map((s) => (
            <li key={s.source} className="text-[0.8125rem] leading-[1.5] text-muted">
              <span className="text-text">{humanize(s.source)}</span>
              {s.reason ? ` — ${s.reason}` : ""}
            </li>
          ))}
        </ul>
      ) : null}
      {sources.missing_credentials.length > 0 ? (
        <p className="text-[0.8125rem] leading-[1.5] text-needs">
          Needs a key: {sources.missing_credentials.map(humanize).join(", ")}.
        </p>
      ) : null}
    </div>
  );
}

/** The live run's own view: stage, evidence so far, and the ideas appearing. */
function LiveRun({
  run,
  ideas,
  onChanged,
}: {
  run: ChannelResearchRun;
  ideas: IdeaSummary[];
  onChanged: () => void;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const [open, setOpen] = useState(true);
  const id = runId(run);
  const live = isActiveRun(run.status);
  const mine = ideas.filter((i) => i.run_id === id || (live && i.is_new));
  const failures = scriptFailuresOf(run as unknown as Record<string, unknown>);

  async function act(name: "pause" | "cancel" | "resume") {
    setBusy(name);
    try {
      if (name === "pause") await channelApi.pauseRun(id);
      else if (name === "cancel") await channelApi.cancelRun(id);
      else await channelApi.resumeRun(id);
      toast(
        name === "pause" ? "Pausing at the next safe point" : name === "cancel" ? "Stopping" : "Resuming from its last checkpoint",
        "success",
      );
      onChanged();
    } catch (e) {
      toast(errorText(e, `Could not ${name} the run`), "danger");
    } finally {
      setBusy(null);
    }
  }

  return (
    <li className="flex flex-col gap-4 border-y border-border py-5 animate-pop">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Status kind={RUN_KIND[run.status] ?? "queued"}>{words(run.status)}</Status>
        <div className="min-w-[12rem] flex-1">
          <p className="text-[0.9375rem] font-medium leading-snug">{run.interest_label || "Every active topic"}</p>
          <p className="text-[0.8125rem] leading-[1.5] text-muted">
            {live ? runStageLabel(run.stage) || words(run.stage) || run.detail || "Working" : runOutcome(run).text}
            {run.created_at ? ` · started ${relativeTime(run.created_at)}` : ""}
            {duration(run) ? ` · ran ${duration(run)}` : ""}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {live ? (
            <>
              <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => void act("pause")}>
                Pause
              </Button>
              <Button size="sm" variant="danger" disabled={busy !== null} onClick={() => void act("cancel")}>
                Stop
              </Button>
            </>
          ) : RESUMABLE.has(run.status) ? (
            <Button size="sm" variant="secondary" disabled={busy !== null} onClick={() => void act("resume")}>
              Resume
            </Button>
          ) : null}
          <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
            {open ? "Hide" : "Watch"}
          </Button>
        </div>
      </div>

      {open ? (
        <div className="flex flex-col gap-4 pl-1">
          <SourceHealth run={run} />
          {mine.length > 0 ? (
            <section className="flex flex-col gap-2">
              <span className="folio">Emerging ideas</span>
              <Ledger>
                {mine.slice(0, 4).map((i) => (
                  <LedgerRow
                    key={i.id}
                    href={`/research/ideas/${i.id}`}
                    title={i.title}
                    detail={[i.recommended ? "passed the critic" : "exploratory", relativeTime(i.created_at)].filter(Boolean).join(" · ")}
                  />
                ))}
              </Ledger>
            </section>
          ) : null}
          {failures.length > 0 ? (
            <p className="text-[0.8125rem] leading-[1.5] text-danger">{failures.join(" · ")}</p>
          ) : null}
          {id ? (
            <div className="rounded-[14px] border border-border bg-surface p-4">
              <RunEventTimeline runId={id} executing={live} />
            </div>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

/* --------------------------------------------------------------- evidence map */

/**
 * The provenance of one run as a small map: the direction in the middle, the
 * sources it read on the left, the ideas it produced on the right. Nodes are
 * real records; clicking one names it below.
 */
function EvidenceMap({
  run,
  ideas,
  sources,
}: {
  run: ChannelResearchRun;
  ideas: IdeaSummary[];
  sources: ReturnType<typeof runSourcesOf>;
}) {
  const [picked, setPicked] = useState<string | null>(null);
  const left = (sources?.selected ?? []).slice(0, 4);
  const right = ideas.slice(0, 4);
  if (!left.length && !right.length) return null;

  const W = 520;
  const H = 150;
  const cx = W / 2;
  const cy = H / 2;
  const node = (x: number, y: number, key: string, label: string, tone: string) => (
    <g key={key} transform={`translate(${x} ${y})`}>
      <circle
        r="4"
        fill={tone}
        className="cursor-pointer"
        onClick={() => setPicked(key)}
        role="button"
        aria-label={label}
      />
      <text
        x="0"
        y="-9"
        textAnchor="middle"
        fontSize="9"
        fontFamily="var(--font-geist-mono), monospace"
        fill={picked === key ? "var(--text)" : "var(--muted)"}
      >
        {short(label, 18)}
      </text>
    </g>
  );

  return (
    <div className="flex flex-col gap-2">
      <span className="folio">Evidence map</span>
      <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="img" aria-label="Sources and ideas connected to this run">
        {/* centre: the direction */}
        <circle cx={cx} cy={cy} r="26" fill="none" stroke="var(--border)" strokeWidth="1" />
        <text
          x={cx}
          y={cy + 3}
          textAnchor="middle"
          fontSize="9"
          fontFamily="var(--font-geist-mono), monospace"
          fill="var(--text)"
        >
          {short(run.interest_label || "direction", 14)}
        </text>
        {left.map((s, i) => {
          const y = 24 + i * 38;
          return (
            <g key={`l-${s}`}>
              <line x1={cx - 26} y1={cy} x2={64} y2={y} stroke="var(--border)" strokeWidth="1" strokeDasharray="2 4" />
              {node(56, y, `s:${s}`, humanize(s), "var(--hi)")}
            </g>
          );
        })}
        {right.map((i, k) => {
          const y = 24 + k * 38;
          return (
            <g key={`r-${i.id}`}>
              <line x1={cx + 26} y1={cy} x2={W - 64} y2={y} stroke="var(--border)" strokeWidth="1" strokeDasharray="2 4" />
              <Link href={`/research/ideas/${i.id}`}>
                {node(W - 56, y, `i:${i.id}`, short(i.title, 18), "var(--lavender)")}
              </Link>
            </g>
          );
        })}
      </svg>
      <p className="text-[0.8125rem] leading-[1.5] text-muted">
        {picked
          ? picked.startsWith("s:")
            ? `Source: ${humanize(picked.slice(2))}. Every idea keeps its links to the evidence behind it.`
            : `Idea: ${ideas.find((i) => `i:${i.id}` === picked)?.title ?? ""}. Open it to read the evidence.`
          : "Dashed lines are provenance: what the run read, and what it wrote."}
      </p>
    </div>
  );
}

/* ------------------------------------------------------------------- desk */

export function ResearchDesk({ initialChannel = "" }: { initialChannel?: string }) {
  const toast = useToast();
  const [channels, setChannels] = useState<DashboardChannel[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [channelId, choose] = useChannelChoice(channels ?? [], channels?.[0]?.id ?? null);
  const [interests, setInterests] = useState<Interest[] | null>(null);
  const [runs, setRuns] = useState<ChannelResearchRun[] | null>(null);
  const [runsError, setRunsError] = useState<string | null>(null);
  const [sources, setSources] = useState<ResearchSource[] | null>(null);
  const [ideas, setIdeas] = useState<IdeaSummary[]>([]);

  const [direction, setDirection] = useState("");
  const [mode, setMode] = useState<Mode>("daily");
  const [scope, setScope] = useState<"direction" | "all">("direction");
  const [starting, setStarting] = useState(false);
  const [paired, setPaired] = useState<boolean | null>(null);
  const [compare, setCompare] = useState<string[]>([]);
  const [mapFor, setMapFor] = useState<string | null>(null);
  const request = useRef(0);

  const loadChannels = useCallback(() => {
    dashboardApi
      .dashboard()
      .then((d) => {
        setChannels(d.channels);
        setPaired(d.worker?.paired ?? null);
        setLoadError(null);
      })
      .catch((e) => setLoadError(errorMessage(e, "Could not load your channels")));
  }, []);

  useEffect(() => {
    loadChannels();
    researchApi
      .sources()
      .then((r) => setSources(r.sources))
      .catch(() => setSources([]));
  }, [loadChannels]);

  // A link from a channel opens on that channel.
  const linked = useRef(false);
  useEffect(() => {
    if (linked.current || !channels?.length) return;
    linked.current = true;
    if (initialChannel && channels.some((c) => c.id === initialChannel)) choose(initialChannel);
  }, [channels, initialChannel, choose]);

  const loadRuns = useCallback(async () => {
    if (!channelId) return;
    const mine = ++request.current;
    try {
      const [runRes, feed] = await Promise.all([
        researchApi.channelRuns(channelId),
        researchApi.feed({ channelId, filter: "latest", limit: 30 }).catch(() => null),
      ]);
      if (mine !== request.current) return;
      setRuns(runRes.runs ?? []);
      setIdeas(feed?.items ?? []);
      setRunsError(null);
    } catch (e) {
      if (mine !== request.current) return;
      setRunsError(errorMessage(e, "Could not load research runs"));
    }
  }, [channelId]);

  const resumeRun = useCallback(
    async (id: string) => {
      try {
        await channelApi.resumeRun(id);
        toast("Resuming from its last checkpoint", "success");
        await loadRuns();
      } catch (e) {
        toast(errorText(e, "Could not resume that run"), "danger");
      }
    },
    [loadRuns, toast],
  );

  useEffect(() => {
    setInterests(null);
    setRuns(null);
    setDirection("");
    setScope("direction");
    if (!channelId) return;
    let live = true;
    channelApi
      .interests(channelId)
      .then((r) => live && setInterests((r.items ?? []).filter((i) => i.status === "active")))
      .catch(() => live && setInterests([]));
    void loadRuns();
    return () => {
      live = false;
    };
  }, [channelId, loadRuns]);

  const live = useMemo(() => (runs ?? []).filter((r) => isActiveRun(r.status)), [runs]);
  useEffect(() => {
    if (live.length === 0) return;
    const t = setInterval(() => void loadRuns(), 5000);
    return () => clearInterval(t);
  }, [live.length, loadRuns]);

  const channel = channels?.find((c) => c.id === channelId) ?? null;
  const chosen = MODES.find((m) => m.id === mode) ?? MODES[1];
  const available = (sources ?? []).filter((s) => s.status === "available");

  async function start() {
    if (!channelId) return;
    setStarting(true);
    try {
      let interestId: string | null = null;
      if (scope === "direction" && direction.trim()) {
        const text = direction.trim();
        // `POST …/interests` answers with the channel's whole interest list, so
        // the new row is matched by the question we just wrote — never by index.
        await channelApi.addInterests(channelId, [{ label: short(text), question: text }]);
        const after = await channelApi.interests(channelId);
        const found = (after.items ?? []).find((i) => i.question === text) ?? null;
        interestId = found?.id ?? null;
        if (!interestId) throw new Error("The direction was saved, but the topic could not be found to research.");
        setInterests((after.items ?? []).filter((i) => i.status === "active"));
      }
      const res =
        scope === "all" || !interestId
          ? await channelApi.researchBatch(channelId, { all: true, mode })
          : await channelApi.researchBatch(channelId, { interest_ids: [interestId], mode });
      const started = res.runs.filter((r) => r.run_id && !r.duplicate).length;
      const already = res.runs.filter((r) => r.duplicate).length;
      toast(
        res.waiting_for_worker
          ? `Queued for ${channel?.name ?? "this channel"}. It starts when your computer is online.`
          : started
            ? `Research started on ${started} topic${started === 1 ? "" : "s"}`
            : already
              ? "Those topics are already being researched"
              : res.runs[0]?.reason || "Nothing was started",
        started ? "success" : undefined,
      );
      setDirection("");
      await loadRuns();
    } catch (e) {
      toast(errorText(e, "Could not start research"), "danger");
    } finally {
      setStarting(false);
    }
  }

  const toggleCompare = (id: string) =>
    setCompare((prev) => (prev.includes(id) ? prev.filter((p) => p !== id) : prev.length >= 2 ? [prev[1], id] : [...prev, id]));
  const compared = compare.map((id) => (runs ?? []).find((r) => runId(r) === id)).filter((r): r is ChannelResearchRun => !!r);

  const composer = (
    <Block
      index="01 · Composer"
      title="What should the Brain look into?"
      aside={<span>{channel ? channel.name : "No channel"}</span>}
    >
      <form
        className="flex flex-col gap-5"
        onSubmit={(e) => {
          e.preventDefault();
          void start();
        }}
      >
        <label htmlFor="research-direction" className="sr-only">
          Describe a research direction
        </label>
        <Textarea
          id="research-direction"
          rows={3}
          value={direction}
          maxLength={400}
          onChange={(e) => setDirection(e.target.value)}
          placeholder="e.g. What small robots are actually helping people at home, and what do owners complain about?"
        />

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="flex flex-col gap-2">
            <span className="folio">Depth · deliverable</span>
            <div role="radiogroup" aria-label="Research depth" className="flex flex-col divide-y divide-border border-y border-border">
              {MODES.map((m) => (
                <label key={m.id} className="flex min-h-[3.25rem] cursor-pointer items-start gap-3 py-3">
                  <input
                    type="radio"
                    name="depth"
                    className="mt-1 h-4 w-4 shrink-0 accent-[var(--text)]"
                    checked={mode === m.id}
                    onChange={() => setMode(m.id)}
                  />
                  <span className="flex flex-col gap-0.5">
                    <span className="text-[0.9375rem] font-medium leading-snug">{m.label}</span>
                    <span className="text-[0.8125rem] leading-[1.5] text-muted">{m.delivers}</span>
                  </span>
                </label>
              ))}
            </div>
          </div>

          <div className="flex flex-col gap-2">
            <span className="folio">Scope</span>
            <div role="radiogroup" aria-label="Research scope" className="flex flex-col divide-y divide-border border-y border-border">
              <label className="flex min-h-[3.25rem] cursor-pointer items-start gap-3 py-3">
                <input
                  type="radio"
                  name="scope"
                  className="mt-1 h-4 w-4 shrink-0 accent-[var(--text)]"
                  checked={scope === "direction"}
                  onChange={() => setScope("direction")}
                />
                <span className="flex flex-col gap-0.5">
                  <span className="text-[0.9375rem] font-medium leading-snug">This direction only</span>
                  <span className="text-[0.8125rem] leading-[1.5] text-muted">Saves the sentence above as a topic and researches it.</span>
                </span>
              </label>
              <label className="flex min-h-[3.25rem] cursor-pointer items-start gap-3 py-3">
                <input
                  type="radio"
                  name="scope"
                  className="mt-1 h-4 w-4 shrink-0 accent-[var(--text)]"
                  checked={scope === "all"}
                  onChange={() => setScope("all")}
                />
                <span className="flex flex-col gap-0.5">
                  <span className="text-[0.9375rem] font-medium leading-snug">Every active topic</span>
                  <span className="text-[0.8125rem] leading-[1.5] text-muted">
                    {interests?.length ?? 0} active topics, one after another.
                  </span>
                </span>
              </label>
            </div>
            <p className="text-[0.8125rem] leading-[1.5] text-muted">{chosen.effort}</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-5">
          <p className="max-w-[52ch] text-[0.8125rem] leading-[1.5] text-muted">
            Plan: save “{short(direction.trim() || "the direction you typed", 48)}” as a topic, then one {chosen.label.toLowerCase()}{" "}
            {scope === "all" ? "across every active topic" : ""} reading {available.length} configured source
            {available.length === 1 ? "" : "s"}. Nothing leaves this machine except search queries.
          </p>
          <Button type="submit" size="lg" disabled={starting || (scope === "direction" && !direction.trim())}>
            {starting ? "Starting…" : scope === "all" ? "Start research" : "Save topic and research"}
          </Button>
        </div>
      </form>

      {paired === false ? (
        <p className="text-[0.8125rem] text-muted">
          Your computer is not connected, so research queues until it is.{" "}
          <Link
            href="/settings/devices"
            className="inline-flex min-h-[2.75rem] items-center -my-3 px-1 text-text underline underline-offset-4"
          >
            Connect it
          </Link>
        </p>
      ) : null}
    </Block>
  );

  const lab = (
    <Block
      index="02 · In the lab"
      title={live.length ? `${live.length} run${live.length === 1 ? "" : "s"} in flight` : "Nothing is researching"}
      aside={live.length ? <Status kind="running">Live</Status> : null}
    >
      {runsError ? (
        <InlineError message={runsError} onRetry={() => void loadRuns()} />
      ) : runs === null ? (
        <Skeleton className="h-32" />
      ) : live.length > 0 ? (
        <ul className="flex flex-col">
          {live.map((r) => (
            <LiveRun key={runId(r) || r.created_at || "run"} run={r} ideas={ideas} onChanged={() => void loadRuns()} />
          ))}
        </ul>
      ) : (
        <div className="flex flex-col gap-4">
          <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
            Start a direction above and this becomes the live bench: evidence as it is found, the sources that answered,
            the ones that could not, and the first ideas the moment they qualify.
          </p>
          <div>
            <Go href="/discover" variant="secondary">
              Find references first
            </Go>
          </div>
        </div>
      )}
    </Block>
  );

  const history = (
    <Block
      index="03 · History"
      title="What it has looked into"
      aside={
        <div className="flex items-center gap-2">
          {compare.length ? (
            <Button size="sm" variant="ghost" onClick={() => setCompare([])}>
              Clear
            </Button>
          ) : null}
          <span>{runs?.length ?? 0} runs</span>
        </div>
      }
    >
      {runs === null ? (
        <Skeleton className="h-24" />
      ) : runs.length === 0 ? (
        <Unavailable>No research has run for this channel yet.</Unavailable>
      ) : (
        <>
          <p className="-mt-2 text-[0.8125rem] text-muted">Select two runs to compare their evidence and outcome.</p>
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {runs.slice(0, 12).map((r) => {
              const id = runId(r);
              const out = runOutcome(r);
              const picked = compare.includes(id);
              return (
                <li key={id || r.created_at} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
                  <label className="flex min-h-[2.75rem] shrink-0 cursor-pointer items-center gap-2 whitespace-nowrap rounded-full border border-border px-3 text-[0.8125rem] text-muted hover:border-text hover:text-text">
                    <input
                      type="checkbox"
                      className="h-4 w-4 accent-[var(--text)]"
                      checked={picked}
                      onChange={() => toggleCompare(id)}
                    />
                    Compare
                  </label>
                  <div className="min-w-[12rem] flex-1">
                    <p className="text-[0.9375rem] font-medium leading-snug">{r.interest_label || "Every active topic"}</p>
                    <p className="text-[0.8125rem] leading-[1.5] text-muted">
                      <span className={out.tone === "success" ? "text-success" : out.tone === "danger" ? "text-danger" : undefined}>{out.text}</span>
                      {` · ${(r.ideas_count ?? 0)} idea${(r.ideas_count ?? 0) === 1 ? "" : "s"}`}
                      {r.result?.recovery_pending
                        ? ` · ${r.result.recovery_pending} held for recovery`
                        : ""}
                      {duration(r) ? ` · ${duration(r)}` : ""}
                      {r.created_at ? ` · ${relativeTime(r.created_at)}` : ""}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {RESUMABLE.has(r.status) ? (
                      <Button size="sm" variant="secondary" onClick={() => void resumeRun(id)}>
                        Resume
                      </Button>
                    ) : null}
                    <Button size="sm" variant="ghost" onClick={() => setMapFor((cur) => (cur === id ? null : id))}>
                      {mapFor === id ? "Hide map" : "Map"}
                    </Button>
                    {(r.ideas_count ?? 0) > 0 ? <Go href={`/ideas?channel=${channelId}`}>See ideas</Go> : null}
                  </div>
                </li>
              );
            })}
          </ul>

          {mapFor
            ? (() => {
                const run = runs.find((r) => runId(r) === mapFor);
                if (!run) return null;
                return (
                  <div className="pt-2 animate-entry">
                    <EvidenceMap
                      run={run}
                      ideas={ideas.filter((i) => i.run_id === mapFor)}
                      sources={runSourcesOf(run as unknown as Record<string, unknown>)}
                    />
                  </div>
                );
              })()
            : null}

          {compared.length === 2 ? (
            <div className="grid gap-x-6 gap-y-4 border-t border-border pt-5 sm:grid-cols-2 animate-entry">
              {compared.map((r) => {
                const src = runSourcesOf(r as unknown as Record<string, unknown>);
                return (
                  <div key={runId(r)} className="flex min-w-0 flex-col gap-2">
                    <p className="text-[0.9375rem] font-medium leading-snug">{r.interest_label || "Every active topic"}</p>
                    <p className="text-[0.8125rem] leading-[1.5] text-muted">{runOutcome(r).text}</p>
                    <dl className="flex flex-col gap-1 font-mono text-[10.5px] text-muted">
                      <div className="flex justify-between gap-3">
                        <dt>Ideas</dt>
                        <dd className="text-text">{r.ideas_count ?? 0}</dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt>Duration</dt>
                        <dd className="text-text">{duration(r) ?? "—"}</dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt>Requests</dt>
                        <dd className="text-text">{src?.requests ?? "—"}</dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt>Evidence</dt>
                        <dd className="text-text">{src?.evidence ?? "—"}</dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt>Sources skipped</dt>
                        <dd className="text-text">{src?.skipped.length ?? "—"}</dd>
                      </div>
                    </dl>
                  </div>
                );
              })}
            </div>
          ) : null}
        </>
      )}
    </Block>
  );

  const side = (
    <>
      <Block index="Where it looks" title="Sources" aside={<span>{available.length} ready</span>}>
        {sources === null ? (
          <Skeleton className="h-24" />
        ) : sources.length === 0 ? (
          <Unavailable>The source list could not be read.</Unavailable>
        ) : (
          <>
            <ul className="flex flex-col divide-y divide-border border-y border-border">
              {sources.slice(0, 8).map((s) => (
                <li key={s.id} className="flex items-start gap-3 py-2.5">
                  <span
                    aria-hidden
                    className={`mt-1 h-2 w-2 shrink-0 rounded-full ${s.status === "available" ? "bg-success" : "bg-border"}`}
                  />
                  <span className="min-w-0 flex-1">
                    <span className="block text-[0.8125rem] leading-snug">{s.label}</span>
                    {s.status !== "available" && s.reason ? (
                      <span className="block text-[0.8125rem] leading-[1.5] text-muted">{s.reason}</span>
                    ) : null}
                  </span>
                  <span className="shrink-0 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                    {s.status === "available" ? "ready" : words(s.status)}
                  </span>
                </li>
              ))}
            </ul>
            <p className="text-[0.8125rem] leading-[1.5] text-muted">
              The keyless sources answer with no commercial provider. When one is missing, the run says so instead of
              guessing — and the ideas keep the links to what was actually read.
            </p>
          </>
        )}
      </Block>

      <Block
        index="Directions"
        title="Active topics"
        aside={
          <Link
            href={`/channels/${channelId}#topics`}
            className="inline-flex min-h-[2.75rem] items-center -my-3 px-1 underline underline-offset-4"
          >
            Manage
          </Link>
        }
      >
        {interests === null ? (
          <Skeleton className="h-20" />
        ) : interests.length === 0 ? (
          <Unavailable>No active topics yet. Describe a direction above and it is saved here.</Unavailable>
        ) : (
          <Ledger label="Active topics">
            {interests.slice(0, 8).map((i) => (
              <LedgerRow
                key={i.id}
                title={i.label}
                detail={[i.question ? short(i.question, 70) : null, i.last_researched_at ? relativeTime(i.last_researched_at) : "Never researched"]
                  .filter(Boolean)
                  .join(" · ")}
              />
            ))}
          </Ledger>
        )}
      </Block>
    </>
  );

  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="Research"
        title={
          <>
            Describe the <Mark>direction</Mark>. Watch the evidence.
          </>
        }
        lede="One sentence becomes a real topic and a real run. Follow the sources, the findings and the first ideas as they arrive — on your computer, with the providers you enable."
        actions={channel ? <Go href={`/ideas?channel=${channel.id}`}>Ideas for {channel.name}</Go> : null}
      />

      {loadError ? <InlineError message={loadError} onRetry={loadChannels} /> : null}

      {!channels && !loadError ? (
        <div role="status" aria-busy="true" aria-label="Loading research" className="flex flex-col gap-3">
          <Skeleton className="h-12" />
          <Skeleton className="h-64" />
        </div>
      ) : channels && channels.length === 0 ? (
        <Block rule={false} title="Research needs a channel">
          <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
            The Brain researches for one channel at a time, so it knows the audience and what you have already covered.
          </p>
          <div>
            <Go href="/channels/new" variant="primary" size="lg">
              Create a channel
            </Go>
          </div>
        </Block>
      ) : channels && channelId ? (
        <>
          <ChannelSwitch channels={channels} value={channelId} onChange={(id) => id && choose(id)} />
          <Split main={composer} side={side} />
          {lab}
          {history}
        </>
      ) : null}
    </div>
  );
}
