// The channel page's aggregate reads (`api/app/ui_feeds.py`): one request for
// everything the workspace tabs show, and one for the Operations tab.
// Browser-only: every caller is a client component going through /api.
import { dashboardRequest, normSources, type IdeaSummary, type RunSources } from "./dashboard-api";

export type WorkspaceIdea = IdeaSummary & {
  production_status?: string | null;
  in_production?: boolean;
  open_claims?: number;
  script_error?: string | null;
  /** Creator-facing premise (concept, promise, or angle). Absent when none is stored. */
  premise?: string | null;
  /** low | medium | high, as stored on the idea. */
  production_effort?: string | null;
  /* Idea artifact (round-4 contract 4, owner D), read by ui_feeds.card_copy.
     Each field is absent when the idea does not carry it — never invented. */
  effort?: { level: "easy" | "moderate" | "hard"; why: string | null } | null;
  readiness?: "concept_ready" | "script_ready" | null;
  exploratory?: boolean | null;
  reason_to_watch?: string | null;
  target_audience?: string | null;
  mechanism?: string | null;
  viewer_payoff?: string | null;
  twist?: string | null;
  original_contribution?: string | null;
  required_resources?: string[] | null;
  /** The creator picked this idea to make next. */
  favorite?: boolean;
};

export type JourneyStepId = "topic" | "ideas" | "favorite" | "script" | "recording" | "footage" | "edit" | "published";

export type Journey = {
  steps: { id: JourneyStepId; label: string; done: boolean; current: boolean }[];
  reached: number;
  stage: JourneyStepId;
  complete: boolean;
  focus: { id: string; title: string | null; favorite: boolean } | null;
  next: { title: string; detail: string; href: string | null; view: string };
};

export type ArchiveKind = "idea" | "run" | "topic";

export type ArchiveResult = {
  kind: ArchiveKind;
  restore: boolean;
  done: string[];
  skipped: { id: string; reason: string }[];
};

export type ChannelHistory = {
  ideas: { id: string; title: string; archived_at: string | null }[];
  runs: { id: string; label: string; status: string; created_at: string | null; error: string | null; ideas: number; archived_at: string | null }[];
  topics: { id: string; label: string; archived_at: string | null }[];
  old_failures: { id: string; label: string; created_at: string | null; error: string | null; archived: boolean }[];
};

export type WorkspaceRun = {
  id: string;
  status: string;
  stage: string | null;
  detail: string | null;
  mode: string | null;
  created_at: string | null;
  finished_at: string | null;
  error: string | null;
  resumed_from: string | null;
  interest_id: string | null;
  label: string;
  topic_name: string | null;
  ideas: number;
  evidence: number | null;
  sources: RunSources | null;
  no_new: boolean;
  outcome?: string | null;
  evidence_reused?: number;
  /** A pause was requested and lands at the next checkpoint (survives a refresh). */
  pause_requested?: boolean;
};

export type InvestigationTopic = {
  run_id: string;
  label: string;
  interest_id: string | null;
  status: string;
  stage: string | null;
  detail: string | null;
  error: string | null;
  ideas: number;
  evidence: number | null;
  sources: RunSources | null;
  no_new: boolean;
  outcome?: string | null;
  evidence_reused?: number;
  pause_requested?: boolean;
  created_at: string | null;
  finished_at: string | null;
  attempts: { run_id: string; status: string; created_at: string | null; error: string | null }[];
};

export type Investigation = {
  id: string;
  kind: "daily" | "batch" | "single";
  label: string;
  state: "running" | "done" | "partial" | "failed" | "stopped";
  report_id: string | null;
  daily_state: string | null;
  daily_stage: string | null;
  picked: number | null;
  reused: number;
  created_at: string | null;
  finished_at: string | null;
  error?: string | null;
  topics: InvestigationTopic[];
  counts: {
    topics: number;
    running: number;
    failed: number;
    done: number;
    ideas: number;
    evidence: number | null;
    retries: number;
  };
};

export type IncidentFix = {
  label: string;
  href: string | null;
  run_ids?: string[];
  idea_ids?: string[];
  daily?: boolean;
};

export type Incident = {
  id: string;
  kind: string;
  severity: "blocker" | "warning" | string;
  title: string;
  detail: string | null;
  cause: string | null;
  count: number;
  fix: IncidentFix | null;
  href: string | null;
};

export type Completion = {
  id: string;
  kind: "daily" | "run" | "script";
  at: string | null;
  title: string;
  detail: string | null;
  ref: string;
};

export type NextStep = {
  id: string;
  title: string;
  detail: string | null;
  label: string;
  href?: string;
  tab?: string;
  daily?: boolean;
};

export type IdeaBuckets = {
  counts: Record<"recommended" | "candidates" | "failed" | "approved" | "rejected", number> & {
    /** Archived ideas are not loaded into a bucket; this is the stored count. */
    archived?: number;
  };
  recommended: WorkspaceIdea[];
  candidates: WorkspaceIdea[];
  failed: WorkspaceIdea[];
  approved: WorkspaceIdea[];
  rejected: WorkspaceIdea[];
};

