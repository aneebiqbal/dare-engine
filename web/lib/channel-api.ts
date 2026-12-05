// Channel onboarding, interests and research client (sprint contract A4/A5/A6).
// Browser-only: every caller is a client component going through the /api proxy.
import { ApiError, type Channel } from "./api";

function csrfToken(): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(/(?:^|;\s*)clipdesk_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const out = await send<T>(method, path, body);
  // Any change to research, daily pipelines or audits: the rail follows at once.
  if (method !== "GET" && /\/(research|research-runs|daily|context)(\/|$)/.test(path)) pingPipelines();
  return out;
}

async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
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

const get = <T>(path: string) => request<T>("GET", path);
const post = <T>(path: string, body: unknown = {}) => request<T>("POST", path, body);
const patch = <T>(path: string, body: unknown) => request<T>("PATCH", path, body);
const del = <T>(path: string) => request<T>("DELETE", path);

/** Human message for a failed call; 404 means the endpoint is not deployed. */
export function errorText(e: unknown, fallback: string): string {
  if (e instanceof ApiError) {
    if (e.status === 404 && /not found/i.test(e.message)) return `${fallback} (endpoint unavailable).`;
    return e.message || fallback;
  }
  return e instanceof Error && e.message ? e.message : fallback;
}

/* ------------------------------------------------------------------ channel */

export type ChannelFull = Channel & {
  avatar_url?: string | null;
  description?: string | null;
  video_count?: number | null;
  public_url?: string | null;
  channel_created_at?: string | null;
  connection_type?: "planned" | "public_reference" | "oauth";
  ownership_state?: "unverified" | "verified";
  metadata_refreshed_at?: string | null;
  last_refresh_ok_at?: string | null;
  provider_status?: "ok" | "stale" | "failed" | "pending" | "n/a";
  freshness?: "fresh" | "stale" | "unknown";
  category?: string | null;
  niches?: string[];
  active_persona_id?: string | null;
};

/** One creative persona/strategy pair for a channel (migration 0097). */
export type ChannelPersona = {
  id: string;
  channel_id: string;
  name: string;
  persona: Record<string, unknown>;
  strategy: Record<string, unknown>;
  persona_version: number;
  strategy_version: number;
  is_active: boolean;
  created_at: string | null;
  updated_at: string | null;
};

export type ChannelPersonasView = {
  items: ChannelPersona[];
  active_persona_id: string | null;
};

export type ResolvedChannel = {
  resolved_id: string | null;
  handle: string | null;
  display_name: string | null;
  avatar_url: string | null;
  description: string | null;
  subscriber_count: number | null;
  video_count: number | null;
  channel_created_at: string | null;
  public_url: string | null;
};

export type ResolveResult = {
  found: boolean;
  provider_status: "ok" | "unavailable" | "not_found";
  channel: ResolvedChannel | null;
  already_attached: string | null;
};

/* --------------------------------------------------------------- onboarding */

export type Horizon = "now" | "2027" | "2030";
export type OpportunityType =
  | "CURRENT_OBSERVED_OPPORTUNITY"
  | "EMERGING_OPPORTUNITY"
  | "EVERGREEN_OPPORTUNITY"
  | "LONG_TERM_HYPOTHESIS";

export type Category = { id: string; label: string; niches?: { id: string; label: string }[] };
export type Niche = {
  id: string;
  label: string;
  why?: string | null;
  opportunity_type?: OpportunityType | null;
  horizon?: Horizon | null;
  source?: "ai" | "curated" | null;
};
/**
 * Why there is (or is not) a personalisation job behind a curated answer.
 * `queued` = a job is running on the creator's device; the rest mean no job
 * was queued and the curated set is all there is for now.
 */
export type AiStatus = "queued" | "no_device" | "device_offline" | "not_configured" | "unavailable" | "unknown";
type AiJob = { job_id: string | null; job_model?: string | null; ai_status?: AiStatus | null };

