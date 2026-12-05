"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { channelApi, errorText, type Interest } from "@/lib/channel-api";
import { dashboardApi, relativeTime, type DashboardChannel } from "@/lib/dashboard-api";
import { researchApi, errorMessage, type ChannelResearchRun, type ResearchSource } from "@/lib/research-api";
import { isActiveRun, runOutcome } from "@/lib/research-live";
import { Button, Mark, Skeleton, Status, useToast, type StatusKind } from "@/components/ui";
import { Block, Go, PageHead, Split, Unavailable } from "@/components/dash/kit";
import { InlineError, RunEventTimeline } from "@/components/dashboard-sections";
import { ChannelSwitch, useChannelChoice } from "./idea-parts";

/**
 * The research desk: choose what the Brain looks into, how deep, and follow
 * each run. Ideas live on /ideas; this page is about the looking.
 * Every control calls a route that already existed.
 */

type Mode = "quick" | "daily" | "deep";
const MODES: { id: Mode; label: string; what: string }[] = [
  { id: "quick", label: "Quick scan", what: "Evidence and angles only. No ideas are saved, so it is the fastest look." },
  { id: "daily", label: "Ideas with scripts", what: "The standard pass: researched ideas, each with a script to read." },
  { id: "deep", label: "Deep dive", what: "More sources and more passes per topic. Takes the longest." },
];

const RUN_KIND: Record<string, StatusKind> = {
  running: "running",
  waiting: "queued",
  paused: "paused",
  done: "done",
  failed: "failed",
  interrupted: "failed",
  budget_exhausted: "preview",
  cancelled: "paused",
  canceled: "paused",
};
const RESUMABLE = new Set(["paused", "failed", "interrupted", "budget_exhausted", "cancelled", "canceled"]);
const words = (s: string | null | undefined) => (s ?? "").replace(/_/g, " ").trim();
const runId = (r: ChannelResearchRun) => r.id ?? r.run_id ?? "";

function RunRow({ run, channelId, onChanged }: { run: ChannelResearchRun; channelId: string; onChanged: () => void }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const id = runId(run);
  const live = isActiveRun(run.status);
  const outcome = live ? null : runOutcome(run);
  const ideas = run.ideas_count ?? 0;

  async function act(name: "pause" | "cancel" | "resume") {
    if (name === "cancel" && !window.confirm("Stop this research run? What it has already saved is kept.")) return;
    setBusy(name);
    try {
      if (name === "pause") await channelApi.pauseRun(id);
      else if (name === "cancel") await channelApi.cancelRun(id);
      else await channelApi.resumeRun(id);
      toast(name === "pause" ? "Pausing at the next safe point" : name === "cancel" ? "Stopping" : "Resumed from its last checkpoint", "success");
      onChanged();
    } catch (e) {
      toast(errorText(e, `Could not ${name} the run`), "danger");
    } finally {
      setBusy(null);
    }
  }

  return (
    <li className="flex flex-col gap-3 py-4 animate-pop">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <Status kind={RUN_KIND[run.status] ?? "queued"}>{words(run.status)}</Status>
        <div className="flex min-w-[12rem] flex-1 flex-col gap-1">
          <span className="text-[0.9375rem] font-medium leading-snug">{run.interest_label || "Every active topic"}</span>
          <span className="text-[0.8125rem] leading-[1.5] text-muted">
            {live ? words(run.stage) || run.detail || "Working" : outcome?.text}
            {run.created_at ? ` · ${relativeTime(run.created_at) ?? ""}` : ""}
          </span>
        </div>
        <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
          {ideas} idea{ideas === 1 ? "" : "s"}
        </span>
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
          ) : ideas > 0 ? (
            <Go href={`/ideas?channel=${channelId}`}>See ideas</Go>
          ) : null}
          {id ? (
            <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
              {open ? "Hide steps" : live ? "Watch" : "Steps"}
            </Button>
          ) : null}
        </div>
      </div>
      {open && id ? (
        <div className="rounded-[14px] border border-border bg-surface p-4">
          <RunEventTimeline runId={id} executing={live} />
        </div>
      ) : null}
    </li>
  );
}

