// Domain types the UI consumes. `api-types.ts` is generated from
// contracts/openapi.yaml by `make types`; keep the two in step when the
// contract changes.

export type Role = "admin" | "creator";

export type Me = {
  id: string;
  email: string | null;
  display_name: string | null;
  role: Role;
};

export type MissionCard = {
  id: string;
  question: string;
  hook_text: string;
  setup: string;
  win_condition: string;
  result_type: string;
  est_minutes: number;
  title_options: string[];
  mode: string;
  status: string;
  evidence: { askers: number; source_video_ids: string[] };
  policy: { spoiler: boolean; online_exploit: boolean };
};

export type Today = {
  date: string;
  daily: MissionCard | null;
  picks: MissionCard[];
  accepted: Record<string, string>;
  assignments?: { id: string; mission_id: string; state: string }[];
};

export type MissionSource = {
  kind: "youtube" | "reddit" | "news" | string;
  title: string;
  url: string;
  external_id: string | null;
  published_at: string | null;
};

export type PoolEntry = {
  id: string;
  card: MissionCard;
  score: number;
  state: "candidate" | "unverified" | "rejected";
  sources?: MissionSource[];
};

export type Game = {
  id: string;
  slug: string;
  name: string;
  external_id: string | null;
  source: string;
  genre: string | null;
  release_date: string | null;
  art_url: string | null;
  enabled: boolean;
  created_at: string;
  candidates?: number;
  approved?: number;
  gamers?: number;
  last_run?: {
    id: string;
    status: string;
    stage: string | null;
    detail: string | null;
    ideas_count: number;
    fallback: boolean;
    source_fallback?: boolean;
    ai_fallback?: boolean;
    created_at: string;
  } | null;
};

export type GameSearchEntry = {
  slug: string;
  name: string;
  external_id: string | null;
  genre: string | null;
  release_date: string | null;
  art_url: string | null;
};

export type PlatformRule = {
  id: string;
  rule_id: string;
  slug: string;
  platform: string;
  format: string;
  category: string;
  version: number;
  statement: string;
  evidence_level: "A" | "B" | "C" | "D" | "E";
  source_urls: string[];
  verified_at: string | null;
  review_due_at: string | null;
  applicability: Record<string, unknown>;
  default_weight: number;
  configurable_weight: number;
  enforcement_type: string;
  limitations: string | null;
  status: string;
  change_note: string | null;
  created_at: string | null;
  published_at: string | null;
};

export type EditorialBlock = {
  algorithm_version: string;
  score: number;
  verdict: "PROMISING" | "VIABLE" | "WEAK" | "REJECTED";
  rejected: boolean;
  coverage: number;
  uncertainty: number;
  breakdown?: Record<string, { rating: number; weight: number; evidenced: boolean }>;
};

export type TopicCandidate = {
  title: string;
  angle: string;
  audience: string;
  why_now: string;
  hook: string;
  promise: string;
  sources: string[];
  editorial: EditorialBlock;
};

export type TopicResult = {
  topic_id: string;
  topic_name: string;
  counters: Record<string, unknown>;
  lifecycle: Record<string, unknown>;
  clusters: { key: string; title: string; members: number; providers: string[] }[];
  candidates: TopicCandidate[];
  ai_fallback: boolean;
  demand_signals?: string[];
  demand_counts?: Record<string, number>;
  gap_trace?: { round: number; added: number; gaps: { query: string; purpose: string; added: number }[] }[];
  rejected?: { title: string; gates: string[]; classification?: string | null }[];
};

export type Topic = {
  id: string;
  slug: string;
  name: string;
  categories: string[];
  keywords: string[];
  region: string | null;
  language: string | null;
  enabled: boolean;
};

export type EvidenceItem = {
  provider: string;
  method: string;
  source_url: string;
  external_id: string | null;
  title: string;
  summary: string | null;
  published_at: string | null;
  retrieved_at: string | null;
  allowed_usage: string;
  fingerprint: string;
};

