// Shared rules for showing research as it happens: which runs are still live,
// how an idea's state reads as a chip, what a finished run honestly produced,
// and what a run's sources actually did. Used by the dashboard, the channel
// page and the /research feed so the three never disagree.
import type { RunSources, SourceNote } from "./dashboard-api";

/** Run states that are still in flight. `waiting` = parked for the local worker. */
export const ACTIVE_RUN = new Set(["queued", "running", "waiting", "waiting_for_worker", "pending"]);
export const DONE_RUN = new Set(["done", "partially_completed", "budget_exhausted", "completed"]);
export const LIVE_POLL_MS = 5_000;

export const isActiveRun = (status: string | null | undefined): boolean => !!status && ACTIVE_RUN.has(status);

export type ChipTone = "muted" | "accent" | "needs" | "success" | "danger";

const CHIP: Record<string, { label: string; tone: ChipTone }> = {
  researching: { label: "Researching", tone: "accent" },
  generating_script: { label: "Generating script", tone: "accent" },
  ready_to_review: { label: "Ready to review", tone: "needs" },
  needs_fact_check: { label: "Needs fact-check", tone: "needs" },
  script_failed: { label: "Script failed", tone: "danger" },
  approved: { label: "Approved", tone: "success" },
  assigned: { label: "Assigned", tone: "muted" },
  recorded: { label: "Recorded", tone: "muted" },
  ready_to_publish: { label: "Ready to publish", tone: "success" },
  rejected: { label: "Rejected", tone: "danger" },
};

/** The status chip of an idea. The script state wins while it is in flight. */
export function ideaChip(idea: {
  display_status?: string | null;
  script_state?: string | null;
  status?: string | null;
}): { label: string; tone: ChipTone } | null {
  const settled = idea.status === "rejected" || idea.status === "approved";
  if (!settled && idea.script_state === "failed") return CHIP.script_failed;
  if (!settled && idea.script_state === "generating") return CHIP.generating_script;
  const key = idea.display_status || idea.status;
  if (!key) return null;
  return CHIP[key] ?? { label: key.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase()), tone: "muted" };
}

type RunLike = {
  status: string;
  stage?: string | null;
  ideas_count?: number | null;
  error?: string | null;
  outcome?: string | null;
  result?: {
    no_new_opportunities?: boolean | null;
    idea_ids?: unknown[] | null;
    outcome?: string | null;
  } | null;
};

/** The pipeline's internal stage keys, in the words a creator expects. */
export const RUN_STAGE_LABELS: Record<string, string> = {
  queued: "Queued",
  plan: "Planning the research",
  retrieve: "Retrieving sources",
  demand: "Measuring demand",
  cluster: "Clustering evidence",
  gap: "Looking for gaps",
  qualify: "Qualifying opportunities",
  ideate: "Generating ideas",
  angle: "Finding angles",
  gate: "Applying editorial gates",
  script: "Writing scripts",
  validate: "Checking claims",
  save: "Saving ideas",
  inference: "Waiting on a model call",
};

export const runStageLabel = (stage: string | null | undefined): string | null =>
  (stage && RUN_STAGE_LABELS[stage]) || null;

/** One honest line for a run, and its toast tone. */
export function runOutcome(run: RunLike): { text: string; tone: "success" | "danger" | "info" } {
  const status = run.status;
  if (status === "failed") {
    return { text: run.error ? `Research failed: ${run.error}` : "Research failed", tone: "danger" };
  }
  if (status === "cancelled" || status === "canceled") {
    return { text: "Research cancelled — anything already found is kept", tone: "info" };
  }
  if (status === "interrupted") {
    return { text: "Research interrupted — partial results were saved", tone: "info" };
  }
  if (status === "paused") {
    return { text: "Research paused — resume it from its last checkpoint", tone: "info" };
  }
  if (status === "waiting" || status === "waiting_for_worker") {
    return { text: "Waiting for your computer to come online", tone: "info" };
  }
  if (status === "budget_exhausted") {
    return { text: "Research stopped at the time budget — partial results saved", tone: "info" };
  }

  const outcome = run.outcome ?? run.result?.outcome ?? null;
  const ids = run.result?.idea_ids;
  const n = Array.isArray(ids) ? ids.length : (run.ideas_count ?? null);
  if (outcome === "PROVIDER_UNAVAILABLE") {
    return { text: "Finished, but the AI provider was unavailable — no new ideas", tone: "danger" };
  }
  if (outcome === "NO_QUALIFIED_OPPORTUNITY") {
    return { text: "Finished with exploratory work — no idea cleared the bar", tone: "info" };
  }
  if (outcome === "EXPLORATORY") {
    return { text: "Finished — exploratory ideas only, none fully qualified", tone: "info" };
  }
  if (run.result?.no_new_opportunities === true || (status === "done" && n === 0)) {
    return { text: "No new qualified ideas this time", tone: "info" };
  }
  if (n != null && n > 0) {
    const qualified = outcome === "COMPLETE" || outcome === "PARTIAL";
    const suffix = qualified || outcome == null ? "" : ", none fully qualified";
    return {
      text: `Research finished — ${n} new ${n === 1 ? "idea" : "ideas"}${suffix}`,
      tone: qualified || outcome == null ? "success" : "info",
    };
  }
  return { text: "Research finished", tone: "success" };
}

