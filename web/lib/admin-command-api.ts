import { dashboardRequest } from "./dashboard-api";

/**
 * The admin command center's measured numbers (`GET /admin/command`) and the
 * channel roster (`GET /admin/command/channels`). Admin-only on the server.
 * A `null` rate or duration means "not measured yet": show an em dash, never 0.
 */

export type CommandData = {
  window_days: number;
  creators: { total: number; active_7d: number; admins: number; locked: number };
  channels: { total: number; with_persona: number; with_strategy: number; verified: number };
  output: {
    ideas_today: number;
    ideas_24h: number;
    ideas_7d: number;
    scripts_today: number;
    scripts_24h: number;
    scripts_7d: number;
    scripts_failed_7d: number;
  };
  research: {
    by_status: Record<string, number>;
    succeeded: number;
    failed: number;
    finished: number;
    rate: number | null;
  };
  first_idea: { measured: number; median_seconds: number | null };
  recovery: { resumed: number; recovered: number };
  job_times: { kind: string; done: number; median_seconds: number | null }[];
  models: { model: string; calls: number; errors: number; tokens_per_second: number | null }[];
  failure_causes: { key: string; cause: string; count: number }[];
  audit: { action: string; target_type: string | null; actor: string | null; at: string | null }[];
};

export type CommandChannel = {
  id: string;
  name: string;
  handle: string | null;
  platform: string | null;
  avatar_url: string | null;
  avatar_color: string | null;
  connection: "planned" | "public" | "verified";
  ownership_state: string | null;
  persona_version: number;
  strategy_version: number;
  onboarding_done: boolean;
  created_at: string | null;
  owner_id: string | null;
  owner: string | null;
  /** True when the signed-in admin owns the channel: only then can they act on it. */
  mine: boolean;
  interests: number;
  favorites: number;
  references: number;
  active_runs: number;
  last_run: { status: string | null; at: string | null } | null;
  ideas: {
    total: number;
    to_review: number;
    approved: number;
    scripts_ready: number;
    scripts_pending: number;
    in_production: number;
    published: number;
  };
  readiness: { ready: boolean; missing: string[] };
};

export const commandApi = {
  load: () => dashboardRequest<CommandData>("GET", "/admin/command"),
  channels: () => dashboardRequest<{ items: CommandChannel[]; total: number }>("GET", "/admin/command/channels"),
};

/** "4 min", "1 h 12 min", or an em dash when nothing was measured. */
export function duration(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return "—";
  if (seconds < 90) return `${Math.round(seconds)} s`;
  const m = Math.round(seconds / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
}

/** "50%", or an em dash when the rate has no finished runs behind it. */
export function percent(rate: number | null | undefined): string {
  return rate == null || !Number.isFinite(rate) ? "—" : `${Math.round(rate * 100)}%`;
}

/** Stored concepts the model wrote that have not been delivered as ideas. */
export type RecoveryStatus = { waiting: number; delivered: number; rejected: number };
export type RecoveryResult = {
  examined: number;
  created: number;
  already_ideas: number;
  rejected: number;
  held: number;
  near_duplicates: number;
  no_channel: number;
  ideas: { id: string | null; title: string; defects: string[] }[];
};

/** Turn stored concepts into exploratory ideas. Nothing is regenerated. */
export const recoveryApi = {
  status: (channelId: string) =>
    dashboardRequest<RecoveryStatus>("GET", `/me/channels/${channelId}/candidates/recovery`),
  recover: (channelId: string, more = false) =>
    dashboardRequest<RecoveryResult>("POST", `/me/channels/${channelId}/candidates/recover`, { more }),
  adminStatus: () => dashboardRequest<RecoveryStatus>("GET", "/admin/candidates/recovery"),
  adminRecover: () => dashboardRequest<RecoveryResult>("POST", "/admin/candidates/recover", {}),
};