export type NichesResult = AiJob & {
  source: "ai" | "curated";
  model: string | null;
  niches: Niche[];
};

export type QuestionOption = { id: string; label: string; recommended?: boolean };
export type Question = {
  id: string;
  prompt: string;
  multi: boolean;
  options: QuestionOption[];
  allow_custom?: boolean;
  allow_skip?: boolean;
  /** AI follow-ups are optional and come after the deterministic questions. */
  optional?: boolean;
  source?: "ai" | "curated";
};
/** What the creator already stated elsewhere, so it is not asked again. */
export type KnownAnswer = {
  values: string[];
  source: "profile" | "channel_persona" | "public_channel" | "inferred" | "rejected";
  label: string;
};
export type QuestionsResult = AiJob & {
  questions: Question[];
  done?: boolean;
  source?: "ai";
  model?: string | null;
  /** core = the first five questions; followup = adaptive rounds built from the answers. */
  round?: "core" | "followup" | "complete";
  /** Question ids still unknown about this creator. */
  unknown?: string[];
  known?: Record<string, KnownAnswer>;
  /** Hard deadline of the AI follow-up job, in seconds. */
  ai_deadline_seconds?: number;
};
export type Answers = Record<string, string[]>;

export type Scenario = {
  id: string;
  concept: string;
  audience?: string | null;
  positioning?: string | null;
  primary_niche?: string | null;
  supporting_niches?: string[];
  pillars?: string[];
  formats?: string[];
  differentiation?: string | null;
  example_videos?: string[];
  effort?: string | null;
  production_requirements?: string[] | string | null;
  advantages?: string[];
  limitations?: string[];
};
export type ScenariosResult = AiJob & {
  source: "ai" | "curated";
  model: string | null;
  scenarios: Scenario[];
};

export type Provenance =
  | "USER_SELECTED"
  | "USER_SUPPLIED"
  | "AI_SUGGESTED"
  | "PUBLIC_CHANNEL_OBSERVED"
  | "RESEARCH_SUPPORTED"
  | "UNVERIFIED_HYPOTHESIS"
  | "confirmed"
  | "inferred"
  | "approved"
  | "edited"
  | "rejected";
export type CreativeBriefStatus = "confirmed" | "approved" | "edited" | "inferred";
export type CreativeBrief = {
  identity?: string;
  positioning?: string;
  personality?: string[] | string;
  humor_style?: string;
  interests?: string[] | string;
  open_topics?: string[];
  provenance: Record<string, CreativeBriefStatus | string>;
  version: number;
  set_aside: { field: string; value: unknown }[];
  [key: string]: unknown;
};
export type PersonaField = { value: unknown; provenance: Provenance | null };
export type SuggestedInterest = { label: string; question?: string | null; source?: string | null };

/** A topic observed trending in the channel's niche (real views, real dates). */
export type TrendingTopic = SuggestedInterest & {
  score: number;
  videos: number;
  channels: number;
  /** Sum of reported views; null when no item reported a count (never a made-up 0). */
  views: number | null;
  /** Human label of the source this topic came from. */
  source_label?: string;
  why_now: string;
  evidence: { title: string; url: string; channel: string | null; views: number | null; published_at: string | null; source?: string | null }[];
};

export type TrendingResult = {
  items: TrendingTopic[];
  seeds: string[];
  status: "ok" | "no_seed" | "no_youtube_key" | "no_results" | "no_trend" | string;
  detail: string | null;
  /** Where the trend came from, down the fallback chain: YouTube views, SocialCrawl, recent web, or news. */
  source?: "youtube" | "social" | "web" | "news" | null;
  source_label?: string;
  chain?: { source: string; outcome: string; found?: number; detail?: string | null }[];
  notes?: string[];
  videos_scanned?: number;
  window_days?: number;
};
export type PersonaResult = Partial<AiJob> & {
  persona: Record<string, unknown>;
  strategy: Record<string, unknown>;
  suggested_interests?: SuggestedInterest[];
  source?: "ai" | "curated";
  model?: string | null;
  /** Fields the model filled (always tagged AI_SUGGESTED). */
  ai_fields?: string[];
};

