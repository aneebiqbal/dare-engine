// Dashboard client: types + calls for the operating surface at `/`.
// Shapes follow the sprint contract (A6 `/dashboard`, A7 `/dashboard/runtime`,
// A4 research). Everything is normalised defensively: a missing optional field
// becomes `null` / `[]`, never an invented value.
import { ApiError } from "./api";

/* ------------------------------------------------------------------ types */

export type ChannelConnection = "planned" | "public" | "verified";

export type DashboardChannel = {
  id: string;
  name: string;
  avatar_url: string | null;
  avatar_color: string | null;
  handle: string | null;
  platform: string | null;
  category: string | null;
  connection: ChannelConnection | string | null;
  metadata_refreshed_at: string | null;
  last_research_at: string | null;
  new_ideas: number;
  ideas_total: number;
  active_runs: number;
};

export type ActivityStatus = "queued" | "running" | "waiting_for_worker" | "failed" | "paused";

export type ActivityItem = {
  id: string;
  source: "research_run" | "job" | "deepen" | string;
  kind: string;
  label: string;
  channel_id: string | null;
  channel_name: string | null;
  status: ActivityStatus | string;
  stage: string | null;
  detail: string | null;
  progress: { done: number; total: number; label?: string; kind?: string } | null;
  counters: Record<string, unknown> | null;
  started_at: string | null;
  updated_at: string | null;
  worker_name: string | null;
  model: string | null;
  reason: string | null;
  partial: { ideas?: number } | null;
  /** Research runs ahead of this one in the lane; null once it is executing. */
  queue_ahead?: number | null;
  cancel: { method: string; path: string } | null;
  /** Present only while the run is actually live; absent once paused. */
  pause: { method: string; path: string } | null;
  /** Present only on a paused run. */
  resume: { method: string; path: string } | null;
  /** Always present on a research run: add live guidance at the next checkpoint. */
  instruct: { method: string; path: string } | null;
  href: string | null;
  /** The inference job a research run is waiting on, shown under the run. */
  child: ActivityChild | null;
  /** Sources selected vs actually reached; `null` when the run recorded none. */
  sources: RunSources | null;
};

export type ActivityChild = {
  id: string;
  kind: string | null;
  label: string | null;
  status: string | null;
  stage: string | null;
  model: string | null;
  worker_name: string | null;
};

export type SourceNote = { source: string; reason: string | null; detail?: string | null; count?: number | null };

/** What a run asked for versus what it reached. `null` numbers = not recorded. */
export type RunSources = {
  selected: string[];
  queried: string[] | null;
  skipped: SourceNote[];
  failed: SourceNote[];
  missing_credentials: string[];
  requests: number | null;
  successful_requests: number | null;
  evidence: number | null;
  socialcrawl_credits_used?: number | null;
  socialcrawl_requests?: number | null;
  coverage: Record<string, string | number | boolean | null> | null;
};

export type IdeaDisplayStatus =
  | "researching"
  | "generating_script"
  | "ready_to_review"
  | "needs_fact_check"
  | "approved"
  | "assigned"
  | "recorded"
  | "ready_to_publish"
  | "rejected"
  | "script_failed";

export type IdeaSummary = {
  id: string;
  title: string;
  channel_id: string | null;
  channel_name: string | null;
  created_at: string | null;
  status: string | null;
  display_status: IdeaDisplayStatus | string | null;
  evidence_count: number | null;
  has_script: boolean;
  script_state: "none" | "generating" | "ready" | "failed" | string | null;
  /** Narration saved but thumbnail/titles/description still filling. */
  package_state: "none" | "pending" | "complete" | string | null;
  /** Recovered from the pre-reset archive: readable history, never auto-featured. */
  recovery: boolean;
  /** The creator approved the current stored version. */
  approved: boolean;
  score: number | null;
  verdict: string | null;
  is_new: boolean;
  run_id: string | null;
  recommended: boolean;
  updated_at: string | null;
  /** Present only when the script failed: the existing regenerate route. */
  retry: { method: string; path: string } | null;
};

export type RecentItem = {
  id: string;
  kind: string;
  title: string;
  channel_id: string | null;
  channel_name: string | null;
  status: string | null;
  at: string | null;
  href: string | null;
  /** Present on a research run that stopped before finishing. */
  resume?: { method: string; path: string; label: string } | null;
};

export type ActionItem = {
  id: string;
  kind: string;
  severity: "blocker" | "warning" | string;
  title: string;
  detail: string | null;
  href: string | null;
  /** Grouped incidents: how many runs share this cause, and the fix. */
  count?: number;
  cause?: string | null;
  fix?: { label: string; href: string | null; run_ids?: string[]; idea_ids?: string[]; daily?: boolean } | null;
};

export type WorkerSummary = {
  paired: boolean | null;
  online: boolean | null;
  device_name: string | null;
  last_seen_at: string | null;
  capabilities: string[];
};

export type DashboardData = {
  generated_at: string | null;
  cursor: string | null;
  channels: DashboardChannel[];
  active: ActivityItem[];
  ideas: IdeaSummary[];
  recent: RecentItem[];
  actions: ActionItem[];
  worker: WorkerSummary | null;
};