export type TopicRun = {
  id: string;
  topic_id: string | null;
  status: string;
  stage: string | null;
  detail: string | null;
  counters: Record<string, number>;
  source_counts: Record<string, number>;
  ideas_count: number;
  fallback: boolean;
  error: string | null;
  result: TopicResult | null;
  channel_id?: string | null;
  mode?: string;
  checkpoints?: string[];
  job_id?: string | null;
  cancel_requested?: boolean;
  created_at: string | null;
  finished_at: string | null;
};

export type TopicDetail = {
  topic: Topic;
  evidence: EvidenceItem[];
  runs: TopicRun[];
  qualification: Record<string, unknown>;
};

export type ResearchRun = {
  id: string;
  game_id: string;
  game_name: string;
  status: string;
  stage: string | null;
  detail: string | null;
  source_counts: Record<string, number>;
  ideas_count: number;
  fallback: boolean;
  source_fallback: boolean;
  ai_fallback: boolean;
  error: string | null;
  created_at: string;
  finished_at: string | null;
};

export type GameProfile = {
  game: Game;
  candidates: PoolEntry[];
  approved: PoolEntry[];
  assigned: {
    assignment_id: string;
    user_id: string;
    display_name: string;
    state: string;
    date: string;
    mission_id: string;
  }[];
  runs: ResearchRun[];
};

export type List<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};

export type Clip = {
  id: string;
  assignment_id: string | null;
  file_key: string | null;
  title: string | null;
  state: "queued" | "rendering" | "ready" | "approved" | "posted" | "discarded" | "failed";
  template: string | null;
  duration_seconds: number | null;
  stage: string | null;
  progress: number;
  error: string | null;
  layout: string | null;
  caption_style: string | null;
  voice_over: boolean;
  voice: string | null;
  export_title: string | null;
  export_description: string | null;
  export_tags: string[] | null;
  transcript: { start: number; end: number; text: string }[] | null;
  commentary?: string | null;
  platform?: string;
  download_url: string | null;
  thumb_url?: string | null;
};

export type SsdVideo = {
  name: string;
  path: string;
  size_bytes: number;
  duration_seconds?: number;
  width?: number;
  height?: number;
  error?: string;
};

export type SsdDrive = {
  name: string;
  path: string;
  error?: string;
  videos: SsdVideo[];
};

export type SsdResponse = {
  enabled: boolean;
  reason?: string;
  error?: string;
  how_to?: string;
  mount?: string;
  drives: SsdDrive[];
};

export type ObsStatus = {
  enabled: boolean;
  connected: boolean;
  error?: string;
  detail?: string;
  how_to_enable?: string;
  obs_version?: string;
  websocket_version?: string;
  rpc_version?: number;
  streaming?: boolean;
  recording?: boolean;
  record_paused?: boolean;
  scene?: string;
  audio_inputs?: { name: string; muted: boolean }[];
};

export type Mark = {
  id: string;
  assignment_id: string;
  kind: string;
  stream_time: number;
  result: string | null;
};

export type Attempt = {
  rank: number;
  user_id: string;
  result_value: number | null;
  clip_id: string | null;
};

export type Stream = {
  id: string;
  rtmp_url: string;
  stream_key: string;
};

export type HistoryEntry = {
  mission_id: string;
  date: string;
  state: string;
  result_value: number | null;
  clip_id: string | null;
  clip_state: string | null;
  duration_seconds: number | null;
  question?: string | null;
};

export type Results = {
  clips: {
    clip_id: string;
    title: string | null;
    views: number;
    avg_view_percentage: number | null;
    swiped: number;
    saves: number;
    shares: number;
    source: string;
  }[];
  by_type: {
    mode: string;
    clips: number;
    views: number;
    avg_view_percentage?: number | null;
    swiped: number;
    saves: number;
    shares: number;
  }[];
  leading: {
    views: number;
    swiped: number;
    swipe_through_rate: number | null;
    saves: number;
    shares: number;
    saves_per_1000: number | null;
    shares_per_1000: number | null;
  };
};

export type Settings = {
  plan: "free" | "paid";
  clips_used: number;
  clips_limit: number;
  caption_style: string;
  layout_preference: string;
  voice_over_default: boolean;
  voice: string | null;
};

