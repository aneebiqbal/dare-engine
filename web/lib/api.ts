import type {
  AiConfig,
  PipelineRun,
  PipelineCandidate,
  PipelineClip,
  Platform,
  AiUsage,
  Attempt,
  AuditEntry,
  Clip,
  ClipExport,
  EditorResult,
  ErrorReport,
  Game,
  GameProfile,
  GameSearchEntry,
  HelpAnswer,
  HistoryEntry,
  Invite,
  Job,
  List,
  Mark,
  Me,
  ObsStatus,
  Project,
  EngineEvent,
  WizardState,
  WizardStep,
  SsdDrive,
  SsdResponse,
  SsdVideo,
  MissionCard,
  PoolEntry,
  ResearchRun,
  PlatformRule,
  Topic,
  TopicDetail,
  TopicRun,
  Channel,
  ChannelPersona,
  ChannelStrategy,
  ReferenceChannel,
  ReferenceVideo,
  DirectorToday,
  AssetWorkspace,
  SceneAsset,
  Claim,
  CreatorOverview,
  CreatorProfile,
  VideoIdea,
  VideoScript,
  Results,
  ReviewResult,
  Settings,
  Stream,
  StudioCandidate,
  StudioRecording,
  Suggestion,
  SystemLoad,
  ModelStatus,
  PullTask,
  CalendarResponse,
  AdminClip,
  LongForm,
  ProviderStatus,
  IntegrationKey,
  KeyStatusResponse,
  KeyTestResponse,
  AdminOverview,
  Today,
  TourProgress,
  User,
  VoiceOver,
  Discovery,
  DiscoveredVideo,
  DiscoveryChannel,
  ResearchBrief,
  DiscoveryQuota,
  CreativeMemoryItem,
  StoredCandidate,
} from "./types";

export type {
  AiConfig,
  PipelineRun,
  PipelineCandidate,
  PipelineClip,
  Platform,
  AiUsage,
  Attempt,
  AuditEntry,
  Clip,
  ClipExport,
  EditorResult,
  ErrorReport,
  Game,
  GameProfile,
  GameSearchEntry,
  HelpAnswer,
  HistoryEntry,
  Invite,
  Job,
  List,
  Mark,
  Me,
  ObsStatus,
  Project,
  EngineEvent,
  WizardState,
  WizardStep,
  SsdDrive,
  SsdResponse,
  SsdVideo,
  MissionCard,
  PoolEntry,
  ResearchRun,
  PlatformRule,
  Topic,
  TopicDetail,
  TopicRun,
  Channel,
  ChannelPersona,
  ChannelStrategy,
  ReferenceChannel,
  ReferenceVideo,
  DirectorToday,
  AssetWorkspace,
  SceneAsset,
  Claim,
  CreatorOverview,
  CreatorProfile,
  VideoIdea,
  VideoScript,
  Results,
  ReviewResult,
  Settings,
  Stream,
  StudioCandidate,
  StudioRecording,
  Suggestion,
  SystemLoad,
  ModelStatus,
  PullTask,
  CalendarResponse,
  AdminClip,
  LongForm,
  ProviderStatus,
  IntegrationKey,
  KeyStatusResponse,
  KeyTestResponse,
  AdminOverview,
  Today,
  TourProgress,
  User,
  VoiceOver,
  Discovery,
  DiscoveredVideo,
  DiscoveryChannel,
  ResearchBrief,
  DiscoveryQuota,
  CreativeMemoryItem,
  StoredCandidate,
} from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
    this.name = "ApiError";
  }
}

const SERVER_BASE = process.env.API_URL ?? "http://api:8000";
export const MOCK = process.env.NEXT_PUBLIC_API_MOCK === "1";

// Slow, stable endpoints cached in the browser. Never cache anything polled for
// freshness (studio candidates, clip render state).
const CLIENT_CACHE: [RegExp, number][] = [
  [/^\/admin\/setup$/, 60_000],
  [/^\/help\/guide$/, 60_000],
  [/^\/tours$/, 30_000],
  [/^\/me$/, 30_000],
];
const clientCache = new Map<string, { at: number; value: unknown }>();

function cacheTtl(path: string): number | undefined {
  return typeof window === "undefined"
    ? undefined
    : CLIENT_CACHE.find(([re]) => re.test(path))?.[1];
}

// Server components: cache the slow, stable reads so warm navigations are
// instant. Mutations go through the /api proxy, which calls clearApiCache().
const SERVER_CACHE: [RegExp, number][] = [
  [/^\/admin\/setup$/, 60_000],
  [/^\/help\/guide$/, 60_000],
  [/^\/today$/, 15_000],
  [/^\/results$/, 15_000],
  [/^\/history$/, 15_000],
  [/^\/tours$/, 30_000],
  [/^\/me$/, 30_000],
];
const serverCache = new Map<string, { at: number; value: unknown }>();

export function clearApiCache() {
  serverCache.clear();
}

function base() {
  return typeof window === "undefined" ? SERVER_BASE : "/api";
}

// Links and images rendered into HTML must be same-origin, even during server
// rendering: the browser resolves them through the web app's /api proxy.
function browserBase() {
  return "/api";
}