export type FinishedItem = {
  id: string;
  kind: string | null;
  title: string | null;
  status: string | null;
  channel_id: string | null;
  channel_name: string | null;
  href: string | null;
  /** Ideas the run saved; `null` when the server did not say. */
  ideas: number | null;
  /** The run's own record that it found nothing new; `null` = not recorded. */
  no_new_opportunities: boolean | null;
  no_new_reason: string | null;
};

export type ActivityPoll = {
  cursor: string | null;
  changed: boolean | null;
  /** `null` when the server omitted the list (treat as "no change"). */
  active: ActivityItem[] | null;
  new_ideas: IdeaSummary[];
  /** Ideas already on screen that changed (script finished/failed, approved…). */
  updated_ideas: IdeaSummary[];
  finished: FinishedItem[];
  worker: WorkerSummary | null;
};

export type ModelState =
  | "NOT_INSTALLED"
  | "INSTALLED"
  | "AVAILABLE"
  | "LOADING"
  | "RUNNING"
  | "LOADED_IDLE"
  | "IDLE"
  | "OFFLINE"
  | "FAILED"
  | "UNKNOWN";

export type RuntimeDevice = {
  id: string;
  name: string;
  status: "online" | "offline" | "pending" | "revoked" | string;
  last_seen_at: string | null;
  capabilities: string[];
  memory: { used_gb: number | null; total_gb: number | null } | null;
  running_job: { id: string; kind: string | null; model: string | null } | null;
  tools: Record<string, boolean | null>;
};

export type RuntimeModel = {
  name: string;
  purpose: string | null;
  runtime: string | null;
  device_id: string | null;
  device_name: string | null;
  state: ModelState;
  loaded: boolean | null;
  running_task: string | null;
  last_success_at: string | null;
  last_error: string | null;
  size_gb: number | null;
};

export type RuntimeStatus = {
  generated_at: string | null;
  mode: string | null;
  devices: RuntimeDevice[];
  models: RuntimeModel[];
  setup: { connected: boolean | null; steps: string[]; pair_href: string };
};

export type ResearchStart = {
  runs: { run_id: string; job_id: string | null; status: string | null; duplicate?: boolean }[];
  waiting_for_worker: boolean;
};

/* ---------------------------------------------------------------- request */