export type Suggestion = {
  suggestions: MissionCard[];
  fallback: boolean;
  notice?: string;
};

export type EditorResult = {
  hook_text: string;
  win_condition: string;
  title_spoiler?: boolean;
  fallback: boolean;
  notice?: string;
};

export type ReviewAssessment =
  | "UNRATED"
  | "PARTIALLY_EVALUATED"
  | "EVALUATED"
  | "REJECTED"
  | "EVALUATION_FAILED";

export type ReviewResult = {
  hook_line: string;
  /** null when no model produced a score; never an invented number. */
  score: number | null;
  assessment: ReviewAssessment;
  weaknesses: string[];
  beats: { start: number; end: number }[];
  fallback: boolean;
  notice?: string;
};

export type ClipExport = {
  titles: string[];
  description: string;
  tags: string[];
  fallback: boolean;
  notice?: string;
};

export type HelpAnswer = {
  answer: string;
  fallback: boolean;
  notice?: string;
};

export type VoiceOver = {
  id: string;
  state: string;
  voice: string;
  text: string;
  audio_url: string | null;
};

export type TourProgress = {
  tour_id: string;
  step_index: number;
  completed: boolean;
  skipped: boolean;
};

export type User = {
  id: string;
  email: string | null;
  display_name: string | null;
  role: Role;
  created_at: string;
  last_login_at: string | null;
  locked: boolean;
};

export type Invite = {
  id: string;
  code: string;
  email: string | null;
  url?: string;
  created_at: string;
  expires_at: string;
  used: boolean;
  revoked: boolean;
};

export type Job = {
  id: string;
  kind: string;
  state: string;
  attempts: number;
  retry_count: number;
  error: string | null;
  payload: Record<string, unknown>;
  updated_at: string;
  stage?: string | null;
  capability?: string | null;
  user_id?: string | null;
  result?: Record<string, unknown> | null;
};

export type AuditEntry = {
  id: string;
  actor_id: string | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  meta: Record<string, unknown>;
  created_at: string;
  actor_name?: string | null;
};

export type AiUsage = {
  id: string;
  user_id: string | null;
  page: string;
  kind: string;
  provider: string;
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  latency_ms: number;
  fallback: boolean;
  created_at: string;
};

export type AiConfig = {
  provider: string;
  base_url: string;
  model: string;
  key_present: boolean;
  configured: boolean;
};

export type IntegrationKey = {
  name: string;
  label: string;
  group: string;
  docs: string;
  env_var: string;
  masked: string;
  configured: boolean;
  source: "stored" | "env" | "none";
  status: "connected" | "invalid" | "unreachable" | "untested";
  status_detail: string | null;
  tested_at: string | null;
};

export type KeyStatusResponse = {
  integrations: IntegrationKey[];
  research_sources_configured: boolean;
};

export type KeyTestResponse = {
  ok: boolean;
  status: IntegrationKey["status"];
  detail: string;
};

export type StudioCandidate = {
  id: string;
  start: number;
  end: number;
  score: number;
  reasons: string[];
  state: string;
  template_id: string | null;
  clip_id: string | null;
  /** audio = the cheap detector; vision = the sampled VLM pass. */
  source?: "audio" | "vision";
  thumb_url?: string | null;
};

export type StudioRecording = {
  recording: {
    id: string;
    filename: string;
    duration_seconds: number;
    width: number;
    height: number;
  };
  compute: {
    whisper_device: string | null;
    whisper_compute_type: string | null;
    encoder: string | null;
    gpu: boolean;
  };
  vision: {
    model: string | null;
    seconds_added: number | null;
  };
  job: { kind: string; state: string; stage: string | null } | null;
  candidates: StudioCandidate[];
};

export type EngineEvent = {
  id: string;
  kind: string;
  detail: string | null;
  created_at: string | null;
};

export type WizardStep = {
  id: string;
  title: string;
  body: string;
  help: string;
  status: "pending" | "done" | "failed";
  detail: string | null;
  updated_at: string | null;
};