/* ------------------------------------------------------------ run sources */

type Loose = Record<string, unknown>;
const isObj = (v: unknown): v is Loose => !!v && typeof v === "object" && !Array.isArray(v);
const numOf = (...values: unknown[]): number | null => {
  for (const v of values) if (typeof v === "number" && Number.isFinite(v)) return v;
  return null;
};

function names(v: unknown): string[] {
  const out: string[] = [];
  for (const item of Array.isArray(v) ? v : []) {
    const name = typeof item === "string" ? item : isObj(item) ? (item.source ?? item.provider) : null;
    if (typeof name === "string" && name && !out.includes(name)) out.push(name);
  }
  return out;
}

function notes(v: unknown): SourceNote[] {
  const list: unknown[] = Array.isArray(v)
    ? v
    : isObj(v)
      ? Object.entries(v).map(([source, info]) => (isObj(info) ? { source, ...info } : { source, reason: info }))
      : [];
  const out: SourceNote[] = [];
  for (const item of list) {
    if (typeof item === "string") {
      out.push({ source: item, reason: null });
      continue;
    }
    if (!isObj(item)) continue;
    const source = item.source ?? item.provider;
    if (typeof source !== "string" || !source) continue;
    const reason = item.reason ?? item.error;
    out.push({
      source,
      reason: typeof reason === "string" ? reason : null,
      detail: typeof item.detail === "string" ? item.detail : null,
      count: typeof item.count === "number" ? item.count : null,
    });
  }
  return out;
}

const CREDENTIAL = /credential|api[ _]key|not configured|missing key|no key|token|unauthor/i;

/**
 * Sources selected vs actually queried for a serialized research run
 * (`GET /me/channels/{id}/research`). Reads what the run records today
 * (`source_plan`, `sources_skipped`, `failures`, `counters.requests`,
 * `counters.requests_by_provider`, `counters.evidence`) and, when present, the
 * newer `coverage` object / `queried` list. Nothing is inferred: a number the
 * run did not record stays `null`.
 */
export function runSourcesOf(run: Loose): RunSources | null {
  const counters = isObj(run.counters) ? run.counters : {};
  const coverage = isObj(run.coverage) ? run.coverage : isObj(counters.coverage) ? counters.coverage : {};
  const selected = names(run.source_plan).length
    ? names(run.source_plan)
    : names(coverage.selected).length
      ? names(coverage.selected)
      : names(counters.source_plan);
  const skipped = notes(coverage.skipped ?? run.sources_skipped ?? counters.sources_skipped);
  // Script failures are about the model, not a source: they are shown elsewhere.
  const failed = notes(coverage.failed ?? coverage.failures ?? run.failures ?? counters.failures).filter(
    (f) => f.source !== "script" && f.source !== "run",
  );
  const byProvider = isObj(counters.requests_by_provider) ? counters.requests_by_provider : null;
  let queried: string[] | null = names(coverage.queried ?? run.queried ?? counters.queried);
  if (queried.length === 0) {
    queried = byProvider
      ? Object.entries(byProvider)
          .filter(([, n]) => typeof n === "number" && n > 0)
          .map(([k]) => k)
      : Object.keys(coverage).length
        ? []
        : null;
  }
  let missing = names(coverage.missing_credentials ?? run.missing_credentials ?? counters.missing_credentials);
  if (missing.length === 0) missing = skipped.filter((x) => CREDENTIAL.test(x.reason ?? "")).map((x) => x.source);
  const requests = numOf(coverage.requests, counters.requests);
  let successful = numOf(coverage.successful_requests, coverage.successful, counters.successful_requests);
  if (successful == null && requests != null) {
    successful = Math.max(0, requests - failed.reduce((sum, f) => sum + (f.count ?? 1), 0));
  }
  const evidence = numOf(coverage.evidence, counters.evidence);
  const socialcrawlCredits = numOf(
    coverage.socialcrawl_credits_used,
    counters.socialcrawl_credits_used,
  );
  const socialcrawlRequests = numOf(
    coverage.socialcrawl_requests,
    counters.socialcrawl_requests,
  );
  if (
    !selected.length &&
    !queried?.length &&
    !skipped.length &&
    !failed.length &&
    requests == null &&
    evidence == null &&
    socialcrawlCredits == null
  ) {
    return null;
  }
  const flat = Object.fromEntries(
    Object.entries(coverage).filter(([, v]) => v === null || ["string", "number", "boolean"].includes(typeof v)),
  ) as NonNullable<RunSources["coverage"]>;
  return {
    selected,
    queried,
    skipped,
    failed,
    missing_credentials: missing,
    requests,
    successful_requests: successful,
    evidence,
    socialcrawl_credits_used: socialcrawlCredits,
    socialcrawl_requests: socialcrawlRequests,
    coverage: Object.keys(flat).length ? flat : null,
  };
}

/** Script failures recorded on a run (model-side, not a source). */
export function scriptFailuresOf(run: Loose): string[] {
  const out: string[] = [];
  for (const f of notes(run.failures)) {
    if (f.source === "script") out.push([f.detail, f.reason].filter(Boolean).join(" — ") || "script failed");
  }
  return out;
}