// `web/lib/api.ts` keeps its `request` helper private and is frozen for this
// sprint, so this mirrors it for browser use: same `/api` proxy, same CSRF
// header, same `ApiError`. The dashboard only calls it from client components.
function csrfToken(): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(/(?:^|;\s*)clipdesk_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

function describeBody(data: unknown): string {
  const body = obj(data);
  if (!body) return "";
  const err = obj(body.error);
  const detail = err ? err.message : body.detail ?? body.message;
  if (typeof detail === "string" && detail.trim()) return detail.trim();
  if (Array.isArray(detail)) {
    // FastAPI validation errors: [{loc, msg, type}] -> one readable line.
    const parts = detail
      .map((d) => {
        const o = obj(d);
        if (!o) return null;
        const where = Array.isArray(o.loc) ? (o.loc as unknown[]).filter((x) => x !== "body").join(".") : "";
        return o.msg ? (where ? `${where}: ${String(o.msg)}` : String(o.msg)) : null;
      })
      .filter(Boolean);
    if (parts.length) return parts.join("; ");
  }
  return "";
}

export async function dashboardRequest<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const csrf = csrfToken();
  if (csrf) headers["X-CSRF-Token"] = csrf;
  const res = await fetch(`/api${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      detail = describeBody(data) || res.statusText;
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

/* -------------------------------------------------------------- normalise */

type Raw = Record<string, unknown>;

const obj = (v: unknown): Raw | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Raw) : null);
const arr = (v: unknown): Raw[] => (Array.isArray(v) ? (v.filter((x) => obj(x)) as Raw[]) : []);
const str = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v : typeof v === "number" ? String(v) : null);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const bool = (v: unknown): boolean | null => (typeof v === "boolean" ? v : null);
const strs = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);

function normChannel(r: Raw): DashboardChannel {
  return {
    id: str(r.id) ?? "",
    name: str(r.name) ?? str(r.display_name) ?? "Untitled channel",
    avatar_url: str(r.avatar_url),
    avatar_color: str(r.avatar_color),
    handle: str(r.handle),
    platform: str(r.platform),
    category: str(r.category),
    connection: str(r.connection),
    metadata_refreshed_at: str(r.metadata_refreshed_at),
    last_research_at: str(r.last_research_at),
    new_ideas: num(r.new_ideas) ?? 0,
    ideas_total: num(r.ideas_total) ?? 0,
    active_runs: num(r.active_runs) ?? 0,
  };
}

function normNotes(v: unknown): SourceNote[] {
  return arr(v)
    .map((x) => ({ source: str(x.source) ?? "", reason: str(x.reason), detail: str(x.detail), count: num(x.count) }))
    .filter((x) => x.source);
}

export function normSources(v: unknown): RunSources | null {
  const r = obj(v);
  if (!r) return null;
  const coverage = obj(r.coverage);
  return {
    selected: strs(r.selected),
    queried: Array.isArray(r.queried) ? strs(r.queried) : null,
    skipped: normNotes(r.skipped),
    failed: normNotes(r.failed),
    missing_credentials: strs(r.missing_credentials),
    requests: num(r.requests),
    successful_requests: num(r.successful_requests),
    evidence: num(r.evidence),
    socialcrawl_credits_used: num(r.socialcrawl_credits_used),
    socialcrawl_requests: num(r.socialcrawl_requests),
    coverage: coverage
      ? (Object.fromEntries(
          Object.entries(coverage).filter(([, x]) => x === null || ["string", "number", "boolean"].includes(typeof x)),
        ) as RunSources["coverage"])
      : null,
  };
}

function normActivity(r: Raw): ActivityItem {
  const ch = obj(r.child);
  const p = obj(r.progress);
  const done = p ? num(p.done) : null;
  const total = p ? num(p.total) : null;
  const c = obj(r.cancel);
  const cancelPath = c ? str(c.path) : null;
  const pz = obj(r.pause);
  const pausePath = pz ? str(pz.path) : null;
  const rs = obj(r.resume);
  const resumePath = rs ? str(rs.path) : null;
  const ins = obj(r.instruct);
  const instructPath = ins ? str(ins.path) : null;
  const partial = obj(r.partial);
  return {
    id: str(r.id) ?? "",
    source: str(r.source) ?? "job",
    kind: str(r.kind) ?? "",
    label: str(r.label) ?? str(r.kind) ?? "Task",
    channel_id: str(r.channel_id),
    channel_name: str(r.channel_name),
    status: str(r.status) ?? "running",
    stage: str(r.stage),
    detail: str(r.detail),
    progress:
      done != null && total != null
        ? {
            done,
            total,
            label: str(p?.label) ?? undefined,
            kind: str(p?.kind) ?? undefined,
          }
        : null,
    counters: obj(r.counters),
    started_at: str(r.started_at),
    updated_at: str(r.updated_at),
    worker_name: str(r.worker_name),
    model: str(r.model),
    reason: str(r.reason),
    partial: partial ? { ideas: num(partial.ideas) ?? undefined } : null,
    cancel: cancelPath ? { method: str(c?.method) ?? "POST", path: cancelPath } : null,
    pause: pausePath ? { method: str(pz?.method) ?? "POST", path: pausePath } : null,
    resume: resumePath ? { method: str(rs?.method) ?? "POST", path: resumePath } : null,
    instruct: instructPath ? { method: str(ins?.method) ?? "POST", path: instructPath } : null,
    href: str(r.href),
    child: ch && str(ch.id)
      ? {
          id: str(ch.id) as string,
          kind: str(ch.kind),
          label: str(ch.label),
          status: str(ch.status),
          stage: str(ch.stage),
          model: str(ch.model),
          worker_name: str(ch.worker_name),
        }
      : null,
    sources: normSources(r.sources),
  };
}

function normIdea(r: Raw): IdeaSummary {
  const scriptState = str(r.script_state);
  const retry = obj(r.retry);
  const retryPath = retry ? str(retry.path) : null;
  return {
    id: str(r.id) ?? "",
    title: str(r.title) ?? "Untitled idea",
    channel_id: str(r.channel_id),
    channel_name: str(r.channel_name),
    created_at: str(r.created_at),
    status: str(r.status),
    display_status: str(r.display_status),
    evidence_count: num(r.evidence_count),
    has_script: bool(r.has_script) ?? scriptState === "ready",
    script_state: scriptState,
    package_state: str(r.package_state),
    recovery: bool(r.recovery) ?? false,
    approved: bool(r.approved) ?? false,
    score: num(r.score),
    verdict: str(r.verdict),
    is_new: bool(r.is_new) ?? false,
    run_id: str(r.run_id),
    recommended: bool(r.recommended) ?? false,
    updated_at: str(r.updated_at),
    // Only in-app idea routes are ever called back.
    retry: retryPath && /^\/ideas\/[^/]+\/regenerate$/.test(retryPath)
      ? { method: str(retry?.method) ?? "POST", path: retryPath }
      : null,
  };
}

/**
 * Merge polled ideas into a list by id: an idea already shown is updated in
 * place (its script finished, it was approved…), a new one is added, and the
 * list stays newest-first by `created_at`. A row the user already opened is
 * never turned "New" again by a late poll.
 */
export function mergeIdeas<T extends { id: string; created_at?: string | null; is_new?: boolean }>(
  current: T[],
  incoming: T[],
  limit?: number,
): T[] {
  if (incoming.length === 0) return current;
  const byId = new Map(current.map((i) => [i.id, i]));
  for (const next of incoming) {
    const prev = byId.get(next.id);
    byId.set(next.id, prev && prev.is_new === false ? { ...prev, ...next, is_new: false } : { ...prev, ...next });
  }
  const time = (i: T) => {
    const t = i.created_at ? Date.parse(i.created_at) : NaN;
    return Number.isNaN(t) ? 0 : t;
  };
  const merged = [...byId.values()].sort((a, b) => time(b) - time(a) || (a.id < b.id ? 1 : -1));
  return typeof limit === "number" ? merged.slice(0, limit) : merged;
}

function normWorker(v: unknown): WorkerSummary | null {
  const r = obj(v);
  if (!r) return null;
  return {
    paired: bool(r.paired),
    online: bool(r.online),
    device_name: str(r.device_name),
    last_seen_at: str(r.last_seen_at),
    capabilities: strs(r.capabilities),
  };
}

function normDashboard(v: unknown): DashboardData {
  const r = obj(v) ?? {};
  return {
    generated_at: str(r.generated_at),
    cursor: str(r.cursor),
    channels: arr(r.channels).map(normChannel).filter((c) => c.id),
    active: arr(r.active).map(normActivity).filter((a) => a.id),
    ideas: arr(r.ideas).map(normIdea).filter((i) => i.id),
    recent: arr(r.recent).map((x) => ({
      id: str(x.id) ?? "",
      kind: str(x.kind) ?? "",
      title: str(x.title) ?? "Untitled",
      channel_id: str(x.channel_id),
      channel_name: str(x.channel_name),
      status: str(x.status),
      at: str(x.at),
      href: str(x.href),
      resume: (() => {
        const a = obj(x.resume);
        const path = a ? str(a.path) : null;
        return a && path ? { method: str(a.method) ?? "POST", path, label: str(a.label) ?? "Resume" } : null;
      })(),
    })),
    actions: arr(r.actions).map((x) => ({
      id: str(x.id) ?? `${str(x.kind) ?? "action"}:${str(x.title) ?? ""}`,
      kind: str(x.kind) ?? "",
      severity: str(x.severity) ?? "warning",
      title: str(x.title) ?? "Action required",
      detail: str(x.detail),
      href: str(x.href),
      count: num(x.count) ?? 1,
      cause: str(x.cause),
      fix: (() => {
        const f = obj(x.fix);
        const label = f ? str(f.label) : null;
        return f && label ? { label, href: str(f.href), run_ids: strs(f.run_ids), idea_ids: strs(f.idea_ids), daily: f.daily === true } : null;
      })(),
    })),
    worker: normWorker(r.worker),
  };
}

function normPoll(v: unknown): ActivityPoll {
  const r = obj(v) ?? {};
  return {
    cursor: str(r.cursor),
    changed: bool(r.changed),
    active: Array.isArray(r.active) ? arr(r.active).map(normActivity).filter((a) => a.id) : null,
    new_ideas: arr(r.new_ideas).map(normIdea).filter((i) => i.id),
    updated_ideas: arr(r.updated_ideas).map(normIdea).filter((i) => i.id),
    finished: arr(r.finished).map((x) => ({
      id: str(x.id) ?? "",
      kind: str(x.kind),
      title: str(x.title),
      status: str(x.status),
      channel_id: str(x.channel_id),
      channel_name: str(x.channel_name),
      href: str(x.href),
      ideas: num(x.ideas),
      no_new_opportunities: bool(x.no_new_opportunities),
      no_new_reason: str(x.no_new_reason),
    })),
    worker: normWorker(r.worker),
  };
}

const MODEL_STATES: ModelState[] = [
  "NOT_INSTALLED",
  "INSTALLED",
  "AVAILABLE",
  "LOADING",
  "RUNNING",
  "LOADED_IDLE",
  "IDLE",
  "OFFLINE",
  "FAILED",
  "UNKNOWN",
];

function normRuntime(v: unknown): RuntimeStatus {
  const r = obj(v) ?? {};
  const setup = obj(r.setup) ?? {};
  return {
    generated_at: str(r.generated_at),
    mode: str(r.mode),
    devices: arr(r.devices).map((d) => {
      const mem = obj(d.memory);
      const used = mem ? num(mem.used_gb) : null;
      const total = mem ? num(mem.total_gb) : null;
      const job = obj(d.running_job);
      const tools = obj(d.tools) ?? {};
      return {
        id: str(d.id) ?? "",
        name: str(d.name) ?? "Unnamed device",
        status: str(d.status) ?? "unknown",
        last_seen_at: str(d.last_seen_at),
        capabilities: strs(d.capabilities),
        // Only a measured reading counts; an empty object is "not measured".
        memory: used != null || total != null ? { used_gb: used, total_gb: total } : null,
        running_job: job ? { id: str(job.id) ?? "", kind: str(job.kind), model: str(job.model) } : null,
        tools: Object.fromEntries(Object.entries(tools).map(([k, val]) => [k, bool(val)])),
      };
    }),
    models: arr(r.models).map((m) => {
      const state = (str(m.state) ?? "UNKNOWN").toUpperCase() as ModelState;
      return {
        name: str(m.name) ?? "unnamed model",
        purpose: str(m.purpose),
        runtime: str(m.runtime),
        device_id: str(m.device_id),
        device_name: str(m.device_name),
        state: MODEL_STATES.includes(state) ? state : "UNKNOWN",
        loaded: bool(m.loaded),
        running_task: str(m.running_task),
        last_success_at: str(m.last_success_at),
        last_error: str(m.last_error),
        size_gb: num(m.size_gb),
      };
    }),
    setup: {
      connected: bool(setup.connected),
      steps: strs(setup.steps),
      // In-app paths only; anything else falls back to the known pairing page.
      pair_href: /^\/(?!\/)/.test(str(setup.pair_href) ?? "") ? (str(setup.pair_href) as string) : "/settings/devices",
    },
  };
}

/* ------------------------------------------------------------------ calls */

export const dashboardApi = {
  dashboard: async () => normDashboard(await dashboardRequest<unknown>("GET", "/dashboard")),
  activity: async (cursor: string | null) =>
    normPoll(
      await dashboardRequest<unknown>(
        "GET",
        `/dashboard/activity${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`,
      ),
    ),
  runtime: async () => normRuntime(await dashboardRequest<unknown>("GET", "/dashboard/runtime")),
  ideaSeen: (id: string) =>
    dashboardRequest<{ ok: boolean }>("POST", `/ideas/${encodeURIComponent(id)}/seen`),
  startResearch: async (channelId: string): Promise<ResearchStart> => {
    const r =
      obj(
        // `daily` is the mode that saves ideas with scripts; `quick` saves none.
        await dashboardRequest<unknown>("POST", `/me/channels/${encodeURIComponent(channelId)}/research`, {
          mode: "daily",
        }),
      ) ?? {};
    return {
      runs: arr(r.runs).map((x) => ({
        run_id: str(x.run_id) ?? "",
        job_id: str(x.job_id),
        status: str(x.status),
        duplicate: bool(x.duplicate) ?? false,
      })),
      waiting_for_worker: bool(r.waiting_for_worker) ?? false,
    };
  },
  /** Runs the server-provided cancel action (`cancel: {method, path}`). */
  cancel: (action: { method: string; path: string }) =>
    dashboardRequest<{ ok?: boolean; status?: string }>(action.method || "POST", action.path),
  /** Requests a safe-checkpoint pause (`pause: {method, path}`). */
  pause: (action: { method: string; path: string }) =>
    dashboardRequest<{ ok?: boolean; status?: string }>(action.method || "POST", action.path),
  /** Resumes a paused/failed/interrupted run from its last checkpoint. */
  resume: (action: { method: string; path: string }) =>
    dashboardRequest<{ run_id?: string; status?: string; duplicate?: boolean }>(
      action.method || "POST", action.path,
    ),
  /** Adds live guidance, applied at the run's next safe checkpoint. */
  addInstruction: (action: { method: string; path: string }, text: string) =>
    dashboardRequest<{ id?: string; text?: string }>(action.method || "POST", action.path, { text }),
  /** Re-runs script generation through the existing regenerate route. */
  retryScript: (action: { method: string; path: string }) =>
    dashboardRequest<unknown>(action.method || "POST", action.path, {}),
};

/* ------------------------------------------------- creator: opportunity */

/** One page of the idea feed (`GET /ideas/feed`), normalised like the dashboard. */
export async function ideasFeed(filter: "recommended" | "latest" | "approved" | "in_production", limit = 30) {
  const r = obj(await dashboardRequest<unknown>("GET", `/ideas/feed?filter=${filter}&limit=${limit}`)) ?? {};
  return arr(r.items).map(normIdea).filter((i) => i.id);
}

/** An idea whose script is written and ready to read. */
export const scriptReady = (i: Pick<IdeaSummary, "has_script" | "script_state">): boolean =>
  i.has_script && (i.script_state == null || i.script_state === "ready");

/**
 * Today's best opportunity: the highest-scored qualified idea whose script is
 * ready. Qualified = the server's own `recommended` rule (viable verdict, no
 * failed gate). Ideas without a score rank below scored ones, newest first.
 * Returns null when nothing qualifies; never promotes an unqualified idea.
 */
/** Ideas older than this are history, not today's recommendation. They stay
 *  in Ideas and the channel's research history; only active views skip them
 *  (matches the health panel's "older than 3 weeks"). */
export const STALE_IDEA_DAYS = 21;

export function bestOpportunity(ideas: IdeaSummary[], now: number = Date.now()): IdeaSummary | null {
  const t = (i: IdeaSummary) => (i.created_at ? Date.parse(i.created_at) || 0 : 0);
  const cutoff = now - STALE_IDEA_DAYS * 86_400_000;
  const pool = ideas.filter(
    (i) =>
      i.recommended &&
      scriptReady(i) &&
      i.status !== "rejected" &&
      i.status !== "archived" &&
      // An undated idea cannot be shown to be stale; a dated old one is.
      (t(i) === 0 || t(i) >= cutoff),
  );
  if (pool.length === 0) return null;
  return [...pool].sort((a, b) => (b.score ?? -Infinity) - (a.score ?? -Infinity) || t(b) - t(a))[0];
}

/* ------------------------------------------------------ admin operations */

export type OpsAction = { id: string; label: string; method: string; path: string };

export type OpsIssue = {
  id: string;
  severity: "blocker" | "warning" | string;
  title: string;
  detail: string | null;
  href: string | null;
};

export type OpsDevice = {
  id: string;
  name: string;
  owner: string | null;
  status: "online" | "offline" | "pending" | string;
  last_seen_at: string | null;
  capabilities: string[];
  shared: boolean;
  models: string[];
  loaded: string[];
  default_model: string | null;
  client_version: string | null;
  ollama_reachable: boolean | null;
  memory: { used_gb: number; total_gb: number } | null;
  job: { id: string | null; kind: string | null; stage: string | null; model: string | null; since: string | null } | null;
};

export type OpsJob = {
  id: string;
  kind: string;
  state: string;
  stage: string | null;
  error: string | null;
  attempts: number | null;
  capability: string | null;
  owner: string | null;
  mine: boolean;
  device: string | null;
  run_id: string | null;
  created_at: string | null;
  updated_at: string | null;
  lease_expires_at: string | null;
  heartbeat_at: string | null;
  flags: string[];
  actions: OpsAction[];
};

export type OpsRun = {
  id: string;
  status: string;
  stage: string | null;
  detail: string | null;
  error: string | null;
  mode: string | null;
  channel_id: string | null;
  channel: string | null;
  owner: string | null;
  mine: boolean;
  active: boolean;
  ideas: number;
  job_state: string | null;
  created_at: string | null;
  finished_at: string | null;
  href: string | null;
  flags: string[];
  actions: OpsAction[];
};

export type OpsKey = {
  name: string;
  label: string;
  group: string | null;
  configured: boolean;
  status: string;
  status_detail: string | null;
  tested_at: string | null;
};

export type OpsSource = { id: string; label: string; status: string; reason: string | null };

export type OpsUsage = {
  provider: string;
  requests_today: number;
  units_today: number;
  requests_7d: number;
  units_7d: number;
  daily_cap: number | null;
};

export type AdminOps = {
  generated_at: string | null;
  thresholds: { stuck_queued_seconds: number | null; silent_running_seconds: number | null; failed_window_hours: number | null };
  issues: OpsIssue[];
  integrations: { keys: OpsKey[]; sources: OpsSource[]; research_sources_configured: boolean | null; errors: string[] };
  workers: { devices: OpsDevice[]; online: number; total: number };
  jobs: { counts: Record<string, number>; queued: number; running: number; failed_recent: number; stuck: number; items: OpsJob[] };
  research: { active: OpsRun[]; failed: OpsRun[] };
  budgets: {
    providers: OpsUsage[];
    socialcrawl: {
      settings: { enabled: boolean; daily_budget: number | null; per_run_budget: number | null } | null;
      today: { credits_used: number; requests: number };
      balance: { credits_remaining: number | null; created_at: string | null } | null;
      failed_24h: number;
    };
  };
};

function normAction(v: unknown): OpsAction | null {
  const a = obj(v);
  const path = a ? str(a.path) : null;
  // Only in-app API paths are ever called back.
  if (!a || !path || !/^\/(admin|me|dashboard)\//.test(path)) return null;
  return { id: str(a.id) ?? "action", label: str(a.label) ?? "Run", method: str(a.method) ?? "POST", path };
}
const actions = (v: unknown): OpsAction[] =>
  (Array.isArray(v) ? v.map(normAction) : []).filter((x): x is OpsAction => !!x);

function normOpsRun(r: Raw): OpsRun {
  return {
    id: str(r.id) ?? "",
    status: str(r.status) ?? "unknown",
    stage: str(r.stage),
    detail: str(r.detail),
    error: str(r.error),
    mode: str(r.mode),
    channel_id: str(r.channel_id),
    channel: str(r.channel),
    owner: str(r.owner),
    mine: bool(r.mine) ?? false,
    active: bool(r.active) ?? false,
    ideas: num(r.ideas) ?? 0,
    job_state: str(r.job_state),
    created_at: str(r.created_at),
    finished_at: str(r.finished_at),
    href: /^\/(?!\/)/.test(str(r.href) ?? "") ? str(r.href) : null,
    flags: strs(r.flags),
    actions: actions(r.actions),
  };
}

function normOps(v: unknown): AdminOps {
  const r = obj(v) ?? {};
  const th = obj(r.thresholds) ?? {};
  const integ = obj(r.integrations) ?? {};
  const workers = obj(r.workers) ?? {};
  const jobs = obj(r.jobs) ?? {};
  const research = obj(r.research) ?? {};
  const budgets = obj(r.budgets) ?? {};
  const sc = obj(budgets.socialcrawl) ?? {};
  const scSet = obj(sc.settings);
  const scToday = obj(sc.today) ?? {};
  const scBal = obj(sc.balance);
  const counts = obj(jobs.counts) ?? {};
  return {
    generated_at: str(r.generated_at),
    thresholds: {
      stuck_queued_seconds: num(th.stuck_queued_seconds),
      silent_running_seconds: num(th.silent_running_seconds),
      failed_window_hours: num(th.failed_window_hours),
    },
    issues: arr(r.issues).map((x) => ({
      id: str(x.id) ?? str(x.title) ?? "issue",
      severity: str(x.severity) ?? "warning",
      title: str(x.title) ?? "Needs attention",
      detail: str(x.detail),
      href: /^\/(?!\/)/.test(str(x.href) ?? "") ? str(x.href) : null,
    })),
    integrations: {
      keys: arr(integ.keys).map((k) => ({
        name: str(k.name) ?? "",
        label: str(k.label) ?? str(k.name) ?? "Key",
        group: str(k.group),
        configured: bool(k.configured) ?? false,
        status: str(k.status) ?? "untested",
        status_detail: str(k.status_detail),
        tested_at: str(k.tested_at),
      })),
      sources: arr(integ.sources).map((x) => ({
        id: str(x.id) ?? "",
        label: str(x.label) ?? str(x.id) ?? "Source",
        status: str(x.status) ?? "unknown",
        reason: str(x.reason),
      })),
      research_sources_configured: bool(integ.research_sources_configured),
      errors: strs(integ.errors),
    },
    workers: {
      devices: arr(workers.devices).map((d) => {
        const job = obj(d.job);
        const mem = obj(d.memory);
        return {
          id: str(d.id) ?? "",
          name: str(d.name) ?? "Unnamed device",
          owner: str(d.owner),
          status: str(d.status) ?? "offline",
          last_seen_at: str(d.last_seen_at),
          capabilities: strs(d.capabilities),
          shared: bool(d.shared) ?? false,
          models: strs(d.models),
          loaded: strs(d.loaded),
          default_model: str(d.default_model),
          client_version: str(d.client_version),
          ollama_reachable: bool(d.ollama_reachable),
          memory: mem && num(mem.total_gb) != null ? { used_gb: num(mem.used_gb) ?? 0, total_gb: num(mem.total_gb) as number } : null,
          job: job
            ? { id: str(job.id), kind: str(job.kind), stage: str(job.stage), model: str(job.model), since: str(job.since) }
            : null,
        };
      }),
      online: num(workers.online) ?? 0,
      total: num(workers.total) ?? 0,
    },
    jobs: {
      counts: Object.fromEntries(Object.entries(counts).filter(([, n]) => typeof n === "number")) as Record<string, number>,
      queued: num(jobs.queued) ?? 0,
      running: num(jobs.running) ?? 0,
      failed_recent: num(jobs.failed_recent) ?? 0,
      stuck: num(jobs.stuck) ?? 0,
      items: arr(jobs.items).map((j) => ({
        id: str(j.id) ?? "",
        kind: str(j.kind) ?? "job",
        state: str(j.state) ?? "unknown",
        stage: str(j.stage),
        error: str(j.error),
        attempts: num(j.attempts),
        capability: str(j.capability),
        owner: str(j.owner),
        mine: bool(j.mine) ?? false,
        device: str(j.device),
        run_id: str(j.run_id),
        created_at: str(j.created_at),
        updated_at: str(j.updated_at),
        lease_expires_at: str(j.lease_expires_at),
        heartbeat_at: str(j.heartbeat_at),
        flags: strs(j.flags),
        actions: actions(j.actions),
      })),
    },
    research: {
      active: arr(research.active).map(normOpsRun).filter((x) => x.id),
      failed: arr(research.failed).map(normOpsRun).filter((x) => x.id),
    },
    budgets: {
      providers: arr(budgets.providers).map((u) => ({
        provider: str(u.provider) ?? "provider",
        requests_today: num(u.requests_today) ?? 0,
        units_today: num(u.units_today) ?? 0,
        requests_7d: num(u.requests_7d) ?? 0,
        units_7d: num(u.units_7d) ?? 0,
        daily_cap: num(u.daily_cap),
      })),
      socialcrawl: {
        settings: scSet
          ? { enabled: bool(scSet.enabled) ?? false, daily_budget: num(scSet.daily_budget), per_run_budget: num(scSet.per_run_budget) }
          : null,
        today: { credits_used: num(scToday.credits_used) ?? 0, requests: num(scToday.requests) ?? 0 },
        balance: scBal ? { credits_remaining: num(scBal.credits_remaining), created_at: str(scBal.created_at) } : null,
        failed_24h: num(sc.failed_24h) ?? 0,
      },
    },
  };
}

export const adminOpsApi = {
  load: async () => normOps(await dashboardRequest<unknown>("GET", "/admin/operations")),
  /** Runs a server-listed row action (`{method, path}`) exactly as given. */
  act: (a: OpsAction) => dashboardRequest<Record<string, unknown>>(a.method || "POST", a.path, {}),
};

/** The honest one-line outcome of a finished research run. */
export function researchOutcome(f: Pick<FinishedItem, "ideas" | "no_new_opportunities">, counted?: number): string {
  const n = f.ideas ?? counted ?? null;
  if (f.no_new_opportunities === true || n === 0) return "No new qualified ideas this time";
  if (n != null && n > 0) return `Research finished — ${n} new ${n === 1 ? "idea" : "ideas"}`;
  return "Research finished";
}

const SOURCE_REASON: Record<string, string> = {
  rate_limited: "rate limited",
  deadline_exceeded: "timed out",
  quota_exhausted: "quota exhausted",
  unauthorized: "credentials rejected",
  circuit_open: "paused after repeated errors",
};

export const sourceReason = (reason: string | null | undefined): string =>
  reason ? (SOURCE_REASON[reason] ?? reason.replace(/_/g, " ")) : "no reason recorded";

/* ---------------------------------------------------------------- display */

/**
 * What an active item is really doing. The server reports a research run as
 * `running` from the moment it is (re)queued; while it still has a place in
 * the lane (`queue_ahead` is set only before it starts executing) it is
 * queued, and saying "running" would make an idle computer look busy.
 */
export function effectiveStatus(a: Pick<ActivityItem, "status" | "queue_ahead">): string {
  if (a.status === "running" && a.queue_ahead != null) return "queued";
  return a.status;
}

/** True only while work is actually executing (not queued, waiting or paused). */
export const isExecuting = (a: Pick<ActivityItem, "status" | "queue_ahead">): boolean =>
  effectiveStatus(a) === "running";

/** The inference job whose live text can be watched, if the caller may see it. */
export function liveJobId(a: Pick<ActivityItem, "source" | "id" | "child" | "cancel">): string | null {
  if (a.child?.id) return a.child.id;
  // A job row carries `cancel` only when it is the caller's own inference job,
  // which is exactly when `/me/jobs/{id}/live` has text to stream.
  if (a.source === "job" && a.cancel) return a.id;
  return null;
}

export function relativeTime(iso: string | null | undefined, now: number = Date.now()): string | null {
  if (!iso) return null;
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return null;
  const s = Math.max(0, Math.round((now - t) / 1000));
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  if (s < 86400 * 14) return `${Math.round(s / 86400)} d ago`;
  return new Date(t).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function elapsed(iso: string | null | undefined, now: number): string | null {
  if (!iso) return null;
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return null;
  const s = Math.max(0, Math.floor((now - t) / 1000));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${pad(m)}:${pad(sec)}` : `${m}:${pad(sec)}`;
}

export const humanize = (s: string | null | undefined): string =>
  (s ?? "").replace(/[_-]+/g, " ").replace(/^\w/, (c) => c.toUpperCase());

/* ------------------------------------------ pipelines (rail + operations) */

/** One research run's live state, from `GET /me/ui/pipelines`. */
export type PipelineRun = {
  id: string;
  channel_id: string | null;
  channel_name: string | null;
  status: string;
  stage: string | null;
  detail: string | null;
  mode: string | null;
  created_at: string | null;
  finished_at: string | null;
  error: string | null;
  topic_name: string | null;
  interest_id: string | null;
  ideas: number;
  counters: Record<string, number>;
};

export type MyPipelines = {
  daily: import("./channel-api").DailyReport[];
  audits: { channel_id: string; channel_name: string | null; audit: import("./channel-api").ContextAudit }[];
  runs: Record<string, PipelineRun>;
};

export type AdminDaily = {
  id: string;
  channel_id: string | null;
  channel_name: string | null;
  trigger: string;
  state: string;
  stage: string | null;
  detail: string | null;
  error: string | null;
  created_at: string | null;
  finished_at: string | null;
  deadline_at: string | null;
  runs: number;
  live_runs: number;
  ideas: number | null;
  cancel_requested: boolean;
};

export type AdminPipelines = {
  migrated: boolean;
  daily: AdminDaily[];
  daily_counts: Record<string, number>;
  batches: {
    at: string | null;
    channel_id: string | null;
    channel_name: string | null;
    requested: number | null;
    started: number | null;
    again: boolean;
    all: boolean;
    mode: string | null;
  }[];
  audits: { channel_id: string; channel_name: string | null; state: string | null; stage: string | null; trigger: string | null; started_at: string | null }[];
};

export const pipelinesApi = {
  /** The owner's daily pipelines, audits in flight and the state of `runIds`. */
  mine: (runIds: string[] = []) =>
    dashboardRequest<MyPipelines>(
      "GET",
      `/me/ui/pipelines${runIds.length ? `?runs=${encodeURIComponent(runIds.slice(0, 30).join(","))}` : ""}`,
    ),
  admin: () => dashboardRequest<AdminPipelines>("GET", "/admin/ui/pipelines"),
  /** The signed-in user's own studio recordings (attachable to a project). */
  myRecordings: () =>
    dashboardRequest<{
      items: {
        id: string;
        filename: string;
        duration_seconds: number;
        created_at: string | null;
        idea_id: string | null;
        idea_kind: string | null;
        idea_title: string | null;
        idea_status: string | null;
      }[];
    }>(
      "GET",
      "/me/ui/recordings",
    ),
  /** The clips rendered from ONE project's recording (not every clip of the user). */
  projectClips: (projectId: string) =>
    dashboardRequest<{
      items: { id: string; title: string | null; state: string; duration_seconds: number | null; export_title: string | null; created_at: string | null }[];
      recording_id: string | null;
    }>("GET", `/me/ui/projects/${encodeURIComponent(projectId)}/clips`),
};