export type WizardState = {
  steps: WizardStep[];
  ready: boolean;
  next: string | null;
};

export type Platform = {
  id: string;
  label: string;
  aspect: string;
  width: number;
  height: number;
  min_seconds: number;
  max_seconds: number;
  hook_seconds: number;
  caption_style: string;
  hint: string;
};

export type Project = {
  id: string;
  name: string;
  game_id: string | null;
  idea_id: string | null;
  recording_id: string | null;
  stream_id: string | null;
  vision: boolean;
  platform?: string;
  stage: "planned" | "recording" | "imported" | "analyzing" | "clips_ready" | "reviewed" | "exported";
  stage_index: number;
  progress: number;
  stage_note: string | null;
  candidates: number;
  clips: { ready: number; total: number; reviewed: number };
  pipeline?: PipelineRun | null;
  queued: boolean;
  queue_position: number | null;
  created_at: string | null;
  updated_at: string | null;
};

export type PipelineRun = {
  id: string;
  project_id?: string;
  state: "queued" | "running" | "paused" | "done" | "failed";
  stage: string;
  progress: number;
  action: string;
  eta_seconds: number | null;
  remaining_seconds: number | null;
  model_loaded: string;
  platform?: string;
  stage_timings: Record<string, number>;
  compute_path: string;
  error: string | null;
  no_speech: boolean;
  name?: string;
  created_at?: string | null;
  finished_at?: string | null;
};

export type PipelineCandidate = {
  id: string;
  start: number;
  end: number;
  cheap_score: number;
  vision_score: number | null;
  final_score: number;
  reasons: string[];
  vision_reason: string | null;
  origin: "ai" | "user";
  selected: boolean;
  status: string;
  label?: string | null;
  hook?: string | null;
  reason?: string | null;
  scores?: Record<string, number> | null;
  composite?: number | null;
  thumb_url: string | null;
  clip_id: string | null;
  error: string | null;
};

export type PipelineClip = {
  id: string;
  state: string;
  duration_seconds: number | null;
  title: string | null;
  layout: string | null;
  caption_style: string | null;
  platform?: string;
  thumb_url: string;
  download_url: string;
};

export type ErrorReport = {
  id: string;
  message: string;
  path: string | null;
  created_at: string;
  user: string | null;
};

export type SystemLoad = {
  cpu_percent: number;
  memory_percent: number;
  gpu: {
    utilization_percent: number;
    memory_used_mb: number;
    memory_total_mb: number;
  } | null;
};

export type OllamaModel = {
  name: string;
  size_bytes: number;
  modified_at: string | null;
};

export type RunningModel = {
  name: string;
  size_bytes: number;
  size_vram_bytes: number;
  expires_at: string | null;
  /** Context window the engine allocated, in tokens. */
  context?: number;
};

export type HostMemory = {
  total_bytes: number;
  used_bytes: number;
  percent: number;
};

export type MlxState = {
  model: string;
  transcribing: boolean;
  last_elapsed_s: number | null;
  peak_memory_bytes: number | null;
  downloaded: boolean;
  error: string | null;
};

export type ModelProvider = {
  llm_provider: string;
  llm_model: string;
  llm_base_url: string;
  configured: boolean;
  asr: string;
  mlx_model: string;
  vision_model: string;
};

export type ModelInventoryEntry = {
  params?: string;
  active_params?: string;
  size_gb?: number;
  resident_gb?: number;
  context?: number;
  quant?: string;
  license?: string;
  capabilities?: string[];
  quality?: Record<string, number>;
  available?: boolean;
  measured_2026_12_05?: { creative_tok_s?: number; reasoning_tok_s?: number;
                           schema_valid?: string; [k: string]: unknown };
  note?: string;
  installed: boolean;
  footprint_gb?: number | null;
  footprint_measured?: boolean;
  usage?: { calls: number; tokens: number; last_used: string | null;
            mean_latency_ms?: number; mean_prompt_tokens?: number;
            mean_completion_tokens?: number; fallback_pct?: number };
};

