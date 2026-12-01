// Channel onboarding, interests and research client (sprint contract A4/A5/A6).
// Browser-only: every caller is a client component going through the /api proxy.
import { ApiError, type Channel } from "./api";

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
};
export type NichesResult = {
  source: "ai" | "curated";
  model: string | null;
  job_id: string | null;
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
export type ScenariosResult = {
  source: "ai" | "curated";
  model: string | null;
  job_id: string | null;
  scenarios: Scenario[];
};

export type Provenance =
  | "USER_SELECTED"
  | "USER_SUPPLIED"
  | "AI_SUGGESTED"
  | "PUBLIC_CHANNEL_OBSERVED";
export type PersonaField = { value: unknown; provenance: Provenance | null };
export type SuggestedInterest = { label: string; question?: string | null };
export type PersonaResult = {
  persona: Record<string, unknown>;
  strategy: Record<string, unknown>;
  suggested_interests?: SuggestedInterest[];
  source?: "ai" | "curated";
  model?: string | null;
  job_id?: string | null;
};

export type OnboardingJob<T = unknown> = {
  status: "queued" | "running" | "waiting_for_worker" | "done" | "failed";
  result: T | null;
  error: string | null;
};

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

export type SourceFailure = { source?: string; reason?: string; error?: string } | string;
export type ChannelRun = {
  id: string;
  status: string;
  stage: string | null;
  detail?: string | null;
  mode?: string;
  error?: string | null;
  counters?: Record<string, number>;
  source_counts?: Record<string, number>;
  ideas_count?: number;
  created_at: string | null;
  finished_at?: string | null;
  interest_label?: string | null;
  source_plan?: { source: string; reason?: string | null }[];
  failures?: SourceFailure[] | Record<string, string> | null;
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
};

type Selection = { category: string; niches: string[]; answers: Answers };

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
  niches: (body: { category: string; selected?: string[]; horizon?: Horizon; context?: string }) =>
    post<NichesResult>("/onboarding/niches", body),
  questions: (body: Selection) =>
    post<{ questions: Question[]; done?: boolean }>("/onboarding/questions", body),
  scenarios: (body: Selection & { exclude?: string[]; count?: number }) =>
    post<ScenariosResult>("/onboarding/scenarios", body),
  persona: (body: Selection & { scenarios: Scenario[]; channel_public?: ResolvedChannel | null }) =>
    post<PersonaResult>("/onboarding/persona", body),
  job: <T,>(jobId: string) => get<OnboardingJob<T>>(`/onboarding/jobs/${jobId}`),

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
  suggestInterests: (id: string) =>
    post<{ source?: string; job_id: string | null; items: SuggestedInterest[] }>(
      `/me/channels/${id}/interests/suggest`,
    ),

  research: (
    id: string,
    body: { interest_id?: string; mode?: "quick" | "daily" | "deep"; more?: boolean; feedback?: Feedback[]; note?: string } = {},
  ) => post<ResearchStart>(`/me/channels/${id}/research`, body),
  runs: (id: string) => get<{ runs: ChannelRun[] }>(`/me/channels/${id}/research`),
  cancelRun: (runId: string) => post<{ ok: boolean; status: string }>(`/me/research-runs/${runId}/cancel`),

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
): Promise<{ result: T | null; error: string | null }> {
  const deadline = Date.now() + (opts.maxMs ?? 180_000);
  while (Date.now() < deadline) {
    if (opts.signal?.cancelled) return { result: null, error: null };
    try {
      const job = await channelApi.job<T>(jobId);
      opts.onStatus?.(job.status);
      if (job.status === "done") return { result: job.result, error: null };
      if (job.status === "failed") return { result: null, error: job.error || "The AI job failed." };
    } catch (e) {
      return { result: null, error: errorText(e, "Could not check the AI job") };
    }
    await new Promise((r) => setTimeout(r, 2500));
  }
  return { result: null, error: "The AI job is still running; keeping the starting points." };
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
