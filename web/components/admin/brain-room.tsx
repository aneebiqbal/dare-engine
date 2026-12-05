"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { Block, Go, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { Button, Mark, Skeleton, Status, useToast, type StatusKind } from "@/components/ui";
import { api } from "@/lib/api";
import {
  commandApi,
  duration,
  percent,
  recoveryApi,
  type CommandChannel,
  type RecoveryStatus,
} from "@/lib/admin-command-api";
import {
  adminOpsApi,
  elapsed,
  humanize,
  type AdminOps,
  type OpsAction,
  type OpsDevice,
  type OpsJob,
  type OpsRun,
} from "@/lib/dashboard-api";
import { errorMessage } from "@/lib/research-api";
import {
  FLAG_TEXT,
  OpsActionButton,
  ago,
  jobKind,
  runKind,
  runTitle,
  useCommand,
  useOpsAction,
} from "./command-center";
import { BrainHero, MOOD_HUB, MOOD_LEDEx, type BrainMood, type CapView, type HeroFact } from "./brain-organism";
import { AgentMap, Glyph, Ring, Thumb, type AgentNode } from "./brain-visuals";
import { LiveOutput } from "@/components/live-output";
import { useActivityFeed } from "@/components/activity-provider";
import "./brain-room.css";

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
    const id = setInterval(() => void load(), 30_000);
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
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      const r = await commandApi.channels();
      setItems(r.items);
      setError(null);
    } catch (exc) {
      setError(errorMessage(exc, "Could not read the channels."));
    }
  }, []);
  useEffect(() => {
    void load();
    const id = setInterval(() => void load(), 30_000);
    return () => clearInterval(id);
  }, [load]);
  return { items, error, load };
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

/* ---------------------------------------------------------------- mission */

type GroupKey = "executing" | "evidence" | "waiting" | "fact" | "writing" | "deferred" | "completed" | "needs";

const GROUP_META: Record<GroupKey, { label: string; icon: string }> = {
  executing: { label: "Currently executing", icon: "radio" },
  evidence: { label: "Retrieving evidence", icon: "search" },
  waiting: { label: "Waiting for inference", icon: "clock" },
  fact: { label: "Fact-checking", icon: "check" },
  writing: { label: "Writing scripts", icon: "scroll" },
  deferred: { label: "Deferred", icon: "queue" },
  completed: { label: "Completed", icon: "check" },
  needs: { label: "Needs attention", icon: "target" },
};

