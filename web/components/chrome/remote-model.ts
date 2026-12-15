// Pure derivation for the Activity remote. Everything here maps what the
// server already reports to a human state; nothing invents a number.

import {
  effectiveStatus,
  humanize,
  type ActivityItem,
  type IdeaSummary,
  type RecentItem,
  type WorkerSummary,
} from "@/lib/dashboard-api";

export type BrainState =
  | "thinking"
  | "researching"
  | "writing"
  | "verifying"
  | "learning"
  | "waiting"
  | "recovering"
  | "sleeping"
  | "offline";

export const BRAIN_META: Record<BrainState, { label: string; detail: string }> = {
  thinking: { label: "Thinking", detail: "Working through the next step." },
  researching: { label: "Researching", detail: "Gathering evidence and sources." },
  writing: { label: "Writing", detail: "Composing scripts, titles and narration." },
  verifying: { label: "Verifying", detail: "Checking claims against evidence." },
  learning: { label: "Learning", detail: "Updating persona and memory." },
  waiting: { label: "Waiting", detail: "Queued until the computer or a slot is free." },
  recovering: { label: "Recovering", detail: "Restarting interrupted work." },
  sleeping: { label: "Sleeping", detail: "Idle. Background work resumes when admitted." },
  offline: { label: "Offline", detail: "No computer connected." },
};

const STAGES = [
  "plan",
  "retrieve",
  "demand",
  "cluster",
  "gap",
  "qualify",
  "ideate",
  "angle",
  "gate",
  "script",
  "validate",
  "save",
] as const;

/** Mirrors the server's stage labels; unknown stages fall back to humanized. */
const STAGE_LABELS: Record<string, string> = {
  plan: "Planning the research",
  retrieve: "Retrieving evidence",
  demand: "Measuring demand",
  cluster: "Clustering evidence",
  gap: "Looking for gaps",
  qualify: "Qualifying opportunities",
  ideate: "Generating ideas",
  angle: "Finding angles",
  gate: "Applying editorial gates",
  script: "Writing scripts",
  validate: "Checking claims",
  save: "Saving ideas",
};

export const stageLabel = (stage: string | null | undefined): string | null => {
  if (!stage) return null;
  return STAGE_LABELS[stage] ?? humanize(stage);
};

/** The server reports stage position only; clients must not draw a percent. */
export const progressLabel = (a: ActivityItem): string | null => {
  const p = a.progress;
  if (p && p.total > 0) {
    return p.label ?? `Stage ${p.done + 1} of ${p.total}`;
  }
  return stageLabel(a.stage);
};

export function stageIndex(a: ActivityItem): number {
  const s = a.stage;
  if (!s) return -1;
  const i = (STAGES as readonly string[]).indexOf(s);
  return i;
}

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

/** Execution time the run itself recorded, separate from time spent queued. */
export function executionSeconds(a: ActivityItem): number | null {
  return num(a.counters?.active_seconds);
}

export function queuedSeconds(a: ActivityItem): number | null {
  return num(a.counters?.queued_seconds);
}

/**
 * The one task the Brain is on right now, and the state that describes it.
 * Executing work wins over waiting; among executing work the most specific
 * operation (writing, verifying, researching, learning) wins over thinking.
 */
export function brainStateFor(
  active: ActivityItem[],
  worker: WorkerSummary | null,
): { state: BrainState; item: ActivityItem | null } {
  const executing = active.filter((a) => effectiveStatus(a) === "running");
  const ranked = executing
    .map((a) => ({ a, state: operationState(a) }))
    .sort((x, y) => rank(x.state) - rank(y.state));
  if (ranked.length > 0) return { state: ranked[0].state, item: ranked[0].a };

  if (active.some((a) => effectiveStatus(a) === "waiting_for_worker" || effectiveStatus(a) === "queued")) {
    return { state: "waiting", item: active.find((a) => effectiveStatus(a) !== "running") ?? null };
  }
  // A failed run that still has a resume route is recoverable work, not dead.
  const failed = active.find((a) => effectiveStatus(a) === "failed" && a.resume);
  if (failed) return { state: "recovering", item: failed };

  if (worker && (worker.paired === false || worker.online === false)) {
    return { state: "offline", item: null };
  }
  return { state: "sleeping", item: null };
}

