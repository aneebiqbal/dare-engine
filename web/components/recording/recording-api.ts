/**
 * Client for the recording workspace (api/app/recording.py, round 4 contract
 * #6) and agent E's per-scene rewrite/simplify endpoints (contract: POST
 * /me/scripts/{id}/scenes/{n}/rewrite|simplify, which save a new script
 * version). Same-origin through the web app's /api proxy.
 *
 * The scene endpoints may not exist on every server: `sceneAction` reports
 * `{ available: false }` on 404/405/501 instead of throwing, so the workspace
 * degrades to a clear message.
 */
import { ApiError } from "@/lib/api";

function csrfToken(): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(/(?:^|;\s*)clipdesk_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function detail(res: Response): Promise<string> {
  try {
    const data = await res.json();
    const raw = data?.error?.message ?? data?.detail ?? data;
    return typeof raw === "string" ? raw : JSON.stringify(raw);
  } catch {
    return res.statusText;
  }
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
  if (!res.ok) throw new ApiError(res.status, await detail(res));
  return (await res.json()) as T;
}

/* ----------------------------------------------------------------- types */

export type Take = {
  id: string;
  scene_n: number;
  recording_id: string | null;
  file_ref: string | null;
  note: string | null;
  script_version: number | null;
  at: string | null;
  filename: string | null;
  duration_seconds: number | null;
  width: number | null;
  height: number | null;
  stale: boolean;
  selected: boolean;
};

export type SceneStatus = "todo" | "recorded" | "skipped";

export type Scene = {
  n: number;
  purpose: string;
  duration_s: number;
  duration_estimated: boolean;
  start_s: number;
  say: string[];
  show: string;
  action: string;
  camera: string;
  broll: string[];
  edit: string;
  sound_cue: string;
  humor_cue: string;
  transition: string;
  on_screen: string;
  depends_on_real_result: boolean;
  result_placeholder: string;
  words: number;
  shots: string[];
  fingerprint: string;
  brief: {
    say: string[];
    show: string;
    record: string[];
    prepare: string[];
    duration_s: number;
    duration_estimated: boolean;
    assets: string[];
    editing: string[];
  };
  progress: {
    status: SceneStatus;
    stored_status: SceneStatus;
    stale: boolean;
    note: string | null;
    selected_take_id: string | null;
    updated_at: string | null;
    set_on_version: number | null;
    takes: Take[];
  };
};

export type Workspace = {
  script_id: string;
  idea_id: string;
  title: string | null;
  language: string | null;
  platform: string | null;
  channel_name: string | null;
  script_version: number | null;
  script_fingerprint: string;
  approved: boolean;
  source: "scenes" | "narrative";
  hook: string;
  payoff: string;
  premise: string;
  prepare: {
    recording_prep: string[];
    demo_requirements: string[];
    broll_requirements: string[];
    required_resources: string[];
  };
  scenes: Scene[];
  current_scene: number | null;
  progress: {
    total: number;
    done: number;
    recorded: number;
    skipped: number;
    todo: number;
    stale: number;
    percent: number;
    takes: number;
    planned_seconds: number;
    recorded_seconds: number;
  };
  capabilities: { rewrite: boolean; simplify: boolean };
  versions: number[];
};

export type RecordingAction = "mark_recorded" | "mark_todo" | "skip" | "note" | "select_take";

export type Cut = {
  scene_n: number;
  purpose: string | null;
  take_id: string;
  filename: string | null;
  in_s: number;
  out_s: number;
  timeline_start_s: number;
  timeline_end_s: number;
  alignment: number;
  planned_s: number | null;
};

export type AlignmentRow = {
  take_id: string;
  filename: string | null;
  scene_n: number;
  score: number;
  best_scene: number;
  best_score: number;
  mismatch: boolean;
  low: boolean;
  words: number;
};

export type ShortCandidate = {
  source: "script" | "selector";
  title: string | null;
  start_s: number | null;
  end_s: number | null;
  text?: string;
  prior?: number;
  placed: boolean;
  note?: string | null;
  from_scene?: number | null;
};

export type Assembly = {
  id: string;
  state: "queued" | "running" | "done" | "failed";
  stage: string | null;
  error: string | null;
  script_version: number | null;
  created_at: string | null;
  updated_at: string | null;
  result: {
    decisions: {
      cuts: Cut[];
      broll_slots: { scene_n: number; item: string; at_s: number; until_s: number }[];
      sound_cues: { scene_n: number; cue: string; at_s: number }[];
      transitions: { after_scene: number; kind: string; at_s: number }[];
      overlays: { scene_n: number; text: string; at_s: number; until_s: number }[];
      missing_scenes: number[];
      runtime_s: number;
    };
    alignment: AlignmentRow[];
    shorts: ShortCandidate[];
    captions: { segments: number; burned_into_preview: boolean; language: string | null };
    export: { width: number; height: number; duration_s: number };
    stage_seconds: Record<string, number>;
    steps: Record<string, string>;
  } | null;
  files: { preview: string | null; export: string | null; captions: string | null; decisions: string | null };
};

export type PdfKind = "book" | "recording" | "editing";

export type SceneActionResult =
  | { available: true; data: unknown }
  | { available: false; reason: string };

/* ------------------------------------------------------------- requests */

const base = (id: string) => `/me/scripts/${encodeURIComponent(id)}`;

export const recordingApi = {
  workspace: (id: string) => request<Workspace>("GET", `${base(id)}/recording`),
  act: (id: string, scene: number, action: RecordingAction, extra: { note?: string; take_id?: string } = {}) =>
    request<Workspace>("POST", `${base(id)}/recording`, { scene, action, ...extra }),

  /** Upload one take through the existing recording storage. */
  async uploadTake(id: string, scene: number, file: File, note?: string) {
    const form = new FormData();
    form.append("file", file);
    if (note) form.append("note", note);
    const headers: Record<string, string> = {};
    const csrf = csrfToken();
    if (csrf) headers["X-CSRF-Token"] = csrf;
    const res = await fetch(`/api${base(id)}/recording/scenes/${scene}/takes`, {
      method: "POST",
      headers,
      body: form,
    });
    if (!res.ok) throw new ApiError(res.status, await detail(res));
    return (await res.json()) as { take_id: string; recording_id: string; duration_seconds: number };
  },

  takeUrl: (ref: string) => `/api${ref}`,
  pdfUrl: (id: string, kind: PdfKind, version?: number | null) =>
    `/api${base(id)}/pdf?kind=${kind}${version ? `&version=${version}` : ""}`,
  publishingUrl: (id: string, format: "txt" | "json") => `/api${base(id)}/publishing?format=${format}`,

  edit: (id: string) => request<{ assembly: Assembly | null; stale: boolean }>("GET", `${base(id)}/edit`),
  startEdit: (id: string) => request<Assembly>("POST", `${base(id)}/edit`),
  fileUrl: (ref: string) => `/api${ref}`,

  /** Agent E's scene rewrite/simplify. Absent endpoint -> { available: false }. */
  async sceneAction(id: string, scene: number, kind: "rewrite" | "simplify"): Promise<SceneActionResult> {
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    const csrf = csrfToken();
    if (csrf) headers["X-CSRF-Token"] = csrf;
    let res: Response;
    try {
      res = await fetch(`/api${base(id)}/scenes/${scene}/${kind}`, {
        method: "POST",
        headers,
        body: JSON.stringify({}),
        cache: "no-store",
      });
    } catch {
      return { available: false, reason: "The server could not be reached." };
    }
    if (res.status === 404 || res.status === 405 || res.status === 501) {
      return {
        available: false,
        reason: `Scene ${kind === "rewrite" ? "rewriting" : "simplifying"} is not available on this server yet. Edit the scene on the idea page instead.`,
      };
    }
    if (!res.ok) throw new ApiError(res.status, await detail(res));
    return { available: true, data: await res.json().catch(() => null) };
  },
};

export function fmtSeconds(seconds: number | null | undefined): string {
  const s = Math.max(0, Math.round(seconds ?? 0));
  const m = Math.floor(s / 60);
  return `${m}:${String(s % 60).padStart(2, "0")}`;
}
