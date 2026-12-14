/**
 * Client for the automatic first draft (api/app/draft.py): the real editing
 * plan, the rendered playable video and its honest state. Same-origin through
 * the web app's /api proxy.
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

export type DraftItem = {
  index: number;
  scene: string;
  source_start: number;
  source_end: number;
  timeline_start: number;
  timeline_end: number;
  caption: string;
  narration: string;
  clamped?: boolean;
};

export type DraftSource = {
  recording_id: string;
  filename: string;
  duration_seconds: number;
} | null;

export type DraftPlan = {
  idea_id: string;
  title: string | null;
  language: string;
  source: DraftSource;
  items: DraftItem[];
  missing: { scene: string; reason: string }[];
  planned_duration_seconds: number;
  captions: boolean;
  basis: string;
};

export type Draft = {
  id: string;
  idea_id: string;
  state: "pending" | "ready" | "failed";
  video_key: string | null;
  duration_seconds: number | null;
  error: string | null;
  plan: DraftPlan;
  created_at: string | null;
};

export type DraftStatus = { source: DraftSource; plan: DraftPlan; draft: Draft | null };

export type DraftPlanVersion = {
  id: string;
  plan: DraftPlan;
  reason: string | null;
  created_at: string | null;
};

export type EditResult = { plan: DraftPlan & Record<string, unknown>; applied: number };
export type DirectorResult = {
  reason: string | null;
  needs_review: boolean;
  plan: DraftPlan & Record<string, unknown>;
  applied: number;
};

export type TreatmentFormat = {
  id: string;
  label: string;
  experience: string;
  tone: string;
  opening: string;
  pacing: string;
  narration: string;
  captions: { treatment: string; position: string };
  graphics: { kind: string; when: string; [key: string]: unknown }[];
  audio: { ducking: boolean; level: number };
  ending: string;
  aspect: string;
  style: Record<string, unknown>;
  camera_style: string;
  summary: string[];
};

export type TreatmentLibrary = {
  formats: TreatmentFormat[];
  camera_styles: { id: string; settings: Record<string, unknown> }[];
};

export const draftApi = {
  status: (ideaId: string) => request<DraftStatus>("GET", `/execution/ideas/${ideaId}/draft`),
  /** Apply a validated editing transaction and persist it as the current plan. */
  edit: (ideaId: string, commands: Record<string, unknown>[], expectedRevision?: number) =>
    request<EditResult>("POST", `/execution/ideas/${ideaId}/edit`, {
      commands,
      expected_revision: expectedRevision ?? 0,
    }),
  director: (ideaId: string, body: Record<string, unknown>) =>
    request<DirectorResult>("POST", `/execution/ideas/${ideaId}/director`, body),
  cameraSuggest: (ideaId: string, body: Record<string, unknown>) =>
    request<{ regions: Record<string, unknown>[] }>(
      "POST", `/execution/ideas/${ideaId}/camera/suggest`, body),
  treatments: () => request<TreatmentLibrary>("GET", "/execution/treatments"),
  /** A real rendered sample of a treatment on this project's own footage. */
  treatmentPreview: async (ideaId: string, format: string): Promise<Blob> => {
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    const csrf = csrfToken();
    if (csrf) headers["X-CSRF-Token"] = csrf;
    const res = await fetch(`/api/execution/ideas/${ideaId}/treatment/preview`, {
      method: "POST",
      headers,
      body: JSON.stringify({ format }),
      cache: "no-store",
    });
    if (!res.ok) throw new ApiError(res.status, res.statusText);
    return res.blob();
  },
  cameraPreview: (ideaId: string, body: Record<string, unknown>) =>
    request<{ rate: number; camera: number[][]; cursor: number[][]; clicks: Record<string, unknown>[] }>(
      "POST", `/execution/ideas/${ideaId}/camera/preview`, body),
  create: (ideaId: string, plan?: DraftPlan) =>
    request<{ draft: Draft; metadata?: Record<string, unknown> }>(
      "POST",
      `/execution/ideas/${ideaId}/draft`,
      plan ? { plan } : {},
    ),
  history: (ideaId: string) =>
    request<{ current: DraftPlan | null; history: DraftPlanVersion[] }>(
      "GET", `/execution/ideas/${ideaId}/draft/history`,
    ),
  undo: (ideaId: string) =>
    request<{ draft: Draft; metadata?: Record<string, unknown> }>(
      "POST", `/execution/ideas/${ideaId}/draft/undo`, {},
    ),
  redo: (ideaId: string) =>
    request<{ draft: Draft; metadata?: Record<string, unknown> }>(
      "POST", `/execution/ideas/${ideaId}/draft/redo`, {},
    ),
  url: (ideaId: string) => `/api/execution/ideas/${ideaId}/draft/download`,
};

/** The real recorded media for one recording (same-origin, session cookie). */
export const recordingFileUrl = (recordingId: string) =>
  `/api/execution/recordings/${recordingId}/file`;