export type OnboardingJob<T = unknown> = {
  status: "queued" | "running" | "waiting_for_worker" | "done" | "failed";
  result: T | null;
  error: string | null;
  /** The model the worker reported (requested model until it has run). */
  model?: string | null;
  stage?: string | null;
};

/* --------------------------------------------------------- channel context */

/** Where a channel-context field comes from. Every field carries one. */
export type ContextProvenance = "creator_answer" | "youtube_public" | "research" | "model_inference";
export type ContextField = {
  label: string;
  value: string | string[];
  provenance: ContextProvenance;
  source: string;
  detail?: string | null;
  items?: Record<string, unknown>[];
  editable: boolean;
  edited?: boolean;
  edited_at?: string;
};
export type ContextTopic = { label: string; question?: string | null; provenance: ContextProvenance; why?: string | null };
export type ChannelContextDoc = {
  schema: number;
  generated_at: string;
  trigger: string;
  fields: Record<string, ContextField>;
  unknown: string[];
  unavailable: { field: string; reason: string }[];
  suggested_topics: ContextTopic[];
  edited_fields?: string[];
  sources: Record<ContextProvenance, { status?: string | null; detail?: string | null; units?: number }>;
  timing?: { non_model_ms?: number; model_ms?: number };
};
export type ContextAudit = {
  state: "never_run" | "queued" | "running" | "waiting" | "done" | "failed" | "interrupted" | "cancelled";
  stage?: string | null;
  /** The queue job of the audit itself. */
  job_id?: string | null;
  /** The one model call's inference job on the paired computer: watch it live. */
  model_job_id?: string | null;
  cancel_requested?: boolean;
  detail?: string | null;
  /** Set when a manual audit was refused (daily limit). */
  limited?: boolean;
  reused?: boolean;
  trigger?: string;
  version?: number;
  started_at?: string;
  finished_at?: string;
  error?: string | null;
  youtube?: string;
  model?: string;
  already_running?: boolean;
};
export type ChannelContextResult = {
  context: ChannelContextDoc | null;
  version: number;
  audit: ContextAudit;
  migrated?: boolean;
};

export type OnboardingDraft = { state: Record<string, unknown> | null; updated_at: string | null; persisted?: boolean };

/* ------------------------------------------------------ interests / research */

export type Interest = {
  id: string;
  label: string;
  question: string | null;
  priority: number;
  status: "active" | "paused";
  source?: string | null;
  topic_id?: string | null;
  last_researched_at?: string | null;
  research_questions?: string[];
};

export const FEEDBACK = [
  ["too_generic", "Too generic"],
  ["not_interesting", "Not interesting"],
  ["wrong_audience", "Wrong audience"],
  ["too_difficult", "Too difficult"],
  ["already_covered", "Already covered"],
  ["not_original", "Not original"],
  ["not_enough_evidence", "Not enough evidence"],
  ["different_direction", "Different direction"],
] as const;
export type Feedback = (typeof FEEDBACK)[number][0];

export type ResearchStart = {
  runs: {
    run_id: string;
    job_id: string | null;
    interest_id: string | null;
    topic_id: string | null;
    status: string;
    duplicate?: boolean;
  }[];
  waiting_for_worker?: boolean;
};

export type SourceFailure = { source?: string; reason?: string; error?: string; detail?: string; count?: number } | string;
export type ChannelRun = {
  id: string;
  status: string;
  stage: string | null;
  detail?: string | null;
  mode?: string;
  error?: string | null;
  // Mostly numbers, plus the source bookkeeping (`requests_by_provider`,
  // `failures`, and the newer `coverage` / `queried`), read defensively.
  counters?: Record<string, unknown>;
  source_counts?: Record<string, number>;
  ideas_count?: number;
  created_at: string | null;
  finished_at?: string | null;
  interest_id?: string | null;
  interest_label?: string | null;
  source_plan?: { source: string; reason?: string | null }[];
  sources_skipped?: { source: string; reason?: string | null }[];
  failures?: SourceFailure[] | Record<string, unknown> | null;
  coverage?: Record<string, unknown> | null;
  waiting_for_worker?: boolean;
  result?: {
    no_new_opportunities?: boolean | null;
    no_new_reason?: string | null;
    idea_ids?: string[] | null;
  } | null;
};

