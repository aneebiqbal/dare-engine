// Creator persona, competitor intelligence and the channel Creative Playbook (round 4, agent B).
// Server: api/app/persona.py, competitor_intel.py, playbook.py via api/app/persona_routes.py.
// Browser-only: every caller is a client component going through the /api proxy.
import { ApiError } from "@/lib/api";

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

/* ------------------------------------------------------------------ persona */

export type FieldStatus = "confirmed" | "inferred" | "approved" | "edited" | "rejected" | "unknown";
export type Evidence = { kind: string; text: string; ref?: string };
export type PersonaField = {
  key: string;
  group: string;
  label: string;
  kind: "text" | "list";
  present: boolean;
  /** Confirmed, approved or edited: the creator's word, binding for ideas. */
  binding: boolean;
  read_only: boolean;
  status: FieldStatus;
  value: string | string[] | null;
  /** 0-1, inferred fields only. */
  confidence?: number | null;
  source?: string;
  evidence: Evidence[];
  per_item?: Record<string, Evidence[]>;
  alternatives?: { value: string; source: string; evidence: Evidence[] }[];
  suggestion?: { value: string | string[]; source?: string; evidence?: Evidence[]; confidence?: number | null };
  rejected_values?: (string | string[])[];
  previous_value?: string | string[] | null;
};
export type PersonaOption = { id: string; label: string };
export type PersonaQuestion = {
  id: string;
  field?: string | null;
  prompt: string;
  hint: string | null;
  multi: boolean;
  options: PersonaOption[];
  allow_custom: boolean;
  why: string | null;
  /** What is already known and therefore not offered again. */
  known: string | null;
  source: "persona_bank" | "model_inference";
};
export type InferenceState = {
  state: "not_requested" | "queued" | "running" | "done" | "failed" | "limited" | "no_device" | "device_offline" | "not_configured" | string;
  detail?: string | null;
  model?: string | null;
  kept?: number;
  asked_at?: string;
};
export type PersonaHistoryItem = {
  version: number;
  at: string;
  by: "creator" | "system";
  change: { action?: string; fields?: string[]; before?: unknown; after?: unknown; to?: number; before_status?: string; after_status?: string };
};
export type PersonaView = {
  migrated: boolean;
  version: number | null;
  fields: PersonaField[];
  groups: string[];
  counts?: Record<string, number>;
  interview: {
    questions: PersonaQuestion[];
    remaining: number;
    asked: number;
    quick_start_done: boolean;
    known: { what: string; from: string; value: string }[];
    inference: InferenceState;
  };
  history: PersonaHistoryItem[];
  brief_bytes?: number;
};
export type FieldAction = "approve" | "edit" | "reject" | "restore" | "accept_suggestion";

/* -------------------------------------------------------------- competitors */

export type VideoRef = { id: string; title: string; url: string; views: number | null; published_at?: string; relative?: number };
export type Claim = { claim: string; count: number; of: number; evidence: VideoRef[]; [k: string]: unknown };
export type EditorialProfile = {
  sampled_videos: number;
  exploratory?: boolean;
  unavailable?: string;
  caveats: string[];
  claims: Partial<Record<
    "topic_selection" | "premise_patterns" | "humor" | "formats" | "title_patterns" | "hooks" | "thumbnail_composition" | "production_complexity",
    Claim[]
  >>;
  cadence_days?: number;
  overlap_with_you?: string[];
  performance_context?: { note: string; sampled: number; above_median?: VideoRef[]; ordinary?: VideoRef[]; below_median?: VideoRef[] };
  principles?: { principle: string; from: string; evidence: VideoRef[] }[];
};
export type CompetitorProfile = {
  id: string;
  external_id: string;
  display_name: string | null;
  source_url: string | null;
  niche: string | null;
  origin: "youtube_api" | "fixture" | "creator_added";
  status: string;
  fetched_at: string | null;
  discovered_by: { queries?: string[]; lens?: string; subscriber_count?: number | null; description?: string };
  profile: EditorialProfile;
};
export type CompetitorView = {
  profiles: CompetitorProfile[];
  caveats: string[];
  origins: string[];
  limits: { max_searches: number; max_creators: number; unit_cap: number };
};
export type DiscoverResult = {
  status: string;
  origin: string;
  detail?: string | null;
  units: number;
  calls: number;
  steps: { step: string; status: string; detail?: string; q?: string; items?: number }[];
  queries: { q: string; lens: string; subject: string }[];
  profiles: CompetitorProfile[];
};

/* ----------------------------------------------------------------- playbook */

export type SignatureFormat = {
  id: string;
  name: string;
  archetype: string;
  mechanism: string;
  example_shape: string;
  effort: "quick" | "moderate" | "heavy";
  within_preferred_effort: boolean;
  why: Evidence[];
  learned_from: { principle: string; creator: string | null; origin: string | null; evidence: string[] }[];
  originality: string;
};
export type ChannelPlaybook = {
  version?: number;
  persona_version: number | null;
  identity: string | null;
  signature_formats: SignatureFormat[];
  creative_mechanisms: { name: string; how: string }[];
  storytelling: { pattern: string; basis: string }[];
  presentation: { pattern: string; basis: string; evidence?: string[] }[];
  learned_principles: { principle: string; creator: string | null; origin: string | null; from: string | null }[];
  exploratory: boolean;
  notes: string[];
};

const base = (channelId: string) => `/me/channels/${encodeURIComponent(channelId)}`;

export const personaApi = {
  get: (channelId: string) => send<PersonaView>("GET", `${base(channelId)}/persona`),
  answer: (channelId: string, answers: Record<string, string[]>, skip: string[] = []) =>
    send<PersonaView>("POST", `${base(channelId)}/persona/answers`, { answers, skip }),
  decide: (channelId: string, key: string, action: FieldAction, value?: string | string[]) =>
    send<PersonaView>("POST", `${base(channelId)}/persona/fields/${encodeURIComponent(key)}`, { action, value }),
  revert: (channelId: string, version: number) =>
    send<PersonaView>("POST", `${base(channelId)}/persona/revert`, { version }),
  infer: (channelId: string) => send<PersonaView>("POST", `${base(channelId)}/persona/infer`, {}),
  brief: (channelId: string) => send<Record<string, unknown>>("GET", `${base(channelId)}/persona/brief`),
  competitors: (channelId: string) => send<CompetitorView>("GET", `${base(channelId)}/competitors`),
  discover: (channelId: string, mode: "live" | "fixture") =>
    send<DiscoverResult>("POST", `${base(channelId)}/competitors/discover`, { mode }),
  dismiss: (channelId: string, profileId: string, restore = false) =>
    send<{ profiles: CompetitorProfile[] }>("POST", `${base(channelId)}/competitors/${encodeURIComponent(profileId)}/dismiss`, { restore }),
  playbook: (channelId: string) => send<ChannelPlaybook>("GET", `${base(channelId)}/playbook`),
};

export function errorMessage(e: unknown, fallback: string): string {
  if (e instanceof ApiError) return e.message || fallback;
  return e instanceof Error && e.message ? e.message : fallback;
}