export function ResearchDesk({ initialChannel = "" }: { initialChannel?: string }) {
  const toast = useToast();
  const [channels, setChannels] = useState<DashboardChannel[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [channelId, choose] = useChannelChoice(channels ?? [], channels?.[0]?.id ?? null);
  const [interests, setInterests] = useState<Interest[] | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [mode, setMode] = useState<Mode>("daily");
  const [runs, setRuns] = useState<ChannelResearchRun[] | null>(null);
  const [runsError, setRunsError] = useState<string | null>(null);
  const [sources, setSources] = useState<ResearchSource[] | null>(null);
  const [starting, setStarting] = useState(false);
  const [paired, setPaired] = useState<boolean | null>(null);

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
    try {
      setRuns((await researchApi.channelRuns(channelId)).runs ?? []);
      setRunsError(null);
    } catch (e) {
      setRunsError(errorMessage(e, "Could not load research runs"));
    }
  }, [channelId]);

  useEffect(() => {
    setInterests(null);
    setRuns(null);
    setPicked(new Set());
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

  // Follow live runs; stop polling when nothing is in flight.
  const anyLive = useMemo(() => (runs ?? []).some((r) => isActiveRun(r.status)), [runs]);
  useEffect(() => {
    if (!anyLive) return;
    const t = setInterval(() => void loadRuns(), 5000);
    return () => clearInterval(t);
  }, [anyLive, loadRuns]);

  const channel = channels?.find((c) => c.id === channelId) ?? null;
  const count = picked.size || interests?.length || 0;

  async function start() {
    if (!channelId) return;
    setStarting(true);
    try {
      const res = await channelApi.researchBatch(
        channelId,
        picked.size ? { interest_ids: [...picked], mode } : { all: true, mode },
      );
      const started = res.runs.filter((r) => r.run_id && !r.duplicate).length;
      const already = res.runs.filter((r) => r.duplicate).length;
      toast(
        started
          ? `Research started on ${started} topic${started === 1 ? "" : "s"}${already ? `, ${already} already running` : ""}`
          : already
            ? "Those topics are already being researched"
            : res.runs[0]?.reason || "Nothing was started",
        started ? "success" : undefined,
      );
      setPicked(new Set());
      void loadRuns();
    } catch (e) {
      toast(errorText(e, "Could not start research"), "danger");
    } finally {
      setStarting(false);
    }
  }

  const toggle = (id: string) =>
    setPicked((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="Research"
        title={
          <>
            What should the Brain <Mark>look into</Mark>?
          </>
        }
        lede="Pick the topics and how deep to go. It reads public sources, keeps the evidence, and writes ideas you can open the moment each one is ready."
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
          {paired === false ? (
            <p className="-mt-6 text-[0.8125rem] text-muted">
              Your computer is not connected, so research queues until it is.{" "}
              <Link href="/settings/devices" className="text-text underline underline-offset-4">
                Connect it
              </Link>
            </p>
          ) : null}

          <Split
            main={
              <>
                <Block
                  index="01 · Topics"
                  title={picked.size ? `${picked.size} selected` : "Every active topic"}
                  aside={
                    <Link href={`/channels/${channelId}#topics`} className="underline underline-offset-4">
                      Manage topics
                    </Link>
                  }
                >
                  {interests === null ? (
                    <Skeleton className="h-24" />
                  ) : interests.length === 0 ? (
                    <Unavailable>
                      This channel has no active topics, so there is nothing to research yet. Add one from the channel
                      page, or ask My Brain to suggest some.
                    </Unavailable>
                  ) : (
                    <ul className="flex flex-col divide-y divide-border border-y border-border">
                      {interests.map((i) => (
                        <li key={i.id}>
                          <label className="flex min-h-[3.25rem] cursor-pointer items-center gap-3 py-2.5">
                            <input
                              type="checkbox"
                              className="h-4 w-4 shrink-0 accent-[var(--text)]"
                              checked={picked.has(i.id)}
                              onChange={() => toggle(i.id)}
                            />
                            <span className="flex min-w-0 flex-1 flex-col">
                              <span className="text-[0.9375rem] font-medium leading-snug">{i.label}</span>
                              {i.question ? (
                                <span className="truncate text-[0.8125rem] text-muted">{i.question}</span>
                              ) : null}
                            </span>
                            <span className="shrink-0 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                              {i.last_researched_at ? relativeTime(i.last_researched_at) : "Never researched"}
                            </span>
                          </label>
                        </li>
                      ))}
                    </ul>
                  )}
                </Block>

                <Block index="02 · Depth" title="How far to go">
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
                          <span className="text-[0.8125rem] leading-[1.5] text-muted">{m.what}</span>
                        </span>
                      </label>
                    ))}
                  </div>
                  <div className="flex flex-wrap items-center gap-4">
                    <Button size="lg" disabled={starting || !interests?.length} onClick={() => void start()}>
                      {starting ? "Starting…" : `Research ${count} topic${count === 1 ? "" : "s"}`}
                    </Button>
                    <span className="text-[0.8125rem] leading-[1.5] text-muted">
                      Runs on your computer. Follow it here or in Activity.
                    </span>
                  </div>
                </Block>
              </>
            }
            side={
              <Block index="Where it looks" title="Sources">
                {sources === null ? (
                  <Skeleton className="h-24" />
                ) : sources.length === 0 ? (
                  <Unavailable>The source list could not be read.</Unavailable>
                ) : (
                  <>
                    <ul className="flex flex-col divide-y divide-border border-y border-border">
                      {sources
                        .filter((s) => s.status === "available")
                        .map((s) => (
                          <li key={s.id} className="flex items-center gap-3 py-2.5 text-[0.8125rem]">
                            <span aria-hidden className="h-2 w-2 shrink-0 rounded-full bg-success" />
                            <span className="min-w-0 flex-1">{s.label}</span>
                          </li>
                        ))}
                    </ul>
                    <p className="text-[0.8125rem] leading-[1.5] text-muted">
                      {sources.filter((s) => s.status !== "available").length} more are not set up. Search queries go to
                      the sources above; everything else stays on your computer.
                    </p>
                  </>
                )}
              </Block>
            }
          />

          <Block
            index="03 · Runs"
            title="What it has looked into"
            aside={anyLive ? <Status kind="running">Researching now</Status> : null}
          >
            {runsError ? (
              <InlineError message={runsError} onRetry={() => void loadRuns()} />
            ) : runs === null ? (
              <Skeleton className="h-24" />
            ) : runs.length === 0 ? (
              <Unavailable>No research has run for this channel yet. Start one above.</Unavailable>
            ) : (
              <ul className="flex flex-col divide-y divide-border border-y border-border">
                {runs.slice(0, 20).map((r) => (
                  <RunRow key={runId(r) || r.created_at} run={r} channelId={channelId} onChanged={() => void loadRuns()} />
                ))}
              </ul>
            )}
          </Block>
        </>
      ) : null}
    </div>
  );
}