export type IdeaFilter =
  | "latest"
  | "unread"
  | "recommended"
  | "approved"
  | "rejected"
  | "in_production"
  | "all";

export type IdeaSummary = {
  id: string;
  title: string;
  channel_id: string | null;
  channel_name?: string | null;
  created_at: string | null;
  status?: string;
  display_status?: string;
  evidence_count?: number | null;
  has_script?: boolean;
  script_state?: "none" | "generating" | "ready" | "failed";
  score?: number | null;
  verdict?: string | null;
  is_new?: boolean;
  run_id?: string | null;
  recommended?: boolean;
  updated_at?: string | null;
  retry?: { method: string; path: string } | null;
};

/**
 * What the creator has told the wizard so far. `followups` are the AI
 * follow-up questions they were shown (so the server can read their answers),
 * `channel_public` the public facts of a channel being attached.
 */
type Selection = {
  category: string;
  niches: string[];
  answers: Answers;
  followups?: Question[];
  channel_public?: ResolvedChannel | null;
  /** Questions the creator skipped: never asked again in this interview. */
  skipped?: string[];
  /** An existing channel: its saved persona answers are not asked again. */
  channel_id?: string | null;
};

/* ------------------------------------------------- batch research (selected / all / again) */

export type BatchRun = {
  interest_id: string;
  label: string;
  run_id: string | null;
  job_id: string | null;
  topic_id: string | null;
  status: string;
  /** True when the run already existed (researching now, or researched today). */
  duplicate: boolean;
  reason?: string | null;
};
export type BatchResult = { runs: BatchRun[]; started: number; waiting_for_worker?: boolean };

/* ------------------------------------------------------------ daily pipeline */

export type DailySettings = {
  enabled: boolean;
  run_hour: number;
  timezone: string;
  quiet_start: number | null;
  quiet_end: number | null;
  max_interests: number;
  max_ideas: number;
  deadline_minutes: number;
  daily_run_budget: number;
  updated_at?: string | null;
  configured?: boolean;
  migrated?: boolean;
};
export type DailyVerdict = {
  interest_id: string;
  label: string;
  topic_id?: string | null;
  last_researched_at?: string | null;
  ideas?: number;
  rejected?: number;
  approved?: number;
  verdict: "research" | "reuse" | "skip" | string;
  reason: string;
  run_id?: string | null;
};
export type DailyRunSlot = {
  interest_id: string;
  label: string;
  run_id?: string | null;
  topic_id?: string | null;
  status: string;
  started_by_pipeline?: boolean;
  started_at?: string | null;
  ideas?: number;
  reason?: string | null;
};
export type DailyIdea = {
  idea_id: string;
  title: string;
  angle?: string | null;
  score?: number | null;
  verdict?: string | null;
  evidence?: number | null;
  why_now?: string | null;
  run_id?: string | null;
  interest_id?: string | null;
  interest?: string | null;
};
export type DailyAuditNote = {
  state?: string | null;
  job_id?: string | null;
  reused?: boolean;
  detail?: string | null;
  version?: number;
  model?: string | null;
  youtube?: string | null;
  note?: string | null;
};
export type DailyReport = {
  id: string;
  channel_id: string;
  channel_name?: string | null;
  trigger: "manual" | "scheduled" | string;
  report_date: string | null;
  state: "queued" | "running" | "waiting" | "done" | "partial" | "failed" | "cancelled" | string;
  stage: string | null;
  detail: string | null;
  error: string | null;
  job_id: string | null;
  cancel_requested: boolean;
  deadline_at: string | null;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  progress: { audit: DailyAuditNote | null; interests: DailyVerdict[]; runs: DailyRunSlot[] };
  report: {
    ideas?: DailyIdea[];
    dropped?: { idea_id?: string | null; title?: string | null; reason?: string | null }[];
    interests?: DailyVerdict[];
    runs?: DailyRunSlot[];
    context?: DailyAuditNote | null;
    notes?: string[];
    limits?: Record<string, number>;
    elapsed_seconds?: number;
    generated_at?: string;
  };
  /** Set by daily/run when a pipeline was already active. */
  already_running?: boolean;
};
export type DailyStatus = {
  settings: DailySettings;
  reports: DailyReport[];
  active: DailyReport | null;
  schedule: { due: boolean; reason: string; local_time: string };
  limits: { max_manual_per_day: number; queue_limit: number; parallel: number };
};
export const DAILY_ACTIVE = new Set(["queued", "running", "waiting"]);

