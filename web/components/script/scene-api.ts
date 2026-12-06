// Scene-based script (round 4 contract #5): client + types for
// GET /ideas/{id}/script/scenes and the per-scene studio actions.
// Browser-only, through the web app's /api proxy with the session cookie.
import { ApiError } from "@/lib/api";

export type ScenePurpose =
  | "hook"
  | "setup"
  | "first_discovery"
  | "escalation"
  | "surprise"
  | "twist"
  | "payoff"
  | string;

export type Scene = {
  n: number;
  purpose: ScenePurpose;
  label: string;
  duration_s: number;
  say: string[];
  show: string;
  action: string;
  camera: string;
  broll: string[];
  edit: string;
  sound_cue: string;
  humor_cue: string;
  transition: string;
  depends_on_real_result: boolean;
  result_placeholder: string;
  point?: string;
  fact_ids?: string[];
  edited_in_beat_editor?: boolean;
};

export type QualityCheck = {
  id: string;
  label: string;
  ok: boolean;
  detail: string;
  scenes: number[];
  blocking: boolean;
};

export type QualityReport = {
  version: string;
  passed: boolean;
  failed: string[];
  blocking_failed: string[];
  score: number;
  checks: QualityCheck[];
  stats: {
    scenes: number;
    lines: number;
    words: number;
    avg_words_per_line: number;
    questions: number;
    seconds: number;
    result_scenes: number;
  };
};

export type HonestyFix = {
  scene: number;
  line: string;
  kind: string;
  reason: string;
  action: "removed" | "moved_to_result_placeholder" | string;
};

export type SceneClaim = {
  id: string | null;
  status: string | null;
  sentence: string | null;
  blocking: boolean;
  correction?: string | null;
  explanation?: string | null;
};

export type SceneStudioRun = {
  action: string;
  label: string;
  state: "running" | "done" | "failed";
  stage: string | null;
  error: string | null;
  params: { scene_index?: number; instruction?: string } | null;
  result: Record<string, unknown> | null;
  seconds_left?: number;
  finished_at: string | null;
};

export type SceneView = {
  idea_id: string;
  version: number | null;
  title: string | null;
  hook: string | null;
  payoff: string | null;
  language: string;
  thumbnail_concept: string | null;
  derived: boolean;
  scenes_version: string | null;
  scenes: Scene[];
  quality: QualityReport;
  honesty_fixes: HonestyFix[];
  claims_by_scene: Record<string, SceneClaim[]>;
  studio: SceneStudioRun | null;
};

export type CritiqueResult = {
  version: number;
  overall: string;
  promise_kept: boolean | null;
  payoff_satisfying: boolean | null;
  scenes: { n: number; naturalness: number; problem: string; fix: string }[];
  deterministic: QualityReport;
  source: string;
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

type Accepted = { studio: SceneStudioRun; accepted: boolean };

export const sceneApi = {
  view: (ideaId: string) => request<SceneView>("GET", `/ideas/${ideaId}/script/scenes`),
  rewriteScene: (ideaId: string, sceneIndex: number, instruction?: string) =>
    request<Accepted>("POST", `/ideas/${ideaId}/studio/rewrite-scene`, {
      scene_index: sceneIndex,
      ...(instruction ? { instruction } : {}),
    }),
  simplifyScene: (ideaId: string, sceneIndex: number, instruction?: string) =>
    request<Accepted>("POST", `/ideas/${ideaId}/studio/simplify-scene`, {
      scene_index: sceneIndex,
      ...(instruction ? { instruction } : {}),
    }),
  critique: (ideaId: string) => request<Accepted>("POST", `/ideas/${ideaId}/studio/critique-script`, {}),
};

export function sceneErrorMessage(e: unknown, fallback: string): string {
  if (e instanceof ApiError && e.status === 404) return `${fallback} (not available on this server yet).`;
  return e instanceof Error && e.message ? e.message : fallback;
}
