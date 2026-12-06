// Creative memory and lightweight feedback (agent F, contract #2).
// Shapes: docs/contracts/round4-F.md.
import { dashboardRequest } from "@/lib/dashboard-api";

export type FeedbackSignal =
  | "more_like_this"
  | "less_technical"
  | "funnier"
  | "more_surprising"
  | "easier_to_record"
  | "too_generic"
  | "too_difficult"
  | "different_direction"
  | "not_my_audience"
  | "liked"
  | "rejected"
  | "archived"
  | "selected_title"
  | "selected_thumbnail"
  | "script_edited"
  | "recorded"
  | "published";

/** The nine lightweight chips, in display order. */
export const FEEDBACK_CHIPS: { signal: FeedbackSignal; label: string; tone: "positive" | "steer" | "negative" }[] = [
  { signal: "more_like_this", label: "More like this", tone: "positive" },
  { signal: "funnier", label: "Funnier", tone: "steer" },
  { signal: "more_surprising", label: "More surprising", tone: "steer" },
  { signal: "less_technical", label: "Less technical", tone: "steer" },
  { signal: "easier_to_record", label: "Easier to record", tone: "steer" },
  { signal: "too_generic", label: "Too generic", tone: "negative" },
  { signal: "too_difficult", label: "Too difficult", tone: "negative" },
  { signal: "different_direction", label: "Different direction", tone: "negative" },
  { signal: "not_my_audience", label: "Not my audience", tone: "negative" },
];

export type MemoryKind =
  | "liked_pattern"
  | "rejected_pattern"
  | "preference"
  | "audience_question"
  | "production_note"
  | "open_opportunity"
  | "useful_research";

export const KIND_LABEL: Record<MemoryKind, string> = {
  liked_pattern: "What worked",
  rejected_pattern: "What to avoid",
  preference: "Preferences",
  audience_question: "Audience questions",
  production_note: "Production notes",
  open_opportunity: "Open opportunities",
  useful_research: "Useful research",
};

export type SignalResult = {
  signal: FeedbackSignal;
  learned: boolean;
  version: number;
  reason?: string | null;
  items: { kind: MemoryKind; text: string; weight: number }[];
  deltas: Record<string, number>;
};

export type MemoryItem = {
  id: string;
  kind: MemoryKind;
  text: string;
  weight: number;
  source: string;
  topic: string | null;
  evidence_count: number;
  edited: boolean;
  updated_at: string | null;
};

export type MemoryOverview = {
  channel_id: string | null;
  version: number;
  learning_enabled: boolean;
  weights: { key: string; value: number; text: string | null }[];
  items: MemoryItem[];
  versions: { version: number; reason: string; created_at: string | null }[];
  recent_signals: { signal: FeedbackSignal; note: string | null; idea_id: string | null; at: string | null }[];
  bounds: { weight: number; half_life_days: number; max_items_per_kind: number; retrieve_max: number };
};

const q = (channelId?: string | null) => (channelId ? `?channel_id=${encodeURIComponent(channelId)}` : "");

export const learningApi = {
  signal: (ideaId: string, signal: FeedbackSignal, note?: string) =>
    dashboardRequest<{ memory: SignalResult }>("POST", `/ideas/${encodeURIComponent(ideaId)}/feedback`, {
      signal,
      ...(note ? { note } : {}),
    }),
  overview: (channelId?: string | null) => dashboardRequest<MemoryOverview>("GET", `/me/memory${q(channelId)}`),
  retrieve: (purpose: string, channelId?: string | null, topic?: string) =>
    dashboardRequest<{ items: { kind: MemoryKind; text: string; weight: number; source: string }[]; prompt_block: string }>(
      "GET",
      `/me/memory/retrieve?purpose=${encodeURIComponent(purpose)}${channelId ? `&channel_id=${encodeURIComponent(channelId)}` : ""}${
        topic ? `&topic=${encodeURIComponent(topic)}` : ""
      }`,
    ),
  edit: (id: string, fields: { text?: string; weight?: number; kind?: MemoryKind }) =>
    dashboardRequest<{ version: number }>("PATCH", `/me/memory/items/${encodeURIComponent(id)}`, fields),
  remove: (id: string) => dashboardRequest<{ version: number }>("DELETE", `/me/memory/items/${encodeURIComponent(id)}`),
  add: (kind: MemoryKind, text: string, channelId?: string | null) =>
    dashboardRequest<{ id: string }>("POST", "/me/memory/items", { kind, text, channel_id: channelId ?? null }),
  forgetWeight: (key: string, channelId?: string | null) =>
    dashboardRequest<{ version: number }>("DELETE", `/me/memory/weights/${encodeURIComponent(key)}${q(channelId)}`),
  rollback: (version: number, channelId?: string | null) =>
    dashboardRequest<{ version: number }>("POST", "/me/memory/rollback", { version, channel_id: channelId ?? null }),
  setLearning: (enabled: boolean, channelId?: string | null) =>
    dashboardRequest<{ learning_enabled: boolean }>("POST", "/me/memory/learning", { enabled, channel_id: channelId ?? null }),
};
