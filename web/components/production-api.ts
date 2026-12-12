/**
 * Client for the production endpoints in api/app/production.py: the recording
 * plan + checklist, valid board moves, bulk actions, the export package and the
 * creator's outcome reviews. Same-origin through the web app's /api proxy.
 */
import { ApiError } from "@/lib/api";
import type { BoardCard, BoardLaneId, ProductionBoard } from "@/lib/research-api";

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

/* ----------------------------------------------------------------- types */

export type PlanItem = { key: string; text: string; done: boolean; kind?: string; scene?: number | null };

export type LineAlternative = {
  exact: string;
  simpler: string;
  points: string;
  improv: string;
  none: string;
  default: string;
  language: string;
  translated: string | null;
};

export type PlanScene = {
  key: string;
  index: number;
  beat: string;
  narration: string;
  visual: string;
  duration_seconds: number;
  start_seconds: number;
  words: number;
  shots: PlanItem[];
  shorts: string[];
  recorded: boolean;
  role: string;
  purpose: string;
  show: string;
  action: string;
  camera: string;
  on_screen: string;
  broll: string;
  editing: string;
  sound: string;
  transition: string;
  alternatives?: { lines: LineAlternative[]; default_language: string };
};

export type RecordingPlan = {
  idea_id: string;
  title: string | null;
  language: string | null;
  platform: string | null;
  status: string | null;
  production_status: string;
  script_version: number | null;
  /** Canonical script state (none | generating | ready | failed), derived from
   *  the stored body. Never inferred from `script_version`. */
  script_state?: string;
  script_complete?: boolean;
  script_error?: string | null;
  /** The device job writing the script, present only while it is generating. */
  script_job_id?: string | null;
  /** The durable script_write mission; its id is the continuous session key. */
  script_parent_id?: string | null;
  /** Sections already persisted across a park or a failed attempt. */
  script_progress?: { outline?: unknown; beats?: unknown } | null;
  channel_name?: string | null;
  hook: string;
  payoff: string;
  experiment_status: string;
  planned_seconds: number;
  scenes: PlanScene[];
  shots: PlanItem[];
  broll: PlanItem[];
  demo: PlanItem[];
  prep: PlanItem[];
  setup: PlanItem[];
  sections: { id: string; label: string; items: PlanItem[] }[];
  gates: { id: string; label: string; ok: boolean; detail: string | null }[];
  progress: { done: number; total: number; scenes_recorded: number; scenes_total: number };
  preferences?: Record<string, unknown>;
  approaches?: { id: string; label: string; works: boolean; tradeoff: string }[];
  recording_profile?: { approach?: string; face_camera?: string; practice?: boolean };
  simple_edit?: {
    clip: number;
    source: string;
    duration_seconds: number;
    keep: string;
    spoken_line: string;
    visual_action: string;
    essential_cut: string;
    caption: string;
  }[];
  assembly?: AssemblyPlan;
};

export type AssemblyClip = {
  clip: number;
  source: string;
  duration_seconds: number;
  keep: string;
  spoken_line: string;
  visual_action: string;
  essential_cut: string;
  caption: string;
};

export type AssemblyPlan = {
  clips: AssemblyClip[];
  assembly_order: number[];
  instructions: string[];
  draft: { available: boolean; reason: string; engine: string | null };
};

export type MoveVerdict = {
  allowed: boolean;
  reason: string;
  label: string | null;
  kind: "rewrite" | "status" | "review" | null;
};

export type BulkAction = "start_production" | "write_script";

/** The board card plus the server's drop/bulk verdicts (production.annotate_moves). */
export type MovableCard = BoardCard & {
  moves?: Partial<Record<BoardLaneId, MoveVerdict>>;
  bulk?: Partial<Record<BulkAction, string | null>>;
  scenes?: { total: number; recorded: number };
};

export type BulkResult = { id: string; ok: boolean; reason?: string; project_id?: string; duplicate?: boolean };

export type Publication = {
  id: string;
  platform: string;
  url: string | null;
  published_at: string | null;
  version: number | null;
  created_at: string | null;
};

export type Outcome = {
  id: string;
  publication_id: string | null;
  platform: string;
  url: string | null;
  views: number | null;
  likes: number | null;
  comments: number | null;
  shares: number | null;
  subscribers_gained: number | null;
  avg_view_duration_seconds: number | null;
  ctr_percent: number | null;
  watch_time_hours: number | null;
  avg_percentage_viewed: number | null;
  notes: string | null;
  what_worked: string | null;
  what_to_change: string | null;
  measured_at: string | null;
  recorded_at: string;
  script_version: number | null;
  source: "creator_entered";
};

export type ExportPackage = {
  idea_id: string;
  script_version: number | null;
  approved: boolean;
  production_status: string;
  format: string | null;
  title: string | null;
  alternative_titles: string[];
  description: string;
  chapters: {
    items: { start_seconds: number; timecode: string; title: string; duration_seconds: number }[];
    text: string;
    valid: boolean;
    problems: string[];
    basis: string;
  };
  tags: string[];
  thumbnail_concepts: string[];
  shorts_candidates: { title: string | null; hook: string | null; from_beat: string | null; script: string | null }[];
  project: { id: string; stage: string; clips: { ready: number; total: number; reviewed: number }; recording_id: string | null } | null;
  claims: {
    total: number;
    by_status: Record<string, number>;
    open: { text: string; status: string; reason: string | null }[];
    readiness: string;
  };
  handoff: {
    cut_order: string[];
    important_moments: string[];
    visual_rhythm: string | null;
    captions: string | null;
    delivery: Record<string, string | null>;
  };
  requirements: Record<string, unknown>;
  publication_checklist: string[];
  disclosure_checklist: string[];
  ready_to_publish: boolean;
  publications: Publication[];
  outcomes: Outcome[];
  can_record_outcome: boolean;
};

/* ------------------------------------------------------------- endpoints */

export const productionApi = {
  plan: (ideaId: string) => request<RecordingPlan>("GET", `/production/ideas/${ideaId}/plan`),
  setChecklist: (ideaId: string, set: Record<string, boolean>) =>
    request<RecordingPlan>("POST", `/production/ideas/${ideaId}/checklist`, { set }),
  move: (ideaId: string, toLane: BoardLaneId) =>
    request<{ ok: boolean; moved: string; board: ProductionBoard }>("POST", "/production/move", {
      idea_id: ideaId,
      to_lane: toLane,
    }),
  bulk: (action: BulkAction, ideaIds: string[]) =>
    request<{ action: BulkAction; results: BulkResult[]; board: ProductionBoard }>("POST", "/production/bulk", {
      action,
      idea_ids: ideaIds,
    }),
  pkg: (ideaId: string) => request<ExportPackage>("GET", `/production/ideas/${ideaId}/package`),
  recordOutcome: (ideaId: string, fields: Record<string, unknown>) =>
    request<{ outcome: Outcome; outcomes: Outcome[] }>("POST", `/production/ideas/${ideaId}/outcome`, fields),
  recordPublication: (ideaId: string, fields: Record<string, unknown>) =>
    request<Record<string, unknown>>("POST", `/ideas/${ideaId}/publishing/record`, fields),
};

export function fmtTime(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}` : `${m}:${String(sec).padStart(2, "0")}`;
}