/* ------------------------------------------------------------ channel memory */

export type MemoryKind = "finding" | "rejected_idea" | "feedback" | "outcome";
export type MemoryRecord = {
  subject: string | null;
  detail: Record<string, unknown>;
  provenance: string | null;
  source_type: string | null;
  source_id: string | null;
  observed_at: string | null;
  line?: string;
};
export type ChannelMemory = {
  migrated: boolean;
  summary: { counts: Record<string, number>; latest: Record<string, MemoryRecord[]>; window_days: number };
  slice: { task: string; text: string | null; items: MemoryRecord[] };
};

/* ------------------------------------------------------- remembered batches */

/**
 * A batch has no row of its own on the server: it is the response of one
 * `research/batch` call (the exact run ids it started or reused). The browser
 * keeps the last few for a day so the channel page and the activity rail can
 * show the batch as a parent with its child runs.
 */
export type StoredBatch = {
  id: string;
  channel_id: string;
  channel_name: string | null;
  at: string;
  again: boolean;
  scope: "selected" | "all";
  runs: BatchRun[];
};
const BATCH_KEY = "clipdesk.batches";
const BATCH_TTL_MS = 24 * 3600 * 1000;

export function storedBatches(channelId?: string): StoredBatch[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = JSON.parse(localStorage.getItem(BATCH_KEY) || "[]") as StoredBatch[];
    const now = Date.now();
    return raw
      .filter((b) => b && Array.isArray(b.runs) && now - Date.parse(b.at) < BATCH_TTL_MS)
      .filter((b) => !channelId || b.channel_id === channelId);
  } catch {
    return [];
  }
}

export function rememberBatch(b: Omit<StoredBatch, "id" | "at">): StoredBatch {
  const entry: StoredBatch = { ...b, id: `b${Date.now().toString(36)}`, at: new Date().toISOString() };
  try {
    const kept = [entry, ...storedBatches()].slice(0, 6);
    localStorage.setItem(BATCH_KEY, JSON.stringify(kept));
    window.dispatchEvent(new Event("clipdesk:batches"));
  } catch {
    /* storage unavailable: the batch is shown on this page only */
  }
  return entry;
}

/** Tell the activity rail that a pipeline, audit or run changed here: it re-reads now. */
export function pingPipelines() {
  if (typeof window !== "undefined") window.dispatchEvent(new Event("clipdesk:pipelines"));
}

export function forgetBatch(id: string) {
  try {
    localStorage.setItem(BATCH_KEY, JSON.stringify(storedBatches().filter((b) => b.id !== id)));
    window.dispatchEvent(new Event("clipdesk:batches"));
  } catch {
    /* ignore */
  }
}

export type DirectionSignal = { kind: string; text: string; ref?: string; at?: string };