function rank(state: BrainState): number {
  // Lower sorts first: the operation the creator would name first.
  return { writing: 0, verifying: 1, researching: 2, learning: 3, thinking: 4 }[state as keyof typeof RANK] ?? 5;
}
const RANK = { writing: 0, verifying: 1, researching: 2, learning: 3, thinking: 4 } as const;

function operationState(a: ActivityItem): BrainState {
  const kind = (a.kind ?? "").toLowerCase();
  const stage = (a.stage ?? "").toLowerCase();
  const childKind = (a.child?.kind ?? "").toLowerCase();
  const all = `${kind} ${childKind}`;

  if (stage === "script" || all.includes("script") || all.includes("production")) return "writing";
  if (
    stage === "validate" ||
    stage === "gate" ||
    all.includes("claim_review") ||
    all.includes("editorial_review")
  ) {
    return "verifying";
  }
  if (
    all.includes("research") ||
    all.includes("deepen") ||
    all.includes("evidence_plan") ||
    all.includes("topic") ||
    all.includes("interest")
  ) {
    return "researching";
  }
  if (
    all.includes("onboarding") ||
    all.includes("persona") ||
    all.includes("memory") ||
    all.includes("audit")
  ) {
    return "learning";
  }
  return "thinking";
}

/** Human-readable operation shown under the title. */
export function operationFor(a: ActivityItem): string {
  switch (operationState(a)) {
    case "writing":
      return "Writing";
    case "verifying":
      return "Verifying";
    case "researching":
      return "Researching";
    case "learning":
      return "Learning";
    default:
      return "Thinking";
  }
}

/**
 * The task's title. A deep-research run carries its video idea in the label;
 * a research run's own label is already the topic. Never the internal job id.
 */
export function titleFor(a: ActivityItem, ideas: IdeaSummary[] = []): string {
  // Mission 023: a production action is a real step, not an internal job kind.
  if (a.kind.startsWith("production_action")) return "Preparing your video";
  if (a.kind === "deep_research" && a.label.includes(": ")) {
    return a.label.slice(a.label.indexOf(": ") + 2).trim();
  }
  const idea = ideas.find((i) => i.run_id && i.run_id === a.id);
  if (idea && idea.title) return idea.title;
  return a.label || humanize(a.kind) || "Task";
}

const TASK_TYPES: Record<string, string> = {
  script_generation: "Script",
  idea_generation: "Ideas",
  deep_research: "Deep research",
  research: "Research",
  inference: "Verification",
  media_analysis: "Media analysis",
  render: "Render",
  transcription: "Transcription",
  production_action: "Production",
  pdf: "PDF",
  model_download: "Model download",
};

/** The work type shown on a card; never an internal job identifier. */
export function taskTypeOf(a: ActivityItem): string {
  return TASK_TYPES[a.kind] ?? humanize(a.kind) ?? "Task";
}

/** Why a queued task is not running yet, in one short line. */
export function waitingReason(a: ActivityItem): string {
  const status = effectiveStatus(a);
  if (status === "paused") return "Paused at a checkpoint";
  if (status === "failed") return "Failed — recovery available";
  if (a.queue_ahead != null) return `${a.queue_ahead} ahead in the lane`;
  if (status === "waiting_for_worker") return a.reason ?? "Waiting for your computer";
  return "Waiting its turn";
}

export type Capability = "Scripts" | "Research" | "Production" | "Intelligence" | "Media";

