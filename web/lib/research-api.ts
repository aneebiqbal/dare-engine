// Client calls for the Research / Production / Settings surfaces (product
// reset contract). Browser-only: every call goes through the web app's /api
// proxy with the session cookie, like `lib/api.ts` does on the client.
import { ApiError } from "./api";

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
  status: string;
  display_status: IdeaDisplayStatus | string;
  evidence_count: number | null;
  has_script: boolean;
  /** True only when the stored body is a recordable script (the same gate as
   *  `has_script`; the server derives it, a page must never re-derive it). */
  script_complete?: boolean;
  script_state: "none" | "generating" | "ready" | "failed" | string;
  /** Server-derived package gate: none | pending | complete. A ready script can
   *  still be filling its thumbnail, titles and description. */
  package_state?: "none" | "pending" | "complete" | string | null;
  score: number | null;
  verdict: string | null;
  is_new: boolean;
  run_id: string | null;
  recommended: boolean;
  updated_at?: string | null;
  /** The creator's stored reaction, so every surface agrees without a second call. */
  reaction?: "like" | "dislike" | null;
  /** Present only when the script failed: the existing regenerate route. */
  retry?: { method: string; path: string } | null;
};

export type BoardLaneId = "script" | "fact_check" | "ready" | "editing" | "done";

export type BoardAction = {
  label: string;
  /** link: go to href. post: call path. start: create the production project. busy: work is running. */
  kind: "link" | "post" | "start" | "busy";
  href: string | null;
  method: string | null;
  path: string | null;
};

export type BoardCard = IdeaSummary & {
  project_only?: boolean;
  production_status: string | null;
  due_date: string | null;
  priority: string;
  open_claims: number;
  claims_total: number;
  assigned: boolean;
  running: boolean;
  pdf: string | null;
  project: {
    id: string;
    stage: string;
    progress: number;
    clips: { ready: number; total: number; reviewed?: number };
    pipeline_state: string | null;
  } | null;
  lane: BoardLaneId;
  action: BoardAction;
  blockers: string[];
};

export type ProductionBoard = {
  generated_at: string;
  lanes: { id: BoardLaneId; label: string; hint: string; count: number }[];
  cards: BoardCard[];
  summary: { total: number; blocked: number; due_soon: number; running: number };
  active: import("./dashboard-api").ActivityItem[];
  worker: { paired: boolean; online: boolean; device_name: string | null } | null;
};

export type IdeaFilter =
  | "latest"
  | "unread"
  | "recommended"
  | "approved"
  | "rejected"
  | "in_production"
  | "all";

export const IDEA_FILTERS: { id: IdeaFilter; label: string }[] = [
  { id: "latest", label: "Latest" },
  { id: "unread", label: "Unread" },
  { id: "recommended", label: "Recommended" },
  { id: "approved", label: "Approved" },
  { id: "rejected", label: "Rejected" },
  { id: "in_production", label: "In production" },
  { id: "all", label: "All" },
];

export type ResearchFeedback =
  | "too_generic"
  | "not_interesting"
  | "wrong_audience"
  | "too_difficult"
  | "already_covered"
  | "not_original"
  | "not_enough_evidence"
  | "different_direction";

export const RESEARCH_FEEDBACK: { id: ResearchFeedback; label: string }[] = [
  { id: "too_generic", label: "Too generic" },
  { id: "not_interesting", label: "Not interesting" },
  { id: "wrong_audience", label: "Wrong audience" },
  { id: "too_difficult", label: "Too difficult" },
  { id: "already_covered", label: "Already covered" },
  { id: "not_original", label: "Not original" },
  { id: "not_enough_evidence", label: "Not enough evidence" },
  { id: "different_direction", label: "Different direction" },
];

/** A serialized research run; every field beyond `status` is optional so a
 * partially-built backend never breaks the list. */
export type ChannelResearchRun = {
  id?: string;
  run_id?: string;
  status: string;
  stage?: string | null;
  detail?: string | null;
  mode?: string | null;
  ideas_count?: number | null;
  error?: string | null;
  outcome?: string | null;
  created_at?: string | null;
  finished_at?: string | null;
  interest_label?: string | null;
  source_plan?: { source: string; reason: string }[];
  sources_skipped?: unknown;
  failures?: unknown;
  counters?: Record<string, unknown> | null;
  coverage?: Record<string, unknown> | null;
  result?: {
    no_new_opportunities?: boolean | null;
    no_new_reason?: string | null;
    idea_ids?: string[] | null;
    outcome?: string | null;
    /** Stored concepts the run did not deliver; the creator can still ask for them. */
    recovery_pending?: number | null;
  } | null;
};