export type ModelAssignment = {
  kind: string;
  capability: string;
  model: string | null;
  /** Context window this job kind is allowed, in tokens. */
  context?: number | null;
};

export type ModelStatus = {
  bridge: "up" | "down";
  error: string | null;
  provider: ModelProvider;
  engine: {
    compute: string;
    model: string;
    ollama: {
      available: boolean;
      error: string | null;
      models: OllamaModel[];
      running: RunningModel[];
    };
    mlx: MlxState;
    host: HostMemory;
  } | null;
  inventory?: Record<string, ModelInventoryEntry>;
  assignments?: ModelAssignment[];
  profiles?: Record<string, { max_resident_gb?: number; note?: string }>;
  router?: { available_gb: number | null; resident_models: string[] };
  /** Per-kind context windows, and the default for anything unlisted. */
  context_budgets?: Record<string, number>;
  context_default?: number;
};

export type PullTask = {
  id: string;
  name: string;
  done: boolean;
  progress: number;
  status: string;
  error: string | null;
};

export type CalendarEntry = {
  id: string;
  clip_id: string;
  date: string;
  platform: string;
  state: string;
  title: string;
  duration_seconds: number | null;
};

export type CalendarResponse = {
  month: string;
  entries: CalendarEntry[];
  unscheduled: { id: string; title: string; duration_seconds: number | null }[];
  warnings: string[];
  daily_limit: number;
  platforms: Record<string, string>;
  gated: string[];
};

export type AdminClip = {
  id: string;
  title: string | null;
  state: string;
  duration_seconds: number | null;
  created_at: string;
};

export type LongForm = {
  id: string;
  title: string;
  state: string;
  clip_ids: string[];
  error?: string | null;
  created_at: string;
  intro?: string | null;
  outro?: string | null;
  download_url?: string | null;
};

export type ProviderStatus = {
  env: {
    llm_provider: string;
    llm_model: string;
    llm_base_url: string;
    configured: boolean;
  };
  stored: Record<string, string | null>;
  effective: {
    llm_provider: string;
    llm_model: string;
    llm_base_url: string;
    asr: string;
    configured: boolean;
  };
};

export type ResultClip = {
  clip_id: string;
  title: string | null;
  views: number;
  avg_view_percentage: number | null;
  swiped: number;
  saves: number;
};

export type AdminOverview = {
  generated_at: string;
  jobs: {
    counts: Record<string, number>;
    active: Job[];
    running: number;
    failed: number;
  };
  research: { active: ResearchRun[]; recent: ResearchRun[] };
  projects: Project[];
  pool: { candidate: number; unverified: number; rejected: number };
  keys: {
    research_sources_configured: boolean;
    failing: string[];
    unreachable: string[];
    integrations: IntegrationKey[];
  };
  system: SystemLoad | null;
  activity: EngineEvent[];
  results: { best: ResultClip | null; worst: ResultClip | null; total_views: number };
  clips_today: number;
  users: { total: number; admins: number; locked: number };
  invites: { open: number };
};

// --- Creator intelligence (Cycle 3) ---------------------------------------

export type Claim = {
  text: string;
  source_ids: string[];
  status?: string;
  reason?: string;
  evidence_overlap?: number;
  validator?: string;
  validated_at?: string;
  script_version?: number;
  script_fingerprint?: string;
};

export type RepairHint = {
  text: string;
  status?: string;
  reason?: string;
  action: "attach_evidence" | "creator_supplied" | "edit_script";
  evidence_ids?: string[];
  becomes?: string | null;
  note: string;
};

export type ScriptBeat = {
  beat: string;
  narration: string;
  visual: string;
  duration_seconds: number;
};

export type ShortBrief = {
  hook: string;
  title: string;
  script: string;
  source?: string;
  from_beat?: string;
};

