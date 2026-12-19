/**
 * Client for the creator-execution endpoints (api/app/creator_execution.py):
 * the filmability verdict, the daily pick, speaking alternatives, the idea
 * shelf and the camera-optional approach. Same-origin through /api.
 */
import { ApiError } from "@/lib/api";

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

/** Multipart upload; the CSRF header is the only thing the API needs. */
async function upload<T>(path: string, blob: Blob, filename: string): Promise<T> {
  const form = new FormData();
  form.append("file", blob, filename);
  const csrf = csrfToken();
  const headers: Record<string, string> = {};
  if (csrf) headers["X-CSRF-Token"] = csrf;
  const res = await fetch(`/api${path}`, { method: "POST", headers, body: form, cache: "no-store" });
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

export type FilmFormatId =
  | "make_reveal"
  | "try_react"
  | "visual_explanation"
  | "challenge"
  | "comparison"
  | "transformation"
  | "mini_story"
  | "interactive_invention";

export type FilmFormat = { id: FilmFormatId; label: string };

export type FirstAction = { label: string; href: string | null; kind: string };

export type Filmability = {
  score: number;
  verdict: "film_today" | "film_this_week" | "future_project";
  film_today: boolean;
  beginner_friendly: boolean;
  hard_gates: { code: string; label: string }[];
  uncertainty: string[];
  format: FilmFormat;
  mechanism: { id: string; label: string } | null;
  prep_minutes: number;
  record_minutes: number;
  edit_minutes: number;
  total_minutes: number;
  face_camera: "required" | "optional" | "not_needed";
  first_action: FirstAction;
  approaches: { id: string; label: string; works: boolean; tradeoff: string }[];
  reasons: string[];
  plan: ActionPlan;
  preferences: Record<string, unknown>;
  /** Why a viewer would watch, from stored fields only. */
  why_interesting: string;
  /** What the viewer will actually see on screen. */
  viewer_sees: string;
  /** No hard gates and the preparation fits the creator's stated budget. */
  prep_ready: boolean;
  prep_notes: { tools: string[]; within_budget: boolean; budget_minutes: number };
  recording_approach: { id: string; label: string; tradeoff: string } | null;
};

export type ActionPlan = {
  objective: string;
  format: string;
  tools: string[];
  build_or_try: string;
  capture: string[];
  moments: { label: string; duration_seconds: number }[];
  lines: string[];
  outcome: string;
  branches: { if: string; say: string }[];
  implementation_prompt: string | null;
  first_action: FirstAction;
};

export type DailyPick = {
  id: string | null;
  title: string | null;
  channel_id?: string | null;
  score: number;
  verdict: string;
  film_today: boolean;
  beginner_friendly: boolean;
  format: FilmFormat;
  mechanism: { id: string; label: string } | null;
  prep_minutes: number;
  record_minutes: number;
  edit_minutes: number;
  total_minutes: number;
  face_camera: "required" | "optional" | "not_needed";
  first_action: FirstAction;
  hard_gates: { code: string; label: string }[];
  plan: ActionPlan;
  why_interesting?: string | null;
  viewer_sees?: string | null;
  prep_ready?: boolean;
  prep_notes?: { tools: string[]; within_budget: boolean; budget_minutes: number };
  recording_approach?: { id: string; label: string; tradeoff: string } | null;
  has_script: boolean;
  script_state: string | null;
  /** Which discovery lane: an original experiment or an evidence-backed find. */
  lane: "evidence" | "experiment" | "idea";
  freshness: { label: string; date: string | null; days: number | null };
  source_count: number;
  /** Preparation still missing (for example "script", "demonstration"). Empty = ready. */
  ready_blockers?: string[];
  /** How this concept is prepared: a browser demonstration or a recording brief. */
  preparation_method?: string;
  /** A prepared demonstration, when one is approved. Never a stand-in. */
  preview?: string | null;
};

export type TodayPick = {
  pick: DailyPick | null;
  alternatives: DailyPick[];
  why: string;
  future_projects: number;
  /** Exciting but impractical ideas, explicitly not offered as today's video. */
  future_sample?: DailyPick[];
  generated_at?: string;
  preferences: Record<string, unknown>;
  first_video?: FirstVideo;
};

export type FirstVideo = {
  idea_id: string;
  title: string;
  premise: string;
  demonstration: string;
  visible_result: string;
  mechanism: string | null;
  prep_minutes: number;
  record_minutes: number;
  edit_minutes: number;
  total_minutes: number;
  face_camera: string;
  format: FilmFormat;
  first_action: FirstAction;
  narration: string[];
  segments: { say: string; show: string; do: string; done_when: string }[];
  editing_sequence: string[];
  demo: { available: boolean; kind: string | null; preview_path: string | null };
  awaiting_selection: boolean;
  approved: boolean;
};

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

export type SceneAlternatives = {
  key: string;
  index: number;
  beat: string;
  alternatives: { lines: LineAlternative[]; default_language: string };
};

export type Shelf = {
  total: number;
  duplicate_groups: { ids: string[]; titles: (string | null)[] }[];
  duplicates: number;
  immediate_ids: string[];
  shortlist: {
    id: string;
    title: string | null;
    score: number;
    format: FilmFormat;
    total_minutes: number;
    face_camera: string;
    first_action: FirstAction;
  }[];
  difficult_ids: string[];
  simplifiable: {
    id: string;
    title: string | null;
    simplification: {
      original_title: string | null;
      keep_premise: string;
      simpler_action: string;
      format: string;
      preserves_original: boolean;
    };
  }[];
  already_explored: {
    id: string;
    title: string | null;
    script_state: string | null;
    approved: boolean;
  }[];
  future_projects: { id: string; title: string | null; reason: string }[];
  preserved: boolean;
};

export type InventionPackage = {
  title: string | null;
  mechanism: { id: string; label: string } | null;
  minimum_viable_invention: string;
  functionality: string[];
  visual_design: {
    layout: string;
    elements: string[];
    palette: string;
    motion: string;
    reference: string;
  };
  tools: string[];
  coding_agent_prompt: string;
  demonstration_steps: string[];
  recording_opportunities: string[];
  test_procedure: string[];
  demo: {
    available: boolean;
    kind: string | null;
    label: string | null;
    why: string;
    preview_path?: string | null;
    prepared?: boolean;
  };
  language: string;
  face_camera: string;
  outcome: string;
};

export type SimplifyResult = {
  id: string;
  created: boolean;
  original_id: string;
  title: string;
  simplification: {
    original_title: string | null;
    keep_premise: string;
    simpler_action: string;
    format: string;
    preserves_original: boolean;
  };
};

export type WorkshopVersion = {
  id: string;
  instruction: string | null;
  kind: string;
  approved: boolean;
  created_at: string | null;
  preview_path: string;
};

export type WorkshopStatus = {
  idea_id: string;
  current: { html: string } | null;
  versions: WorkshopVersion[];
  outcome_contract?: {
    initial: string; action: string; expected: string; progression: string;
    payoff: string; stop: string; reset: string;
  } | null;
  certification?: { ok: boolean; evidence: Record<string, unknown>;
                    certified_at: string } | null;
};

export type RecordingProfile = {
  approach?: string;
  face_camera?: "required" | "optional" | "avoid";
  practice?: boolean;
};

export type Preferences = {
  mode: "beginner" | "standard" | "advanced";
  comfortable_speaking_seconds: number;
  camera_confidence: "low" | "medium" | "high";
  face_camera: "required" | "optional" | "avoid";
  voiceover_comfort: "low" | "medium" | "high";
  screen_record_comfort: "low" | "medium" | "high";
  improvisation_comfort: "low" | "medium" | "high";
  available_recording_minutes: number;
  equipment: string[];
  editing_experience: "none" | "some" | "experienced";
  language: "en" | "ur" | "mixed";
  speaking_style: string;
  preferred_video_length: string;
  max_preparation_minutes: number;
};

export type IdeaRecording = {
  id: string;
  filename: string | null;
  duration_seconds: number;
  width: number;
  height: number;
  analyzed: boolean;
  kind: string;
  created_at: string | null;
  marks?: { at: number; kind: string; note?: string }[];
};

export type RecordingAnalysis = {
  recording_id: string;
  state: "analyzing" | "waiting" | "connect_intelligence" | "complete"
    | "complete_silent" | "failed" | "ready";
  label: string;
  detail: string;
  action: string | null;
  manual_editing: boolean;
  advanced: boolean;
};

export type RecordingDetail = {
  id: string;
  filename: string | null;
  duration_seconds: number;
  width: number;
  height: number;
  transcript: { start: number; end: number; text: string }[] | null;
  moments: { start: number; end: number; score: number; reasons: string[] }[] | null;
  grounded_lines: string[];
  analysis?: RecordingAnalysis | null;
};

export type UnderstandJob = {
  job: { job_id: string; state: string; stage: string | null; error: string | null } | null;
} & RecordingDetail;

export type CursorTelemetry = {
  recording_id: string;
  source_width: number;
  source_height: number;
  samples: { t: number; x: number; y: number; v?: boolean }[];
  clicks: { t: number; x: number; y: number; button?: string }[];
};

export type Voiceover = {
  id: string;
  idea_id: string;
  item_index: number;
  text: string;
  source: "mic" | "import" | "tts";
  duration_seconds: number;
  preferred: boolean;
  offset_seconds: number;
  volume: number;
  audio_url: string;
};

export const executionApi = {
  discover: (channelId?: string) =>
    request<{ items: DailyPick[]; generated_at: string; preferences: Record<string, unknown> }>(
      "GET", `/execution/discover${channelId ? `?channel_id=${channelId}` : ""}`),
  today: (channelId?: string) =>
    request<TodayPick>("GET", `/execution/today${channelId ? `?channel_id=${channelId}` : ""}`),
  prepareDemo: (ideaId: string) =>
    request<{
      idea_id: string;
      version: { id: string; preview_path: string };
      gates: string[];
      outcome_gates: string[];
    }>("POST", `/execution/ideas/${ideaId}/workshop-demo`, {}),
  approveDemo: (ideaId: string, versionId: string) =>
    request<{ idea_id: string; approved_id: string }>(
      "POST",
      `/execution/ideas/${ideaId}/workshop-demo/approve`,
      { version_id: versionId },
    ),
  filmability: (ideaId: string) =>
    request<{ id: string; filmability: Filmability; action_plan: ActionPlan; preferences: Preferences }>(
      "GET",
      `/execution/ideas/${ideaId}/filmability`,
    ),
  refresh: (ideaId: string) =>
    request<{ filmability: Filmability; action_plan: ActionPlan }>(
      "POST",
      `/execution/ideas/${ideaId}/refresh`,
    ),
  alternatives: (ideaId: string) =>
    request<{ id: string; language: string; scenes: SceneAlternatives[] }>(
      "GET",
      `/execution/ideas/${ideaId}/alternatives`,
    ),
  approach: (ideaId: string, approach: string, extra?: Partial<RecordingProfile>) =>
    request<{ id: string; recording_profile: RecordingProfile }>(
      "POST",
      `/execution/ideas/${ideaId}/approach`,
      { approach, ...extra },
    ),
  shelf: (channelId: string) => request<Shelf>("GET", `/execution/channels/${channelId}/shelf`),
  firstVideo: (channelId: string) =>
    request<FirstVideo>("GET", `/execution/channels/${channelId}/first-video`),
  prepareFirstVideo: (channelId: string, body: Record<string, unknown>) =>
    request<FirstVideo>("POST", `/execution/channels/${channelId}/first-video`, body),
  recordings: (ideaId: string) =>
    request<{ idea_id: string; current_id: string | null; recordings: IdeaRecording[] }>(
      "GET", `/execution/ideas/${ideaId}/recordings`),
  uploadRecording: (ideaId: string, blob: Blob, filename: string, kind: string) =>
    upload<IdeaRecording>(`/execution/ideas/${ideaId}/recordings?kind=${kind}`, blob, filename),
  recordingDetail: (recordingId: string) =>
    request<RecordingDetail>("GET", `/execution/recordings/${recordingId}`),
  recordingCursor: (recordingId: string) =>
    request<{ cursor: CursorTelemetry | null }>(
      "GET", `/execution/recordings/${recordingId}/cursor`,
    ),
  saveRecordingMarks: (recordingId: string, marks: { at: number; kind: string; note?: string }[]) =>
    request<{ recording_id: string; marks: unknown[] }>(
      "POST", `/execution/recordings/${recordingId}/marks`, { marks }),
  saveRecordingCursor: (recordingId: string, body: CursorTelemetry) =>
    request<{ cursor: CursorTelemetry }>(
      "POST", `/execution/recordings/${recordingId}/cursor`, body,
    ),
  understand: (recordingId: string, regenerate = false) =>
    request<{ job_id: string; state: string; stage: string | null; duplicate: boolean }>(
      "POST",
      `/execution/recordings/${recordingId}/understand${regenerate ? "?regenerate=true" : ""}`,
    ),
  understandState: (recordingId: string) =>
    request<UnderstandJob>("GET", `/execution/recordings/${recordingId}/understand`),
  voiceovers: (ideaId: string) =>
    request<{ idea_id: string; voiceovers: Voiceover[] }>(
      "GET", `/execution/ideas/${ideaId}/voiceovers`),
  recordVoiceover: (ideaId: string, blob: Blob, itemIndex: number, text: string,
                    source: "mic" | "import", preferred = true) =>
    upload<{ voiceover: Voiceover }>(
      `/execution/ideas/${ideaId}/voiceovers?item_index=${itemIndex}&text=${encodeURIComponent(text)}&source=${source}&preferred=${preferred}`,
      blob, `line-${itemIndex}.webm`),
  updateVoiceover: (voiceoverId: string, patch: Partial<
    Pick<Voiceover, "preferred" | "offset_seconds" | "volume">>) =>
    request<{ voiceover: Voiceover }>(
      "PATCH", `/execution/voiceovers/${voiceoverId}`, patch),
  deleteVoiceover: (voiceoverId: string) =>
    request<{ ok: true }>("DELETE", `/execution/voiceovers/${voiceoverId}`),
  invention: (ideaId: string) =>
    request<{ id: string; package: InventionPackage }>("GET", `/execution/ideas/${ideaId}/invention`),
  prepare: (ideaId: string) =>
    request<{ id: string; package: InventionPackage }>("POST", `/execution/ideas/${ideaId}/prepare`),
  workshopStatus: (ideaId: string) =>
    request<WorkshopStatus>("GET", `/execution/ideas/${ideaId}/workshop-demo`),
  workshopGenerate: (ideaId: string, instruction?: string) =>
    request<{ idea_id: string; version: { id: string; preview_path: string }; gates: string[]; revision: boolean }>(
      "POST", `/execution/ideas/${ideaId}/workshop-demo`,
      instruction ? { instruction } : {}),
  workshopApprove: (ideaId: string, versionId: string) =>
    request<{ idea_id: string; approved_id: string }>(
      "POST", `/execution/ideas/${ideaId}/workshop-demo/approve`, { version_id: versionId }),
  workshopRollback: (ideaId: string, versionId: string) =>
    request<{ idea_id: string; approved_id: string }>(
      "POST", `/execution/ideas/${ideaId}/workshop-demo/rollback`, { version_id: versionId }),
  simplify: (ideaId: string) =>
    request<SimplifyResult>("POST", `/execution/ideas/${ideaId}/simplify`),
  feedback: (decision: string, channelId: string, ideaId?: string, note?: string) =>
    request<Record<string, unknown>>("POST", "/execution/feedback", {
      decision,
      channel_id: channelId,
      idea_id: ideaId,
      note,
    }),
};

/* ---------------------------------------------------------------- moments */
/* Mission 023: the moments workspace and alternative playable openings. Every
   range is a real source range from the recording; nothing is invented. */

export type Moment = {
  id: string;
  start: number;
  end: number;
  score: number;
  reasons: string[];
  state: string | null;
  source: string;
  decision: string | null;
  note: string | null;
  frame_url: string;
};

export type Opening = {
  id: string;
  label: string;
  start: number;
  end: number;
  rationale: string;
  evidence: Record<string, unknown>;
  chosen: boolean;
};

export const momentsApi = {
  list: (recordingId: string) =>
    request<{ recording: { id: string; filename: string; duration_seconds: number };
              moments: Moment[]; transcript: { start: number; text: string }[];
              decisions: string[] }>(
      "GET", `/studio/recordings/${recordingId}/moments`),
  decide: (momentId: string, decision: string, note = "") =>
    request<{ id: string; decision: string; note: string }>(
      "POST", `/studio/moments/${momentId}/decision`, { decision, note }),
  openings: (ideaId: string) =>
    request<{ items: Opening[] }>("GET", `/studio/ideas/${ideaId}/openings`),
  propose: (ideaId: string) =>
    request<{ items: Opening[]; proposed: string[] }>(
      "POST", `/studio/ideas/${ideaId}/openings`),
  choose: (openingId: string) =>
    request<{ items: Opening[] }>("POST", `/studio/openings/${openingId}/choose`),
  learn: (ideaId: string, signal: string, note = "") =>
    request<{ ok?: true }>("POST", "/execution/learning/signal",
      { idea_id: ideaId, signal, note }),
  recordingFile: (recordingId: string) => `/api/studio/recordings/${recordingId}/file`,
  frame: (momentId: string) => `/api/studio/moments/${momentId}/frame`,
};