export type ScriptBuckets = {
  counts: Record<"ready" | "writing" | "failed" | "missing", number>;
  ready: WorkspaceIdea[];
  writing: WorkspaceIdea[];
  failed: WorkspaceIdea[];
  missing: WorkspaceIdea[];
};

export type WorkspaceWorker = {
  paired: boolean | null;
  online: boolean | null;
  device_name: string | null;
  last_seen_at?: string | null;
};

export type Workspace = {
  channel_id: string;
  channel_name: string | null;
  generated_at: string | null;
  worker: WorkspaceWorker;
  interests: { active: number; total: number };
  running: {
    runs: WorkspaceRun[];
    daily: {
      id: string;
      state: string;
      stage: string | null;
      /** Research runs this daily pipeline started. */
      run_ids?: string[];
    } | null;
  };
  investigations: Investigation[];
  ideas: IdeaBuckets;
  scripts: ScriptBuckets;
  incidents: Incident[];
  completed: Completion[];
  next: NextStep[];
  /** Round 4 (H). Absent on an older server. */
  favorites?: string[];
  archived?: { topic_ids: string[]; runs: number; topics: number };
  journey?: Journey;
};

export type ProviderHealth = {
  source: string;
  runs: number;
  queried: number;
  evidence: number;
  failures: number;
  last_failure: string | null;
  missing_credentials: boolean;
  skipped: number;
  skip_reason: string | null;
  status: "ok" | "degraded" | "failing" | "skipped" | "missing_credentials";
  members?: number;
};

export type Diagnostic = {
  id: string;
  severity: "blocker" | "warning" | string;
  title: string;
  detail: string | null;
  fix: IncidentFix | null;
};

export type ChannelOperations = {
  worker: WorkspaceWorker;
  queue: {
    queued: number | null;
    running: number | null;
    oldest_queued_at: string | null;
    channel_live: number;
    channel_waiting: number;
  };
  execution: {
    runs: number;
    finished: number;
    succeeded: number;
    failed: number;
    success_rate: number | null;
    median_seconds: number | null;
    causes: { key: string; cause: string; count: number; run_ids: string[]; fix: IncidentFix }[];
  };
  providers: ProviderHealth[];
  diagnostics: Diagnostic[];
};

type Raw = Record<string, unknown>;

function withSources<T extends { sources: RunSources | null }>(x: T): T {
  return { ...x, sources: normSources((x as unknown as Raw).sources) };
}

function normWorkspace(raw: Workspace): Workspace {
  return {
    ...raw,
    running: { ...raw.running, runs: (raw.running?.runs ?? []).map(withSources) },
    investigations: (raw.investigations ?? []).map((g) => ({ ...g, topics: (g.topics ?? []).map(withSources) })),
    incidents: raw.incidents ?? [],
    completed: raw.completed ?? [],
    next: raw.next ?? [],
  };
}

export const workspaceApi = {
  load: async (channelId: string, fresh = false) =>
    normWorkspace(
      await dashboardRequest<Workspace>("GET", `/me/ui/channels/${channelId}/workspace${fresh ? "?fresh=true" : ""}`),
    ),
  operations: (channelId: string) =>
    dashboardRequest<ChannelOperations>("GET", `/me/ui/channels/${channelId}/operations`),
  /** Resume / Retry a stopped run from its last checkpoint. */
  resumeRun: (runId: string) =>
    dashboardRequest<{ run_id?: string; duplicate?: boolean }>("POST", `/me/research-runs/${runId}/resume`),
  instruct: (runId: string, text: string) =>
    dashboardRequest<unknown>("POST", `/me/research-runs/${runId}/instructions`, { text }),
  regenerate: (ideaId: string) => dashboardRequest<unknown>("POST", `/ideas/${ideaId}/regenerate`),
  deepen: (ideaId: string) => dashboardRequest<{ id?: string; status?: string }>("POST", `/ideas/${ideaId}/deepen`, {}),
  /** Archive (or restore) ideas, research runs or topics. Nothing is deleted. */
  archive: (channelId: string, kind: ArchiveKind, ids: string[], restore = false) =>
    dashboardRequest<ArchiveResult>("POST", `/me/ui/channels/${channelId}/archive`, { kind, ids, restore }),
  favorite: (channelId: string, ideaId: string, on = true) =>
    dashboardRequest<{ idea_id: string; favorite: boolean }>("POST", `/me/ui/channels/${channelId}/favorite`, { idea_id: ideaId, on }),
  history: (channelId: string) => dashboardRequest<ChannelHistory>("GET", `/me/ui/channels/${channelId}/history`),
};

export const LIVE_STATES = new Set(["queued", "running", "waiting"]);