export type VideoScript = {
  title: string;
  why_now: string;
  audience: string;
  angle: string;
  hook: string;
  alternative_hooks: string[];
  narrative: ScriptBeat[];
  payoff: string;
  shot_list: string[];
  broll_requirements: string[];
  demo_requirements: string[];
  thumbnail_concept: string;
  alternative_titles: string[];
  estimated_minutes: number;
  production_effort: string;
  claims: Claim[];
  claim_validation?: Claim[];
  sources?: string[];
  /** Planned short-form cuts derived from the long-form script. */
  shorts?: ShortBrief[];
  /** Packaging fields still filling after the narration was saved. */
  package_pending?: string[];
  package_missing?: string[];
  package_error?: string | null;
};

/** Narration, packaging and recordability are separate delivery states. */
export type DeliveryState = {
  narration: "none" | "generating" | "ready";
  package: "none" | "pending" | "complete";
  recordable: boolean;
  pending_fields: string[];
};

/** (Agent F) GET /ideas and /ideas/{id}: whether every part of a finished
 *  recommendation is present. Separate from `readiness` (the fact check). */
export type RecommendationState = {
  state: "complete" | "incomplete";
  missing: { item: string; reason: string }[];
  checks: Record<string, boolean>;
};

export type VideoIdea = {
  recommendation?: RecommendationState;
  delivery?: DeliveryState;
  tier?: string;
  tier_label?: string;
  id: string;
  topic_id: string | null;
  run_id: string | null;
  fingerprint: string;
  title: string;
  angle: string;
  audience: string;
  why_now: string;
  hook: string;
  promise: string;
  platform: string;
  duration_seconds: number | null;
  language: string | null;
  production_effort: string | null;
  thumbnail_concept: string | null;
  alternative_titles: string[];
  sources: string[];
  editorial: { score?: number; verdict?: string; coverage?: number; breakdown?: Record<string, { rating: number; weighted: number; evidenced: boolean; anchor_4?: string }> };
  rules_applied: { slug: string; version: number }[];
  claims: Claim[];
  script: VideoScript | null;
  /** The Director list only needs to know a script exists. */
  has_script?: boolean;
  status: "candidate" | "approved" | "rejected" | "archived";
  current_version: number;
  edited_fields: string[];
  production_status: string;
  production_notes: string | null;
  checklist: Record<string, boolean>;
  platform_drafts: Record<string, { title?: string; description?: string }>;
  recording_id: string | null;
  owner_id: string | null;
  channel_id?: string | null;
  opportunity_type?: string | null;
  demand_signal_ids?: string[];
  angles?: { angle: string; approach?: string; why_original?: string; source?: string }[];
  gaps?: { round: number; added: number; gaps: { query: string; purpose: string; added: number }[] }[];
  qualification?: {
    algorithm_version?: string;
    classification?: string;
    gates?: string[];
    deferred_reasons?: string[];
    demand?: { observed: number; indirect: number; demand_match: boolean };
    signals?: string[];
    specificity?: { title: number; hook: number; payoff: number };
    creative?: { concept_score: number; defects: string[]; critique_fallback: boolean };
    outcome_pending?: boolean;
  };
  concept?: {
    audience_problem?: string;
    premise?: string;
    demonstration?: string;
    visible_result?: string;
    viewer_transformation?: string;
    unique_contribution?: string;
    experiment_status?: string;
  };
  creative?: { concept_score: number; defects: string[]; critique_fallback: boolean };
  assignee_id?: string | null;
  assigned_by?: string | null;
  assigned_at?: string | null;
  due_date?: string | null;
  priority?: string;
  editorial_review?: {
    review: Record<string, { rating: number; rationale: string; evidence_ids?: string[]; limitations?: string }>;
    algorithm_version: string;
  } | null;
  created_at: string | null;
  updated_at: string | null;
  versions?: { id: string; version: number; script: VideoScript; claims: Claim[]; edit_note: string | null; created_at: string | null }[];
  blocking_claims?: Claim[];
  repair_hints?: RepairHint[];
};

export type CreatorProfile = {
  id: string;
  display_name: string | null;
  expertise: string[];
  interests: string[];
  audience: string | null;
  language: string;
  region: string | null;
  goals: string[];
  preferred_formats: string[];
  production_resources: Record<string, unknown>;
  weekly_recording_minutes: number | null;
  avoid_topics: string[];
  research_timezone: string;
  research_hour: number;
  daily_research_enabled: boolean;
  /** Bounded learned preferences, including per-idea like/dislike reactions. */
  preferences: Record<string, unknown>;
};

