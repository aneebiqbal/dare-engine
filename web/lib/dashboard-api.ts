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

export type ActivityStatus = "queued" | "running" | "waiting_for_worker" | "failed";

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
  progress: { done: number; total: number } | null;
  counters: Record<string, unknown> | null;
  started_at: string | null;
  updated_at: string | null;
  worker_name: string | null;
  model: string | null;
  reason: string | null;
  partial: { ideas?: number } | null;
  cancel: { method: string; path: string } | null;
  href: string | null;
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
  | "rejected";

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
  score: number | null;
  verdict: string | null;
  is_new: boolean;
  run_id: string | null;
  recommended: boolean;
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
};

export type ActionItem = {
  id: string;
  kind: string;
  severity: "blocker" | "warning" | string;
  title: string;
  detail: string | null;
  href: string | null;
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
  href: string | null;
};

export type ActivityPoll = {
  cursor: string | null;
  changed: boolean | null;
  /** `null` when the server omitted the list (treat as "no change"). */
  active: ActivityItem[] | null;
  new_ideas: IdeaSummary[];
  finished: FinishedItem[];
  worker: WorkerSummary | null;
};

export type ModelState =
  | "NOT_INSTALLED"
  | "INSTALLED"
  | "AVAILABLE"
  | "LOADING"
  | "RUNNING"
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
      const d = data?.error?.message ?? data?.detail;
      detail = typeof d === "string" ? d : JSON.stringify(data);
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

function normActivity(r: Raw): ActivityItem {
  const p = obj(r.progress);
  const done = p ? num(p.done) : null;
  const total = p ? num(p.total) : null;
  const c = obj(r.cancel);
  const cancelPath = c ? str(c.path) : null;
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
    progress: done != null && total != null ? { done, total } : null,
    counters: obj(r.counters),
    started_at: str(r.started_at),
    updated_at: str(r.updated_at),
    worker_name: str(r.worker_name),
    model: str(r.model),
    reason: str(r.reason),
    partial: partial ? { ideas: num(partial.ideas) ?? undefined } : null,
    cancel: cancelPath ? { method: str(c?.method) ?? "POST", path: cancelPath } : null,
    href: str(r.href),
  };
}

function normIdea(r: Raw): IdeaSummary {
  const scriptState = str(r.script_state);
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
    score: num(r.score),
    verdict: str(r.verdict),
    is_new: bool(r.is_new) ?? false,
    run_id: str(r.run_id),
    recommended: bool(r.recommended) ?? false,
  };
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
    })),
    actions: arr(r.actions).map((x) => ({
      id: str(x.id) ?? `${str(x.kind) ?? "action"}:${str(x.title) ?? ""}`,
      kind: str(x.kind) ?? "",
      severity: str(x.severity) ?? "warning",
      title: str(x.title) ?? "Action required",
      detail: str(x.detail),
      href: str(x.href),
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
    finished: arr(r.finished).map((x) => ({
      id: str(x.id) ?? "",
      kind: str(x.kind),
      title: str(x.title),
      status: str(x.status),
      channel_id: str(x.channel_id),
      href: str(x.href),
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
      pair_href: /^\/(?!\/)/.test(str(setup.pair_href) ?? "") ? (str(setup.pair_href) as string) : "/admin/local-workers",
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
      obj(await dashboardRequest<unknown>("POST", `/me/channels/${encodeURIComponent(channelId)}/research`, {})) ?? {};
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
};

/* ---------------------------------------------------------------- display */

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