export type StartResearchResult = {
  runs: {
    run_id: string;
    job_id: string | null;
    interest_id: string | null;
    topic_id: string | null;
    status: string;
    duplicate: boolean;
  }[];
  waiting_for_worker: boolean;
};

export type ResearchSource = {
  id: string;
  label: string;
  status: "available" | "unavailable" | "disabled" | string;
  reason: string | null;
};

export type ResearchExecutionEvent = {
  id: string;
  stage: string | null;
  event_type: string;
  severity: "info" | "warn" | "error" | string;
  message: string;
  counters: Record<string, unknown> | null;
  model: string | null;
  worker_id: string | null;
  duration_ms: number | null;
  created_at: string | null;
};

function csrfToken(): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(/(?:^|;\s*)clipdesk_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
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
      const raw = data?.error?.message ?? data?.detail ?? data;
      detail = typeof raw === "string" ? raw : JSON.stringify(raw);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

/** One provider of the research gateway (api/app/research_registry.py). */
export type GatewayProvider = {
  id: string;
  category: "LOCAL" | "KEYLESS" | "FREE_QUOTA" | "OPTIONAL_PAID" | "AUTHORIZATION_REQUIRED";
  capabilities: string[];
  access: string;
  terms: string;
  quota: string;
  timeout_seconds: number;
  available: boolean;
  reason: string | null;
};

export type SearxngHealth = {
  configured: boolean;
  reachable: boolean | null;
  detail: string | null;
  token: boolean;
  engines: { engine: string; state: "open" | "closed"; reason: string | null; retry_in_seconds: number | null }[];
};

export const researchApi = {
  feed: (opts: { channelId?: string; filter?: IdeaFilter; limit?: number; before?: string | null } = {}) => {
    const q = new URLSearchParams();
    if (opts.channelId) q.set("channel_id", opts.channelId);
    q.set("filter", opts.filter ?? "latest");
    if (opts.limit) q.set("limit", String(opts.limit));
    if (opts.before) q.set("before", opts.before);
    return request<{ items: IdeaSummary[]; next_before: string | null }>("GET", `/ideas/feed?${q}`);
  },
  markSeen: (id: string) => request<{ ok: boolean }>("POST", `/ideas/${id}/seen`, {}),
  channelRuns: (channelId: string) =>
    request<{ runs: ChannelResearchRun[] }>("GET", `/me/channels/${channelId}/research`),
  startResearch: (
    channelId: string,
    body: { mode?: "quick" | "daily" | "deep"; more?: boolean; feedback?: ResearchFeedback[]; note?: string } = {},
    // `daily` is the mode that saves ideas with scripts; `quick` saves none.
  ) => request<StartResearchResult>("POST", `/me/channels/${channelId}/research`, { mode: "daily", ...body }),
  retryScript: (ideaId: string) => request<unknown>("POST", `/ideas/${ideaId}/regenerate`, {}),
  productionBoard: () => request<ProductionBoard>("GET", "/production/board"),
  sources: () => request<{ sources: ResearchSource[] }>("GET", "/research/sources"),
  gatewayProviders: () =>
    request<{ providers: GatewayProvider[]; paid_enabled: boolean; categories: string[] }>(
      "GET",
      "/research/gateway/providers",
    ),
  searxngHealth: () => request<SearxngHealth>("GET", "/admin/research/searxng"),
  runEvents: (runId: string, after?: string | null) => {
    const q = new URLSearchParams();
    if (after) q.set("after", after);
    q.set("limit", "100");
    const qs = q.toString();
    return request<{ run_id: string; items: ResearchExecutionEvent[] }>(
      "GET",
      `/me/research-runs/${encodeURIComponent(runId)}/events${qs ? `?${qs}` : ""}`,
    );
  },
};

export function errorMessage(e: unknown, fallback: string): string {
  if (e instanceof ApiError && e.status === 404) return `${fallback} (not available on this server yet).`;
  return e instanceof Error && e.message ? e.message : fallback;
}

/** "3 h ago" style relative time; empty string when the timestamp is unknown. */
export function ago(iso: string | null | undefined): string {
  if (!iso) return "";
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return "";
  const s = Math.max(0, Math.round((Date.now() - t) / 1000));
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 86400 * 30) return `${Math.floor(s / 86400)} d ago`;
  return new Date(t).toLocaleDateString();
}

// --- Script Studio (/ideas/{id}/studio) ------------------------------------
// Each action returns at once; the model work runs on the paired computer in
// the background under a hard deadline. Poll `studio(id)` for how it ended and
// for the device job id to stream with <WatchAI jobId=… />.