function csrfToken(): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(/(?:^|;\s*)clipdesk_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  if (MOCK) {
    const { mockRequest } = await import("./mock");
    return mockRequest<T>(method, path, body);
  }
  const headers: Record<string, string> = {};
  if (body) headers["Content-Type"] = "application/json";
  const csrf = csrfToken();
  if (csrf) headers["X-CSRF-Token"] = csrf;
  const ttl = cacheTtl(path);
  if (method === "GET" && ttl) {
    const hit = clientCache.get(path);
    if (hit && Date.now() - hit.at < ttl) return hit.value as T;
  }
  let session = "";
  if (typeof window === "undefined") {
    const { cookies } = await import("next/headers");
    const store = await cookies();
    session = store.get("clipdesk_session")?.value ?? "";
    if (session) headers["Cookie"] = `clipdesk_session=${session}`;
  }
  const serverTtl =
    typeof window === "undefined"
      ? SERVER_CACHE.find(([re]) => re.test(path))?.[1]
      : undefined;
  if (method === "GET" && serverTtl) {
    const key = `${session}:${path}`;
    const hit = serverCache.get(key);
    if (hit && Date.now() - hit.at < serverTtl) return hit.value as T;
  }
  const res = await fetch(`${base()}${path}`, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      detail = data?.error?.message ?? data?.detail ?? JSON.stringify(data);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  const data = (await res.json()) as T;
  if (method === "GET" && ttl) {
    if (clientCache.size > 200) clientCache.clear();
    clientCache.set(path, { at: Date.now(), value: data });
  }
  if (method === "GET" && serverTtl) {
    if (serverCache.size > 200) serverCache.clear();
    serverCache.set(`${session}:${path}`, { at: Date.now(), value: data });
  }
  return data;
}

const get = <T>(path: string) => request<T>("GET", path);
const post = <T>(path: string, body?: unknown) => request<T>("POST", path, body);
const patch = <T>(path: string, body?: unknown) => request<T>("PATCH", path, body);
const put = <T>(path: string, body?: unknown) => request<T>("PUT", path, body);
const del = <T>(path: string) => request<T>("DELETE", path);

export const api = {
  // --- auth -------------------------------------------------------------
  csrf: () => get<{ csrf: string }>("/auth/csrf"),
  authPolicy: () =>
    get<{ signup_open: boolean; invite_required: boolean }>("/auth/policy"),
  signUp: (email: string, password: string, display_name: string, invite_code?: string) =>
    post<{ ok?: boolean }>("/auth/sign-up", { email, password, display_name, invite_code }),
  signIn: (email: string, password: string) =>
    post<{ ok?: boolean }>("/auth/sign-in", { email, password }),
  signOut: () => post<{ ok?: boolean }>("/auth/sign-out"),
  signOutAll: () => post<{ ok?: boolean }>("/auth/sign-out-all"),
  changePassword: (current_password: string, new_password: string) =>
    post<{ ok?: boolean }>("/auth/change-password", { current_password, new_password }),
  resetPassword: (token: string, new_password: string) =>
    post<{ ok?: boolean }>("/auth/reset-password", { token, new_password }),
  devSignIn: (display_name: string) =>
    post<{ ok?: boolean }>("/auth/dev/sign-in", { display_name }),
  me: () => get<{ user: Me }>("/me"),

  // --- missions --------------------------------------------------------
  today: () => get<Today>("/today"),
  accept: (mission_id: string) => post("/assignments", { mission_id }),
  swap: (id: string, mission_id: string) => post(`/assignments/${id}/swap`, { mission_id }),
  mission: (id: string) => get<PoolEntry>(`/missions/${id}`),
  updateMission: (id: string, card: MissionCard) =>
    patch(`/missions/${id}`, { card }),
  suggest: (mission_id: string) => post<Suggestion>("/ai/suggest", { mission_id }),
  missionEditor: (card: MissionCard, field: string) =>
    post<EditorResult>("/ai/mission-editor", { card, field }),

  // --- admin: pool -----------------------------------------------------
  pool: (params = "") => get<List<PoolEntry>>(`/admin/pool${params}`),
  writeCards: (questions: string[]) => post("/admin/questions", { questions }),
  approve: (id: string) => post(`/admin/pool/${id}/approve`, {}),
  reject: (id: string) => post(`/admin/pool/${id}/reject`, {}),
  assign: (id: string, user_id: string) => post(`/admin/pool/${id}/assign`, { user_id }),
  poolReview: (questions: string[]) =>
    post<{
      merged: { question: string; count: number }[];
      policy_flags: { question: string; reason: string }[];
      fallback: boolean;
    }>("/ai/pool-review", { questions }),

  // --- clips -----------------------------------------------------------
  clips: (params = "") => get<List<Clip>>(`/clips${params}`),
  clip: (id: string) => get<Clip>(`/clips/${id}`),
  clipCaptions: (id: string) =>
    get<{
      captions: { start: number; end: number; text: string }[];
      source: "override" | "transcript";
      caption_style: string | null;
    }>(`/clips/${id}/captions`),
  updateClip: (id: string, fields: Record<string, unknown>) =>
    patch<Clip>(`/clips/${id}`, fields),
  trim: (id: string, start: number, end: number) =>
    post<{ id: string; trim_start: number; trim_end: number }>(`/clips/${id}/trim`, { start, end }),
  voiceOver: (id: string, enabled: boolean, voice?: string) =>
    post<{ id: string; voice_over: boolean; voice: string | null }>(`/clips/${id}/voice-over`, { enabled, voice }),
  voicePreview: (id: string, voice?: string) =>
    post<{ id: string; state: string }>(`/clips/${id}/voice-preview`, { voice }),
  voiceOverStatus: (id: string) => get<VoiceOver>(`/voice-overs/${id}`),
  voiceOverAudioUrl: (id: string) => `${browserBase()}/voice-overs/${id}/audio`,
  approveClip: (id: string) => post<{ id: string; state: string }>(`/clips/${id}/approve`, {}),
  postClip: (id: string) => post<{ id: string; state: string }>(`/clips/${id}/post`, {}),
  createExport: (id: string, fields: Record<string, unknown>) =>
    post<{ id: string }>(`/clips/${id}/export`, fields),
  downloadClipUrl: (id: string) => `${browserBase()}/clips/${id}/download`,
  downloadExportUrl: (id: string) => `${browserBase()}/clips/${id}/export`,
  thumbnailUrl: (id: string) => `${browserBase()}/clips/${id}/thumbnail`,
  reviewClip: (id: string) => post<ReviewResult>("/ai/clip-review", { clip_id: id }),
  exportCopy: (id: string) => post<ClipExport>("/ai/export", { clip_id: id }),

  // --- marks / streams -------------------------------------------------
  mark: (assignment_id: string, kind: "start" | "done", result?: string, stream_time?: number) =>
    post("/marks", { assignment_id, kind, result, stream_time }),
  createStream: (title: string) => post<Stream>("/streams", { title }),
  streamStatus: (id: string) => get<{ connected: boolean }>(`/streams/${id}/status`),
  obsStatus: () => get<ObsStatus>("/live/obs"),
  obsSnapshotUrl: () => `${browserBase()}/live/obs/snapshot`,

  // --- uploads ---------------------------------------------------------
  uploadStart: () => post<{ upload_id: string; chunk_size: number }>("/uploads/start", {}),
  uploadChunk: (upload_id: string, index: number, blob: Blob) => {
    const headers: Record<string, string> = { "Content-Type": "application/octet-stream" };
    const csrf = csrfToken();
    if (csrf) headers["X-CSRF-Token"] = csrf;
    return fetch(`${base()}/uploads/${upload_id}/chunks/${index}`, {
      method: "PUT",
      headers,
      body: blob,
    }).then(async (r) => {
      if (!r.ok) throw new ApiError(r.status, await r.text());
      return r.json();
    });
  },
  uploadComplete: (upload_id: string, marks: unknown[], filename: string) =>
    post(`/uploads/${upload_id}/complete`, { marks, filename }),
  uploadStatus: (upload_id: string) => get(`/uploads/${upload_id}`),

  // --- results / history / settings ------------------------------------
  results: () => get<Results>("/results"),
  resultsSummary: () => get<{ summary: string; fallback: boolean; by_type: Results["by_type"] }>(
    "/ai/results-summary",
  ),
  recordMetric: (
    clip_id: string,
    views: number,
    avg_view_percentage: number,
    extra?: { swiped?: number; saves?: number; shares?: number },
  ) =>
    post("/metrics", { clip_id, views, avg_view_percentage, ...extra }),
  history: (params = "") => get<List<HistoryEntry>>(`/history${params}`),
  settings: () => get<Settings>("/settings"),
  systemStatus: () =>
    get<{
      api_version?: string;
      app_env?: string;
      execution_mode?: string;
      execution_mode_source?: string;
      deployment_id?: string;
      job_contract_version?: string | number;
      database?: string;
      database_name?: string | null;
      connected_device?: {
        id: string;
        name: string;
        status: string;
        last_seen_at?: string | null;
      } | null;
      inference?: { ready?: boolean; reason?: string; action?: string | null };
    }>("/system/status"),
  goldenTime: () =>
    get<{
      mode: string;
      modes: string[];
      resources: {
        available_gb: number | null;
        swap_used_gb: number | null;
        load: number | null;
        power: string | null;
        idle_seconds: number | null;
        resident_models: string[];
        model_memory: { name: string; context: number | null; size_gb: number | null }[];
        taken_at: number;
      };
      blockers: string[];
      admitted: { class: number; label: string }[];
      queued: { class: number; label: string; queued: number }[];
      active: { class: number; label: string; active: number }[];
      last_defer: { at: number; reason: string } | null;
      last_recovery: { at: number; released: string | null; recovered: boolean;
                       available_gb_before: number | null;
                       available_gb_after: number | null } | null;
    }>("/system/golden-time"),
  setGoldenTimeMode: (mode: string) =>
    put<{ mode: string; modes: string[] }>("/system/golden-time", { mode }),
  recoverGoldenTime: () =>
    post<{ recovered: boolean; released: string | null;
           available_gb_before: number | null; available_gb_after: number | null;
           blockers_before: string[]; blockers_after: string[] }>(
      "/system/golden-time/recover"),
  updateSettings: (fields: Record<string, unknown>) =>
    patch<{ ok: boolean } & Record<string, unknown>>("/settings", fields),
  deleteAccount: () => del("/account"),
  exportAccountUrl: () => `${browserBase()}/account/export`,

  // --- ai --------------------------------------------------------------
  help: (question: string) => post<HelpAnswer>("/ai/help", { question }),
  helpGuide: () => get<{ guide: string }>("/help/guide"),

  // --- tours -----------------------------------------------------------
  tours: () => get<TourProgress[]>("/tours"),
  saveTour: (tour_id: string, step_index: number, completed: boolean, skipped: boolean) =>
    post(`/tours/${tour_id}`, { step_index, completed, skipped }),
  resetTour: (tour_id: string) => del(`/tours/${tour_id}`),

  // --- admin -----------------------------------------------------------
  adminUsers: (params = "") => get<List<User>>(`/admin/users${params}`),
  adminCreateUser: (body: { email: string; password: string; display_name: string; role: string }) =>
    post<User>("/admin/users", body),
  adminUpdateUser: (id: string, role: string) =>
    patch<{ id: string; role: string }>(`/admin/users/${id}`, { role }),
  adminResetLink: (id: string) => post<{ url: string }>(`/admin/users/${id}/reset-link`, {}),
  adminInvites: (params = "") => get<List<Invite>>(`/admin/invites${params}`),
  adminCreateInvite: (email?: string) =>
    post<{ id: string; code: string; url: string }>("/admin/invites", { email }),
  adminRevokeInvite: (id: string) => post(`/admin/invites/${id}/revoke`, {}),
  adminJobs: (params = "") => get<List<Job>>(`/admin/jobs${params}`),
  adminWorkerDevices: () =>
    get<{
      items: {
        id: string; name: string; fingerprint: string | null;
        capabilities: string[]; status: string; paired_at: string | null;
        last_seen_at: string | null; created_at: string;
      }[];
    }>("/admin/worker-devices"),
  retryJob: (id: string) => post(`/admin/jobs/${id}/retry`, {}),
  adminAudit: (params = "") => get<List<AuditEntry>>(`/admin/audit${params}`),
  adminAiUsage: (params = "") => get<List<AiUsage>>(`/admin/ai-usage${params}`),
  adminAiConfig: () => get<AiConfig>("/admin/ai-config"),
  adminStorage: () => get<{ driver: string; bytes: number }>("/admin/storage"),
  adminSetup: () => get<{ checks: { name: string; ok: boolean; detail: string }[] }>(
    "/admin/setup",
  ),
  adminTemplates: (params = "") => get<List<unknown>>(`/admin/templates${params}`),
  adminOverview: () => get<AdminOverview>("/admin/overview"),
  adminGrowthSummary: () =>
    get<{
      window_days: number;
      signups: { total: number; per_day: { day: string; count: number }[] };
      users: { total: number; per_day: { day: string; count: number }[] };
      activation: { active_users: number; rate: number | null };
      retention: { day: string; active_users: number }[];
      revenue: { billing_events: number; by_type: Record<string, number> };
      landing_events: { day: string; name: string; count: number }[];
    }>("/admin/growth/summary"),
  adminProjects: () => get<{ items: Project[] }>("/admin/projects"),
  adminResearchRun: (run_id: string) => get<ResearchRun>(`/admin/research/${run_id}`),
  poolBulk: (ids: string[], action: "approve" | "reject" | "assign", user_id?: string) =>
    post<{ updated: number }>("/admin/pool/bulk", { ids, action, user_id }),

  // --- admin: local models -----------------------------------------------
  adminModels: () => get<ModelStatus>("/admin/models"),
  adminModelPull: (name: string) =>
    post<PullTask>("/admin/models/pull", { name }),
  adminModelPullStatus: (id: string) => get<PullTask>(`/admin/models/pull/${id}`),
  adminModelUnload: (name: string) => post<{ ok: boolean }>("/admin/models/unload", { name }),
  adminModelFree: () => post<{ ok: boolean; error?: string | null }>("/admin/models/free"),

  // --- admin: posting calendar --------------------------------------------
  adminCalendar: (month = "") => get<CalendarResponse>(`/admin/calendar?month=${month}`),
  adminSchedule: (clip_id: string, scheduled_for: string, platform = "youtube") =>
    post<{ ok: boolean }>("/admin/calendar", { clip_id, scheduled_for, platform }),
  adminPublish: (id: string) =>
    post<{ ok: boolean; unproven?: string }>(`/admin/calendar/${id}/publish`, {}),
  adminUnschedule: (id: string) => del<{ ok: boolean }>(`/admin/calendar/${id}`),

  // --- admin: long-form builder -------------------------------------------
  adminClips: () => get<{ items: AdminClip[] }>("/admin/clips"),
  adminLongForms: () => get<{ items: LongForm[] }>("/admin/long-form"),
  adminCreateLongForm: (title: string, clip_ids: string[], intro = "", outro = "") =>
    post<{ id: string; state: string }>("/admin/long-form", { title, clip_ids, intro, outro }),
  adminLongForm: (id: string) => get<LongForm>(`/admin/long-form/${id}`),
  adminLongFormUrl: (id: string) => `${browserBase()}/admin/long-form/${id}/download`,

  // --- admin: provider picker ---------------------------------------------
  adminProvider: () => get<ProviderStatus>("/admin/provider"),
  adminSaveProvider: (fields: Record<string, string>) =>
    post<{ ok: boolean }>("/admin/provider", fields),

  // --- admin: integration keys --------------------------------------------
  adminKeys: () => get<KeyStatusResponse>("/admin/keys"),
  adminSaveKey: (name: string, value: string) =>
    post<{ ok: boolean; masked: string }>("/admin/keys", { name, value }),
  adminRemoveKey: (name: string) => del<{ ok: boolean }>(`/admin/keys/${name}`),
  adminTestKey: (name: string) =>
    post<KeyTestResponse>("/admin/keys/test", { name }),
  adminSocialcrawl: () =>
    get<{
      configured: boolean;
      settings: Record<string, unknown>;
      today: { credits_used: number; requests: number };
      by_channel: { channel_id: string; credits_used: number; requests: number }[];
      history: Record<string, unknown>[];
      balance: Record<string, unknown> | null;
      balance_error: string | null;
    }>("/admin/socialcrawl"),
  adminSocialcrawlPatch: (fields: Record<string, unknown>) =>
    patch<Record<string, unknown>>("/admin/socialcrawl", fields),
  adminSocialcrawlTest: (body?: {
    mode?: "connection" | "live";
    query?: string;
    platforms?: string[];
  }) =>
    post<{
      ok: boolean;
      mode: string;
      credits_used?: number;
      balance?: Record<string, unknown>;
      total?: number;
      platforms?: string[];
      request_id?: string;
      sample?: unknown[];
      sources?: unknown;
    }>("/admin/socialcrawl/test", body || { mode: "connection" }),

  // --- games / research -------------------------------------------------
  games: () => get<Game[]>("/games"),
  adminGames: (params = "") => get<List<Game>>(`/admin/games${params}`),
  adminGameSearch: (query: string) =>
    post<{ results: GameSearchEntry[] }>("/admin/games/search", { query }),
  adminCreateGame: (fields: Record<string, unknown>) =>
    post<{ id: string; slug: string; name: string }>("/admin/games", fields),
  adminGame: (id: string) => get<GameProfile>(`/admin/games/${id}`),
  adminUpdateGame: (id: string, fields: Record<string, unknown>) =>
    patch<{ id: string; enabled: boolean }>(`/admin/games/${id}`, fields),
  adminRunResearch: (id: string) =>
    post<{ run_id: string; status: string; stage: string }>(
      `/admin/games/${id}/research`,
      {},
    ),
  platformRules: () => get<{ items: PlatformRule[] }>("/platform-rules"),
  adminPlatformRules: () =>
    get<{ items: PlatformRule[]; statuses: string[]; enforcement_types: string[] }>(
      "/admin/platform-rules"
    ),
  platformRuleVersions: (id: string) =>
    get<{ rule: { id: string; slug: string; status: string }; items: PlatformRule[] }>(
      `/admin/platform-rules/${id}/versions`
    ),
  proposePlatformRuleVersion: (id: string, fields: Record<string, unknown>) =>
    post(`/admin/platform-rules/${id}/versions`, fields),
  publishPlatformRule: (id: string, changeNote?: string) =>
    post(`/admin/platform-rules/${id}/publish`, { change_note: changeNote }),
  evaluatePlatformRules: (fields: Record<string, unknown>) =>
    post<{ applied: { slug: string; version: number; enforcement_type: string }[] }>(
      "/admin/platform-rules/evaluate",
      fields
    ),

  topics: () => get<{ items: Topic[] }>("/admin/topics"),
  topicDetail: (id: string) => get<TopicDetail>(`/admin/topics/${id}`),
  createTopic: (fields: Record<string, unknown>) =>
    post<Topic>("/admin/topics", fields),
  updateTopic: (id: string, fields: Record<string, unknown>) =>
    patch<Topic>(`/admin/topics/${id}`, fields),
  deleteTopic: (id: string) => del(`/admin/topics/${id}`),
  runTopicResearch: (id: string, channelId = "", mode = "daily", force = false) =>
    post<{ run_id: string; status: string }>(
      `/admin/topics/${id}/research`,
      {
        ...(channelId ? { channel_id: channelId } : {}),
        ...(mode !== "daily" ? { mode } : {}),
        ...(force ? { force: true } : {}),
      },
    ),
  topicRun: (runId: string) => get<TopicRun>(`/admin/research-runs/${runId}`),
  researchRuns: (channelId = "") =>
    get<{ items: TopicRun[] }>(
      `/admin/research-runs${channelId ? `?channel_id=${channelId}` : ""}`,
    ),
  resumeResearchRun: (runId: string) =>
    post<{ run_id: string; job_id: string; status: string }>(
      `/admin/research-runs/${runId}/resume`,
      {},
    ),
  cancelResearchRun: (runId: string) =>
    post<{ run_id: string; cancel_requested: boolean }>(
      `/admin/research-runs/${runId}/cancel`,
      {},
    ),
  enabledTopics: () => get<{ items: Topic[] }>("/topics"),

  // --- creator intelligence ---------------------------------------------
  creatorOverview: () => get<CreatorOverview>("/creator/overview"),
  adminCreatorIdeas: (params = "") =>
    get<{ items: VideoIdea[] }>(`/admin/creator-ideas${params}`),
  adminCreatorChannels: () =>
    get<{
      items: {
        id: string; platform: string; channel_ref: string; handle: string | null;
        channel_name: string | null; connection_method: string;
        verified_ownership: boolean; profile_name: string | null;
        owner_email: string | null;
      }[];
    }>("/admin/creator-channels"),
  ideas: (params = "") => get<{ items: VideoIdea[] }>(`/ideas${params}`),
  idea: (id: string) =>
    get<VideoIdea & { versions: NonNullable<VideoIdea["versions"]>; blocking_claims: Claim[] }>(
      `/ideas/${id}`,
    ),
  // Loaded on demand: the detail carries version metadata only.
  ideaVersions: (id: string) =>
    get<{ items: NonNullable<VideoIdea["versions"]> }>(`/ideas/${id}/versions`),
  ideaRepairHints: (id: string) =>
    get<{ items: NonNullable<VideoIdea["repair_hints"]> }>(`/ideas/${id}/repair-hints`),
  updateIdea: (id: string, fields: Record<string, unknown>) =>
    patch<VideoIdea>(`/ideas/${id}`, fields),
  rejectIdea: (id: string, reason: string, note = "") =>
    post<{ idea: VideoIdea; preferences: Record<string, unknown> }>(
      `/ideas/${id}/feedback`,
      { reason, note },
    ),
  /**
   * Like / dislike an idea, or reverse it. A like is a positive evaluation,
   * never an approval; `unlike` / `undislike` undo the learning contribution.
   */
  reactIdea: (id: string, action: "like" | "unlike" | "dislike" | "undislike", reason?: string, note = "") =>
    post<{ reaction: string | null; preferences: Record<string, unknown> }>(
      `/ideas/${id}/reaction`,
      { action, reason, note },
    ),
  regenerateIdea: (id: string) => post<VideoIdea>(`/ideas/${id}/regenerate`, {}),
  prioritizeIdea: (id: string) =>
    post<VideoIdea & { control?: string; job_id?: string; display_status?: string }>(
      `/ideas/${id}/prioritize`,
      {},
    ),
  resumeScript: (id: string) =>
    post<VideoIdea & { control?: string; job_id?: string }>(`/ideas/${id}/resume-script`, {}),
  pauseScript: (id: string) =>
    post<VideoIdea & { control?: string; cancelled_jobs?: number; display_status?: string }>(
      `/ideas/${id}/pause-script`,
      {},
    ),
  deepenIdea: (id: string) =>
    post<{
      idea_id: string;
      added: number;
      revised: boolean;
      version?: number;
      sources: string[];
      gaps: { query: string; purpose: string }[];
      idea?: VideoIdea;
      reason?: string;
    }>(`/ideas/${id}/deepen`, {}),
  reviewIdea: (id: string) =>
    post<{ editorial_review: VideoIdea["editorial_review"] }>(`/ideas/${id}/review`, {}),
  myWork: () => get<{ items: VideoIdea[] }>("/creator/my-work"),
  directorToday: () => get<DirectorToday>("/director/today"),
  compareIdeas: (ids: string[]) =>
    post<{
      ranking: { id: string; title: string | null; wins?: number; points?: number; source: string }[];
      comparisons: { a: string | null; b: string | null; winner: string | null; reason: string; source: string }[];
      fallback: boolean;
      source: string;
    }>("/director/compare", { idea_ids: ids }),
  // --- scene visual assets -------------------------------------------------
  assetWorkspace: (ideaId: string) => get<AssetWorkspace>(`/me/ideas/${ideaId}/assets`),
  addAsset: (ideaId: string, fields: Record<string, unknown>) =>
    post<AssetWorkspace>(`/me/ideas/${ideaId}/assets`, fields),
  patchAsset: (ideaId: string, assetId: string, fields: Record<string, unknown>) =>
    patch<AssetWorkspace>(`/me/ideas/${ideaId}/assets/${assetId}`, fields),
  deleteAsset: (ideaId: string, assetId: string) =>
    del<AssetWorkspace>(`/me/ideas/${ideaId}/assets/${assetId}`),
  verifyAsset: (ideaId: string, assetId: string) =>
    post<{ id: string; source_url: string; availability: string; verified_at: string; note: string }>(
      `/me/ideas/${ideaId}/assets/${assetId}/verify`,
      {},
    ),
  team: () =>
    get<{ items: { id: string; email: string; display_name: string | null; role: string }[] }>(
      "/director/team",
    ),
  assignIdea: (id: string, fields: Record<string, unknown>) =>
    post<VideoIdea>(`/ideas/${id}/assign`, fields),
  reviewProduction: (id: string, decision: string, note = "") =>
    post<VideoIdea>(`/ideas/${id}/production-review`, { decision, note }),
  dossier: (id: string) => get<Record<string, unknown>>(`/ideas/${id}/dossier`),
  publishing: (id: string) => get<Record<string, unknown>>(`/ideas/${id}/publishing`),
  recordPublication: (id: string, fields: Record<string, unknown>) =>
    post<Record<string, unknown>>(`/ideas/${id}/publishing/record`, fields),
  deepenStatus: (id: string) =>
    get<{ run: Record<string, unknown> | null }>(`/ideas/${id}/deepen`),
  cancelDeepen: (id: string, runId: string) =>
    post<Record<string, unknown>>(`/ideas/${id}/deepen/${runId}/cancel`, {}),
  profile: () => get<{ profile: CreatorProfile | null }>("/me/profile"),
  saveProfile: (fields: Record<string, unknown>) =>
    put<{ profile: CreatorProfile }>("/me/profile", fields),
  channels: () =>
    get<{ items: Channel[]; oauth_configured: boolean }>("/me/channels"),
  attachChannel: (channel_ref: string) =>
    post<Channel>("/me/channels", { channel_ref }),
  createChannel: (fields: Record<string, unknown>) =>
    post<Channel>("/me/channels", fields),
  updateChannel: (id: string, fields: Record<string, unknown>) =>
    put<Channel>(`/me/channels/${id}`, fields),
  channelVersions: (id: string, kind: "persona" | "strategy") =>
    get<{ items: { version: number; payload: Record<string, unknown>; created_at: string | null }[] }>(
      `/me/channels/${id}/versions/${kind}`,
    ),
  deleteChannel: (id: string) => del(`/me/channels/${id}`),
  disconnectChannel: (id: string) =>
    post<{ ok: boolean }>(`/me/channels/${id}/disconnect`, {}),
  connectUrl: (id: string) =>
    get<{ url: string; state: string; expires_in_seconds: number }>(
      `/me/channels/${id}/connect-url`,
    ),
  references: (channelId: string, includeArchived = false) =>
    get<{ items: ReferenceChannel[] }>(
      `/me/channels/${channelId}/references${includeArchived ? "?include_archived=true" : ""}`,
    ),
  addReference: (channelId: string, fields: Record<string, unknown>) =>
    post<{ items: ReferenceChannel[] }>(
      `/me/channels/${channelId}/references`,
      fields,
    ),
  updateReference: (channelId: string, id: string, fields: Record<string, unknown>) =>
    patch<{ reference: ReferenceChannel }>(
      `/me/channels/${channelId}/references/${id}`,
      fields,
    ),
  deleteReference: (channelId: string, id: string) =>
    del(`/me/channels/${channelId}/references/${id}`),
  addReferenceVideo: (channelId: string, id: string, fields: Record<string, unknown>) =>
    post<{ videos: ReferenceVideo[] }>(
      `/me/channels/${channelId}/references/${id}/videos`,
      fields,
    ),
  deleteReferenceVideo: (channelId: string, id: string, videoId: string) =>
    del(`/me/channels/${channelId}/references/${id}/videos/${videoId}`),
  // YouTube-first discovery: the real videos and channels a channel's research
  // found, plus the structured brief and the remaining search capacity.
  channelDiscovery: (channelId: string, params = "") =>
    get<Discovery>(`/me/channels/${channelId}/discovery${params}`),
  topicSuggestions: (channelId: string) =>
    get<{ items: Suggestion[] }>(`/me/channels/${channelId}/topic-suggestions`),
  // Premises and concepts stored the moment the model returned them, with the
  // validation that has actually been done. Never shown as verified picks.
  storedCandidates: (channelId: string, stage?: string) =>
    get<{ items: StoredCandidate[]; count: number }>(
      `/me/channels/${channelId}/candidates${stage ? `?stage=${stage}` : ""}`,
    ),
  // Creator memory: what this channel has liked and rejected, used as steer by
  // the lab and shown beside the references so the creator sees the through-line.
  creativeMemory: (channelId: string, purpose = "ideation") =>
    get<{ items: CreativeMemoryItem[] }>(
      `/creative-memory?channel_id=${channelId}&purpose=${purpose}`,
    ),
  rememberSignal: (fields: {
    signal: string;
    channel_id: string;
    topic_id?: string;
    idea_id?: string;
    note?: string;
  }) => post<{ ok: boolean }>("/creative-memory/signal", fields),

  cardImageUrl: (id: string) => `${browserBase()}/missions/${id}/card.svg`,
  pdfUrl: (id: string) => `${browserBase()}/ideas/${id}/pdf`,
  dossierUrl: (id: string) => `${browserBase()}/ideas/${id}/dossier`,

  // --- studio -----------------------------------------------------------
  studioUpload: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    const headers: Record<string, string> = {};
    const csrf = csrfToken();
    if (csrf) headers["X-CSRF-Token"] = csrf;
    return fetch(`${base()}/studio/upload`, {
      method: "POST",
      headers,
      body: form,
    }).then(async (r) => {
      if (!r.ok) throw new ApiError(r.status, await r.text());
      return r.json();
    });
  },
  studioDetect: (recording_id: string, top_n = 5) =>
    post("/studio/detect", { recording_id, top_n }),
  studioVision: (recording_id: string, top_n = 5) =>
    post("/studio/vision", { recording_id, top_n }),
  candidateThumbUrl: (id: string) => `${browserBase()}/studio/candidates/${id}/thumb`,
  studioRecording: (id: string) => get<StudioRecording>(`/studio/recordings/${id}`),
  studioRecordings: () =>
    get<{
      items: {
        id: string;
        filename: string;
        duration_seconds: number;
        width: number;
        height: number;
      }[];
    }>("/studio/recordings"),
  studioGenerate: (recording_id: string, mission_id: string, windows: Record<string, unknown>[]) =>
    post<{ clips: string[]; count: number }>("/studio/generate", {
      recording_id,
      mission_id,
      windows,
    }),
  studioSystem: () => get<SystemLoad>("/studio/system"),
  studioTemplates: () =>
    get<{ caption_styles: Record<string, unknown>; templates: { id: string }[] }>(
      "/studio/templates",
    ),
  studioRecordingUrl: (id: string) => `${browserBase()}/studio/recordings/${id}/file`,
  studioSsd: () => get<SsdResponse>("/studio/ssd"),
  studioSsdImport: (path: string, release = true) =>
    post<{
      recording_id: string;
      filename: string;
      duration_seconds: number;
      width: number;
      height: number;
      released?: boolean;
    }>("/studio/ssd/import", { path, release }),

  // --- first-run wizard --------------------------------------------------
  wizard: () => get<WizardState>("/admin/wizard"),
  saveWizardStep: (step: string, status: string, detail?: string) =>
    post<WizardState>(`/admin/wizard/${step}`, { status, detail }),

  // --- engine activity ---------------------------------------------------
  engineEvents: (limit = 20) => get<{ items: EngineEvent[] }>(`/admin/engine-events?limit=${limit}`),

  // --- projects ---------------------------------------------------------
  platforms: () => get<{ items: Platform[]; default: string }>("/platforms"),
  projects: () => get<{ items: Project[] }>("/projects"),
  project: (id: string) => get<Project>(`/projects/${id}`),
  createProject: (name: string, game_id?: string, platform?: string) =>
    post<Project>("/projects", { name, game_id, platform }),
  createProjectFromIdea: (idea_id: string) =>
    post<Project & { duplicate?: boolean }>("/projects/from-idea", { idea_id }),
  attachProject: (id: string, recording_id: string) =>
    post<Project>(`/projects/${id}/attach`, { recording_id }),
  queueProject: (id: string, vision?: boolean, platform?: string) =>
    post<{ queued: boolean; project_id: string; state: Project }>(
      `/projects/${id}/queue`,
      { vision, platform },
    ),
  setProjectVision: (id: string, vision: boolean) =>
    post<Project>(`/projects/${id}/vision`, { vision }),
  deleteProject: (id: string) => del(`/projects/${id}`),

  // --- automatic upload-to-Shorts pipeline -----------------------------
  pipelineUpload: (file: File, platform?: string) => {
    const form = new FormData();
    form.append("file", file);
    if (platform) form.append("platform", platform);
    const headers: Record<string, string> = {};
    const csrf = csrfToken();
    if (csrf) headers["X-CSRF-Token"] = csrf;
    return fetch(`${base()}/pipeline/upload`, {
      method: "POST",
      headers,
      body: form,
    }).then(async (r) => {
      if (!r.ok) throw new ApiError(r.status, await r.text());
      return r.json();
    });
  },
  pipelines: () => get<{ items: PipelineRun[] }>("/pipeline"),
  pipeline: (run_id: string) =>
    get<{
      run: PipelineRun;
      candidates: PipelineCandidate[];
      clips: PipelineClip[];
    }>(`/pipeline/${run_id}`),
  pipelineTimestamps: (run_id: string, timestamps: { start: number; end: number }[]) =>
    post<{ added: number; ignored: string[] }>(`/pipeline/${run_id}/timestamps`, {
      timestamps,
    }),
  pipelineResume: (run_id: string) =>
    post<{ run_id: string; state: string }>(`/pipeline/${run_id}/resume`, {}),
  pipelineThumbUrl: (run_id: string, candidate_id: string) =>
    `${browserBase()}/pipeline/${run_id}/candidates/${candidate_id}/thumb`,

  // --- community -------------------------------------------------------
  reportError: (message: string, stack?: string | null, path?: string) =>
    post<{ ok: boolean }>("/client-error", { message, stack, path }),
  adminErrors: () => get<{ items: ErrorReport[] }>("/admin/errors"),
  leaderboard: (id: string, params = "") =>
    get<List<{ rank: number; user_id: string; display_name: string; result_value: number | null; clip_id: string | null }>>(
      `/missions/${id}/leaderboard${params}`,
    ),
  publicMission: (slug: string) =>
    get<{ slug: string; card: MissionCard; attempts: unknown[] }>(`/m/${slug}`),
  creator: (id: string) =>
    get<List<{ mission_id: string; result_value: number | null; clip_id: string | null; card: { question?: string } }>>(
      `/creators/${id}`,
    ),
};