/** Flat value or provenance-wrapped field from onboarding / Studio V2. */
export type Provenanced<T> = T | { value: T; provenance?: string | null };

export type ChannelPersona = {
  niche?: Provenanced<string>;
  audience?: Provenanced<string>;
  audience_level?: Provenanced<string>;
  expertise?: Provenanced<string[]>;
  interests?: Provenanced<string[]>;
  point_of_view?: Provenanced<string>;
  equipment?: Provenanced<string>;
  format?: Provenanced<string>;
  time_availability?: Provenanced<string>;
  language?: Provenanced<string>;
  region?: Provenanced<string>;
  goals?: Provenanced<string[]>;
  preferred_formats?: Provenanced<string[]>;
  content_pillars?: Provenanced<string[]>;
  exclusions?: Provenanced<string[]>;
  avoid_topics?: Provenanced<string[]>;
  production_resources?: Provenanced<Record<string, unknown>>;
  [key: string]: unknown;
};

export type ChannelStrategy = {
  positioning?: Provenanced<string>;
  content_pillars?: Provenanced<string[]>;
  cadence?: Provenanced<string>;
  differentiators?: Provenanced<string[]>;
  goals?: Provenanced<string[]>;
  notes?: Provenanced<string>;
  [key: string]: unknown;
};

export type Channel = {
  id: string;
  platform: string;
  channel_ref: string;
  handle: string | null;
  display_name: string | null;
  subscribers: number | null;
  connection_method: string;
  verified_ownership: boolean;
  scopes?: string[];
  persona?: ChannelPersona;
  strategy?: ChannelStrategy;
  persona_version?: number;
  strategy_version?: number;
  updated_at?: string | null;
};

export type ReferenceVideo = {
  id: string;
  source_url: string;
  title: string | null;
  note?: string | null;
};

export type ReferenceChannel = {
  id: string;
  channel_id: string;
  kind: "PUBLIC_REFERENCE" | "VERIFIED_CONNECTED" | "CREATOR_ADDED_REFERENCE" | "SYSTEM_SUGGESTED_REFERENCE";
  platform: string;
  ref: string | null;
  resolved_id?: string | null;
  resolved_handle?: string | null;
  display_name?: string | null;
  source_url?: string | null;
  avatar_url?: string | null;
  subscriber_count?: number | null;
  notes?: string | null;
  why_relevant?: string | null;
  content_pillars: string[];
  video_formats: string[];
  observations?: string | null;
  attribution?: string | null;
  freshness_at?: string | null;
  archived: boolean;
  created_by?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  videos: ReferenceVideo[];
};

export type DirectorToday = {
  generated_at: string;
  channels_requiring_attention: Channel[];
  channels: Channel[];
  leading_by_channel: {
    channel_id: string;
    channel: string | null;
    opportunity: VideoIdea | null;
    state: "VIABLE" | "NEEDS_MORE_RESEARCH" | "NO_QUALIFIED_OPPORTUNITY";
  }[];
  leading_overall: VideoIdea | null;
  review_queue: VideoIdea[];
  needs_review: VideoIdea[];
  running_research: {
    id: string; channel_id: string | null; topic_id: string | null;
    status: string; stage: string | null; detail: string | null; created_at: string | null;
  }[];
  unassigned_approved: VideoIdea[];
  active_assignments: VideoIdea[];
  overdue: VideoIdea[];
  publish_ready: VideoIdea[];
  recordings_awaiting_processing: {
    id: string; filename: string; duration_seconds: number | null;
    width: number | null; height: number | null; candidates: number;
    awaiting_processing: boolean; created_at: string | null;
  }[];
  clips_awaiting_review: {
    id: string; title: string | null; state: string; created_at: string | null;
  }[];
  worker: { state: string; detail: string | null };
};

