"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { MotionRoot } from "@/components/landing/motion";
import { Figure, Figures, Go, Split, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { Button, Eyebrow, Mark, Skeleton, Status, useToast, type StatusKind } from "@/components/ui";
import { api } from "@/lib/api";
import { commandApi, duration, percent, recoveryApi, type CommandChannel, type RecoveryStatus } from "@/lib/admin-command-api";
import { elapsed, humanize, relativeTime, type AdminOps, type OpsAction, type OpsDevice, type OpsJob, type OpsRun } from "@/lib/dashboard-api";
import { errorMessage } from "@/lib/research-api";
import { FLAG_TEXT, OpsActionButton, ago, jobKind, runKind, runTitle, useCommand, useOpsAction } from "./command-center";
import { LiveOutput } from "@/components/live-output";
import { useActivityFeed } from "@/components/activity-provider";
import {
  BRAIN_META,
  brainStateFor,
  dedupeActive,
  deliveredItems,
  titleFor,
  type BrainState,
} from "@/components/chrome/remote-model";
import { BrainCore, type CoreMood, type CoreNode } from "./brain-core";
import { Glyph, Ring } from "./brain-visuals";
import "./brain-feature.css";

/* ------------------------------------------------------------------ hooks */

function useNow(active: boolean) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [active]);
  return now;
}

const SECTIONS = [
  { id: "overview", label: "Overview", n: "01" },
  { id: "live", label: "Live", n: "02" },
  { id: "missions", label: "Missions", n: "03" },
  { id: "agents", label: "Agents", n: "04" },
  { id: "golden", label: "Golden time", n: "05" },
  { id: "output", label: "Output", n: "06" },
];

