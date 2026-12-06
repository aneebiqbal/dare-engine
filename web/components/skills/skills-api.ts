// Executable skills: catalog with measured statistics and the owner-gated
// improvement pipeline (agent F, contract #7). Shapes: docs/contracts/round4-F.md.
import { dashboardRequest } from "@/lib/dashboard-api";

export type SkillStats = {
  count: number;
  ok: number;
  failed: number;
  insufficient_evidence: number;
  weak: number;
  interrupted?: number;
  success_rate: number | null;
  p50_ms: number | null;
  p95_ms: number | null;
  last_run_at: string | null;
  provider_calls: number;
};

export type SkillVersion = {
  version: string;
  status: "active" | "candidate" | "rejected" | "retired" | "baseline" | string;
  created_at: string | null;
  activated_at: string | null;
  evaluation?: Record<string, unknown> | null;
};

export type SkillItem = {
  name: string;
  version: string;
  active_version: string;
  description: string;
  runtime: "api" | "media_worker" | string;
  owner: string;
  implementation: string | null;
  call_sites: string[];
  allowed_tools: string[];
  model: { required?: boolean; hint?: string; settings?: string[] };
  budget: { max_seconds: number; max_tokens: number; max_provider_calls: number; enforce?: string };
  params: { defaults: Record<string, unknown>; bounds: Record<string, unknown> };
  status: "operational";
  stats: Record<string, SkillStats>;
  last_error: { outcome: string; error: string | null; at: string | null; version: string } | null;
  versions: SkillVersion[];
};

export type SkillCatalog = {
  items: SkillItem[];
  not_built: { name: string; status: "not built"; reason: string }[];
  stats_source: "database" | "process_memory";
  window_days: number;
};

export type ReviewCheck = { check: string; passed: boolean; detail: string };

export type Proposal = {
  skill: string;
  proposed: boolean;
  reason?: string;
  version?: string;
  status?: "candidate" | "rejected";
  summary?: {
    active_version: string;
    active_eval_accuracy: number | null;
    candidate_eval_accuracy: number | null;
    eval_cases: number;
    train_cases: number;
    feedback_cases: number;
  };
  review?: { checks: ReviewCheck[]; passed: boolean; requires_owner_approval: boolean };
  changed?: Record<string, { from: unknown; to: unknown }>;
};

export type ImprovementItem = {
  skill: string;
  needs_improvement: boolean;
  reasons: string[];
  tunable: boolean;
  integrity_critical: boolean;
  feedback_signals: number;
  feedback_misses: { case: string; label: string }[];
};

export const skillsApi = {
  catalog: (days = 30) => dashboardRequest<SkillCatalog>("GET", `/skills?days=${days}`),
  improvement: () => dashboardRequest<{ items: ImprovementItem[] }>("GET", "/admin/skills/improvement"),
  propose: (name: string) => dashboardRequest<Proposal>("POST", `/admin/skills/${encodeURIComponent(name)}/proposals`, {}),
  activate: (name: string, version: string) =>
    dashboardRequest<{ active_version: string }>(
      "POST",
      `/admin/skills/${encodeURIComponent(name)}/versions/${encodeURIComponent(version)}/activate`,
      { confirm: true },
    ),
  reject: (name: string, version: string) =>
    dashboardRequest<unknown>(
      "POST",
      `/admin/skills/${encodeURIComponent(name)}/versions/${encodeURIComponent(version)}/reject`,
      {},
    ),
  rollback: (name: string) => dashboardRequest<unknown>("POST", `/admin/skills/${encodeURIComponent(name)}/rollback`, {}),
};