export type StudioAction = "improve_hook" | "rewrite_beat" | "verify_claims";

export type StudioHook = { text: string; approach?: string; fact_ids?: string[] };

export type StudioDropped = { text: string; reason: string };

export type StudioHookResult = {
  version: number;
  hooks: StudioHook[];
  dropped: StudioDropped[];
  current_hook: string | null;
};

export type StudioBeatResult = {
  version: number;
  beat_index: number;
  beat: string | null;
  instruction: string | null;
  before: string;
  after: string;
  dropped: StudioDropped[];
  words_before: number;
  words_after: number;
  script_complete: boolean;
  incomplete_reason: string | null;
};

export type StudioVerifyResult = {
  version: number;
  total: number;
  by_status: Record<string, number>;
  blocking: number;
  changed: number;
  added: number;
  removed: number;
  model_check: "done" | "no_answer" | "not_needed" | string;
  readiness: string;
};

export type StudioRun = {
  action: StudioAction;
  label: string;
  state: "running" | "done" | "failed";
  stage: string | null;
  params: { beat_index?: number; instruction?: string } | null;
  started_at: string | null;
  finished_at: string | null;
  deadline_epoch: number;
  deadline_seconds: number;
  seconds_left?: number;
  base_version: number | null;
  job_id: string | null;
  error: string | null;
  result: StudioHookResult | StudioBeatResult | StudioVerifyResult | null;
};

export type StudioChecklistItem = { id: "hook" | "beats" | "claims" | "package" | string; label: string; done: boolean; detail: string };

export type StudioStatus = {
  idea_id: string;
  current_version: number;
  deadline_seconds: number;
  studio: StudioRun | null;
  script_state: "none" | "generating" | "ready" | "failed" | string;
  script_error: string | null;
  /** The child device job currently streaming, when one is claimed. */
  script_job_id: string | null;
  /** The durable script_write mission; its id is the continuous session key. */
  script_parent_id?: string | null;
  /** Sections already persisted across a park or a failed attempt. */
  script_progress?: { outline?: unknown; beats?: unknown } | null;
  readiness: string;
  approved_current: boolean;
  checklist: StudioChecklistItem[];
  hook: string | null;
  alternative_hooks: string[];
  alternative_hooks_grounding: StudioHook[];
  beats: { index: number; beat: string | null; words: number }[];
  claims: { total: number; by_status: Record<string, number>; blocking: number };
  versions: { id: string; version: number; edit_note: string | null; created_at: string | null }[];
};

export type DeepenRun = {
  id: string;
  status: "queued" | "running" | "done" | "failed" | "cancelled" | string;
  stage: string | null;
  detail: string | null;
  added: number | null;
  revised: boolean | null;
  version: number | null;
  error: string | null;
  job_id: string | null;
  created_at: string | null;
  finished_at: string | null;
};

export const studioApi = {
  status: (ideaId: string) => request<StudioStatus>("GET", `/ideas/${ideaId}/studio`),
  improveHook: (ideaId: string) =>
    request<{ studio: StudioRun; accepted: boolean }>("POST", `/ideas/${ideaId}/studio/improve-hook`, {}),
  rewriteBeat: (ideaId: string, beatIndex: number, instruction?: string) =>
    request<{ studio: StudioRun; accepted: boolean }>("POST", `/ideas/${ideaId}/studio/rewrite-beat`, {
      beat_index: beatIndex,
      ...(instruction ? { instruction } : {}),
    }),
  verifyClaims: (ideaId: string) =>
    request<{ studio: StudioRun; accepted: boolean }>("POST", `/ideas/${ideaId}/studio/verify-claims`, {}),
  applyHook: (ideaId: string, hook: string) =>
    request<{ version: number; hook: string }>("POST", `/ideas/${ideaId}/studio/apply-hook`, { hook }),
  /** "Complete script" is the existing regenerate route; it writes in the background. */
  completeScript: (ideaId: string) =>
    request<{ script_state?: string; deadline_seconds?: number }>("POST", `/ideas/${ideaId}/regenerate`, {}),
  /** "Research more" on this idea: the existing durable deepen run. */
  deepen: (ideaId: string) => request<DeepenRun>("POST", `/ideas/${ideaId}/deepen`, {}),
  deepenStatus: (ideaId: string) => request<{ run: DeepenRun | null }>("GET", `/ideas/${ideaId}/deepen`),
  cancelDeepen: (ideaId: string, runId: string) =>
    request<DeepenRun>("POST", `/ideas/${ideaId}/deepen/${runId}/cancel`, {}),
};