export function capabilityOf(a: ActivityItem): Capability {
  const kind = (a.kind ?? "").toLowerCase();
  if (kind.includes("script") || kind.includes("production") || kind.includes("render")) return "Scripts";
  if (kind.includes("transcri") || kind.includes("media") || kind.includes("download")) return "Media";
  if (
    kind.includes("audit") ||
    kind.includes("onboarding") ||
    kind.includes("persona") ||
    kind.includes("memory")
  ) {
    return "Intelligence";
  }
  if (kind.includes("research") || kind.includes("deep") || kind.includes("topic") || kind.includes("inference")) {
    return "Research";
  }
  return "Production";
}

/**
 * Drop an inference job row that duplicates the research run already showing
 * it as a child, so one underlying operation never appears twice.
 */
export function dedupeActive(items: ActivityItem[]): ActivityItem[] {
  const childIds = new Set(items.map((a) => a.child?.id).filter(Boolean));
  return items.filter((a) => !(a.source === "job" && childIds.has(a.id)));
}

export type Delivered = {
  id: string;
  title: string;
  href: string | null;
  at: string | null;
  kind: string;
  channel: string | null;
  tone: "script" | "research" | "idea" | "production" | "claim";
  /** Idea items: narration saved, package still filling. */
  package?: "none" | "pending" | "complete" | string | null;
};

const DONE = new Set(["done", "completed", "finished", "succeeded", "success", "ready", "approved", "recorded"]);
const BAD = new Set(["failed", "error", "cancelled", "canceled", "interrupted", "budget_exhausted", "partially_completed"]);

/**
 * What the Brain actually delivered: finished runs and ideas whose script is
 * ready. Failed or incomplete jobs are excluded by construction.
 */
export function deliveredItems(recent: RecentItem[], ideas: IdeaSummary[], limit = 24): Delivered[] {
  const out: Delivered[] = [];
  for (const r of recent) {
    const status = (r.status ?? "").toLowerCase();
    if (!DONE.has(status)) continue;
    out.push({
      id: `recent:${r.id}`,
      title: r.title ?? "Finished work",
      href: r.href,
      at: r.at,
      kind: r.kind,
      channel: r.channel_name,
      tone: r.kind.includes("research") || r.kind.includes("deep") ? "research" : r.kind.includes("script") ? "script" : "production",
    });
  }
  for (const i of ideas) {
    if (!i.has_script || i.script_state === "failed") continue;
    out.push({
      id: `idea:${i.id}`,
      title: i.title,
      href: `/research/ideas/${i.id}`,
      at: i.updated_at ?? i.created_at,
      kind: "video_idea",
      channel: i.channel_name,
      tone: "script",
      package: i.package_state ?? null,
    });
  }
  const time = (d: Delivered) => {
    const t = d.at ? Date.parse(d.at) : NaN;
    return Number.isNaN(t) ? 0 : t;
  };
  return out.sort((a, b) => time(b) - time(a)).slice(0, limit);
}

export function deliveredToday(items: Delivered[], now: number = Date.now()): Delivered[] {
  const start = new Date(now);
  start.setHours(0, 0, 0, 0);
  const floor = start.getTime();
  return items.filter((d) => {
    const t = d.at ? Date.parse(d.at) : NaN;
    return !Number.isNaN(t) && t >= floor;
  });
}

export function deliveredLastHour(items: Delivered[], now: number = Date.now()): Delivered[] {
  return items.filter((d) => {
    const t = d.at ? Date.parse(d.at) : NaN;
    return !Number.isNaN(t) && now - t <= 3_600_000;
  });
}

export function isFailedStatus(status: string | null | undefined): boolean {
  return BAD.has((status ?? "").toLowerCase());
}

/** Inference slots actually in use, from the runtime model states. */
export function runningModelNames(models: { state: string; running_task?: string | null }[]): string[] {
  return models.filter((m) => m.state === "RUNNING" || m.running_task).map((m) => m.running_task ?? m.state);
}