function useScrollSpy(ids: string[]) {
  const [active, setActive] = useState(ids[0]);
  useEffect(() => {
    const onScroll = () => {
      let current = ids[0];
      for (const id of ids) {
        const el = document.getElementById(id);
        if (el && el.getBoundingClientRect().top <= 140) current = id;
      }
      setActive(current);
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [ids.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  return active;
}

function fmtSecs(s: number | null | undefined): string {
  if (s == null || !Number.isFinite(s)) return "—";
  if (s < 60) return `${Math.max(0, Math.round(s))} s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  return `${h} h ${m % 60} min`;
}

type Golden = Awaited<ReturnType<typeof api.goldenTime>>;

function useGoldenTime() {
  const toast = useToast();
  const [state, setState] = useState<Golden | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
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
    const id = setInterval(() => void load(), 15_000);
    return () => clearInterval(id);
  }, [load]);
  const choose = useCallback(
    async (mode: string) => {
      setBusy(mode);
      try {
        await api.setGoldenTimeMode(mode);
        await load();
        toast(`Autonomous mode: ${mode}`, "success");
      } catch (exc) {
        toast(errorMessage(exc, "Could not change the mode."), "danger");
      } finally {
        setBusy(null);
      }
    },
    [load, toast],
  );
  const recover = useCallback(async () => {
    setBusy("recover");
    try {
      const out = await api.recoverGoldenTime();
      await load();
      toast(
        out.recovered ? `Recovered: ${out.available_gb_after} GB free` : "No owned resources to release; still blocked.",
        out.recovered ? "success" : "info",
      );
    } catch (exc) {
      toast(errorMessage(exc, "Recovery failed."), "danger");
    } finally {
      setBusy(null);
    }
  }, [load, toast]);
  return { state, error, load, busy, choose, recover };
}

function useCommandChannels() {
  const [items, setItems] = useState<CommandChannel[]>([]);
  const load = useCallback(async () => {
    try {
      const r = await commandApi.channels();
      setItems(r.items);
    } catch {
      /* channels are secondary */
    }
  }, []);
  useEffect(() => {
    void load();
    const id = setInterval(() => void load(), 30_000);
    return () => clearInterval(id);
  }, [load]);
  return { items };
}

function useRecovery() {
  const [status, setStatus] = useState<RecoveryStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      setStatus(await recoveryApi.adminStatus());
      setError(null);
    } catch (exc) {
      setError(errorMessage(exc, "Could not read stored concepts."));
    }
  }, []);
  useEffect(() => {
    void load();
    const id = setInterval(() => void load(), 30_000);
    return () => clearInterval(id);
  }, [load]);
  return { status, error, load };
}

/* --------------------------------------------------------------- pipeline */

const baseKind = (k: string | null) => (k ?? "").replace(/\.v\d+$/, "");
const STAGES = ["plan", "retrieve", "demand", "cluster", "gap", "qualify", "ideate", "angle", "gate", "script", "validate", "save"];

const PIPELINE: { key: string; label: string; stages: string[]; kinds: string[]; hint: string; glyph: string }[] = [
  { key: "discovery", label: "Discovery", stages: ["plan", "demand", "cluster", "gap"], kinds: ["research_topic", "topic"], hint: "Planning, demand, clustering, gaps", glyph: "search" },
  { key: "evidence", label: "Evidence", stages: ["retrieve"], kinds: [], hint: "Retrieving sources", glyph: "layers" },
  { key: "invention", label: "Invention", stages: ["ideate", "angle"], kinds: ["lab_invent", "research_deepen", "deepen"], hint: "Ideas and angles", glyph: "spark" },
  { key: "qualification", label: "Qualification", stages: ["qualify"], kinds: [], hint: "Scoring opportunities", glyph: "target" },
  { key: "verification", label: "Verification", stages: ["gate", "validate"], kinds: ["claim_review", "evidence_plan"], hint: "Editorial gates and claims", glyph: "shield" },
  { key: "script", label: "Script", stages: ["script"], kinds: ["script_write", "video_script", "script"], hint: "Writing scripts", glyph: "scroll" },
  { key: "production", label: "Production", stages: ["save"], kinds: ["render_clip", "run_project", "run_pipeline", "transcription", "transcribe"], hint: "Saving and production jobs", glyph: "film" },
  { key: "learning", label: "Learning", stages: [], kinds: ["channel_audit", "channel_daily"], hint: "Channel context and daily reports", glyph: "dial" },
];

function pipelineKeyFor(stage: string | null, kind: string | null): string | null {
  const s = (stage ?? "").toLowerCase();
  const k = baseKind(kind);
  for (const p of PIPELINE) if (p.stages.includes(s)) return p.key;
  for (const p of PIPELINE) if (p.kinds.includes(k)) return p.key;
  return null;
}

const PIPELINE_LABEL: Record<string, string> = Object.fromEntries(PIPELINE.map((p) => [p.key, p.label]));
const PIPELINE_GLYPH: Record<string, string> = Object.fromEntries(PIPELINE.map((p) => [p.key, p.glyph]));

/** The canonical remote state mapped onto the organism's energy vocabulary. */
const STATE_TO_MOOD: Record<BrainState, CoreMood> = {
  thinking: "researching",
  researching: "researching",
  writing: "generating",
  verifying: "researching",
  learning: "learning",
  waiting: "waiting",
  recovering: "recovering",
  sleeping: "idle",
  offline: "offline",
};

/* ---------------------------------------------------------------- mission */

type GroupKey = "executing" | "evidence" | "waiting" | "fact" | "writing" | "deferred" | "completed" | "needs";

const DISPLAY_GROUPS: { key: GroupKey; label: string; icon: string; match: GroupKey[] }[] = [
  { key: "executing", label: "Executing", icon: "radio", match: ["executing", "evidence", "fact", "writing"] },
  { key: "waiting", label: "Waiting", icon: "clock", match: ["waiting", "deferred"] },
  { key: "needs", label: "Needs attention", icon: "target", match: ["needs"] },
  { key: "completed", label: "Completed", icon: "check", match: ["completed"] },
];

type Mission = {
  id: string;
  group: GroupKey;
  pipeline: string | null;
  title: string;
  detail: string;
  meta: string[];
  state: string;
  kind: StatusKind;
  href: string | null;
  actions: OpsAction[];
  at: string | null;
  progress: number;
};

function missionFromRun(r: OpsRun): Mission {
  const key = pipelineKeyFor(r.stage, null);
  const failed = r.status === "failed" || r.status === "interrupted" || r.status === "budget_exhausted";
  const group: GroupKey = failed
    ? "needs"
    : r.status === "waiting" || r.status === "paused"
      ? "waiting"
      : key === "evidence"
        ? "evidence"
        : key === "verification"
          ? "fact"
          : key === "script"
            ? "writing"
            : "executing";
  const stageIndex = STAGES.indexOf((r.stage ?? "").toLowerCase());
  const progress = failed ? 1 : stageIndex >= 0 ? (stageIndex + 1) / STAGES.length : r.status === "running" ? 0.4 : 0.1;
  const meta = [
    r.owner, r.stage ? humanize(r.stage) : null, r.mode ? humanize(r.mode) : null,
    r.ideas ? `${r.ideas} idea${r.ideas === 1 ? "" : "s"} saved` : null,
    r.created_at ? `started ${ago(r.created_at)}` : null,
  ].filter(Boolean) as string[];
  return {
    id: `run:${r.id}`, group, pipeline: key, title: runTitle(r),
    detail: r.error ?? r.detail ?? (r.stage ? humanize(r.stage) : "Research run"),
    meta, state: failed ? "Failed" : humanize(r.status), kind: runKind(r.status), href: r.href,
    actions: r.actions, at: r.created_at, progress,
  };
}

function missionFromJob(j: OpsJob, model: string | null): Mission {
  const key = pipelineKeyFor(j.stage, j.kind);
  const group: GroupKey = j.state === "failed"
    ? "needs"
    : j.flags.length > 0
      ? "deferred"
      : j.state === "queued"
        ? "waiting"
        : key === "evidence"
          ? "evidence"
          : key === "verification"
            ? "fact"
            : key === "script"
              ? "writing"
              : "executing";
  const stageIndex = STAGES.indexOf((j.stage ?? "").toLowerCase());
  const progress = j.state === "failed" ? 1 : j.state === "queued" ? 0.08 : stageIndex >= 0 ? (stageIndex + 1) / STAGES.length : 0.55;
  const meta = [
    j.owner, j.device ? `on ${j.device}` : null, model, j.attempts ? `attempt ${j.attempts}` : null,
    ...j.flags.map((f) => FLAG_TEXT[f] ?? humanize(f)),
  ].filter(Boolean) as string[];
  return {
    id: `job:${j.id}`, group, pipeline: key,
    title: /INFERENCE/.test(j.kind) ? "Local AI task" : humanize(j.kind),
    detail: j.error ?? (j.stage ? humanize(j.stage) : j.capability ? `Needs ${j.capability}` : "Queued job"),
    meta, state: j.state === "failed" ? "Failed" : j.flags.length ? (FLAG_TEXT[j.flags[0]] ?? "Stalled") : humanize(j.state),
    kind: jobKind(j), href: null, actions: j.actions, at: j.updated_at ?? j.created_at, progress,
  };
}

/* ------------------------------------------------------------- component */

export function BrainRoom() {
  const { ops, command, opsError, commandError, reload } = useCommand();
  const { busy, run } = useOpsAction(reload);
  const golden = useGoldenTime();
  const channels = useCommandChannels();
  const recovery = useRecovery();
  const feed = useActivityFeed();
  const toast = useToast();

  const [pipelineFilter, setPipelineFilter] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [showDiagnostics, setShowDiagnostics] = useState(false);
  const [selectedCap, setSelectedCap] = useState<string>("research");
  const [selectedDevice, setSelectedDevice] = useState<string | null>(null);
  const [paused, setPaused] = useState(false);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [memoryNote, setMemoryNote] = useState("");
  const spy = useScrollSpy([...SECTIONS.map((s) => s.id), "diagnostics"]);

  const devices: OpsDevice[] = ops?.workers.devices ?? [];
  // A run can appear in both the active and the failed projection; the wall
  // must show it once, not twice.
  const runs: OpsRun[] = useMemo(() => {
    const byId = new Map<string, OpsRun>();
    for (const r of [...(ops?.research.active ?? []), ...(ops?.research.failed ?? [])]) byId.set(r.id, r);
    return [...byId.values()];
  }, [ops]);
  const jobs: OpsJob[] = ops?.jobs.items ?? [];
  const runningRuns = runs.filter((r) => r.status === "running");
  const runningJobs = jobs.filter((j) => j.state === "running");
  const queuedJobs = jobs.filter((j) => j.state === "queued");
  const activeAny = runningRuns.length + runningJobs.length > 0;
  const waitingAny = queuedJobs.length > 0 || runs.some((r) => r.status === "waiting" || r.status === "paused");
  const now = useNow(activeAny);

  const modelFor = useCallback(
    (job: OpsJob | null) => devices.find((d) => d.job?.id === job?.id)?.job?.model ?? null,
    [devices],
  );

  const firstPersonaChannel = channels.items.find((ch) => ch.persona_version > 0) ?? null;
  const pauseByRun = useMemo(() => {
    const map = new Map<string, OpsAction>();
    for (const a of feed?.snap?.active ?? []) {
      if (a.source === "research_run" && a.pause) map.set(a.id, { id: "pause", label: "Pause", method: a.pause.method, path: a.pause.path });
    }
    return map;
  }, [feed]);

  const references = channels.items.reduce((n, ch) => n + ch.references, 0);
  const inProduction = channels.items.reduce((n, ch) => n + ch.ideas.in_production, 0);
  const published = channels.items.reduce((n, ch) => n + ch.ideas.published, 0);
  const scriptsReady = channels.items.reduce((n, ch) => n + ch.ideas.scripts_ready, 0);
  const toReview = channels.items.reduce((n, ch) => n + ch.ideas.to_review, 0);

  /* the canonical execution projection — the same model Activity Remote and Today use */
  const feedActive = feed?.snap?.active ?? [];
  const feedWorker = feed?.snap?.worker ?? null;
  const feedIdeas = feed?.snap?.ideas ?? [];
  const canonical = brainStateFor(dedupeActive(feedActive), feedWorker);
  const brainState = canonical.state;
  const brainMeta = BRAIN_META[brainState];
  const coreMood: CoreMood = STATE_TO_MOOD[brainState];

  /* missions */
  const missions: Mission[] = useMemo(() => {
    const rows: Mission[] = [...runs.map(missionFromRun), ...jobs.map((j) => missionFromJob(j, modelFor(j)))];
    if (command) {
      for (const a of command.audit) {
        rows.push({
          id: `audit:${a.action}:${a.at ?? ""}`, group: "completed", pipeline: null,
          title: humanize(a.action),
          detail: [a.target_type ? humanize(a.target_type) : null, a.actor].filter(Boolean).join(" · "),
          meta: [a.at ? ago(a.at) : null].filter(Boolean) as string[],
          state: "Recorded", kind: "done", href: null, actions: [], at: a.at, progress: 1,
        });
      }
    }
    // A run and its job, or two jobs of one mission, can describe the same
    // work in the same words; the wall shows that once.
    const seen = new Set<string>();
    return rows.filter((r) => {
      const key = `${r.title}|${r.detail}|${r.meta.join(" · ")}|${r.group}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }, [runs, jobs, command, modelFor]);

  const filtered = missions.filter((m) => {
    if (pipelineFilter && m.pipeline !== pipelineFilter) return false;
    if (query.trim()) {
      const q = query.trim().toLowerCase();
      if (!`${m.title} ${m.detail} ${m.meta.join(" ")}`.toLowerCase().includes(q)) return false;
    }
    return true;
  });

  const byDisplayGroup = useMemo(() => {
    const map = new Map<string, Mission[]>();
    for (const g of DISPLAY_GROUPS) map.set(g.key, []);
    for (const m of filtered) {
      const g = DISPLAY_GROUPS.find((d) => d.match.includes(m.group))!;
      map.get(g.key)!.push(m);
    }
    return map;
  }, [filtered]);

  const pipelineCounts = useMemo(() => {
    const active = new Map<string, number>();
    const done = new Map<string, number>();
    for (const m of missions) {
      if (!m.pipeline) continue;
      if (m.group === "executing" || m.group === "evidence" || m.group === "fact" || m.group === "writing") {
        active.set(m.pipeline, (active.get(m.pipeline) ?? 0) + 1);
      }
    }
    for (const jt of command?.job_times ?? []) {
      const key = pipelineKeyFor(null, jt.kind);
      if (key) done.set(key, (done.get(key) ?? 0) + jt.done);
    }
    return { active, done };
  }, [missions, command]);

  const coreNodes: CoreNode[] = PIPELINE.map((p) => {
    const live = pipelineCounts.active.get(p.key) ?? 0;
    const done = pipelineCounts.done.get(p.key) ?? 0;
    return { key: p.key, label: p.label, count: live, state: live > 0 ? "active" : done > 0 ? "done" : "idle" };
  });

  /* live studio */
  const liveRun = runningRuns[0] ?? runs.find((r) => r.status !== "failed") ?? null;
  const liveJob = runningJobs[0] ?? null;
  const queued = queuedJobs[0] ?? null;
  const currentActivity = feedActive.find((a) => a.status === "running") ?? feedActive[0] ?? null;
  const liveTitle = currentActivity ? titleFor(currentActivity, feedIdeas) : null;
  const liveJobId = liveJob && liveJob.mine ? liveJob.id : null;
  const liveModel = modelFor(liveJob) ?? currentActivity?.model ?? currentActivity?.child?.model ?? null;
  const remainingSecs =
    currentActivity?.counters && typeof currentActivity.counters.budget_remaining_seconds === "number"
      ? (currentActivity.counters.budget_remaining_seconds as number)
      : null;

  const capPanel = (() => {
    switch (selectedCap) {
      case "discovery":
        return { verb: "Discovery", glyph: "search", line: "Plans the research, measures demand, clusters the evidence and finds the gap.", metrics: [
          { label: "Live", value: pipelineCounts.active.get("discovery") ?? 0 },
          { label: "Done 7 d", value: pipelineCounts.done.get("discovery") ?? 0 },
          { label: "Active runs", value: runs.filter((r) => r.active).length },
          { label: "Queued", value: ops?.jobs.queued ?? 0 },
        ] };
      case "evidence":
        return { verb: "Evidence", glyph: "layers", line: "Retrieves the sources that answer the question and keeps them cited.", metrics: [
          { label: "Live", value: pipelineCounts.active.get("evidence") ?? 0 },
          { label: "References", value: references },
          { label: "Channels", value: command?.channels.total ?? 0 },
          { label: "Success", value: percent(command?.research.rate) },
        ] };
      case "invention":
        return { verb: "Invention", glyph: "spark", line: "Collides evidence with your personality into original concepts worth filming.", metrics: [
          { label: "Live", value: pipelineCounts.active.get("invention") ?? 0 },
          { label: "Ideas today", value: command?.output.ideas_today ?? "—" },
          { label: "Ideas 7 d", value: command?.output.ideas_7d ?? "—" },
          { label: "Waiting", value: recovery.status?.waiting ?? "—" },
        ] };
      case "qualification":
        return { verb: "Qualification", glyph: "target", line: "Scores each opportunity against demand, feasibility and your channel.", metrics: [
          { label: "Live", value: pipelineCounts.active.get("qualification") ?? 0 },
          { label: "Accepted", value: recovery.status?.delivered ?? "—" },
          { label: "Rejected", value: recovery.status?.rejected ?? "—" },
          { label: "To review", value: toReview },
        ] };
      case "verification":
        return { verb: "Verification", glyph: "shield", line: "Applies the editorial gates and checks the claims before anything is saved.", metrics: [
          { label: "Live", value: pipelineCounts.active.get("verification") ?? 0 },
          { label: "Claims accepted", value: recovery.status?.delivered ?? "—" },
          { label: "Runs resumed", value: command?.recovery.resumed ?? "—" },
          { label: "Failed 24 h", value: ops?.jobs.failed_recent ?? 0 },
        ] };
      case "script":
        return { verb: "Script", glyph: "scroll", line: "Turns the concept you pick into a complete scene-by-scene script.", metrics: [
          { label: "Live", value: pipelineCounts.active.get("script") ?? 0 },
          { label: "Scripts today", value: command?.output.scripts_today ?? "—" },
          { label: "Scripts 7 d", value: command?.output.scripts_7d ?? "—" },
          { label: "Failed 7 d", value: command?.output.scripts_failed_7d ?? "—" },
        ] };
      case "production":
        return { verb: "Production", glyph: "film", line: "Builds the shot list, teleprompter and production book for recording day.", metrics: [
          { label: "Live", value: pipelineCounts.active.get("production") ?? 0 },
          { label: "In production", value: inProduction },
          { label: "Published", value: published },
          { label: "Scripts ready", value: scriptsReady },
        ] };
      default:
        return { verb: "Learning", glyph: "dial", line: "Folds what you approve and reject into the next round of ideas.", metrics: [
          { label: "Live", value: pipelineCounts.active.get("learning") ?? 0 },
          { label: "Accepted", value: recovery.status?.delivered ?? "—" },
          { label: "Rejected", value: recovery.status?.rejected ?? "—" },
          { label: "Runs resumed", value: command?.recovery.resumed ?? "—" },
        ] };
    }
  })();

  /* memory */
  const [memoryItems, setMemoryItems] = useState<{ kind: string; text: string; weight: number }[]>([]);
  useEffect(() => {
    if (!firstPersonaChannel) {
      setMemoryItems([]);
      return;
    }
    let alive = true;
    api
      .creativeMemory(firstPersonaChannel.id)
      .then((r) => {
        if (alive) setMemoryItems(r.items.map((i) => ({ kind: i.kind, text: i.text, weight: i.weight })));
      })
      .catch(() => alive && setMemoryItems([]));
    return () => {
      alive = false;
    };
  }, [firstPersonaChannel?.id]);

  const remember = useCallback(async () => {
    const channel = firstPersonaChannel;
    const text = memoryNote.trim();
    if (!channel || !text) return;
    try {
      await api.rememberSignal({ signal: text, channel_id: channel.id, note: "Brain control room correction" });
      setMemoryNote("");
      toast("Stored as a creative signal.", "success");
    } catch (exc) {
      toast(errorMessage(exc, "Could not store that signal."), "danger");
    }
  }, [firstPersonaChannel, memoryNote, toast]);

  /* agents */
  const agentNodes = useMemo(() => {
    const n = devices.length;
    return devices.map((d, i) => {
      const angle = n === 1 ? Math.PI / 2 : -Math.PI / 2 + (i * 2 * Math.PI) / n;
      return {
        id: d.id, name: d.name, status: d.status, memory: d.memory, models: d.models, loaded: d.loaded,
        x: 230 + 158 * Math.cos(angle), y: 230 + 158 * Math.sin(angle),
      };
    });
  }, [devices]);
  const selected = devices.find((d) => d.id === selectedDevice) ?? null;

  if (!ops) {
    return (
      <div className="brf">
        {opsError ? <InlineError message={opsError} onRetry={() => void reload()} /> : null}
        <div className="flex flex-col gap-3" role="status" aria-busy="true" aria-label="Loading the Brain">
          <Skeleton className="h-72" />
          <Skeleton className="h-64" />
        </div>
      </div>
    );
  }

  const c = command;
  const working = coreMood === "researching" || coreMood === "generating" || coreMood === "learning";
  const updatedAgo = ops.generated_at ? relativeTime(ops.generated_at, now) : null;

  const gallery = [
    { kind: "New ideas", title: `${c?.output.ideas_today ?? 0} today`, meta: `${c?.output.ideas_7d ?? 0} this week`, seed: 1, href: "/research" },
    { kind: "Research briefs", title: `${c?.research.succeeded ?? 0} runs finished well`, meta: `${percent(c?.research.rate)} success`, seed: 2, href: "/admin/research" },
    { kind: "Video references", title: `${references} saved`, meta: `${channels.items.length} channels`, seed: 3, href: "/admin/channels" },
    { kind: "Completed scripts", title: `${c?.output.scripts_today ?? 0} today`, meta: `${c?.output.scripts_7d ?? 0} this week`, seed: 4, href: "/research" },
    { kind: "Production packages", title: `${inProduction} in production`, meta: `${published} published`, seed: 5, href: "/production" },
    { kind: "Verified claims", title: `${recovery.status?.delivered ?? 0} accepted`, meta: `${recovery.status?.rejected ?? 0} rejected`, seed: 6, href: "/admin/research" },
    { kind: "Creator intelligence", title: `${c?.channels.with_persona ?? 0} personas`, meta: `${c?.channels.with_strategy ?? 0} strategies`, seed: 7, href: "/admin/channels" },
  ];

  const delivered = deliveredItems(feed?.snap?.recent ?? [], feedIdeas, 12);

  return (
    <div className="brf brf-scope">
      <MotionRoot selector=".brf-scope" />

      {/* sub nav */}
      <nav className="brf-subnav" aria-label="Brain sections">
        {SECTIONS.map((s) => (
          <a key={s.id} href={`#${s.id}`} aria-current={spy === s.id ? "true" : undefined}>
            <i>{s.n}</i>
            {s.label}
          </a>
        ))}
        <span className="brf-subnav__live">
          <span className={`brf-live-dot ${working ? "" : "brf-live-dot--off"}`} />
          {working ? "live" : "idle"}
          {updatedAgo ? ` · ${updatedAgo}` : ""}
        </span>
      </nav>

      {opsError ? <InlineError message={opsError} onRetry={() => void reload()} /> : null}
      {commandError ? <InlineError message={commandError} onRetry={() => void reload()} /> : null}
      {golden.error ? <InlineError message={golden.error} onRetry={() => void golden.load()} /> : null}

      {/* ---------------------------------------------------- 01 overview */}
      <section className="brf-hero" id="overview">
        <div className="grid items-center gap-10 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
          <div>
            <Eyebrow>01 · Brain control room</Eyebrow>
            <h1 className="app-h1 mt-5" data-reveal>
              The Brain is{" "}
              <span className="app-serif">
                <Mark>{brainMeta.label.toLowerCase()}</Mark>
              </span>
            </h1>
            <p className="mt-5 max-w-[52ch] text-[0.9375rem] leading-[1.55] text-muted" data-reveal>
              {brainMeta.detail}
            </p>
            <div className="mt-7">
              <Figures>
                <Figure label="Computers online" value={`${ops.workers.online}/${ops.workers.total}`} />
                <Figure label="Executing" value={runningRuns.length + runningJobs.length} />
                <Figure label="Queued" value={ops.jobs.queued} />
                <Figure label="Failed 24 h" value={ops.jobs.failed_recent} tone={ops.jobs.failed_recent > 0 ? "danger" : "plain"} />
              </Figures>
            </div>
            <div className="mt-7 flex flex-wrap items-center gap-3" data-reveal>
              <Button variant="primary" size="sm" onClick={() => void Promise.all([reload(), golden.load()])}>
                Refresh
              </Button>
              <Go href="/admin/models?tab=devices">Devices</Go>
              <Button variant="ghost" size="sm" aria-pressed={paused} onClick={() => setPaused((p) => !p)}>
                <Glyph name={paused ? "play" : "pause"} size={12} strokeWidth={2} />
                {paused ? "Play" : "Pause"}
              </Button>
            </div>
          </div>

          <div className="flex flex-col items-center gap-4">
            <BrainCore mood={coreMood} nodes={coreNodes} selected={selectedCap} onSelect={(k) => setSelectedCap(k)} paused={paused} />
            <div className="w-full max-w-[26rem] rounded-[14px] border border-border bg-surface p-4">
              <div className="flex items-center justify-between gap-3">
                <span className="folio">{capPanel.verb}</span>
                <Glyph name={capPanel.glyph} size={16} className="text-muted" />
              </div>
              <p className="mt-2 text-[0.875rem] leading-[1.5] text-muted">{capPanel.line}</p>
              <div className="mt-3 grid grid-cols-2 gap-x-3 gap-y-3 sm:grid-cols-4">
                {capPanel.metrics.map((m) => (
                  <div key={m.label} className="flex flex-col gap-1">
                    <span className="font-mono text-[0.6rem] uppercase tracking-[0.12em] text-muted">{m.label}</span>
                    <span className="font-display text-base font-semibold leading-none">{m.value}</span>
                  </div>
                ))}
              </div>
              <p className="mt-3 border-t border-border pt-3 font-mono text-[0.66rem] uppercase tracking-[0.14em] text-muted">
                Memory · {recovery.status?.delivered ?? "—"} accepted · {recovery.status?.rejected ?? "—"} rejected ·{" "}
                {c?.channels.with_persona ?? 0} personas · {memoryItems.length} signals
              </p>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void remember();
                }}
                className="mt-3 flex gap-2"
              >
                <input
                  type="text"
                  value={memoryNote}
                  onChange={(e) => setMemoryNote(e.target.value)}
                  disabled={!firstPersonaChannel}
                  placeholder={firstPersonaChannel ? "Correct the record" : "No channel with a persona yet"}
                  aria-label="Correct the record"
                  className="min-h-[2.5rem] flex-1 rounded-[10px] border border-border bg-surface-2 px-3 text-[0.875rem] text-text placeholder:text-muted disabled:opacity-50"
                />
                <Button type="submit" size="sm" disabled={!firstPersonaChannel || !memoryNote.trim()}>
                  Remember
                </Button>
              </form>
            </div>
          </div>
        </div>
      </section>

      {/* ---------------------------------------------------- 02 live */}
      <Section id="live" index="02 · Live" title="The current session">
        <Split
          main={
            <div className="brf-panel">
              <h3 className="brf-panel__title">Execution</h3>
              <dl className="mt-2">
                {[
                  { label: "Topic", value: liveRun?.channel ?? currentActivity?.channel_name ?? "—" },
                  { label: "Working on", value: liveJob ? humanize(liveJob.kind) : liveTitle ?? currentActivity?.label ?? "—" },
                  { label: "Model", value: liveModel ?? "—" },
                  { label: "Tool", value: liveRun?.mode ? humanize(liveRun.mode) : currentActivity?.source ? humanize(currentActivity.source) : "—" },
                  { label: "Stage", value: liveRun?.stage ? humanize(liveRun.stage) : liveJob?.stage ? humanize(liveJob.stage) : "—" },
                  { label: "Executing for", value: activeAny ? (liveRun?.created_at ? elapsed(liveRun.created_at, now) ?? "—" : "—") : "—" },
                  { label: "Queued for", value: !activeAny && queued?.created_at ? (elapsed(queued.created_at, now) ?? "—") : "—" },
                  { label: "Remaining", value: fmtSecs(remainingSecs) },
                ].map((f) => (
                  <div key={f.label} className="brf-kv">
                    <dt>{f.label}</dt>
                    <dd>{f.value}</dd>
                  </div>
                ))}
              </dl>
            </div>
          }
          side={
            <div className="brf-panel">
              <h3 className="brf-panel__title">Generated output</h3>
              <div className="mt-3">
                {liveJobId ? (
                  <LiveOutput jobId={liveJobId} />
                ) : (
                  <p className="rounded-[10px] border border-border bg-surface-2 px-4 py-4 text-[0.9375rem] leading-[1.55] text-muted">
                    {activeAny
                      ? "This task streams no readable text — it is a render, transcription or retrieval step."
                      : waitingAny
                        ? `Nothing is generating. ${queued ? `Waiting: ${queued.flags.length ? (FLAG_TEXT[queued.flags[0]] ?? "Queued") : "queued for a capable device"}.` : "Work is waiting for a resource."}`
                        : "No model is generating right now."}
                  </p>
                )}
              </div>
              <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
                {[
                  { label: "Ideas today", value: c?.output.ideas_today ?? "—" },
                  { label: "Scripts today", value: c?.output.scripts_today ?? "—" },
                  { label: "Ideas 7 d", value: c?.output.ideas_7d ?? "—" },
                  { label: "Scripts 7 d", value: c?.output.scripts_7d ?? "—" },
                ].map((m) => (
                  <div key={m.label} className="rounded-[10px] border border-border bg-surface-2 px-3 py-2.5">
                    <span className="font-mono text-[0.66rem] uppercase tracking-[0.14em] text-muted">{m.label}</span>
                    <div className="mt-1 font-display text-2xl font-semibold leading-none">{m.value}</div>
                  </div>
                ))}
              </div>
            </div>
          }
        />
      </Section>

      {/* ---------------------------------------------------- 03 missions */}
      <Section
        id="missions"
        index="03 · Missions"
        title="Mission wall"
        aside={
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search missions"
              aria-label="Search missions"
              className="min-h-[2.75rem] rounded-[10px] border border-border bg-surface-2 px-4 text-[0.9375rem] text-text placeholder:text-muted"
            />
            <Button variant="ghost" size="sm" onClick={() => void Promise.all([reload(), golden.load()])}>
              Refresh
            </Button>
          </div>
        }
      >
        <div className="brf-filter" role="group" aria-label="Filter by lifecycle stage">
          {PIPELINE.map((p) => {
            const live = pipelineCounts.active.get(p.key) ?? 0;
            const on = pipelineFilter === p.key;
            return (
              <button
                key={p.key}
                type="button"
                className="brf-filter__chip"
                aria-pressed={on}
                onClick={() => setPipelineFilter(on ? null : p.key)}
              >
                <Glyph name={p.glyph} size={13} />
                {p.label}
                <span className="brf-filter__count">{live > 0 ? live : "0"}</span>
              </button>
            );
          })}
        </div>

        {pipelineFilter ? (
          <p className="text-[0.9375rem] text-muted">
            Showing <Mark>{PIPELINE_LABEL[pipelineFilter]}</Mark> work only.
          </p>
        ) : null}

        <div className="flex flex-col gap-8">
          {DISPLAY_GROUPS.map((g) => {
            const rows = byDisplayGroup.get(g.key) ?? [];
            return (
              <section key={g.key} aria-label={g.label}>
                <div className="mb-2 flex items-baseline gap-3">
                  <Glyph name={g.icon} size={16} className="text-muted" />
                  <h3 className="app-h3">{g.label}</h3>
                  <span className="font-mono text-sm text-muted">({rows.length})</span>
                </div>
                {rows.length === 0 ? (
                  <p className="px-1 py-3 text-[0.9375rem] text-muted">
                    {g.key === "needs" ? "Nothing needs attention right now." : `Nothing is ${g.label.toLowerCase()} right now.`}
                  </p>
                ) : (
                  <>
                    {rows.slice(0, expanded[g.key] ? rows.length : 8).map((m) => {
                      const pause = m.id.startsWith("run:") ? pauseByRun.get(m.id.slice(4)) : undefined;
                      return (
                        <article key={m.id} className="brf-mission">
                          <div className="brf-mission__main">
                            <div className="brf-mission__top">
                              <Status kind={m.kind}>{m.state}</Status>
                              {m.pipeline ? (
                                <span className="font-mono text-[0.66rem] uppercase tracking-[0.14em] text-muted">
                                  {PIPELINE_LABEL[m.pipeline]}
                                </span>
                              ) : null}
                            </div>
                            {m.href ? (
                              <Link href={m.href} className="brf-mission__title underline-offset-4 hover:underline">
                                {m.title}
                              </Link>
                            ) : (
                              <h4 className="brf-mission__title">{m.title}</h4>
                            )}
                            <p className="brf-mission__detail">{m.detail}</p>
                            <div className="brf-mission__river" aria-hidden>
                              <i
                                style={{
                                  transform: `scaleX(${m.progress})`,
                                  background:
                                    m.kind === "failed" ? "var(--coral)" : m.kind === "done" ? "var(--success)" : "var(--hi)",
                                  boxShadow: m.kind === "failed" || m.kind === "done" ? "none" : "0 0 0 1px var(--text)",
                                }}
                              />
                            </div>
                            {m.meta.length > 0 ? <p className="brf-mission__meta">{m.meta.join("  ·  ")}</p> : null}
                          </div>
                          <div className="brf-mission__actions">
                            {pause ? (
                              <OpsActionButton action={pause} context={m.title} busy={busy === `${m.id}:pause`} onRun={() => void run(`${m.id}:pause`, pause)} />
                            ) : null}
                            {m.actions.map((a) => (
                              <OpsActionButton key={a.id} action={a} context={m.title} busy={busy === `${m.id}:${a.id}`} onRun={() => void run(`${m.id}:${a.id}`, a)} />
                            ))}
                          </div>
                        </article>
                      );
                    })}
                    {rows.length > 8 ? (
                      <button
                        type="button"
                        className="brf-group__more"
                        onClick={() => setExpanded((e) => ({ ...e, [g.key]: !e[g.key] }))}
                      >
                        {expanded[g.key] ? "Show less" : `Show all ${rows.length}`}
                      </button>
                    ) : null}
                  </>
                )}
              </section>
            );
          })}
        </div>
      </Section>

      {/* ---------------------------------------------------- 04 agents */}
      <Section
        id="agents"
        index="04 · Agents"
        title="The device network"
        aside={<span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">{devices.filter((d) => d.status === "online").length} online</span>}
      >
        <Split
          main={
            devices.length === 0 ? (
              <Unavailable>No computer is paired. Research and scripts that need local AI wait until one connects.</Unavailable>
            ) : (
              <div className="flex justify-center">
                <AgentMapInline nodes={agentNodes} selected={selectedDevice} onSelect={setSelectedDevice} />
              </div>
            )
          }
          side={
            <>
              {selected ? (
                <div className="brf-panel">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <h3 className="app-h3">{selected.name}</h3>
                      <p className="mt-1 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                        {selected.owner ?? "No owner"} · {selected.status}
                      </p>
                    </div>
                    <Status kind={selected.status === "online" ? (selected.job ? "running" : "done") : "paused"}>
                      {selected.status === "online" ? (selected.job ? "Working" : "Online") : humanize(selected.status)}
                    </Status>
                  </div>
                  <div className="mt-4 flex items-center gap-4">
                    <Ring
                      value={selected.memory && selected.memory.total_gb > 0 ? selected.memory.used_gb / selected.memory.total_gb : 0}
                      size={84}
                      tone={selected.memory && selected.memory.total_gb > 0 && selected.memory.used_gb / selected.memory.total_gb > 0.85 ? "var(--coral)" : "var(--hi)"}
                      label={selected.memory ? `${Math.round((selected.memory.used_gb / selected.memory.total_gb) * 100)}%` : "—"}
                      sub="memory"
                    />
                    <div className="flex flex-col gap-1">
                      <span className="folio">Assignment</span>
                      <span className="font-display text-lg font-semibold">{selected.job ? humanize(selected.job.kind) : "Idle"}</span>
                      <span className="font-mono text-[0.8125rem] text-muted">{selected.job?.model ?? selected.default_model ?? "—"}</span>
                    </div>
                  </div>
                  <div className="mt-4 flex flex-col gap-2">
                    <span className="folio">Models</span>
                    {selected.models.length === 0 ? (
                      <span className="text-[0.875rem] text-muted">No models reported on the last heartbeat.</span>
                    ) : (
                      <ul className="brf-chips">
                        {selected.models.slice(0, 12).map((m) => (
                          <li key={m} className={`brf-chip ${selected.loaded.includes(m) ? "brf-chip--loaded" : ""}`}>
                            {m}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                  <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2 border-t border-border pt-4 text-[0.8125rem]">
                    <div className="flex flex-col">
                      <dt className="folio">Capabilities</dt>
                      <dd className="font-mono">{selected.capabilities.join(", ") || "—"}</dd>
                    </div>
                    <div className="flex flex-col">
                      <dt className="folio">Client</dt>
                      <dd className="font-mono">{selected.client_version ?? "—"}</dd>
                    </div>
                    <div className="flex flex-col">
                      <dt className="folio">Last seen</dt>
                      <dd className="font-mono">{ago(selected.last_seen_at)}</dd>
                    </div>
                    <div className="flex flex-col">
                      <dt className="folio">Ollama</dt>
                      <dd className="font-mono">{selected.ollama_reachable == null ? "—" : selected.ollama_reachable ? "reachable" : "unreachable"}</dd>
                    </div>
                  </dl>
                </div>
              ) : (
                <p className="text-[0.9375rem] text-muted">Select a computer on the map to inspect its memory, models and assignment.</p>
              )}

              {c && c.models.length > 0 ? (
                <div className="brf-panel">
                  <h3 className="brf-panel__title">Inference speed, 7 days</h3>
                  <ul className="mt-3 flex flex-col gap-2.5">
                    {c.models.map((m) => (
                      <li key={m.model} className="brf-speed">
                        <span className="brf-speed__name">{m.model}</span>
                        <span className="brf-speed__track">
                          <i style={{ transform: `scaleX(${Math.min(1, m.calls / Math.max(1, c.models[0].calls))})` }} />
                        </span>
                        <span className="brf-speed__meta">
                          {m.calls} · {m.tokens_per_second != null ? `${m.tokens_per_second} tok/s` : "—"}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </>
          }
        />
      </Section>

      {/* ---------------------------------------------------- 05 golden time */}
      <Section id="golden" index="05 · Golden time" title="Autonomous control">
        {!golden.state ? (
          golden.error ? (
            <InlineError message={golden.error} onRetry={() => void golden.load()} />
          ) : (
            <Skeleton className="h-64" />
          )
        ) : (
          <Split
            main={
              <div className="flex flex-col items-center gap-5">
                <DialInline
                  value={
                    golden.state.resources.available_gb != null && golden.state.resources.swap_used_gb != null
                      ? golden.state.resources.available_gb / Math.max(0.1, golden.state.resources.available_gb + golden.state.resources.swap_used_gb)
                      : 0
                  }
                  display={golden.state.resources.available_gb != null ? `${golden.state.resources.available_gb} GB` : "—"}
                  label="free memory"
                />
                <div className="flex flex-wrap justify-center gap-1.5" role="group" aria-label="Operating mode">
                  {golden.state.modes.map((mode) => {
                    const current = mode === golden.state?.mode;
                    return (
                      <button
                        key={mode}
                        type="button"
                        disabled={golden.busy !== null}
                        onClick={() => void golden.choose(mode)}
                        aria-pressed={current}
                        className={`min-h-[2.75rem] rounded-full border-[1.5px] border-text px-4 text-[0.8125rem] font-[560] transition duration-1 ease-out active:scale-[0.97] disabled:opacity-50 ${
                          current ? "bg-hi text-hi-ink" : "bg-transparent text-text hover:bg-text hover:text-bg"
                        }`}
                      >
                        {mode}
                      </button>
                    );
                  })}
                </div>
              </div>
            }
            side={
              <>
                <Figures>
                  <Figure label="Swap in use" value={golden.state.resources.swap_used_gb != null ? `${golden.state.resources.swap_used_gb} GB` : "—"} />
                  <Figure label="Load" value={golden.state.resources.load ?? "—"} />
                  <Figure label="Idle" value={golden.state.resources.idle_seconds == null ? "—" : `${Math.round(golden.state.resources.idle_seconds)} s`} />
                  <Figure label="Resident models" value={golden.state.resources.resident_models.length} />
                </Figures>
                {golden.state.blockers.length > 0 ? (
                  <ul className="brf-danger-text flex flex-col gap-1 rounded-[14px] bg-danger-soft px-4 py-3 text-[0.8125rem]">
                    {golden.state.blockers.map((b) => (
                      <li key={b}>{b}</li>
                    ))}
                  </ul>
                ) : null}
                <div className="flex flex-wrap items-center gap-2">
                  <Button size="sm" variant="outline" onClick={() => void golden.load()} disabled={golden.busy !== null}>
                    Refresh
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => void golden.recover()} disabled={golden.busy !== null}>
                    Recover resources
                  </Button>
                  <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                    {golden.state.last_defer
                      ? `Last deferral ${ago(new Date(golden.state.last_defer.at * 1000).toISOString())}: ${golden.state.last_defer.reason}`
                      : "No resource deferral recorded"}
                  </span>
                </div>
              </>
            }
          />
        )}
      </Section>

      {/* ---------------------------------------------------- 06 output */}
      <Section id="output" index="06 · Output" title="Deliverables, not busy work">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
            {c
              ? `${c.research.succeeded} of ${c.research.finished} research runs finished well in the last ${c.window_days} days.` +
                (c.first_idea.median_seconds != null ? ` A first idea takes about ${duration(c.first_idea.median_seconds)}.` : "")
              : "Reading the measured output."}
          </p>
          <Ring value={c?.research.rate ?? 0} size={76} label={percent(c?.research.rate)} sub="success" />
        </div>

        <Figures>
          <Figure label="Ideas today" value={c?.output.ideas_today ?? "—"} />
          <Figure label="Scripts today" value={c?.output.scripts_today ?? "—"} />
          <Figure label="Ideas 24 h" value={c?.output.ideas_24h ?? "—"} />
          <Figure label="Scripts 24 h" value={c?.output.scripts_24h ?? "—"} />
          <Figure label="Ideas per hour" value={c ? (c.output.ideas_24h / 24).toFixed(1) : "—"} />
          <Figure label="Scripts failed 7 d" value={c?.output.scripts_failed_7d ?? "—"} tone={c && c.output.scripts_failed_7d > 0 ? "danger" : "plain"} />
        </Figures>

        <div className="brf-gallery">
          {gallery.map((g) => (
            <Link key={g.kind} href={g.href} className="brf-art">
              {/* A typographic tile, not abstract artwork: these are counts of
                  real deliverables, and a fabricated thumbnail would imply media
                  that does not exist (skill v6 §AL). */}
              <span className="brf-art__thumb flex items-center justify-center bg-surface-2" aria-hidden>
                <span className="font-display text-[1.75rem] font-semibold leading-none tracking-[-0.03em] text-text">
                  {g.title.split(" ")[0]}
                </span>
              </span>
              <span className="brf-art__kind">{g.kind}</span>
              <span className="brf-art__title">{g.title}</span>
              <span className="brf-art__meta">{g.meta}</span>
            </Link>
          ))}
        </div>

        <div className="flex flex-col gap-3">
          <h3 className="app-h3">Recently delivered</h3>
          {delivered.length === 0 ? (
            <p className="text-[0.9375rem] text-muted">
              Nothing has been delivered yet. Finished work appears here with a link to the real artifact.
            </p>
          ) : (
            <ul className="flex flex-col divide-y divide-border border-y border-border">
              {delivered.map((d) => (
                <li key={d.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                  <div className="flex min-w-0 flex-col gap-0.5">
                    <Link href={d.href ?? "#"} className="text-[0.9375rem] font-medium underline-offset-4 hover:underline">
                      {d.title}
                    </Link>
                    <span className="font-mono text-[0.66rem] uppercase tracking-[0.14em] text-muted">
                      {[d.kind, d.channel].filter(Boolean).join("  ·  ")}
                    </span>
                  </div>
                  <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">{ago(d.at)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="flex flex-col gap-3">
          <h3 className="app-h3">Genuine blockers</h3>
          {ops.issues.length === 0 && golden.state?.blockers.length === 0 ? (
            <p className="text-[0.9375rem] text-muted">Nothing is blocking output right now.</p>
          ) : (
            <div className="brf-blockers">
              {ops.issues.map((i) => (
                <Link key={i.id} href={i.href ?? "#"} className="brf-blocker">
                  <span className="brf-blocker__title">{i.title}</span>
                  {i.detail ? <span className="brf-blocker__detail">{i.detail}</span> : null}
                </Link>
              ))}
              {(golden.state?.blockers ?? []).map((b) => (
                <div key={b} className="brf-blocker">
                  <span className="brf-blocker__title">{b}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </Section>

      {/* ---------------------------------------------------- diagnostics */}
      <Section id="diagnostics" index="07 · Diagnostics" title="Technical detail" rule={false}>
        <Button variant="ghost" size="sm" aria-expanded={showDiagnostics} onClick={() => setShowDiagnostics((v) => !v)} className="self-start">
          {showDiagnostics ? "Hide diagnostics" : "Show diagnostics"}
        </Button>
        {showDiagnostics ? (
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="brf-panel">
              <h3 className="brf-panel__title">Queue thresholds</h3>
              <dl className="mt-2">
                {[
                  { label: "Stuck after", value: fmtSecs(ops.thresholds.stuck_queued_seconds) },
                  { label: "Silent after", value: fmtSecs(ops.thresholds.silent_running_seconds) },
                  { label: "Failed window", value: `${ops.thresholds.failed_window_hours ?? "—"} h` },
                  { label: "Job states", value: Object.entries(ops.jobs.counts).map(([k, n]) => `${k} ${n}`).join(" · ") || "—" },
                ].map((f) => (
                  <div key={f.label} className="brf-kv">
                    <dt>{f.label}</dt>
                    <dd>{f.value}</dd>
                  </div>
                ))}
              </dl>
            </div>
            <div className="brf-panel">
              <h3 className="brf-panel__title">Providers and budgets</h3>
              {ops.budgets.providers.length > 0 ? (
                <ul className="mt-2 flex flex-col">
                  {ops.budgets.providers.map((u) => (
                    <li key={u.provider} className="brf-kv">
                      <dt>{u.provider}</dt>
                      <dd>
                        {u.units_today}/{u.daily_cap ?? "∞"} today · {u.units_7d} 7 d
                      </dd>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-3 text-[0.8125rem] text-muted">No provider usage recorded in the last 7 days.</p>
              )}
            </div>
          </div>
        ) : null}
      </Section>
    </div>
  );
}

/* --------------------------------------------------------------- section */

/** Skill §5 section header: lime-dot index, app-h2, 1.5px editorial rule. */
function Section({
  id,
  index,
  title,
  aside,
  rule = true,
  children,
}: {
  id: string;
  index: string;
  title: ReactNode;
  aside?: ReactNode;
  rule?: boolean;
  children: ReactNode;
}) {
  return (
    <section id={id} className="flex scroll-mt-20 flex-col gap-5">
      <div className={`flex flex-wrap items-end justify-between gap-x-6 gap-y-3 ${rule ? "border-t-[1.5px] border-text pt-5" : ""}`}>
        <div className="flex min-w-0 flex-col gap-2">
          <Eyebrow>{index}</Eyebrow>
          <h2 className="app-h2">{title}</h2>
        </div>
        {aside ? <div className="flex flex-wrap items-center gap-2">{aside}</div> : null}
      </div>
      {children}
    </section>
  );
}

/* --------------------------------------------------------------- inline art */

function AgentMapInline({
  nodes,
  selected,
  onSelect,
}: {
  nodes: { id: string; name: string; status: string; memory: { used_gb: number; total_gb: number } | null; models: string[]; loaded: string[]; x: number; y: number }[];
  selected: string | null;
  onSelect: (id: string | null) => void;
}) {
  const size = 460;
  const cx = size / 2;
  const cy = size / 2;
  return (
    <svg viewBox={`0 0 ${size} ${size}`} className="brf-network" role="img" aria-label="Device network">
      <circle cx={cx} cy={cy} r="150" fill="none" stroke="var(--border)" strokeWidth="1.5" strokeDasharray="3 9" />
      <circle cx={cx} cy={cy} r="104" fill="none" stroke="var(--border)" strokeWidth="1" strokeDasharray="3 9" opacity="0.7" />
      {nodes.map((n) => (
        <line
          key={`l${n.id}`}
          x1={cx}
          y1={cy}
          x2={n.x}
          y2={n.y}
          stroke={n.status === "online" ? "var(--hi)" : "var(--border)"}
          strokeWidth={n.status === "online" ? 2 : 1.2}
          strokeDasharray={n.status === "online" ? "none" : "3 5"}
        />
      ))}
      <g transform={`translate(${cx - 30}, ${cy - 30})`}>
        <rect width="60" height="60" rx="16" fill="var(--hi)" />
        <g transform="translate(11,13) scale(1.6)" color="var(--hi-ink)">
          <Glyph name="brain" size={24} strokeWidth={1.4} />
        </g>
      </g>
      <text x={cx} y={cy + 52} textAnchor="middle" fill="var(--muted)" fontSize="10" fontFamily="var(--font-geist-mono), monospace" letterSpacing="2">
        BRAIN
      </text>
      {nodes.map((n) => {
        const active = selected === n.id;
        const online = n.status === "online";
        const memPct = n.memory && n.memory.total_gb > 0 ? n.memory.used_gb / n.memory.total_gb : null;
        return (
          <g key={n.id} className="is-node" transform={`translate(${n.x}, ${n.y})`} onClick={() => onSelect(active ? null : n.id)}>
            <circle r="30" fill="var(--surface)" stroke={active ? "var(--hi)" : online ? "var(--text)" : "var(--border)"} strokeWidth={active ? 3 : 1.5} />
            {memPct != null ? (
              <circle
                r="30"
                fill="none"
                stroke={memPct > 0.85 ? "var(--coral)" : "var(--hi)"}
                strokeWidth="3"
                strokeDasharray={`${2 * Math.PI * 30}`}
                strokeDashoffset={`${2 * Math.PI * 30 * (1 - memPct)}`}
                transform="rotate(-90)"
              />
            ) : null}
            <g transform="translate(-13,-13)" color={online ? "var(--text)" : "var(--muted)"}>
              <Glyph name="chip" size={26} />
            </g>
            <text y="50" textAnchor="middle" fill={active ? "var(--text)" : "var(--muted)"} fontSize="11" fontFamily="var(--font-geist-mono), monospace">
              {n.name.slice(0, 12)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

function DialInline({ value, display, label }: { value: number; display: ReactNode; label: string }) {
  const size = 240;
  const r = size / 2 - 24;
  const cx = size / 2;
  const cy = size / 2 - 6;
  const v = Math.max(0, Math.min(1, value));
  const arc = (t: number) => {
    const a = Math.PI * (1 - t);
    return [cx + r * Math.cos(a), cy - r * Math.sin(a)];
  };
  const [x0, y0] = arc(0);
  const [x1, y1] = arc(1);
  return (
    <svg viewBox={`0 0 ${size} ${size * 0.82}`} className="brf-dial" role="img" aria-label={label}>
      <path d={`M ${x0} ${y0} A ${r} ${r} 0 0 1 ${x1} ${y1}`} fill="none" stroke="var(--surface-3)" strokeWidth="10" strokeLinecap="round" />
      <path
        d={`M ${x0} ${y0} A ${r} ${r} 0 0 1 ${x1} ${y1}`}
        fill="none"
        stroke="var(--hi)"
        strokeWidth="10"
        strokeLinecap="round"
        strokeDasharray={`${Math.PI * r}`}
        strokeDashoffset={`${Math.PI * r * (1 - v)}`}
        style={{ transition: "stroke-dashoffset var(--dur-3) var(--ease-out)" }}
      />
      <g className="brf-dial__needle" style={{ transform: `rotate(${v * 180 - 90}deg)` }}>
        <path d={`M ${cx} ${cy} L ${cx} ${cy - (r - 18)}`} stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
      </g>
      <circle cx={cx} cy={cy} r="6" fill="currentColor" />
      <text x={cx} y={cy + 48} textAnchor="middle" fontSize="30" fontWeight="700" fontFamily="var(--font-bricolage), sans-serif" fill="currentColor">
        {display}
      </text>
      <text x={cx} y={cy + 68} textAnchor="middle" fontSize="10" fontFamily="var(--font-geist-mono), monospace" letterSpacing="2" fill="currentColor" opacity="0.7">
        {label.toUpperCase()}
      </text>
    </svg>
  );
}
