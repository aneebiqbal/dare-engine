// Channel profile questionnaire, strategy proposals and health (Agent D).
// Server: api/app/channel_profile.py via the routes in api/app/creators.py.
// Browser-only: every caller is a client component going through the /api proxy.
import { ApiError } from "./api";

function csrfToken(): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(/(?:^|;\s*)clipdesk_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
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

/* ------------------------------------------------------------ questionnaire */

export type ProfileOption = { id: string; label: string; from?: string };
export type ProfileQuestion = {
  id: string;
  prompt: string;
  hint: string | null;
  multi: boolean;
  options: ProfileOption[];
  allow_custom: boolean;
  required: boolean;
  /** core | followup | creative | model */
  group: string;
  /** Why an adaptive question was asked, in the creator's terms. */
  why: string | null;
  source: "bank" | "model_inference";
};
export type FollowupState = {
  state: "not_requested" | "queued" | "running" | "done" | "failed" | "limited" | "no_device" | "device_offline" | "not_configured" | string;
  detail?: string | null;
  job_id?: string;
  model?: string | null;
};
export type Questionnaire = {
  questions: ProfileQuestion[];
  answers: Record<string, string[]>;
  skipped: string[];
  progress: { answered: number; total: number; estimated_seconds_left: number; missing_required: string[]; ready: boolean };
  complete: boolean;
  completed_at: string | null;
  updated_at: string | null;
  revision: number;
  followups: FollowupState;
  migrated: boolean;
};

/* ----------------------------------------------------------------- strategy */

export type Uncertainty = "low" | "medium" | "high";
export type Basis = { kind: string; text: string; ref?: string; at?: string };
export type StrategyItem = {
  label: string;
  detail?: string;
  basis: Basis[];
  uncertainty: Uncertainty;
  provenance: string;
  role?: string;
  feasible?: boolean;
  question?: string | null;
  pillar?: string;
  topic?: string;
  interest_id?: string;
};
export type StrategySection = {
  key: string;
  label: string;
  kind: "text" | "items";
  value: string | null;
  items: StrategyItem[];
  basis: Basis[];
  uncertainty: Uncertainty;
  provenance: string;
  edited: boolean;
  alternative?: string | null;
};
export type StrategyDoc = {
  schema: number;
  generated_at: string;
  sections: Record<string, StrategySection>;
  notes: { kind: string; text: string; basis: Basis[]; interest_ids?: string[] }[];
  unavailable: { what: string; reason: string }[];
  inputs_summary?: Record<string, number | string | null>;
  model?: { used: boolean; status?: string | null; detail?: string | null };
};
export type StrategyChange = {
  key: string;
  label: string;
  change: "added" | "removed" | "changed";
  before?: string | null;
  after?: string | null;
  added?: string[];
  removed?: string[];
  before_count?: number;
  after_count?: number;
};
export type Proposal = {
  id: string;
  version: number;
  status: "draft" | "approved" | "superseded" | "discarded";
  source: "intelligence" | "creator_edit";
  strategy: StrategyDoc;
  diff: { changes?: StrategyChange[]; changed_sections?: string[]; first?: boolean };
  base_version: number | null;
  created_at: string | null;
  updated_at: string | null;
  approved_at: string | null;
};
export type StrategyAudit = {
  state: string;
  stage?: string | null;
  trigger?: string;
  error?: string | null;
  limited?: boolean;
  already_running?: boolean;
  detail?: string | null;
  model?: string | null;
  deadline_at?: string;
  cancel_requested?: boolean;
  finished_at?: string | null;
  strategy?: { wanted?: boolean; stored?: boolean; reason?: string; version?: number; changes?: number; delta?: Record<string, number | boolean> };
};
export type StrategyView = {
  approved: Proposal | null;
  draft: Proposal | null;
  history: { version: number; status: string; source: string; created_at: string | null; approved_at: string | null; changes: number }[];
  audit: StrategyAudit;
  profile: { complete: boolean; answered: number; completed_at: string | null };
  sections: { key: string; label: string; kind: "text" | "items" }[];
  migrated: boolean;
};

/* ------------------------------------------------------------------- health */

export type HealthAction =
  | { kind: "open_questionnaire" | "open_strategy" | "review_draft" | "generate_strategy" | "open_ideas" | "open_production" | "open_topics" | "research_all"; label: string }
  | { kind: "add_topic"; label: string; topic: string }
  | { kind: "research_topic"; label: string; interest_id: string }
  | { kind: "pause_topics"; label: string; interest_ids: string[] };
export type HealthRecommendation = {
  id: string;
  priority: number;
  title: string;
  detail: string;
  basis?: string | null;
  action: HealthAction;
};
export type ChannelHealth = {
  generated_at: string;
  strategy: {
    state: "none" | "draft_only" | "approved" | "approved_with_draft";
    questionnaire: { answered: number; total: number; complete: boolean; completed_at: string | null };
    sections_filled: number;
    sections_total: number;
    missing_sections: string[];
    approved_version: number | null;
    approved_age_days: number | null;
    draft_version: number | null;
    draft_changes: number;
  };
  research: {
    last_finished_at: string | null;
    age_days: number | null;
    freshness: "never" | "fresh" | "aging" | "stale";
    runs_finished: number;
    topics_active: number;
    topics_never_researched: { id: string; label: string }[];
    topics_stale: { id: string; label: string; age_days: number | null }[];
  };
  coverage: {
    pillars: { label: string; ideas: number; topics: number; researched: boolean }[];
    uncovered: string[];
    open_questions: { id: string; text: string; retrieved_at: string | null }[];
    open_questions_total: number;
  };
  pipeline: {
    stages: { id: string; label: string; detail: string; count: number; oldest_days: number | null; stuck: number; examples: { id: string; title: string }[] }[];
    bottleneck: string | null;
    published: number;
    total_ideas: number;
  };
  audience: {
    signals: number;
    newest_at: string | null;
    oldest_at: string | null;
    newest_age_days: number | null;
    oldest_age_days: number | null;
    by_classification: Record<string, number>;
    evidence_items: number;
    evidence_newest_at: string | null;
    evidence_age_days: number | null;
  };
  recommendations: HealthRecommendation[];
};

export const profileApi = {
  questionnaire: (id: string) => send<Questionnaire>("GET", `/me/channels/${id}/profile`),
  /** An empty list clears an answer; values that are not option ids are the creator's own words. */
  answer: (id: string, answers: Record<string, string[]>, skip?: string[]) =>
    send<Questionnaire>("PUT", `/me/channels/${id}/profile`, { answers, skip: skip ?? [] }),
  followups: (id: string) => send<Questionnaire>("POST", `/me/channels/${id}/profile/followups`, {}),
  complete: (id: string) =>
    send<{ profile: Questionnaire; audit: StrategyAudit }>("POST", `/me/channels/${id}/profile/complete`, {}),

  strategy: (id: string) => send<StrategyView>("GET", `/me/channels/${id}/strategy`),
  generate: (id: string) => send<{ audit: StrategyAudit }>("POST", `/me/channels/${id}/strategy/generate`, {}),
  editSection: (id: string, key: string, value: string | (string | { label: string; detail?: string })[]) =>
    send<StrategyView>("PUT", `/me/channels/${id}/strategy/sections/${key}`, { value }),
  approve: (id: string, proposalId?: string) =>
    send<StrategyView>("POST", `/me/channels/${id}/strategy/approve`, { proposal_id: proposalId }),
  discard: (id: string, proposalId?: string) =>
    send<StrategyView>("POST", `/me/channels/${id}/strategy/discard`, { proposal_id: proposalId }),
  /** The strategy job is the channel audit: this is the same cancel. */
  cancel: (id: string) => send<{ audit: StrategyAudit & { ok?: boolean } }>("POST", `/me/channels/${id}/context/cancel`, {}),

  health: (id: string) => send<ChannelHealth>("GET", `/me/channels/${id}/health`),
  pauseTopics: (id: string, interestIds: string[]) =>
    send<{ paused: number }>("POST", `/me/channels/${id}/health/pause-topics`, { interest_ids: interestIds }),
};

export const ACTIVE_AUDIT = new Set(["queued", "running", "waiting"]);