/** One research direction: a channel interest with its evidence card. */
export type Direction = {
  id: string;
  label: string;
  status: "active" | "paused";
  favorite: boolean;
  last_researched_at: string | null;
  opportunity: string;
  fit: string;
  audience_problem: string;
  signals: DirectionSignal[];
  research_questions: string[];
  formats: string[];
  feasibility: string;
  confidence: "low" | "medium" | "high";
  effort: string;
  rank: number;
  strategy_version: number | null;
};

export type DirectionsView = {
  directions: Direction[];
  count: number;
  target: number;
  strategy_version: number | null;
  insufficient: string | null;
};

/** One real video a run found, with the public metadata YouTube returned. */
export type DiscoveredVideo = {
  video_id: string;
  url: string;
  title: string;
  summary: string | null;
  channel_title: string | null;
  channel_id: string | null;
  thumbnail: string | null;
  published_at: string | null;
  duration_seconds: number | null;
  view_count: number | null;
  like_count: number | null;
  comment_count: number | null;
  format: string | null;
  families: string[];
  retrieved_at: string | null;
  topic_name: string;
  topic_id: string;
};

export type DiscoveryView = {
  videos: DiscoveredVideo[];
  channels: {
    channel_id: string | null;
    channel_title: string | null;
    videos: number;
    families: string[];
    latest: string | null;
  }[];
  count: number;
};