const GROUP_ORDER: GroupKey[] = ["executing", "evidence", "waiting", "fact", "writing", "deferred", "completed", "needs"];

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
  glyph: string;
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
    r.owner,
    r.stage ? humanize(r.stage) : null,
    r.mode ? humanize(r.mode) : null,
    r.ideas ? `${r.ideas} idea${r.ideas === 1 ? "" : "s"} saved` : null,
    r.created_at ? `started ${ago(r.created_at)}` : null,
  ].filter(Boolean) as string[];
  return {
    id: `run:${r.id}`,
    group,
    pipeline: key,
    title: runTitle(r),
    detail: r.error ?? r.detail ?? (r.stage ? humanize(r.stage) : "Research run"),
    meta,
    state: failed ? "Failed" : humanize(r.status),
    kind: runKind(r.status),
    href: r.href,
    actions: r.actions,
    at: r.created_at,
    glyph: PIPELINE_GLYPH[key ?? ""] ?? "radio",
    progress,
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
  const progress =
    j.state === "failed" ? 1 : j.state === "queued" ? 0.08 : stageIndex >= 0 ? (stageIndex + 1) / STAGES.length : 0.55;
  const meta = [
    j.owner,
    j.device ? `on ${j.device}` : null,
    model,
    j.attempts ? `attempt ${j.attempts}` : null,
    ...j.flags.map((f) => FLAG_TEXT[f] ?? humanize(f)),
  ].filter(Boolean) as string[];
  return {
    id: `job:${j.id}`,
    group,
    pipeline: key,
    title: /INFERENCE/.test(j.kind) ? "Local AI task" : humanize(j.kind),
    detail: j.error ?? (j.stage ? humanize(j.stage) : j.capability ? `Needs ${j.capability}` : "Queued job"),
    meta,
    state: j.state === "failed" ? "Failed" : j.flags.length ? (FLAG_TEXT[j.flags[0]] ?? "Stalled") : humanize(j.state),
    kind: jobKind(j),
    href: null,
    actions: j.actions,
    at: j.updated_at ?? j.created_at,
    glyph: PIPELINE_GLYPH[key ?? ""] ?? "chip",
    progress,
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
  const [memoryNote, setMemoryNote] = useState("");

  const [pipelineFilter, setPipelineFilter] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [showDiagnostics, setShowDiagnostics] = useState(false);
  const [stage, setStage] = useState(0);
  const [selectedDevice, setSelectedDevice] = useState<string | null>(null);
  const touched = useRef(false);

  const devices: OpsDevice[] = ops?.workers.devices ?? [];
  const runs: OpsRun[] = useMemo(() => [...(ops?.research.active ?? []), ...(ops?.research.failed ?? [])], [ops]);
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

  /** The live feed is the only place a safe-checkpoint Pause is offered, and only on the caller's own runs. */
  const pauseByRun = useMemo(() => {
    const map = new Map<string, OpsAction>();
    for (const a of feed?.snap?.active ?? []) {
      if (a.source === "research_run" && a.pause) {
        map.set(a.id, { id: "pause", label: "Pause", method: a.pause.method, path: a.pause.path });
      }
    }
    return map;
  }, [feed]);

  const references = channels.items.reduce((n, ch) => n + ch.references, 0);
  const inProduction = channels.items.reduce((n, ch) => n + ch.ideas.in_production, 0);
  const published = channels.items.reduce((n, ch) => n + ch.ideas.published, 0);
  const scriptsReady = channels.items.reduce((n, ch) => n + ch.ideas.scripts_ready, 0);
  const toReview = channels.items.reduce((n, ch) => n + ch.ideas.to_review, 0);

  /* ------------------------------------------------------------- mood */
  const learningLive =
    runningJobs.some((j) => /audit|daily/i.test(baseKind(j.kind))) ||
    runningRuns.some((r) => /audit|daily/i.test(r.stage ?? ""));
  const generatingLive =
    runningJobs.some((j) => /script|video_script|creative|topic|lab|ideate|angle|claim_review|evidence_plan/i.test(baseKind(j.kind))) ||
    runningRuns.some((r) => ["ideate", "angle", "script", "gate", "validate", "save"].includes((r.stage ?? "").toLowerCase()));
  const lastRecoveryAt = golden.state?.last_recovery?.at ?? null;
  const recovering = lastRecoveryAt != null && now / 1000 - lastRecoveryAt < 3600;

  const mood: BrainMood =
    !ops || (ops.workers.total > 0 && ops.workers.online === 0) || ops.workers.total === 0
      ? "offline"
      : generatingLive
        ? "generating"
        : runningRuns.length > 0 || runningJobs.length > 0
          ? learningLive
            ? "learning"
            : "researching"
          : learningLive
            ? "learning"
            : recovering
              ? "recovering"
              : waitingAny
                ? "waiting"
                : "idle";

  useEffect(() => {
    if (!touched.current && MOOD_HUB[mood] >= 0) setStage(MOOD_HUB[mood]);
  }, [mood]);

  const facts: HeroFact[] = !ops
    ? []
    : [
        { label: `${ops.workers.online} of ${ops.workers.total} computers online`, tone: ops.workers.online > 0 ? "ok" : "bad" },
        runningRuns.length + runningJobs.length > 0
          ? { label: `${runningRuns.length + runningJobs.length} executing`, tone: "live" }
          : { label: "Nothing executing", tone: "off" },
        ...(ops.jobs.queued > 0 ? [{ label: `${ops.jobs.queued} queued`, tone: "off" as const }] : []),
        ...(ops.jobs.failed_recent > 0 ? [{ label: `${ops.jobs.failed_recent} failed in 24 h`, tone: "bad" as const }] : []),
        ...(golden.state && golden.state.blockers.length > 0
          ? [{ label: `${golden.state.blockers.length} resource blocker${golden.state.blockers.length === 1 ? "" : "s"}`, tone: "bad" as const }]
          : []),
      ];

  /* ---------------------------------------------------------- missions */
  const missions: Mission[] = useMemo(() => {
    const rows: Mission[] = [...runs.map(missionFromRun), ...jobs.map((j) => missionFromJob(j, modelFor(j)))];
    if (command) {
      for (const a of command.audit) {
        rows.push({
          id: `audit:${a.action}:${a.at ?? ""}`,
          group: "completed",
          pipeline: null,
          title: humanize(a.action),
          detail: [a.target_type ? humanize(a.target_type) : null, a.actor].filter(Boolean).join(" · "),
          meta: [a.at ? ago(a.at) : null].filter(Boolean) as string[],
          state: "Recorded",
          kind: "done",
          href: null,
          actions: [],
          at: a.at,
          glyph: "check",
          progress: 1,
        });
      }
    }
    return rows;
  }, [runs, jobs, command, modelFor]);

  const filtered = missions.filter((m) => {
    if (pipelineFilter && m.pipeline !== pipelineFilter) return false;
    if (query.trim()) {
      const q = query.trim().toLowerCase();
      const hay = `${m.title} ${m.detail} ${m.meta.join(" ")}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const byGroup = useMemo(() => {
    const map = new Map<GroupKey, Mission[]>();
    for (const g of GROUP_ORDER) map.set(g, []);
    for (const m of filtered) map.get(m.group)!.push(m);
    return map;
  }, [filtered]);

  const featuredId = filtered.find((m) => m.group === "executing")?.id ?? filtered[0]?.id ?? null;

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

  /* ------------------------------------------------------- live studio */
  const liveRun = runningRuns[0] ?? runs.find((r) => r.status !== "failed") ?? null;
  const liveJob = runningJobs[0] ?? null;
  const queued = queuedJobs[0] ?? null;
  const activity = feed?.snap?.active ?? [];
  const currentActivity = activity.find((a) => a.status === "running") ?? activity[0] ?? null;
  const liveJobId = liveJob && liveJob.mine ? liveJob.id : null;
  const liveModel = modelFor(liveJob) ?? currentActivity?.model ?? currentActivity?.child?.model ?? null;
  const remainingSecs =
    currentActivity?.counters && typeof currentActivity.counters.budget_remaining_seconds === "number"
      ? (currentActivity.counters.budget_remaining_seconds as number)
      : null;

  const studio = [
    { label: "Topic", value: liveRun?.channel ?? currentActivity?.channel_name ?? "No active topic" },
    { label: "Working on", value: liveJob ? humanize(liveJob.kind) : currentActivity?.label ?? (liveRun?.stage ? humanize(liveRun.stage) : "Nothing right now") },
    { label: "Model", value: liveModel ?? "—" },
    { label: "Tool", value: liveRun?.mode ? humanize(liveRun.mode) : currentActivity?.source ? humanize(currentActivity.source) : "—" },
    { label: "Stage", value: liveRun?.stage ? humanize(liveRun.stage) : liveJob?.stage ? humanize(liveJob.stage) : currentActivity?.stage ? humanize(currentActivity.stage) : "—" },
  ];

  /* --------------------------------------------------------- hero caps */
  const caps: CapView[] = [
    {
      key: "research",
      verb: "Research",
      line: "Sweeps public sources for what people in your niche are asking, watching and arguing about.",
      mini: "research",
      metrics: [
        { label: "Active runs", value: runs.filter((r) => r.active).length },
        { label: "Queued", value: ops?.jobs.queued ?? 0 },
        { label: "Finished 7 d", value: command?.research.finished ?? "—" },
        { label: "First idea", value: command?.first_idea.median_seconds != null ? duration(command.first_idea.median_seconds) : "—" },
      ],
      status: [{ kind: runs.some((r) => r.status === "running") ? "running" : "live", text: runs.some((r) => r.status === "running") ? "Live" : "Ready" }],
    },
    {
      key: "discover",
      verb: "Discover",
      line: "Finds real videos around a topic and keeps them as references for the next idea.",
      mini: "discover",
      metrics: [
        { label: "References", value: references },
        { label: "Channels", value: command?.channels.total ?? 0 },
        { label: "Verified", value: command?.channels.verified ?? 0 },
        { label: "Ideas 24 h", value: command?.output.ideas_24h ?? "—" },
      ],
      status: [{ kind: "live" }],
    },
    {
      key: "understand",
      verb: "Understand",
      line: "Learns your channel from a few answers and keeps the persona and strategy current.",
      mini: "understand",
      metrics: [
        { label: "Personas", value: `${command?.channels.with_persona ?? 0}/${command?.channels.total ?? 0}` },
        { label: "Strategies", value: `${command?.channels.with_strategy ?? 0}/${command?.channels.total ?? 0}` },
        { label: "References", value: references },
        { label: "Signals", value: recovery.status?.delivered ?? "—" },
      ],
      status: [{ kind: (command?.channels.with_persona ?? 0) > 0 ? "live" : "preview", text: (command?.channels.with_persona ?? 0) > 0 ? "Learning" : "Not set" }],
    },
    {
      key: "invent",
      verb: "Invent",
      line: "Collides evidence with your personality into original concepts worth filming.",
      mini: "invent",
      metrics: [
        { label: "Ideas today", value: command?.output.ideas_today ?? "—" },
        { label: "Ideas 7 d", value: command?.output.ideas_7d ?? "—" },
        { label: "Accepted", value: recovery.status?.delivered ?? "—" },
        { label: "Waiting", value: recovery.status?.waiting ?? "—" },
      ],
      status: [{ kind: "live" }],
    },
    {
      key: "write",
      verb: "Write",
      line: "Turns the concept you pick into a complete scene-by-scene script.",
      mini: "write",
      metrics: [
        { label: "Scripts today", value: command?.output.scripts_today ?? "—" },
        { label: "Scripts 7 d", value: command?.output.scripts_7d ?? "—" },
        { label: "Failed 7 d", value: command?.output.scripts_failed_7d ?? "—" },
        { label: "Success", value: percent(command?.research.rate) },
      ],
      status: [{ kind: (command?.output.scripts_failed_7d ?? 0) > 0 ? "preview" : "live", text: (command?.output.scripts_failed_7d ?? 0) > 0 ? "Some failed" : "Ready" }],
    },
    {
      key: "produce",
      verb: "Produce",
      line: "Builds the shot list, teleprompter and production book for recording day.",
      mini: "produce",
      metrics: [
        { label: "In production", value: inProduction },
        { label: "Published", value: published },
        { label: "Scripts ready", value: scriptsReady },
        { label: "To review", value: toReview },
      ],
      status: [{ kind: "live" }],
    },
    {
      key: "learn",
      verb: "Learn",
      line: "Remembers what you approve and reject, then steers the next round of ideas.",
      mini: "learn",
      metrics: [
        { label: "Accepted", value: recovery.status?.delivered ?? "—" },
        { label: "Rejected", value: recovery.status?.rejected ?? "—" },
        { label: "Runs resumed", value: command?.recovery.resumed ?? "—" },
        { label: "Recovered", value: command?.recovery.recovered ?? "—" },
      ],
      status: [{ kind: "live" }],
    },
  ];

  /* ------------------------------------------------------ output gallery */
  const c = command;
  const gallery = [
    { kind: "New ideas", title: `${c?.output.ideas_today ?? 0} today`, meta: `${c?.output.ideas_7d ?? 0} this week`, thumb: "idea", seed: 1, href: "/research" },
    { kind: "Research briefs", title: `${c?.research.succeeded ?? 0} runs finished well`, meta: `${percent(c?.research.rate)} success`, thumb: "research", seed: 2, href: "/admin/research" },
    { kind: "Video references", title: `${references} saved`, meta: `${channels.items.length} channels`, thumb: "reference", seed: 3, href: "/admin/channels" },
    { kind: "Completed scripts", title: `${c?.output.scripts_today ?? 0} today`, meta: `${c?.output.scripts_7d ?? 0} this week`, thumb: "script", seed: 4, href: "/research" },
    { kind: "Production packages", title: `${inProduction} in production`, meta: `${published} published`, thumb: "production", seed: 5, href: "/production" },
    { kind: "Verified claims", title: `${recovery.status?.delivered ?? 0} accepted`, meta: `${recovery.status?.rejected ?? 0} rejected`, thumb: "claim", seed: 6, href: "/admin/research" },
    { kind: "Creator intelligence", title: `${command?.channels.with_persona ?? 0} personas`, meta: `${command?.channels.with_strategy ?? 0} strategies`, thumb: "memory", seed: 7, href: "/admin/channels" },
  ];

  /* --------------------------------------------------------- memory panel */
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

  /* ------------------------------------------------------- agent network */
  const agentNodes: AgentNode[] = useMemo(() => {
    const n = devices.length;
    return devices.map((d, i) => {
      const angle = n === 1 ? Math.PI / 2 : -Math.PI / 2 + (i * 2 * Math.PI) / n;
      return {
        id: d.id,
        name: d.name,
        status: d.status,
        owner: d.owner,
        memory: d.memory,
        models: d.models,
        loaded: d.loaded,
        job: d.job ? { kind: d.job.kind, model: d.job.model } : null,
        x: 210 + 132 * Math.cos(angle),
        y: 210 + 132 * Math.sin(angle),
      };
    });
  }, [devices]);

  const selected = devices.find((d) => d.id === selectedDevice) ?? null;

  const scrollToMissions = () => {
    const el = document.getElementById("missions");
    if (!el) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    el.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
  };

  /* -------------------------------------------------------------- render */
  if (opsError && !ops) {
    return (
      <div className="flex flex-col gap-6">
        <InlineError message={opsError} onRetry={() => void reload()} />
        <div className="flex flex-col gap-3" role="status" aria-busy="true" aria-label="Loading the Brain">
          <Skeleton className="h-72" />
          <Skeleton className="h-48" />
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-12">
      <BrainHero
        mood={mood}
        caps={caps}
        stage={stage}
        onStage={(i) => {
          touched.current = true;
          setStage(i);
        }}
        facts={facts}
        updatedAt={ops?.generated_at ? ago(ops.generated_at) : null}
        actions={
          <>
            <Button variant="ghost" size="sm" onClick={() => void Promise.all([reload(), golden.load()])}>
              Refresh
            </Button>
            <Go href="/admin/models?tab=devices">Devices</Go>
          </>
        }
      />

      {opsError ? <InlineError message={opsError} onRetry={() => void reload()} /> : null}
      {commandError ? <InlineError message={commandError} onRetry={() => void reload()} /> : null}
      {golden.error ? <InlineError message={golden.error} onRetry={() => void golden.load()} /> : null}

      {/* ---------------------------------------------------- live studio */}
      <Block id="studio" index="Live" title="What the Brain is doing right now">
        <div className="grid gap-8 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
          <div className="flex flex-col gap-6">
            <div className="grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-3">
              {studio.map((f) => (
                <div key={f.label} className="flex min-w-0 flex-col gap-1.5">
                  <span className="folio">{f.label}</span>
                  <span className="min-w-0 break-words font-display text-lg font-semibold leading-tight tracking-tight">{f.value}</span>
                </div>
              ))}
              <div className="flex min-w-0 flex-col gap-1.5">
                <span className="folio">Executing for</span>
                <span className="font-display text-lg font-semibold leading-tight tracking-tight">
                  {activeAny ? (liveRun?.created_at ? elapsed(liveRun.created_at, now) : liveJob?.created_at ? elapsed(liveJob.created_at, now) : "—") : "—"}
                </span>
              </div>
              <div className="flex min-w-0 flex-col gap-1.5">
                <span className="folio">Queued for</span>
                <span className="font-display text-lg font-semibold leading-tight tracking-tight">
                  {!activeAny && (queued?.created_at || liveRun?.created_at) ? elapsed(queued?.created_at ?? liveRun?.created_at ?? null, now) : "—"}
                </span>
              </div>
              <div className="flex min-w-0 flex-col gap-1.5">
                <span className="folio">Remaining</span>
                <span className="font-display text-lg font-semibold leading-tight tracking-tight">{fmtSecs(remainingSecs)}</span>
              </div>
            </div>

            <div className="flex flex-col gap-3 border-t-[1.5px] border-text pt-5">
              <h3 className="app-h3">Generated output</h3>
              {liveJobId ? (
                <LiveOutput jobId={liveJobId} />
              ) : (
                <div className="br-mini" style={{ width: "100%" }}>
                  <div className="flex items-center gap-2">
                    <span className={`br-live-dot ${activeAny ? "" : waitingAny ? "" : "br-live-dot--off"}`} />
                    <span className="uppercase tracking-[0.14em]">{activeAny ? "Working" : waitingAny ? "Waiting" : "Idle"}</span>
                  </div>
                  <p className="normal-case tracking-normal">
                    {activeAny
                      ? "The model is working, but this task streams no readable text — it is a render, transcription or retrieval step."
                      : waitingAny
                        ? `Nothing is generating. ${queued ? `Waiting: ${queued.flags.length ? (FLAG_TEXT[queued.flags[0]] ?? "Queued") : "queued for a capable device"}.` : "Work is waiting for a resource."}`
                        : "No model is generating right now. The next output appears here the moment work starts."}
                  </p>
                </div>
              )}
            </div>
          </div>

          <aside className="flex flex-col gap-4">
            <h3 className="app-h3">Completed artifacts</h3>
            <div className="grid grid-cols-2 gap-3">
              {[
                { label: "Ideas today", value: c?.output.ideas_today ?? "—" },
                { label: "Scripts today", value: c?.output.scripts_today ?? "—" },
                { label: "Ideas 7 d", value: c?.output.ideas_7d ?? "—" },
                { label: "Scripts 7 d", value: c?.output.scripts_7d ?? "—" },
              ].map((f) => (
                <div key={f.label} className="rounded-[14px] border border-border bg-surface p-4">
                  <span className="folio">{f.label}</span>
                  <div className="mt-2 font-display text-3xl font-semibold leading-none tracking-tight">{f.value}</div>
                </div>
              ))}
            </div>
            <ul className="flex flex-col gap-2">
              {channels.items
                .filter((ch) => ch.ideas.scripts_ready + ch.ideas.in_production + ch.ideas.published + ch.ideas.to_review > 0)
                .slice(0, 4)
                .map((ch) => (
                  <li key={ch.id}>
                    <Link
                      href={`/channels/${ch.id}`}
                      className="flex items-center justify-between gap-3 rounded-[10px] border border-border bg-surface px-4 py-3 transition hover:bg-surface-2"
                    >
                      <span className="min-w-0 truncate text-[0.9375rem] font-medium">{ch.name}</span>
                      <span className="shrink-0 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                        {ch.ideas.scripts_ready} script{ch.ideas.scripts_ready === 1 ? "" : "s"}
                        {ch.ideas.in_production > 0 ? ` · ${ch.ideas.in_production} prod` : ""}
                      </span>
                    </Link>
                  </li>
                ))}
            </ul>
            <Go href="/research">Open research</Go>
          </aside>
        </div>
      </Block>

      {/* ------------------------------------------------------ pipeline */}
      <Block id="pipeline" index="Lifecycle" title="The intelligence pipeline">
        <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
          Real runs and jobs mapped onto the lifecycle. The pulse is the work travelling; select a stage to see what is inside it.
        </p>
        <div className="br-flow">
          <div className="br-flow__track">
            <div className="br-flow__line" />
            <div className="br-flow__run">
              <span className="br-flow__pulse" />
            </div>
            {PIPELINE.map((p, i) => {
              const active = pipelineCounts.active.get(p.key) ?? 0;
              const done = pipelineCounts.done.get(p.key) ?? 0;
              const selectedStage = pipelineFilter === p.key;
              return (
                <button
                  key={p.key}
                  type="button"
                  aria-pressed={selectedStage}
                  data-live={active > 0}
                  data-done={done > 0 && active === 0}
                  onClick={() => {
                    setPipelineFilter(selectedStage ? null : p.key);
                    if (!selectedStage) scrollToMissions();
                  }}
                  className="br-flow__node"
                >
                  <span className="br-flow__dot" aria-hidden />
                  <span className="br-flow__n">{String(i + 1).padStart(2, "0")}</span>
                  <span className="br-flow__label">{p.label}</span>
                  <span className="br-flow__hint">{p.hint}</span>
                  <span className="br-flow__count">
                    {active > 0 ? `${active} live` : "idle"}
                    {done > 0 ? ` · ${done} done` : ""}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      </Block>

      {/* ------------------------------------------------- mission control */}
      <div id="missions" className="flex scroll-mt-8 flex-col gap-10">
        <div className="br-section__head">
          <div className="flex min-w-0 flex-col gap-2">
            <span className="folio">Mission control</span>
            <h2 className="app-h2">Every mission, grouped by what it needs</h2>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search missions"
              aria-label="Search missions"
              className="min-h-[2.75rem] rounded-[10px] border border-border bg-surface-2 px-4 text-[0.9375rem] text-text placeholder:text-muted"
            />
            {golden.state ? (
              <label className="flex items-center gap-2">
                <span className="folio">Admission</span>
                <select
                  value={golden.state.mode}
                  onChange={(e) => void golden.choose(e.target.value)}
                  aria-label="Admission priority"
                  className="min-h-[2.75rem] rounded-[10px] border border-border bg-surface-2 px-3 text-[0.9375rem] text-text"
                >
                  {golden.state.modes.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
            <Button variant="ghost" size="sm" onClick={() => void Promise.all([reload(), golden.load()])}>
              Refresh
            </Button>
          </div>
        </div>

        {pipelineFilter ? (
          <div className="flex flex-wrap items-center gap-3">
            <p className="text-[0.9375rem] text-muted">
              Showing <Mark>{PIPELINE_LABEL[pipelineFilter]}</Mark> work only.
            </p>
            <Button variant="ghost" size="sm" onClick={() => setPipelineFilter(null)}>
              Clear filter
            </Button>
          </div>
        ) : null}

        {GROUP_ORDER.map((g) => {
          const rows = byGroup.get(g) ?? [];
          const meta = GROUP_META[g];
          return (
            <section key={g} aria-label={meta.label} className="flex flex-col gap-4">
              <div className="flex items-center gap-2.5">
                <Glyph name={meta.icon} size={18} className="text-muted" />
                <h3 className="app-h3">{meta.label}</h3>
                <span className="font-mono text-sm font-normal text-muted">({rows.length})</span>
                <span aria-hidden className="ml-2 h-px min-w-4 flex-1 bg-border" />
              </div>
              {rows.length === 0 ? (
                <p className="px-1 text-[0.8125rem] leading-[1.5] text-muted">
                  {g === "needs"
                    ? "Nothing needs attention right now."
                    : g === "completed"
                      ? "No completed work recorded yet."
                      : `Nothing is ${meta.label.toLowerCase()} right now.`}
                </p>
              ) : (
                <div className="br-bento">
                  {rows.slice(0, 24).map((m) => {
                    const featured = m.id === featuredId && rows.length > 1;
                    const pause = m.id.startsWith("run:") ? pauseByRun.get(m.id.slice(4)) : undefined;
                    return (
                      <article key={m.id} className={`br-card ${featured ? "br-card--feature" : ""}`}>
                        <div className="br-card__top">
                          <span className="br-card__glyph">
                            <Glyph name={m.glyph} size={18} />
                          </span>
                          <Status kind={m.kind}>{m.state}</Status>
                        </div>
                        <div className="flex min-w-0 flex-col gap-1.5">
                          {m.href ? (
                            <Link href={m.href} className="br-card__title underline-offset-4 hover:underline">
                              {m.title}
                            </Link>
                          ) : (
                            <h4 className="br-card__title">{m.title}</h4>
                          )}
                          <p className="br-card__detail">{m.detail}</p>
                        </div>
                        <div
                          className="br-card__bar"
                          role="progressbar"
                          aria-valuemin={0}
                          aria-valuemax={100}
                          aria-valuenow={Math.round(m.progress * 100)}
                          aria-label={`${m.title} progress`}
                        >
                          <i style={{ transform: `scaleX(${m.progress})` }} />
                        </div>
                        {m.meta.length > 0 ? <p className="br-card__meta">{m.meta.join("  ·  ")}</p> : null}
                        <div className="br-card__actions">
                          {pause ? (
                            <OpsActionButton
                              action={pause}
                              context={m.title}
                              busy={busy === `${m.id}:pause`}
                              onRun={() => void run(`${m.id}:pause`, pause)}
                            />
                          ) : null}
                          {m.actions.map((a) => (
                            <OpsActionButton
                              key={a.id}
                              action={a}
                              context={m.title}
                              busy={busy === `${m.id}:${a.id}`}
                              onRun={() => void run(`${m.id}:${a.id}`, a)}
                            />
                          ))}
                        </div>
                      </article>
                    );
                  })}
                </div>
              )}
            </section>
          );
        })}

        {golden.state && golden.state.queued.some((q) => q.queued > 0) ? (
          <section aria-label="Held by resource mode" className="flex flex-col gap-3">
            <div className="flex items-center gap-2.5">
              <Glyph name="queue" size={18} className="text-muted" />
              <h3 className="app-h3">Held by the resource mode</h3>
              <span aria-hidden className="ml-2 h-px min-w-4 flex-1 bg-border" />
            </div>
            <div className="br-bento">
              {golden.state.queued
                .filter((q) => q.queued > 0)
                .map((q) => {
                  const admitted = golden.state?.admitted.some((a) => a.class === q.class) ?? false;
                  return (
                    <article key={q.class} className="br-card">
                      <div className="br-card__top">
                        <span className="br-card__glyph">
                          <Glyph name="queue" size={18} />
                        </span>
                        <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                          {q.queued} queued
                        </span>
                      </div>
                      <h4 className="br-card__title">{q.label}</h4>
                      <p className="br-card__detail">{admitted ? "Admitted in this mode" : "Held: not admitted in this mode"}</p>
                    </article>
                  );
                })}
            </div>
          </section>
        ) : null}
      </div>

      {/* ------------------------------------------------------ agent network */}
      <Block id="agents" index="Agents" title="Who is working">
        <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <div className="flex flex-col items-center gap-4">
            {devices.length === 0 ? (
              <Unavailable>
                No computer is paired. Research and scripts that need local AI wait until one connects.
              </Unavailable>
            ) : (
              <>
                <AgentMap nodes={agentNodes} selected={selectedDevice} onSelect={setSelectedDevice} />
                <p className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                  {devices.filter((d) => d.status === "online").length} online · {devices.filter((d) => d.status === "online" && !d.job).length} free slots
                </p>
              </>
            )}
          </div>

          <div className="flex flex-col gap-4">
            {selected ? (
              <article className="flex flex-col gap-4 rounded-[16px] border border-border bg-surface p-5">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex min-w-0 flex-col gap-1">
                    <h3 className="app-h3 break-words">{selected.name}</h3>
                    <p className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                      {selected.owner ?? "No owner"} · {selected.status}
                      {selected.shared ? " · shared" : ""}
                    </p>
                  </div>
                  <Status kind={selected.status === "online" ? (selected.job ? "running" : "done") : "paused"}>
                    {selected.status === "online" ? (selected.job ? "Working" : "Online") : humanize(selected.status)}
                  </Status>
                </div>

                <div className="flex items-center gap-4">
                  <Ring
                    value={selected.memory ? (selected.memory.total_gb > 0 ? selected.memory.used_gb / selected.memory.total_gb : 0) : 0}
                    size={84}
                    tone={selected.memory && selected.memory.total_gb > 0 && selected.memory.used_gb / selected.memory.total_gb > 0.85 ? "var(--coral)" : "var(--hi)"}
                    label={selected.memory ? `${Math.round((selected.memory.used_gb / selected.memory.total_gb) * 100)}%` : "—"}
                    sub="memory"
                  />
                  <div className="flex flex-col gap-2">
                    <span className="folio">Assignment</span>
                    <span className="text-[0.9375rem] font-medium">{selected.job ? humanize(selected.job.kind) : "Idle"}</span>
                    <span className="font-mono text-[0.8125rem] text-muted">{selected.job?.model ?? selected.default_model ?? "—"}</span>
                  </div>
                </div>

                <div className="flex flex-col gap-2">
                  <span className="folio">Models</span>
                  {selected.models.length === 0 ? (
                    <span className="text-[0.8125rem] text-muted">No models reported on the last heartbeat.</span>
                  ) : (
                    <ul className="flex flex-wrap gap-1.5">
                      {selected.models.slice(0, 10).map((m) => (
                        <li
                          key={m}
                          className={`rounded-full border px-2.5 py-1 font-mono text-[0.72rem] ${
                            selected.loaded.includes(m) ? "border-text bg-hi text-hi-ink" : "border-border bg-surface-2 text-muted"
                          }`}
                        >
                          {m}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <dl className="grid grid-cols-2 gap-x-4 gap-y-2 border-t border-border pt-3 text-[0.8125rem]">
                  <div className="flex flex-col">
                    <dt className="folio">Capabilities</dt>
                    <dd className="font-mono text-text">{selected.capabilities.join(", ") || "—"}</dd>
                  </div>
                  <div className="flex flex-col">
                    <dt className="folio">Client</dt>
                    <dd className="font-mono text-text">{selected.client_version ?? "—"}</dd>
                  </div>
                  <div className="flex flex-col">
                    <dt className="folio">Last seen</dt>
                    <dd className="font-mono text-text">{ago(selected.last_seen_at)}</dd>
                  </div>
                  <div className="flex flex-col">
                    <dt className="folio">Ollama</dt>
                    <dd className="font-mono text-text">
                      {selected.ollama_reachable == null ? "—" : selected.ollama_reachable ? "reachable" : "unreachable"}
                    </dd>
                  </div>
                </dl>
              </article>
            ) : (
              <Unavailable>Select a computer on the map to inspect its memory, models and assignment.</Unavailable>
            )}

            {c && c.models.length > 0 ? (
              <div className="flex flex-col gap-3 border-t-[1.5px] border-text pt-5">
                <h3 className="app-h3">Inference speed, last 7 days</h3>
                <ul className="flex flex-col gap-2">
                  {c.models.map((m) => (
                    <li key={m.model} className="flex items-center gap-3">
                      <span className="min-w-0 flex-1 truncate font-mono text-[0.8125rem]">{m.model}</span>
                      <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-surface-3">
                        <span
                          className="block h-full rounded-full bg-text"
                          style={{ width: `${Math.min(100, (m.calls / Math.max(1, c.models[0].calls)) * 100)}%` }}
                        />
                      </span>
                      <span className="shrink-0 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                        {m.calls} call{m.calls === 1 ? "" : "s"}
                        {m.tokens_per_second != null ? ` · ${m.tokens_per_second} tok/s` : ""}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        </div>
      </Block>

      {/* ---------------------------------------------------- memory & learning */}
      <Block id="memory" index="Memory" title="What the Brain knows and learns">
        <div className="grid gap-8 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
          <div className="flex flex-col gap-6">
            <svg viewBox="0 0 320 190" className="w-full rounded-[16px] border border-border bg-surface" role="img" aria-label="Knowledge map of personas, strategies, references and concepts">
              <line x1="160" y1="95" x2="70" y2="45" stroke="var(--border)" strokeWidth="1.5" />
              <line x1="160" y1="95" x2="250" y2="45" stroke="var(--border)" strokeWidth="1.5" />
              <line x1="160" y1="95" x2="70" y2="150" stroke="var(--border)" strokeWidth="1.5" />
              <line x1="160" y1="95" x2="250" y2="150" stroke="var(--border)" strokeWidth="1.5" />
              <circle cx="160" cy="95" r="30" fill="#151515" />
              <g transform="translate(146,82) scale(1.2)" color="#D4FF45">
                <Glyph name="brain" size={24} strokeWidth={1.4} />
              </g>
              {[
                { x: 70, y: 45, label: "Personas", value: command?.channels.with_persona ?? 0, color: "var(--hi)" },
                { x: 250, y: 45, label: "Strategies", value: command?.channels.with_strategy ?? 0, color: "var(--lavender)" },
                { x: 70, y: 150, label: "References", value: references, color: "var(--coral)" },
                { x: 250, y: 150, label: "Concepts", value: recovery.status?.delivered ?? 0, color: "var(--success)" },
              ].map((n) => (
                <g key={n.label} transform={`translate(${n.x}, ${n.y})`}>
                  <circle r="24" fill="var(--surface)" stroke={n.color} strokeWidth="1.5" />
                  <text textAnchor="middle" y="-2" fill="var(--text)" fontSize="15" fontWeight="700" fontFamily="var(--font-bricolage), sans-serif">
                    {n.value}
                  </text>
                  <text textAnchor="middle" y="12" fill="var(--muted)" fontSize="7.5" fontFamily="var(--font-geist-mono), monospace" letterSpacing="1">
                    {n.label.toUpperCase()}
                  </text>
                </g>
              ))}
            </svg>

            <div className="flex flex-col gap-3">
              <h3 className="app-h3">Durable creative memory</h3>
              {memoryItems.length === 0 ? (
                <Unavailable>
                  {firstPersonaChannel
                    ? "No liked or rejected patterns are stored for this channel yet."
                    : "No channel has a persona yet, so there is no creative memory to show."}
                </Unavailable>
              ) : (
                <div className="br-chips">
                  {memoryItems.slice(0, 10).map((m, i) => (
                    <span
                      key={i}
                      className="br-chip"
                      data-tone={
                        /reject/i.test(m.kind) ? "reject" : /like|accept|prefer/i.test(m.kind) ? "accept" : "neutral"
                      }
                      style={{ "--d": `${(i % 6) * 0.2}s` } as CSSProperties}
                    >
                      {m.text}
                    </span>
                  ))}
                </div>
              )}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void remember();
                }}
                className="flex flex-col gap-2"
              >
                <label htmlFor="memory-correct" className="folio">
                  Correct the record
                </label>
                <div className="flex gap-2">
                  <input
                    id="memory-correct"
                    type="text"
                    value={memoryNote}
                    onChange={(e) => setMemoryNote(e.target.value)}
                    disabled={!firstPersonaChannel}
                    placeholder={firstPersonaChannel ? `A signal for ${firstPersonaChannel.name}` : "No channel with a persona yet"}
                    className="min-h-[2.75rem] flex-1 rounded-[10px] border border-border bg-surface-2 px-4 text-[0.9375rem] text-text placeholder:text-muted disabled:opacity-50"
                  />
                  <Button type="submit" size="sm" disabled={!firstPersonaChannel || !memoryNote.trim()}>
                    Remember
                  </Button>
                </div>
              </form>
              <p className="text-[0.8125rem] leading-[1.5] text-muted">
                These are the stored signals the ideation model reads as steer. Approved strategy is never changed silently:
                edits happen in the channel&apos;s persona and strategy.
              </p>
            </div>
          </div>

          <div className="flex flex-col gap-6">
            <section className="flex flex-col gap-3">
              <h3 className="app-h3">Research knowledge</h3>
              {c ? (
                <dl className="flex flex-col divide-y divide-border border-y border-border">
                  {Object.entries(c.research.by_status).map(([status, n]) => (
                    <div key={status} className="flex items-center justify-between gap-4 py-2.5">
                      <dt className="text-[0.8125rem] text-muted">{humanize(status)}</dt>
                      <dd className="font-mono text-[0.8125rem]">{n}</dd>
                    </div>
                  ))}
                  <div className="flex items-center justify-between gap-4 py-2.5">
                    <dt className="text-[0.8125rem] text-muted">Success rate</dt>
                    <dd className="font-mono text-[0.8125rem]">{percent(c.research.rate)}</dd>
                  </div>
                </dl>
              ) : (
                <Skeleton className="h-24" />
              )}
            </section>

            <section className="flex flex-col gap-3">
              <h3 className="app-h3">Stored concepts</h3>
              {recovery.error ? (
                <InlineError message={recovery.error} onRetry={() => void recovery.load()} />
              ) : !recovery.status ? (
                <Skeleton className="h-20" />
              ) : (
                <div className="grid grid-cols-3 gap-3">
                  {[
                    { label: "Waiting", value: recovery.status.waiting },
                    { label: "Delivered", value: recovery.status.delivered },
                    { label: "Rejected", value: recovery.status.rejected },
                  ].map((f) => (
                    <div key={f.label} className="rounded-[14px] border border-border bg-surface p-4">
                      <span className="folio">{f.label}</span>
                      <div className="mt-2 font-display text-2xl font-semibold leading-none">{f.value}</div>
                    </div>
                  ))}
                </div>
              )}
              <p className="text-[0.8125rem] leading-[1.5] text-muted">
                Concepts the model wrote but that have not become ideas yet. They are never shown as finished work.
              </p>
            </section>
          </div>
        </div>
      </Block>

      {/* ------------------------------------------------------- golden time */}
      <Block id="golden" index="Golden time" title="What it does when the computer is free">
        {!golden.state ? (
          golden.error ? (
            <InlineError message={golden.error} onRetry={() => void golden.load()} />
          ) : (
            <Skeleton className="h-40" />
          )
        ) : (
          <div className="flex flex-col gap-8 rounded-[20px] border border-border bg-surface p-[clamp(1.25rem,3vw,2rem)]">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="flex flex-col gap-2">
                <span className="folio">Autonomous mode</span>
                <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
                  {golden.state.mode === "paused"
                    ? "Nothing new starts; active work finishes and checkpoints."
                    : "Work is admitted in this order as resources allow. Automatic recovery is the default for eligible work."}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Operating mode">
                {golden.state.modes.map((mode) => {
                  const current = mode === golden.state?.mode;
                  return (
                    <button
                      key={mode}
                      type="button"
                      disabled={golden.busy !== null}
                      onClick={() => void golden.choose(mode)}
                      aria-pressed={current}
                      className={`min-h-[2.75rem] rounded-full border-[1.5px] px-4 text-[0.8125rem] font-[560] transition duration-1 ease-out active:scale-[0.97] disabled:opacity-50 ${
                        current
                          ? "border-text bg-hi text-hi-ink"
                          : "border-text bg-transparent text-text hover:bg-text hover:text-bg"
                      }`}
                    >
                      {mode}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="flex flex-wrap items-end gap-8">
              <Ring
                value={golden.state.resources.available_gb != null && golden.state.resources.swap_used_gb != null
                  ? golden.state.resources.available_gb / Math.max(0.1, golden.state.resources.available_gb + golden.state.resources.swap_used_gb)
                  : 0}
                size={104}
                label={golden.state.resources.available_gb != null ? `${golden.state.resources.available_gb} GB` : "—"}
                sub="free memory"
              />
              <Ring
                value={golden.state.resources.swap_used_gb != null && golden.state.resources.available_gb != null
                  ? golden.state.resources.swap_used_gb / Math.max(0.1, golden.state.resources.available_gb + golden.state.resources.swap_used_gb)
                  : 0}
                size={104}
                tone="var(--coral)"
                label={golden.state.resources.swap_used_gb != null ? `${golden.state.resources.swap_used_gb} GB` : "—"}
                sub="swap in use"
              />
              <div className="grid flex-1 grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-3">
                {[
                  { label: "Load", value: golden.state.resources.load ?? "—" },
                  { label: "Idle", value: golden.state.resources.idle_seconds == null ? "—" : `${Math.round(golden.state.resources.idle_seconds)} s` },
                  { label: "Resident", value: golden.state.resources.resident_models.length },
                ].map((f) => (
                  <div key={f.label} className="flex flex-col gap-1">
                    <span className="folio">{f.label}</span>
                    <span className="font-display text-2xl font-semibold leading-none tracking-tight">{f.value}</span>
                    {f.label === "Resident" ? (
                      <span className="font-mono text-[0.72rem] text-muted">
                        {golden.state.resources.resident_models.slice(0, 2).join(", ") || "none"}
                      </span>
                    ) : null}
                  </div>
                ))}
              </div>
            </div>

            {golden.state.blockers.length > 0 ? (
              <ul className="flex flex-col gap-1 rounded-[14px] bg-danger-soft px-4 py-3 text-[0.8125rem] text-danger">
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
          </div>
        )}
      </Block>

      {/* ---------------------------------------------------- output gallery */}
      <Block id="output" index="Output" title="Deliverables, not busy work">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
            {c
              ? `${c.research.succeeded} of ${c.research.finished} research runs finished well in the last ${c.window_days} days.` +
                (c.first_idea.median_seconds != null ? ` A first idea takes about ${duration(c.first_idea.median_seconds)}.` : "") +
                (c.recovery.resumed > 0 ? ` ${c.recovery.resumed} run${c.recovery.resumed === 1 ? "" : "s"} resumed after stopping.` : "")
              : "Reading the measured output."}
          </p>
          <div className="flex items-center gap-4">
            <Ring value={c?.research.rate ?? 0} size={84} label={percent(c?.research.rate)} sub="success" />
          </div>
        </div>

        <div className="br-gallery">
          {gallery.map((g) => (
            <Link key={g.kind} href={g.href} className="br-art">
              <span className="br-art__thumb">
                <Thumb kind={g.thumb} seed={g.seed} className="h-full w-full" />
              </span>
              <span className="br-art__kind">{g.kind}</span>
              <span className="br-art__title">{g.title}</span>
              <span className="br-art__meta">{g.meta}</span>
            </Link>
          ))}
        </div>

        <div className="flex flex-col gap-3 border-t-[1.5px] border-text pt-5">
          <h3 className="app-h3">Genuine blockers</h3>
          {ops && ops.issues.length === 0 && golden.state?.blockers.length === 0 ? (
            <p className="text-[0.9375rem] leading-[1.55] text-muted">Nothing is blocking output right now.</p>
          ) : (
            <ul className="grid gap-2 sm:grid-cols-2">
              {(ops?.issues ?? []).map((i) => (
                <li key={i.id}>
                  <Link
                    href={i.href ?? "#"}
                    className="block rounded-[10px] border border-border bg-surface px-4 py-3 transition hover:bg-surface-2"
                  >
                    <span className="block text-[0.9375rem] font-medium">{i.title}</span>
                    {i.detail ? <span className="block text-[0.8125rem] text-muted">{i.detail}</span> : null}
                  </Link>
                </li>
              ))}
              {(golden.state?.blockers ?? []).map((b) => (
                <li key={b} className="rounded-[10px] border border-danger/40 bg-danger-soft px-4 py-3 text-[0.9375rem] text-danger">
                  {b}
                </li>
              ))}
            </ul>
          )}
        </div>
      </Block>

      {/* ------------------------------------------------------- diagnostics */}
      <div className="flex flex-col gap-3 border-t-[1.5px] border-text pt-5">
        <Button
          variant="ghost"
          size="sm"
          aria-expanded={showDiagnostics}
          onClick={() => setShowDiagnostics((v) => !v)}
          className="self-start"
        >
          {showDiagnostics ? "Hide diagnostics" : "Show diagnostics"}
        </Button>
        {showDiagnostics ? (
          <div className="grid gap-4 lg:grid-cols-2">
            <section className="flex flex-col gap-3 rounded-[16px] border border-border bg-surface p-5">
              <h3 className="app-h3">Queue thresholds</h3>
              <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-[0.8125rem]">
                <div className="flex flex-col">
                  <dt className="folio">Stuck after</dt>
                  <dd className="font-mono">{fmtSecs(ops?.thresholds.stuck_queued_seconds ?? null)}</dd>
                </div>
                <div className="flex flex-col">
                  <dt className="folio">Silent after</dt>
                  <dd className="font-mono">{fmtSecs(ops?.thresholds.silent_running_seconds ?? null)}</dd>
                </div>
                <div className="flex flex-col">
                  <dt className="folio">Failed window</dt>
                  <dd className="font-mono">{ops?.thresholds.failed_window_hours ?? "—"} h</dd>
                </div>
                <div className="flex flex-col">
                  <dt className="folio">Job states</dt>
                  <dd className="font-mono">{Object.entries(ops?.jobs.counts ?? {}).map(([k, n]) => `${k} ${n}`).join(" · ") || "—"}</dd>
                </div>
              </dl>
            </section>
            <section className="flex flex-col gap-3 rounded-[16px] border border-border bg-surface p-5">
              <h3 className="app-h3">Providers and budgets</h3>
              {ops && ops.budgets.providers.length > 0 ? (
                <ul className="flex flex-col divide-y divide-border border-y border-border">
                  {ops.budgets.providers.map((u) => (
                    <li key={u.provider} className="flex items-center justify-between gap-3 py-2.5 text-[0.8125rem]">
                      <span className="font-mono">{u.provider}</span>
                      <span className="font-mono text-muted">
                        {u.units_today}/{u.daily_cap ?? "∞"} today · {u.units_7d} 7 d
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-[0.8125rem] text-muted">No provider usage recorded in the last 7 days.</p>
              )}
            </section>
          </div>
        ) : null}
      </div>
    </div>
  );
}