// --- Scene visual assets (rights-aware) --------------------------------------

export type SceneAsset = {
  id: string;
  idea_id: string;
  scene_key: string;
  scene_label: string | null;
  kind: string;
  title: string;
  source_url: string | null;
  source_name: string | null;
  rights_status: string;
  attribution: string | null;
  availability: string;
  preview_url: string | null;
  purpose: string | null;
  action: string | null;
  verified_at: string | null;
  created_at: string | null;
  updated_at: string | null;
};

export type AssetScene = {
  key: string;
  index: number;
  beat: string;
  purpose: string | null;
  visual: string | null;
  broll: string | null;
  narration: string | null;
  duration_seconds: number | null;
  assets: SceneAsset[];
};

export type AssetWorkspace = {
  scenes: AssetScene[];
  unlinked: SceneAsset[];
  counts: {
    total: number;
    usable: number;
    attribution: number;
    creator_action: number;
    unknown: number;
    unavailable: number;
  };
  suggestions: {
    scene_key: string;
    scene_label: string;
    kind: string;
    rights_status: string;
    title: string;
    purpose: string | null;
    action: string | null;
    source: string;
  }[];
};

export type CreatorTopicRun = TopicRun & { checkpoints?: string[]; job_id?: string | null; cancel_requested?: boolean };

export type CreatorOverview = {
  date: string;
  profile: CreatorProfile | null;
  channels: Channel[];
  topics: { topic_id: string; latest_run: CreatorTopicRun }[];
  top_opportunities: VideoIdea[];
  production_queue: VideoIdea[];
  emerging: { topic_id: string | null; title: string; members: number; providers: string[]; newest: string | null }[];
  recent_activity: { id: string; kind: string; detail: string | null; created_at: string }[];
};

// --- Discover: YouTube-first video references (mandate §6) -------------------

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
  format: "long" | "shorts" | "unknown";
  families: string[];
  strategy: string | null;
  matched_terms: string[];
  retrieved_at: string | null;
  topic_name: string;
  topic_id: string;
};

export type DiscoveryChannel = {
  channel_id: string | null;
  channel_title: string | null;
  videos: number;
  families: string[];
  latest: string | null;
};

export type ResearchBrief = {
  topic_id: string;
  topic_name: string;
  brief: {
    video_landscape?: {
      videos?: number;
      channels?: number;
      formats?: Record<string, number>;
      families_covered?: string[];
      published?: { newest?: string | null; oldest?: string | null };
      strategies?: Record<string, number>;
    };
    channel_landscape?: DiscoveryChannel[];
    existing_formats?: Record<string, number>;
    repeated_premises?: { term: string; count: number; titles: string[] }[];
    underexplored_questions?: string[];
    audience_problems?: { problem: string; provider: string }[];
    creative_opportunities?: { kind: string; detail: string }[];
    evidence_limitations?: string[];
    provenance?: Record<string, unknown>;
  };
  counts: Record<string, unknown>;
  updated_at: string;
};

export type DiscoveryQuota = {
  used_units: number | null;
  remaining_units: number;
  reserved_units: number;
  daily_units: number;
  units_per_query: number;
  allowed_queries: number;
  note: string;
};

export type Discovery = {
  videos: DiscoveredVideo[];
  channels: DiscoveryChannel[];
  count: number;
  briefs: ResearchBrief[];
  quota: DiscoveryQuota;
};

// --- Creator memory (mandate §15: Discover is not an isolated browser) -------

export type CreativeMemoryItem = {
  kind: string;
  text: string;
  weight: number;
  source: string;
  created_at: string | null;
};

// --- Progressive creative candidates (mandate §2) ---------------------------

export type StoredCandidate = {
  id: string;
  topic_id: string;
  stage: "premise" | "concept" | "title";
  title: string;
  premise: string | null;
  archetype: string | null;
  effort: string | null;
  angle: string | null;
  hook: string | null;
  source_ids: string[];
  validation: "unvalidated" | "valid" | "rejected" | "failed_schema";
  validation_reason: string | null;
  rank: number | null;
  created_at: string;
};