export const channelApi = {
  list: () => get<{ items: ChannelFull[]; oauth_configured?: boolean }>("/me/channels"),
  resolve: (ref: string) => post<ResolveResult>("/me/channels/resolve", { ref }),
  create: (body: {
    ref?: string;
    display_name?: string;
    persona?: Record<string, unknown>;
    strategy?: Record<string, unknown>;
    category?: string;
    niches?: string[];
    allow_draft?: boolean;
  }) =>
    // `channel_ref` is the pre-sprint field name; sent alongside `ref` so the
    // call works against either handler.
    post<ChannelFull>("/me/channels", { ...body, channel_ref: body.ref, platform: "youtube" }),
  refresh: (id: string) => post<ChannelFull>(`/me/channels/${id}/refresh`),

  categories: () => get<{ categories: Category[] }>("/onboarding/categories"),
  niches: (body: {
    category: string;
    categories?: string[];
    selected?: string[];
    horizon?: Horizon;
    context?: string;
    answers?: Answers;
    followups?: Question[];
    channel_public?: ResolvedChannel | null;
  }) => post<NichesResult>("/onboarding/niches", body),
  /** `ai: true` also asks for the optional AI follow-ups (once per selection). */
  questions: (body: Selection & { ai?: boolean }) => post<QuestionsResult>("/onboarding/questions", body),
  draft: () => get<OnboardingDraft>("/onboarding/draft"),
  saveDraft: (state: unknown) => request<{ ok: boolean }>("PUT", "/onboarding/draft", { state }),
  clearDraft: () => del<{ ok: boolean }>("/onboarding/draft"),
  scenarios: (body: Selection & { exclude?: string[]; count?: number }) =>
    post<ScenariosResult>("/onboarding/scenarios", body),
  persona: (body: Selection & { scenarios: Scenario[]; channel_public?: ResolvedChannel | null; channel_name?: string }) =>
    post<PersonaResult>("/onboarding/persona", body),
  job: <T,>(jobId: string) => get<OnboardingJob<T>>(`/onboarding/jobs/${jobId}`),

  creativeBrief: (id: string) => get<CreativeBrief>(`/me/channels/${id}/creative-brief`),
  decideCreative: (id: string, body: { field: string; action: "approve" | "edit" | "reject"; value?: unknown }) =>
    post<CreativeBrief>(`/me/channels/${id}/creative-brief`, body),
  personas: (id: string) => get<ChannelPersonasView>(`/me/channels/${id}/personas`),
  createPersona: (
    id: string,
    body: {
      name: string;
      copy_active?: boolean;
      persona?: Record<string, unknown>;
      strategy?: Record<string, unknown>;
    },
  ) => post<ChannelPersona>(`/me/channels/${id}/personas`, body),
  updatePersona: (
    id: string,
    personaId: string,
    body: Partial<Pick<ChannelPersona, "name" | "persona" | "strategy">>,
  ) => patch<ChannelPersona>(`/me/channels/${id}/personas/${personaId}`, body),
  activatePersona: (id: string, personaId: string) =>
    post<ChannelPersona>(`/me/channels/${id}/personas/${personaId}/activate`),
  context: (id: string) => get<ChannelContextResult>(`/me/channels/${id}/context`),
  refreshContext: (id: string) => post<{ audit: ContextAudit }>(`/me/channels/${id}/context/refresh`),
  editContext: (id: string, fields: Record<string, string | string[] | null>) =>
    request<ChannelContextResult>("PUT", `/me/channels/${id}/context`, { fields }),

  /** The six research directions from the approved strategy (api/app/directions.py). */
  directions: (id: string) => get<DirectionsView>(`/me/channels/${id}/directions`),
  refreshDirections: (id: string) => post<DirectionsView>(`/me/channels/${id}/directions/refresh`),
  favoriteDirection: (id: string, iid: string, favorite: boolean) =>
    post<{ id: string; favorite: boolean }>(`/me/channels/${id}/directions/${iid}/favorite`, { favorite }),
  interests: (id: string) => get<{ items: Interest[] }>(`/me/channels/${id}/interests`),
  addInterests: (id: string, items: { label: string; question?: string; source?: string }[]) =>
    post<{ items: Interest[] }>(
      `/me/channels/${id}/interests`,
      items.length === 1 ? items[0] : { items },
    ),
  patchInterest: (
    id: string,
    iid: string,
    body: Partial<Pick<Interest, "label" | "question" | "priority" | "status">>,
  ) => patch<unknown>(`/me/channels/${id}/interests/${iid}`, body),
  deleteInterest: (id: string, iid: string) => del<unknown>(`/me/channels/${id}/interests/${iid}`),
  trendingInterests: (id: string) =>
    post<TrendingResult>(`/me/channels/${id}/interests/trending`),
  suggestInterests: (id: string) =>
    post<{ source?: string; job_id: string | null; items: SuggestedInterest[] }>(
      `/me/channels/${id}/interests/suggest`,
    ),

  research: (
    id: string,
    body: { interest_id?: string; mode?: "quick" | "daily" | "deep"; more?: boolean; feedback?: Feedback[]; note?: string } = {},
    // `daily` is the mode that saves ideas with scripts; `quick` saves none.
  ) => post<ResearchStart>(`/me/channels/${id}/research`, { mode: "daily", ...body }),
  retryScript: (ideaId: string) => post<unknown>(`/ideas/${ideaId}/regenerate`),
  runs: (id: string) => get<{ runs: ChannelRun[] }>(`/me/channels/${id}/research`),
  cancelRun: (runId: string) => post<{ ok: boolean; status: string }>(`/me/research-runs/${runId}/cancel`),
  /** Safe-checkpoint pause: the current stage finishes first. */
  pauseRun: (runId: string) => post<{ ok: boolean; status: string }>(`/me/research-runs/${runId}/pause`),
  /** Continue a paused / failed / interrupted / cancelled run from its last checkpoint. */
  resumeRun: (runId: string) =>
    post<{ run_id: string; job_id?: string; status: string; duplicate?: boolean }>(`/me/research-runs/${runId}/resume`),
  /** Live guidance applied at the run's next safe checkpoint. */
  instructRun: (runId: string, text: string) =>
    // `ok: false` (with the run's status) when the run already ended (D10).
    post<{ ok?: boolean; status?: string; id?: string; text?: string; created_at?: string }>(`/me/research-runs/${runId}/instructions`, { text }),
  /** "Research selected" / "Research all" / "Research again". */
  researchBatch: (
    id: string,
    body: { interest_ids?: string[]; all?: boolean; again?: boolean; mode?: "quick" | "daily" | "deep" },
  ) => post<BatchResult>(`/me/channels/${id}/research/batch`, { mode: "daily", ...body }),

  /** Real videos and channels this channel's research has discovered. */
  discovery: (id: string, topicId?: string | null) =>
    get<DiscoveryView>(
      `/me/channels/${id}/discovery?limit=200${topicId ? `&topic_id=${encodeURIComponent(topicId)}` : ""}`,
    ),
  daily: (id: string) => get<DailyStatus>(`/me/channels/${id}/daily`),
  saveDaily: (id: string, settings: Partial<DailySettings>) =>
    request<DailyStatus>("PUT", `/me/channels/${id}/daily/settings`, settings),
  /** "Discover today's best ideas": run the daily pipeline now. */
  runDaily: (id: string) => post<{ report: DailyReport; waiting_for_worker?: boolean }>(`/me/channels/${id}/daily/run`),
  dailyReport: (id: string, reportId: string) =>
    get<{ report: DailyReport }>(`/me/channels/${id}/daily/reports/${reportId}`),
  cancelDaily: (id: string, reportId: string) =>
    post<{ report: { ok?: boolean; state?: string } & Record<string, unknown> }>(
      `/me/channels/${id}/daily/reports/${reportId}/cancel`,
    ),
  cancelContext: (id: string) =>
    post<{ audit: ContextAudit & { ok?: boolean; stopping?: boolean } }>(`/me/channels/${id}/context/cancel`),
  memory: (id: string, task: "audit" | "ideation" | "topic" | "selection" = "audit", topic?: string) =>
    get<ChannelMemory>(
      `/me/channels/${id}/memory?task=${task}${topic ? `&topic=${encodeURIComponent(topic)}` : ""}`,
    ),

  feed: (channelId: string, filter: IdeaFilter, before?: string | null) =>
    get<{ items: IdeaSummary[]; next_before: string | null }>(
      `/ideas/feed?channel_id=${encodeURIComponent(channelId)}&filter=${filter}&limit=20${
        before ? `&before=${encodeURIComponent(before)}` : ""
      }`,
    ),
  seen: (ideaId: string) => post<{ ok: boolean }>(`/ideas/${ideaId}/seen`),
};

/** Poll an onboarding AI job until it settles. Resolves null on failure/timeout. */
export async function pollJob<T>(
  jobId: string,
  opts: { signal?: { cancelled: boolean }; onStatus?: (s: OnboardingJob<T>["status"]) => void; maxMs?: number } = {},
): Promise<{ result: T | null; error: string | null; model: string | null }> {
  const deadline = Date.now() + (opts.maxMs ?? 300_000);
  let model: string | null = null;
  while (Date.now() < deadline) {
    if (opts.signal?.cancelled) return { result: null, error: null, model };
    try {
      const job = await channelApi.job<T>(jobId);
      model = job.model ?? model;
      opts.onStatus?.(job.status);
      // `model` is what the worker reported it actually ran.
      if (job.status === "done") return { result: job.result, error: null, model };
      if (job.status === "failed") return { result: null, error: job.error || "The AI job failed.", model };
    } catch (e) {
      return { result: null, error: errorText(e, "Could not check the AI job"), model };
    }
    await new Promise((r) => setTimeout(r, 2500));
  }
  return { result: null, error: "The AI job is still running; keeping the curated starting points.", model };
}

/* ------------------------------------------------------------------ helpers */

export function ago(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return null;
  const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 90) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}

export function compact(n: number | null | undefined): string | null {
  if (n == null) return null;
  return new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(n);
}

export function connectionOf(c: ChannelFull): "planned" | "public_reference" | "oauth" {
  if (c.connection_type) return c.connection_type;
  if (c.verified_ownership) return "oauth";
  return c.connection_method === "public_reference" ? "public_reference" : "planned";
}

export const CONNECTION_LABEL = {
  planned: "Planned in Clipdesk",
  public_reference: "Public channel · ownership not verified",
  oauth: "Connected · verified",
} as const;
