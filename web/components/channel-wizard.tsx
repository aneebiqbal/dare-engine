"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import {
  channelApi,
  compact,
  errorText,
  pollJob,
  type AiStatus,
  type Answers,
  type Category,
  type Horizon,
  type Niche,
  type NichesResult,
  type OpportunityType,
  type PersonaField,
  type PersonaResult,
  type Provenance,
  type KnownAnswer,
  type Question,
  type QuestionsResult,
  type ResolveResult,
  type Scenario,
  type ScenariosResult,
  type SuggestedInterest,
} from "@/lib/channel-api";
import { Badge, Button, Card, Input, Mark, Notice, Skeleton, Textarea, useToast } from "@/components/ui";
import { WorkHeader } from "./work";
import { Avatar, Chip, ChoiceCard } from "./channel-chip";
import { Go, PageHead } from "./dash/kit";

const STORE_KEY = "clipdesk.channel-wizard.v1";
const STEPS = ["Start", "Category", "Niches", "Questions", "Direction", "Persona", "Interests"];

const OPPORTUNITY: Record<OpportunityType, string> = {
  CURRENT_OBSERVED_OPPORTUNITY: "Current",
  EMERGING_OPPORTUNITY: "Emerging",
  EVERGREEN_OPPORTUNITY: "Evergreen",
  LONG_TERM_HYPOTHESIS: "Long-term hypothesis",
};
const PROVENANCE: Record<Provenance, string> = {
  USER_SELECTED: "You selected",
  USER_SUPPLIED: "You wrote",
  AI_SUGGESTED: "AI suggested",
  PUBLIC_CHANNEL_OBSERVED: "From public channel",
  RESEARCH_SUPPORTED: "Supported by research",
  UNVERIFIED_HYPOTHESIS: "Unverified hypothesis",
  confirmed: "You confirmed",
  inferred: "Proposed",
  approved: "You approved",
  edited: "You edited",
  rejected: "Set aside",
};
const HORIZONS: { id: Horizon; label: string }[] = [
  { id: "now", label: "Now" },
  { id: "2027", label: "2027" },
  { id: "2030", label: "2030" },
];
const NOT_SURE = "not_sure";

type Sourced<T> = T & { _source?: "ai" | "curated"; _model?: string | null };
type Fields = Record<string, PersonaField>;
type PickedInterest = { label: string; question?: string; source: "suggested" | "user" };

type WizardState = {
  step: number;
  maxStep: number;
  mode: "new" | "existing" | null;
  ref: string;
  resolved: ResolveResult | null;
  confirmed: boolean;
  draft: boolean;
  name: string;
  /** Primary category (first selected) — kept for API compatibility. */
  category: string | null;
  categoryLabel: string | null;
  /** Multi-select broad categories (includes primary). */
  categories: { id: string; label: string }[];
  horizon: Horizon;
  niches: Niche[];
  questions: Question[];
  /** The model that wrote the AI follow-up questions, as the worker reported it. */
  questionsModel: string | null;
  /** Selection the AI follow-ups were requested for (asked once per selection). */
  questionsAiSig: string | null;
  qIndex: number;
  answers: Answers;
  skipped: string[];
  scenarios: Sourced<Scenario>[];
  chosen: string[];
  scenarioSig: string | null;
  persona: Fields | null;
  strategy: Fields | null;
  personaSig: string | null;
  personaSource: string | null;
  suggested: SuggestedInterest[];
  channelId: string | null;
  interests: PickedInterest[];
};

const INITIAL: WizardState = {
  step: 0, maxStep: 0, mode: null, ref: "", resolved: null, confirmed: false, draft: false,
  name: "", category: null, categoryLabel: null, categories: [], horizon: "now", niches: [], questions: [],
  questionsModel: null, questionsAiSig: null, qIndex: 0, answers: {}, skipped: [], scenarios: [], chosen: [], scenarioSig: null,
  persona: null, strategy: null, personaSig: null, personaSource: null, suggested: [],
  channelId: null, interests: [],
};

function wrapFields(obj: Record<string, unknown> | undefined | null): Fields {
  const out: Fields = {};
  for (const [k, v] of Object.entries(obj || {})) {
    if (v && typeof v === "object" && !Array.isArray(v) && "value" in (v as object)) {
      const f = v as { value: unknown; provenance?: Provenance | null };
      out[k] = { value: f.value, provenance: f.provenance ?? null };
    } else {
      out[k] = { value: v, provenance: null };
    }
  }
  return out;
}

/** Persist value + provenance so later edits never silently lose authorship. */
function persistFields(fields: Fields | null): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [k, f] of Object.entries(fields || {})) {
    if (f.provenance === "rejected") {
      out[k] = { value: null, provenance: "rejected" };
      continue;
    }
    if (f.value === null || f.value === undefined || f.value === "") continue;
    out[k] = { value: f.value, provenance: f.provenance ?? null };
  }
  return out;
}

const KEPT_PROVENANCE = new Set<Provenance>(["USER_SUPPLIED", "approved", "edited", "rejected", "confirmed"]);

/** Regenerated drafts keep what the user wrote, approved, edited or rejected. */
function mergeFields(prev: Fields | null, next: Fields): Fields {
  const out = { ...next };
  for (const [k, f] of Object.entries(prev || {})) {
    if (f.provenance && KEPT_PROVENANCE.has(f.provenance)) out[k] = f;
  }
  return out;
}

function mergeById<T extends { id: string }>(first: T[], rest: T[]): T[] {
  const seen = new Set<string>();
  return [...first, ...rest].filter((x) => (seen.has(x.id) ? false : (seen.add(x.id), true)));
}

const labelsOf = (niches: Niche[]) => niches.map((n) => n.label);
const humanise = (k: string) => k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

function selectionSig(s: WizardState) {
  return JSON.stringify([s.category, labelsOf(s.niches), s.answers]);
}

/** AI follow-up questions shown so far; the server reads their answers by id. */
const followupsOf = (s: WizardState) => s.questions.filter((q) => q.source === "ai");
/** Public facts of a channel being attached (never for a planned channel). */
const publicOf = (s: WizardState) => (s.mode === "existing" && s.confirmed ? s.resolved?.channel ?? null : null);

const DRAFT_SAVE_MS = 1500;
const DRAFT_WAIT_MS = 2500;

function normalizeWizard(state: WizardState): WizardState {
  if (state.categories?.length) return state;
  if (state.category) {
    return {
      ...state,
      categories: [{ id: state.category, label: state.categoryLabel || state.category }],
    };
  }
  return { ...state, categories: state.categories || [] };
}

export function ChannelWizard() {
  const router = useRouter();
  const params = useSearchParams();
  const toast = useToast();
  const [s, setS] = useState<WizardState>(INITIAL);
  const [ready, setReady] = useState(false);
  const update = useCallback((patch: Partial<WizardState> | ((p: WizardState) => Partial<WizardState>)) => {
    setS((prev) => ({ ...prev, ...(typeof patch === "function" ? patch(prev) : patch) }));
  }, []);

  // Restore progress. sessionStorage is the fast path (same tab, instant); the
  // server draft is what survives a different browser or session, so it is
  // only consulted when this tab has nothing. `?mode=` preselects an untouched
  // wizard and never overrides progress that was restored.
  useEffect(() => {
    let cancelled = false;
    const finish = (restored: WizardState) => {
      if (cancelled) return;
      const mode = params.get("mode");
      const next = normalizeWizard(restored);
      setS((mode === "existing" || mode === "new") && next.maxStep === 0 ? { ...next, mode } : next);
      setReady(true);
    };
    let local: WizardState | null = null;
    try {
      const raw = window.sessionStorage.getItem(STORE_KEY);
      if (raw) local = { ...INITIAL, ...(JSON.parse(raw) as Partial<WizardState>) };
    } catch {
      /* storage unavailable: fall through to the server draft */
    }
    if (local && local.maxStep > 0) {
      finish(local);
      return;
    }
    // Never block on the server: after a short wait the wizard starts fresh.
    const timer = setTimeout(() => finish(local ?? INITIAL), DRAFT_WAIT_MS);
    channelApi
      .draft()
      .then((res) => {
        clearTimeout(timer);
        const state = res?.state as Partial<WizardState> | null;
        finish(state && typeof state === "object" && (state.maxStep ?? 0) > 0 ? { ...INITIAL, ...state } : (local ?? INITIAL));
      })
      .catch(() => {
        clearTimeout(timer);
        finish(local ?? INITIAL);
      });
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!ready) return;
    try {
      window.sessionStorage.setItem(STORE_KEY, JSON.stringify(s));
    } catch {
      /* ignore */
    }
    // Debounced server copy, only once there is progress worth keeping.
    if (s.maxStep === 0) return;
    const timer = setTimeout(() => {
      void channelApi.saveDraft(s).catch(() => undefined);
    }, DRAFT_SAVE_MS);
    return () => clearTimeout(timer);
  }, [s, ready]);

  const go = useCallback(
    (step: number) => update((p) => ({ step, maxStep: Math.max(p.maxStep, step) })),
    [update],
  );

  function reset() {
    try {
      window.sessionStorage.removeItem(STORE_KEY);
    } catch {
      /* ignore */
    }
    // Start over, or the channel is finished: the server draft goes too.
    void channelApi.clearDraft().catch(() => undefined);
    setS(INITIAL);
  }

  const identityOk = s.mode === "new" || (s.mode === "existing" && (s.confirmed || (s.draft && !!s.name.trim())));
  const reachable = (i: number) => {
    if (i === 0) return true;
    if (i === 6) return !!s.channelId;
    if (!identityOk) return false;
    if (i >= 2 && !s.category) return false;
    if (i >= 3 && s.niches.length === 0) return false;
    if (i >= 5 && s.chosen.length === 0) return false;
    return i <= Math.max(s.maxStep, s.step);
  };

  if (!ready) {
    return (
      <div className="flex flex-col gap-6" aria-busy="true">
        <WorkHeader eyebrow="Channels" title="Create a channel" />
        <Skeleton className="h-64" />
      </div>
    );
  }

  return (
    <div className="flex w-full max-w-5xl flex-col gap-10">
      <PageHead
        index={`New channel · step ${s.step + 1} of ${STEPS.length}`}
        title={
          <>
            Give the Brain a <Mark>channel</Mark> to think for
          </>
        }
        lede="Seven short steps. Your answers become the persona and strategy every idea is written against, and you can change any of them later."
        actions={
          <>
            {s.maxStep > 0 ? (
              <Button size="sm" variant="ghost" onClick={reset}>
                Start over
              </Button>
            ) : null}
            <Go href="/channels">All channels</Go>
          </>
        }
      />

      <nav aria-label="Steps">
        <ol className="grid grid-cols-7 border-y-[1.5px] border-text">
          {STEPS.map((label, i) => {
            const can = reachable(i);
            const current = s.step === i;
            const done = i < s.step;
            return (
              <li key={label} className={i > 0 ? "border-l border-border" : ""}>
                <button
                  type="button"
                  disabled={!can}
                  aria-current={current ? "step" : undefined}
                  aria-label={`Step ${i + 1}: ${label}${done ? ", done" : ""}`}
                  onClick={() => go(i)}
                  className={`flex h-full min-h-[3.75rem] w-full flex-col items-start justify-between gap-1.5 px-2 py-2.5 text-left transition-colors duration-1 ease-out disabled:cursor-not-allowed sm:px-3 ${
                    current ? "bg-text text-bg" : can ? "text-text hover:bg-surface-2" : "text-muted"
                  }`}
                >
                  <span className="flex w-full items-center justify-between gap-1">
                    <span className={`font-mono text-[0.72rem] tracking-[0.14em] ${current ? "text-bg/70" : "text-muted"}`}>
                      {String(i + 1).padStart(2, "0")}
                    </span>
                    <span
                      aria-hidden
                      className={`h-2 w-2 shrink-0 rounded-full ${
                        done ? "bg-success" : current ? "bg-hi" : "border border-dashed border-muted"
                      }`}
                    />
                  </span>
                  <span className="hidden truncate text-[0.8125rem] font-medium md:block">{label}</span>
                </button>
              </li>
            );
          })}
        </ol>
        <p className="mt-3 text-[0.8125rem] font-medium md:hidden">{STEPS[s.step]}</p>
      </nav>

      {s.step === 0 && <StepStart s={s} update={update} next={() => go(1)} identityOk={identityOk} />}
      {s.step === 1 && <StepCategory s={s} update={update} next={() => go(2)} />}
      {s.step === 2 && <StepNiches s={s} update={update} next={() => go(3)} back={() => go(1)} />}
      {s.step === 3 && <StepQuestions s={s} update={update} next={() => go(4)} back={() => go(2)} />}
      {s.step === 4 && <StepScenarios s={s} update={update} next={() => go(5)} back={() => go(3)} />}
      {s.step === 5 && <StepPersona s={s} update={update} next={() => go(6)} back={() => go(4)} />}
      {s.step === 6 && s.channelId && (
        <StepInterests
          s={s}
          update={update}
          onDone={(target) => {
            reset();
            if (target === "research") toast("Research started", "success");
            router.push(target === "research" ? "/" : `/channels/${s.channelId}`);
          }}
        />
      )}
    </div>
  );
}

type StepProps = {
  s: WizardState;
  update: (patch: Partial<WizardState> | ((p: WizardState) => Partial<WizardState>)) => void;
  next: () => void;
  back?: () => void;
};

function StepFrame({
  title,
  hint,
  children,
  footer,
}: {
  title: string;
  hint?: React.ReactNode;
  children: React.ReactNode;
  footer?: React.ReactNode;
}) {
  return (
    <section className="flex flex-col gap-6 animate-entry">
      <div className="flex flex-col gap-2">
        <h2 className="app-h2">{title}</h2>
        {hint ? <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">{hint}</p> : null}
      </div>
      {children}
      {footer ? (
        <div className="flex flex-wrap items-center gap-3 border-t-[1.5px] border-text pt-5">{footer}</div>
      ) : null}
    </section>
  );
}

/**
 * Where the options on screen came from. Curated options are shown at once and
 * labelled as such; when the creator's own device answers they are merged in
 * and the label names the model the worker reported. With no device online
 * the wizard says how to connect one and carries on with the curated set.
 */
function SourceLine({
  source,
  model,
  jobStatus,
  jobError,
  aiStatus,
  what = "suggestions",
}: {
  source: "ai" | "curated" | null;
  model?: string | null;
  jobStatus?: string | null;
  jobError?: string | null;
  aiStatus?: AiStatus | null;
  what?: string;
}) {
  if (!source) return null;
  const pending = jobStatus === "queued" || jobStatus === "running";
  const noDevice =
    source !== "ai" &&
    (jobStatus === "waiting_for_worker" || aiStatus === "no_device" || aiStatus === "device_offline");
  return (
    <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted" role="status">
      <Badge tone={source === "ai" ? "accent" : "muted"}>{source === "ai" ? "AI" : "Curated"}</Badge>
      {source === "ai" ? (
        <span>
          Personalised by local AI{model ? <> · <span className="font-mono">{model}</span></> : null}
        </span>
      ) : (
        <span>Curated starting points</span>
      )}
      {pending ? <span>· Personalising {what} on your computer…</span> : null}
      {noDevice ? (
        <span>
          ·{" "}
          <Link href="/settings/devices" className="text-accent hover:underline">
            Connect this computer to get personalised suggestions
          </Link>
          . You can continue with these.
        </span>
      ) : null}
      {jobError ? <span>· Personalisation did not finish ({jobError}). The curated set is unchanged.</span> : null}
    </p>
  );
}

/* ------------------------------------------------------------------ step 0 */

function StepStart({ s, update, next, identityOk }: StepProps & { identityOk: boolean }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const r = s.resolved;
  const unavailable = r?.provider_status === "unavailable";

  async function find(event: React.FormEvent) {
    event.preventDefault();
    const ref = s.ref.trim();
    if (!ref) return;
    setBusy(true);
    setError(null);
    update({ resolved: null, confirmed: false, draft: false });
    try {
      update({ resolved: await channelApi.resolve(ref) });
    } catch (e) {
      setError(errorText(e, "Could not look up that channel"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <StepFrame
      title="How do you want to start?"
      footer={
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={next} disabled={!identityOk}>
            Continue
          </Button>
          {!identityOk ? (
            <span className="text-xs text-muted">Choose how to start to continue.</span>
          ) : null}
        </div>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <ChoiceCard selected={s.mode === "new"} onClick={() => update({ mode: "new" })}>
          <span className="app-h3">Create a new channel plan</span>
          <span className="text-sm text-muted">
            Planned inside Clipdesk. This does not create a YouTube channel.
          </span>
        </ChoiceCard>
        <ChoiceCard selected={s.mode === "existing"} onClick={() => update({ mode: "existing" })}>
          <span className="app-h3">Add an existing channel</span>
          <span className="text-sm text-muted">Paste a handle, URL or channel ID. We look up its public details.</span>
        </ChoiceCard>
      </div>

      {s.mode === "existing" && (
        <Card className="flex flex-col gap-3">
          <form onSubmit={find} className="flex flex-col gap-2 sm:flex-row">
            <Input
              aria-label="Channel handle, URL or ID"
              value={s.ref}
              onChange={(e) => update({ ref: e.target.value })}
              placeholder="@handle, youtube.com/… or UC… channel ID"
            />
            <Button type="submit" disabled={busy || !s.ref.trim()} className="shrink-0">
              {busy ? "Looking up…" : "Find channel"}
            </Button>
          </form>
          <p className="text-xs text-muted">
            Entering a public URL does not prove ownership. Connecting with Google (OAuth) is optional.
          </p>
          {error ? <Notice tone="warn">{error}</Notice> : null}

          {r && r.found && r.channel ? (
            <div className="flex flex-col gap-3 rounded-md bg-surface-2 p-4">
              <div className="flex items-center gap-3">
                <Avatar url={r.channel.avatar_url} name={r.channel.display_name || s.ref} size={48} />
                <div className="min-w-0">
                  <p className="truncate text-base font-semibold">{r.channel.display_name || "Unnamed channel"}</p>
                  <p className="font-mono text-[11px] text-muted">
                    {[
                      r.channel.handle,
                      r.channel.subscriber_count != null ? `${compact(r.channel.subscriber_count)} subscribers` : "subscribers unknown",
                      r.channel.video_count != null ? `${compact(r.channel.video_count)} videos` : "videos unknown",
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                </div>
              </div>
              {r.channel.public_url ? (
                <a href={r.channel.public_url} target="_blank" rel="noreferrer" className="truncate text-xs text-accent hover:underline">
                  {r.channel.public_url}
                </a>
              ) : null}
              {r.already_attached ? (
                <p className="text-sm">
                  This channel is already in your workspace.{" "}
                  <Link href={`/channels/${r.already_attached}`} className="text-accent hover:underline">
                    Open it
                  </Link>
                </p>
              ) : s.confirmed ? (
                <p className="flex flex-wrap items-center gap-2 text-sm">
                  <Badge tone="success">Confirmed</Badge> Added as a public reference · ownership not verified.
                  <button type="button" className="text-muted hover:text-text" onClick={() => update({ confirmed: false })}>
                    Change
                  </button>
                </p>
              ) : (
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" onClick={() => update({ confirmed: true, draft: false })}>
                    Yes, this is the channel
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => update({ resolved: null })}>
                    Not this one
                  </Button>
                </div>
              )}
            </div>
          ) : null}

          {r && !r.found && !unavailable ? (
            <Notice tone="warn">
              No public YouTube channel matched “{s.ref.trim()}”. Nothing was added — check the handle or paste the full URL.
            </Notice>
          ) : null}

          {r && unavailable ? (
            <div className="flex flex-col gap-3 rounded-md bg-surface-2 p-4">
              <p className="text-sm">
                YouTube lookup is unavailable right now, so this channel could not be checked.
              </p>
              {s.draft ? (
                <>
                  <Badge tone="needs">Manual draft · unverified</Badge>
                  <Input
                    aria-label="Channel name for the manual draft"
                    value={s.name}
                    onChange={(e) => update({ name: e.target.value })}
                    placeholder="Channel name"
                  />
                  <p className="text-xs text-muted">
                    Saved without any public data. You can refresh it from the channel page once lookup works.
                  </p>
                </>
              ) : (
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="outline" onClick={() => update({ draft: true, confirmed: false })}>
                    Continue with a manual draft
                  </Button>
                </div>
              )}
            </div>
          ) : null}
        </Card>
      )}
    </StepFrame>
  );
}

/* ------------------------------------------------------------------ step 1 */

function StepCategory({ s, update, next }: StepProps) {
  const [cats, setCats] = useState<Category[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    setError(null);
    channelApi
      .categories()
      .then((res) => setCats(res.categories || []))
      .catch((e) => setError(errorText(e, "Could not load categories")));
  }, []);
  useEffect(load, [load]);

  function toggle(c: Category) {
    const selected = s.categories.some((x) => x.id === c.id);
    const nextCats = selected
      ? s.categories.filter((x) => x.id !== c.id)
      : [...s.categories, { id: c.id, label: c.label }];
    const primary = nextCats[0] || null;
    update({
      categories: nextCats,
      category: primary?.id ?? null,
      categoryLabel: primary ? nextCats.map((x) => x.label).join(" · ") : null,
      niches: [],
      questionsAiSig: null,
    });
  }

  return (
    <StepFrame
      title="What is the channel broadly about?"
      hint="Select every broad area that fits. Niches come next."
      footer={
        <Button onClick={next} disabled={!s.categories.length}>
          Continue{s.categories.length ? ` (${s.categories.length})` : ""}
        </Button>
      }
    >
      {error ? (
        <div className="flex flex-col items-start gap-2">
          <Notice tone="warn">{error}</Notice>
          <Button size="sm" variant="outline" onClick={load}>
            Try again
          </Button>
        </div>
      ) : !cats ? (
        <Skeleton className="h-40" />
      ) : cats.length === 0 ? (
        <Notice>No categories are available yet.</Notice>
      ) : (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
          {cats.map((c) => (
            <ChoiceCard
              key={c.id}
              selected={s.categories.some((x) => x.id === c.id)}
              onClick={() => toggle(c)}
              className="!p-3"
            >
              <span className="text-sm font-medium">{c.label}</span>
            </ChoiceCard>
          ))}
        </div>
      )}
    </StepFrame>
  );
}

/* ------------------------------------------------------------------ step 2 */

function StepNiches({ s, update, next, back }: StepProps) {
  const [data, setData] = useState<NichesResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [jobStatus, setJobStatus] = useState<string | null>(null);
  const [jobError, setJobError] = useState<string | null>(null);
  const [custom, setCustom] = useState("");
  const [reload, setReload] = useState(0);
  const selectedRef = useRef(s.niches);
  selectedRef.current = s.niches;
  const stateRef = useRef(s);
  stateRef.current = s;

  useEffect(() => {
    if (!s.category) return;
    const signal = { cancelled: false };
    setLoading(true);
    setError(null);
    setJobStatus(null);
    setJobError(null);
    channelApi
      .niches({
        category: s.category,
        categories: (s.categories.length ? s.categories : [{ id: s.category, label: s.categoryLabel || s.category }]).map((c) => c.id),
        selected: labelsOf(selectedRef.current),
        horizon: s.horizon,
        // Everything the creator has said so far (answers exist when they
        // came back to this step) and the public facts of an attached channel.
        answers: stateRef.current.answers,
        followups: followupsOf(stateRef.current),
        channel_public: publicOf(stateRef.current),
      })
      .then(async (res) => {
        if (signal.cancelled) return;
        setData(res);
        setLoading(false);
        if (!res.job_id) return;
        setJobStatus("queued");
        const done = await pollJob<NichesResult | Niche[]>(res.job_id, { signal, onStatus: (st) => !signal.cancelled && setJobStatus(st) });
        if (signal.cancelled) return;
        setJobStatus(null);
        if (done.error) setJobError(done.error);
        const ai = Array.isArray(done.result) ? done.result : done.result?.niches;
        if (ai?.length) {
          // The model named is the one the worker reported it ran.
          const model = (Array.isArray(done.result) ? null : done.result?.model) ?? done.model ?? null;
          setData((prev) => ({
            source: "ai",
            model: model ?? prev?.model ?? null,
            job_id: null,
            ai_status: null,
            // Personalised niches first; the curated ones stay available below.
            niches: mergeById(
              ai.map((n) => ({ ...n, source: "ai" as const })),
              prev?.niches || [],
            ),
          }));
        }
      })
      .catch((e) => {
        if (signal.cancelled) return;
        setError(errorText(e, "Could not load niche suggestions"));
        setLoading(false);
      });
    return () => {
      signal.cancelled = true;
    };
  }, [s.category, s.horizon, reload]);

  const isSelected = (n: Niche) => s.niches.some((x) => x.id === n.id || x.label.toLowerCase() === n.label.toLowerCase());
  const toggle = (n: Niche) =>
    update((p) => ({
      niches: p.niches.some((x) => x.id === n.id || x.label.toLowerCase() === n.label.toLowerCase())
        ? p.niches.filter((x) => x.id !== n.id && x.label.toLowerCase() !== n.label.toLowerCase())
        : [...p.niches, n],
    }));

  function addCustom(event: React.FormEvent) {
    event.preventDefault();
    const label = custom.trim();
    if (!label) return;
    if (!s.niches.some((x) => x.label.toLowerCase() === label.toLowerCase())) {
      update((p) => ({ niches: [...p.niches, { id: `custom:${label.toLowerCase()}`, label }] }));
    }
    setCustom("");
  }

  const suggestions = data?.niches || [];
  const extra = s.niches.filter((n) => !suggestions.some((x) => x.id === n.id || x.label.toLowerCase() === n.label.toLowerCase()));

  return (
    <StepFrame
      title="Which niches fit you?"
      hint={`Within ${s.categoryLabel || "your category"}. Pick as many as you like.`}
      footer={
        <>
          <Button onClick={next} disabled={s.niches.length === 0}>
            Continue{s.niches.length ? ` with ${s.niches.length}` : ""}
          </Button>
          <Button variant="ghost" onClick={back}>
            Back
          </Button>
        </>
      }
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="folio">Horizon</span>
        <div role="group" aria-label="Opportunity horizon" className="flex gap-1">
          {HORIZONS.map((h) => (
            <Chip key={h.id} selected={s.horizon === h.id} onClick={() => update({ horizon: h.id })}>
              {h.label}
            </Chip>
          ))}
        </div>
        {s.horizon === "2030" ? (
          <Badge tone="needs">Scenario, not fact</Badge>
        ) : s.horizon === "2027" ? (
          <span className="text-xs text-muted">Projection — treat as a hypothesis.</span>
        ) : null}
      </div>

      <SourceLine
        source={data?.source ?? null}
        model={data?.model}
        jobStatus={jobStatus}
        jobError={jobError}
        aiStatus={data?.ai_status}
        what="niches"
      />

      {error ? (
        <div className="flex flex-col items-start gap-2">
          <Notice tone="warn">{error} You can still add your own niche below.</Notice>
          <Button size="sm" variant="outline" onClick={() => setReload((n) => n + 1)}>
            Try again
          </Button>
        </div>
      ) : loading ? (
        <Skeleton className="h-40" />
      ) : suggestions.length === 0 ? (
        <Notice>No suggestions came back for this category. Add your own niche below.</Notice>
      ) : (
        <div className="grid gap-2 sm:grid-cols-2">
          {suggestions.map((n) => (
            <ChoiceCard key={n.id} selected={isSelected(n)} onClick={() => toggle(n)} className="!p-3">
              <span className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm font-medium">{n.label}</span>
                {n.opportunity_type && OPPORTUNITY[n.opportunity_type] ? (
                  <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted">
                    {n.source === "ai" ? "Personalised · " : ""}
                    {OPPORTUNITY[n.opportunity_type]}
                    {n.horizon && n.horizon !== "now" ? ` · ${n.horizon}` : ""}
                  </span>
                ) : null}
              </span>
              {n.why ? <span className="text-xs text-muted">{n.why}</span> : null}
            </ChoiceCard>
          ))}
        </div>
      )}

      {extra.length ? (
        <div className="flex flex-wrap items-center gap-2">
          <span className="folio">Also selected</span>
          {extra.map((n) => (
            <Chip key={n.id} selected onClick={() => toggle(n)}>
              {n.label}
            </Chip>
          ))}
        </div>
      ) : null}

      <form onSubmit={addCustom} className="flex gap-2">
        <Input
          aria-label="Add your own niche"
          value={custom}
          onChange={(e) => setCustom(e.target.value)}
          placeholder="Add your own niche"
        />
        <Button type="submit" variant="outline" disabled={!custom.trim()} className="shrink-0">
          Add
        </Button>
      </form>
    </StepFrame>
  );
}

/* ------------------------------------------------------------------ step 3 */

const KNOWN_SOURCE: Record<string, string> = {
  profile: "from your profile",
  channel_persona: "from this channel's persona",
  public_channel: "from the public channel",
  inferred: "proposed, review it with the persona",
  rejected: "you set this aside",
};

function StepQuestions({ s, update, next, back }: StepProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [custom, setCustom] = useState("");
  const [advancing, setAdvancing] = useState(false);
  const [jobStatus, setJobStatus] = useState<string | null>(null);
  const [jobError, setJobError] = useState<string | null>(null);
  const [aiStatus, setAiStatus] = useState<AiStatus | null>(null);
  const [known, setKnown] = useState<Record<string, KnownAnswer>>({});
  const [round, setRound] = useState<QuestionsResult["round"] | null>(null);
  const inflight = useRef(false);
  const advanceLock = useRef(false);
  const aiAsked = useRef<string | null>(null);
  const live = useRef({ cancelled: false });
  const questionsRef = useRef(s.questions);
  questionsRef.current = s.questions;
  const skippedRef = useRef(s.skipped);
  skippedRef.current = s.skipped;
  const aiSig = JSON.stringify([s.category, labelsOf(s.niches)]);

  useEffect(() => {
    const current = { cancelled: false };
    live.current = current;
    return () => {
      current.cancelled = true;
    };
  }, []);

  /**
   * The optional AI follow-ups. They never hold the step up: the deterministic
   * questions are already on screen, and these are appended after them when
   * the creator's device answers.
   */
  const followAi = useCallback(
    async (res: QuestionsResult) => {
      setAiStatus(res.ai_status ?? null);
      if (!res.job_id) return;
      const signal = live.current;
      setJobStatus("queued");
      setJobError(null);
      const done = await pollJob<QuestionsResult>(res.job_id, {
        signal,
        onStatus: (st) => !signal.cancelled && setJobStatus(st),
        // The server stops the job at its hard deadline; stop polling just after.
        maxMs: ((res.ai_deadline_seconds ?? 90) + 15) * 1000,
      });
      if (signal.cancelled) return;
      setJobStatus(null);
      if (done.error) setJobError(done.error);
      // Settled for this selection: coming back to the step does not ask again.
      // (Leaving while it was still running does, and reuses the same job.)
      update({ questionsAiSig: aiSig });
      const ai = (done.result?.questions || []).map((q) => ({ ...q, source: "ai" as const, optional: true }));
      if (!ai.length) return;
      const known = new Set(questionsRef.current.map((q) => q.id));
      const merged = [...questionsRef.current, ...ai.filter((q) => !known.has(q.id))];
      questionsRef.current = merged;
      update({ questions: merged, questionsModel: done.result?.model ?? done.model ?? null });
    },
    [update, aiSig],
  );

  /** Fetch questions for the current answers; returns how many new ones arrived. */
  const fetchQuestions = useCallback(
    async (answers: Answers, withAi = false): Promise<number | null> => {
      if (!s.category || inflight.current) return null;
      inflight.current = true;
      setLoading(true);
      setError(null);
      // One model call per selection, asked once the creator has answered
      // something, so the follow-ups can build on those answers.
      const askAi = withAi && aiAsked.current !== aiSig;
      if (askAi) aiAsked.current = aiSig;
      try {
        const res = await channelApi.questions({
          category: s.category,
          niches: labelsOf(s.niches),
          answers,
          ai: askAi || undefined,
          followups: questionsRef.current.filter((q) => q.source === "ai"),
          channel_public: publicOf(s),
          skipped: skippedRef.current,
          channel_id: s.channelId,
        });
        setKnown(res.known || {});
        setRound(res.round ?? null);
        if (askAi) void followAi(res);
        const incoming = res.questions || [];
        // AI follow-ups asked for an earlier selection no longer apply.
        const prev = askAi ? questionsRef.current.filter((q) => q.source !== "ai") : questionsRef.current;
        const seenIds = new Set(prev.map((q) => q.id));
        const fresh = incoming.filter((q) => !seenIds.has(q.id));
        // Deterministic questions first, AI follow-ups always after them.
        const kept = prev.map((q) => incoming.find((n) => n.id === q.id) ?? q);
        const merged = [...kept.filter((q) => q.source !== "ai"), ...fresh, ...kept.filter((q) => q.source === "ai")];
        questionsRef.current = merged;
        update({ questions: merged });
        return fresh.length;
      } catch (e) {
        setError(errorText(e, "Could not load questions"));
        return null;
      } finally {
        inflight.current = false;
        setLoading(false);
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [s.category, s.niches, update, aiSig, followAi],
  );

  useEffect(() => {
    // AI follow-ups are asked once per category + niche selection, after the
    // first answers exist (a resumed draft already has them).
    void fetchQuestions(s.answers, s.questionsAiSig !== aiSig && Object.keys(s.answers).length > 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const index = Math.min(s.qIndex, Math.max(0, s.questions.length - 1));
  const q: Question | undefined = s.questions[index];
  const current = q ? s.answers[q.id] || [] : [];
  const optionIds = new Set((q?.options || []).map((o) => o.id));
  const customValues = current.filter((v) => !optionIds.has(v) && v !== NOT_SURE);

  // One advance per question: a double click on "Next" (or on an answer) must
  // not skip the following question. The lock is released when the question
  // on screen actually changes, or when the fetch that follows the last
  // question returns.
  useEffect(() => {
    advanceLock.current = false;
    setAdvancing(false);
  }, [q?.id]);

  async function advance(answers: Answers) {
    if (advanceLock.current) return;
    advanceLock.current = true;
    setAdvancing(true);
    setCustom("");
    if (index < s.questions.length - 1) {
      update({ qIndex: index + 1 });
      return;
    }
    const before = questionsRef.current.length;
    const added = await fetchQuestions(answers, s.questionsAiSig !== aiSig);
    if (added && added > 0) {
      // New deterministic questions were inserted before any AI follow-up.
      const firstNew = questionsRef.current.findIndex((x, i) => i >= index + 1 && x.source !== "ai");
      update({ qIndex: firstNew >= 0 ? firstNew : before });
    } else if (added !== null) next();
    else {
      advanceLock.current = false;
      setAdvancing(false);
    }
  }

  function setAnswer(values: string[], thenAdvance: boolean) {
    if (!q) return;
    const answers = { ...s.answers };
    if (values.length) answers[q.id] = values;
    else delete answers[q.id];
    update((p) => ({ answers, skipped: p.skipped.filter((id) => id !== q.id) }));
    if (thenAdvance) void advance(answers);
  }

  function pick(optionId: string) {
    if (!q) return;
    if (q.multi) {
      const base = current.filter((v) => v !== NOT_SURE);
      setAnswer(base.includes(optionId) ? base.filter((v) => v !== optionId) : [...base, optionId], false);
    } else {
      setAnswer([optionId], true);
    }
  }

  function addCustom(event: React.FormEvent) {
    event.preventDefault();
    const text = custom.trim();
    if (!text || !q) return;
    if (q.multi) {
      setAnswer([...current.filter((v) => v !== NOT_SURE && v !== text), text], false);
      setCustom("");
    } else {
      setAnswer([text], true);
    }
  }

  function skip() {
    if (!q) return;
    const answers = { ...s.answers };
    delete answers[q.id];
    update((p) => ({ answers, skipped: Array.from(new Set([...p.skipped, q.id])) }));
    void advance(answers);
  }

  return (
    <StepFrame
      title="A few quick questions"
      hint="Tap an answer. Skip anything you like."
      footer={
        <>
          {q?.multi ? (
            <Button onClick={() => void advance(s.answers)} disabled={loading || advancing} aria-busy={advancing}>
              {advancing ? "Saving…" : "Next"}
            </Button>
          ) : null}
          <Button variant="ghost" onClick={() => (index > 0 ? update({ qIndex: index - 1 }) : back?.())}>
            Back
          </Button>
          <Button variant="ghost" onClick={next}>
            Skip to directions
          </Button>
        </>
      }
    >
      {error ? (
        <div className="flex flex-col items-start gap-2">
          <Notice tone="warn">{error}</Notice>
          <Button size="sm" variant="outline" onClick={() => void fetchQuestions(s.answers)}>
            Try again
          </Button>
        </div>
      ) : null}

      {Object.keys(known).length ? (
        <p className="text-xs text-muted" role="note">
          <span className="font-medium text-text">Already known, not asked again:</span>{" "}
          {Object.values(known)
            .map((k) => {
              const shown = k.values.length ? k.values.slice(0, 3).join(", ") : "set aside";
              return `${k.label} (${shown} · ${KNOWN_SOURCE[k.source] ?? k.source})`;
            })
            .join("; ")}
        </p>
      ) : null}
      {round === "followup" && q && q.source !== "ai" ? (
        <p className="text-xs text-muted">Follow-up questions, chosen from what is still unknown about you.</p>
      ) : null}

      {q ? (
        <SourceLine
          source={q.source === "ai" ? "ai" : "curated"}
          model={s.questionsModel}
          jobStatus={q.source === "ai" ? null : jobStatus}
          jobError={q.source === "ai" ? null : jobError}
          aiStatus={q.source === "ai" ? null : aiStatus}
          what="follow-up questions"
        />
      ) : null}

      {!q ? (
        loading ? (
          <Skeleton className="h-40" />
        ) : !error ? (
          <Notice>No extra questions for this selection. Continue to directions.</Notice>
        ) : null
      ) : (
        <Card className="flex flex-col gap-4">
          <div className="flex items-start justify-between gap-3">
            <h3 className="text-lg font-medium leading-snug">{q.prompt}</h3>
            <span className="shrink-0 font-mono text-[11px] text-muted">
              {index + 1} of {s.questions.length}
            </span>
          </div>
          {q.multi || q.optional ? (
            <p className="-mt-2 text-xs text-muted">
              {[q.optional ? "Optional follow-up." : null, q.multi ? "Choose any that apply." : null]
                .filter(Boolean)
                .join(" ")}
            </p>
          ) : null}
          <div className="flex flex-wrap gap-2" role="group" aria-label={q.prompt} aria-busy={advancing}>
            {q.options.map((o) => (
              <Chip key={o.id} selected={current.includes(o.id)} disabled={advancing} onClick={() => pick(o.id)}>
                {o.label}
                {o.recommended ? (
                  <span className="rounded-sm bg-surface-2 px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-[0.12em] text-muted">
                    Recommended
                  </span>
                ) : null}
              </Chip>
            ))}
            {customValues.map((v) => (
              <Chip key={v} selected onClick={() => setAnswer(current.filter((x) => x !== v), false)}>
                {v}
              </Chip>
            ))}
          </div>
          {q.allow_custom !== false ? (
            <form onSubmit={addCustom} className="flex gap-2">
              <Input
                aria-label="Your own answer"
                value={custom}
                onChange={(e) => setCustom(e.target.value)}
                placeholder="Or write your own"
              />
              <Button type="submit" variant="outline" disabled={!custom.trim()} className="shrink-0">
                Use
              </Button>
            </form>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <Chip selected={current.includes(NOT_SURE)} onClick={() => setAnswer([NOT_SURE], true)}>
              Not sure
            </Chip>
            {q.allow_skip !== false ? (
              <Chip selected={s.skipped.includes(q.id) && !current.length} onClick={skip}>
                Skip
              </Chip>
            ) : null}
          </div>
        </Card>
      )}
    </StepFrame>
  );
}

/* ------------------------------------------------------------------ step 4 */

function ListLine({ label, items }: { label: string; items?: string[] | string | null }) {
  const list = Array.isArray(items) ? items.filter(Boolean) : items ? [items] : [];
  if (!list.length) return null;
  return (
    <span className="text-xs">
      <span className="text-muted">{label}: </span>
      {list.join(" · ")}
    </span>
  );
}

function StepScenarios({ s, update, next, back }: StepProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [jobStatus, setJobStatus] = useState<string | null>(null);
  const [jobError, setJobError] = useState<string | null>(null);
  const [source, setSource] = useState<{ source: "ai" | "curated"; model: string | null } | null>(null);
  const [aiStatus, setAiStatus] = useState<AiStatus | null>(null);
  // The in-flight request's own cancel signal. A StrictMode double mount (or a
  // real remount) cancels the first load; the replacement must still run, and
  // the stale one must not leave the step stuck on "Generating…".
  const inflight = useRef<{ cancelled: boolean } | null>(null);
  const signal = useRef({ cancelled: false });
  const sig = selectionSig(s);

  useEffect(() => {
    const current = { cancelled: false };
    signal.current = current;
    return () => {
      current.cancelled = true;
    };
  }, []);

  const load = useCallback(
    async (more: boolean) => {
      const live = signal.current;
      if (!s.category) return;
      if (inflight.current && !inflight.current.cancelled) return;
      inflight.current = live;
      setLoading(true);
      setError(null);
      setJobError(null);
      try {
        const res: ScenariosResult = await channelApi.scenarios({
          category: s.category,
          niches: labelsOf(s.niches),
          answers: s.answers,
          followups: followupsOf(s),
          channel_public: publicOf(s),
          channel_id: s.channelId,
          exclude: more ? s.scenarios.map((x) => x.id) : undefined,
          count: 4,
        });
        if (live.cancelled) return;
        setAiStatus(res.ai_status ?? null);
        const tag = (list: Scenario[], src: "ai" | "curated", model: string | null): Sourced<Scenario>[] =>
          (list || []).map((x) => ({ ...x, _source: src, _model: model }));
        setSource({ source: res.source, model: res.model });
        update((p) => ({
          scenarios: more
            ? mergeById(p.scenarios, tag(res.scenarios, res.source, res.model))
            : mergeById(tag(res.scenarios, res.source, res.model), p.scenarios.filter((x) => p.chosen.includes(x.id))),
          scenarioSig: sig,
        }));
        setLoading(false);
        if (res.job_id) {
          setJobStatus("queued");
          const done = await pollJob<ScenariosResult | Scenario[]>(res.job_id, {
            signal: live,
            onStatus: (st) => !live.cancelled && setJobStatus(st),
          });
          if (live.cancelled) return;
          setJobStatus(null);
          if (done.error) setJobError(done.error);
          const ai = Array.isArray(done.result) ? done.result : done.result?.scenarios;
          if (ai?.length) {
            // The model named is the one the worker reported it ran.
            const model = (Array.isArray(done.result) ? null : done.result?.model) ?? done.model ?? null;
            setSource({ source: "ai", model });
            setAiStatus(null);
            update((p) => ({ scenarios: mergeById(tag(ai, "ai", model), p.scenarios) }));
          }
        }
      } catch (e) {
        if (!live.cancelled) setError(errorText(e, "Could not load channel directions"));
      } finally {
        if (inflight.current === live) inflight.current = null;
        setLoading(false);
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [s.category, s.niches, s.answers, s.scenarios, s.questions, s.mode, s.confirmed, s.resolved, sig, update],
  );

  useEffect(() => {
    if (s.scenarios.length === 0) void load(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const toggle = (id: string) =>
    update((p) => ({ chosen: p.chosen.includes(id) ? p.chosen.filter((x) => x !== id) : [...p.chosen, id] }));
  const stale = s.scenarios.length > 0 && s.scenarioSig !== null && s.scenarioSig !== sig;

  return (
    <StepFrame
      title="Pick a direction"
      hint="Choose one, or combine several."
      footer={
        <>
          <Button onClick={next} disabled={s.chosen.length === 0}>
            {s.chosen.length > 1 ? `Combine ${s.chosen.length} directions` : "Use this direction"}
          </Button>
          <Button variant="outline" onClick={() => void load(true)} disabled={loading}>
            {loading ? "Generating…" : "Generate more"}
          </Button>
          <Button variant="ghost" onClick={back}>
            Back
          </Button>
        </>
      }
    >
      <SourceLine
        source={source?.source ?? (s.scenarios.length ? (s.scenarios.some((x) => x._source === "ai") ? "ai" : "curated") : null)}
        model={source?.model ?? s.scenarios.find((x) => x._source === "ai")?._model}
        jobStatus={jobStatus}
        jobError={jobError}
        aiStatus={aiStatus}
        what="directions"
      />
      {stale ? (
        <Notice>Your niches or answers changed since these were drafted. “Generate more” uses the new selection.</Notice>
      ) : null}
      {error ? <Notice tone="warn">{error}</Notice> : null}
      {s.scenarios.length === 0 ? (
        loading ? (
          <Skeleton className="h-56" />
        ) : !error ? (
          <Notice>No directions came back. Try “Generate more”, or go back and adjust your niches.</Notice>
        ) : null
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {s.scenarios.map((sc) => (
            <ChoiceCard key={sc.id} selected={s.chosen.includes(sc.id)} onClick={() => toggle(sc.id)}>
              <span className="flex items-start justify-between gap-2">
                <span className="app-h3 leading-snug">{sc.concept}</span>
                {sc._source ? (
                  <Badge tone={sc._source === "ai" ? "accent" : "muted"}>
                    {sc._source === "ai" ? "Personalised" : "Curated"}
                  </Badge>
                ) : null}
              </span>
              {sc.positioning ? <span className="text-sm">{sc.positioning}</span> : null}
              <ListLine label="Audience" items={sc.audience} />
              <ListLine label="Pillars" items={sc.pillars} />
              <ListLine label="Formats" items={sc.formats} />
              <ListLine label="Example videos" items={sc.example_videos} />
              <ListLine label="Effort" items={sc.effort} />
              <ListLine label="Needs" items={sc.production_requirements} />
              <ListLine label="Advantages" items={sc.advantages} />
              <ListLine label="Limitations" items={sc.limitations} />
            </ChoiceCard>
          ))}
        </div>
      )}
    </StepFrame>
  );
}

/* ------------------------------------------------------------------ step 5 */

function FieldRow({
  name,
  field,
  onChange,
  onApprove,
  onReject,
}: {
  name: string;
  field: PersonaField;
  onChange: (value: unknown) => void;
  onApprove?: () => void;
  onReject?: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const isList = Array.isArray(field.value);
  const editable = isList || field.value == null || ["string", "number"].includes(typeof field.value);
  const text = isList
    ? (field.value as unknown[]).map(String).join("\n")
    : field.value == null
      ? ""
      : typeof field.value === "object"
        ? JSON.stringify(field.value)
        : String(field.value);
  const [draft, setDraft] = useState(text);

  function commit() {
    setEditing(false);
    if (draft === text) return;
    onChange(isList ? draft.split("\n").map((x) => x.trim()).filter(Boolean) : draft.trim());
  }

  return (
    <div className="flex flex-col gap-1.5 border-t border-border py-3 first:border-t-0 first:pt-0">
      <div className="flex flex-wrap items-center gap-2">
        <span className="folio">{humanise(name)}</span>
        {field.provenance && PROVENANCE[field.provenance] ? (
          <Badge tone={field.provenance === "AI_SUGGESTED" || field.provenance === "inferred" ? "accent" : field.provenance === "PUBLIC_CHANNEL_OBSERVED" ? "success" : "muted"}>
            {PROVENANCE[field.provenance]}
          </Badge>
        ) : null}
        {(field.provenance === "AI_SUGGESTED" || field.provenance === "inferred") && field.value != null && !editing ? (
          <>
            <button type="button" className="text-xs text-accent hover:underline" onClick={onApprove}>
              Approve
            </button>
            <button type="button" className="text-xs text-muted hover:text-text" onClick={onReject}>
              Reject
            </button>
          </>
        ) : null}
        {editable && !editing ? (
          <button
            type="button"
            className="ml-auto text-xs text-accent hover:underline"
            aria-label={`Edit ${humanise(name)}`}
            onClick={() => {
              setDraft(text);
              setEditing(true);
            }}
          >
            Edit
          </button>
        ) : null}
      </div>
      {editing ? (
        <div className="flex flex-col gap-2">
          {isList || text.length > 70 ? (
            <Textarea
              autoFocus
              aria-label={humanise(name)}
              rows={isList ? Math.max(3, draft.split("\n").length) : 3}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
            />
          ) : (
            <Input autoFocus aria-label={humanise(name)} value={draft} onChange={(e) => setDraft(e.target.value)} />
          )}
          {isList ? <span className="text-xs text-muted">One per line.</span> : null}
          <div className="flex gap-2">
            <Button size="sm" onClick={commit}>
              Done
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : isList ? (
        (field.value as unknown[]).length ? (
          <ul className="flex flex-wrap gap-1.5">
            {(field.value as unknown[]).map((v, i) => (
              <li key={i} className="rounded-sm bg-surface-2 px-2 py-0.5 text-sm">
                {String(v)}
              </li>
            ))}
          </ul>
        ) : (
          <span className="text-sm text-muted">Not set</span>
        )
      ) : (
        <p className={`text-sm ${text ? "" : "text-muted"}`}>{text || "Not set"}</p>
      )}
    </div>
  );
}

function StepPersona({ s, update, next, back }: StepProps) {
  const toast = useToast();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [jobStatus, setJobStatus] = useState<string | null>(null);
  const [jobError, setJobError] = useState<string | null>(null);
  const [aiStatus, setAiStatus] = useState<AiStatus | null>(null);
  // See StepScenarios: a cancelled first load must not block the replacement.
  const inflight = useRef<{ cancelled: boolean } | null>(null);
  const signal = useRef({ cancelled: false });
  const sig = JSON.stringify([selectionSig(s), [...s.chosen].sort()]);
  const publicChannel = publicOf(s);

  useEffect(() => {
    const current = { cancelled: false };
    signal.current = current;
    return () => {
      current.cancelled = true;
    };
  }, []);

  const apply = useCallback(
    (res: PersonaResult) => {
      update((p) => ({
        persona: mergeFields(p.persona, wrapFields(res.persona)),
        strategy: mergeFields(p.strategy, wrapFields(res.strategy)),
        suggested: res.suggested_interests?.length ? res.suggested_interests : p.suggested,
        personaSig: sig,
        // "ai · <model>" once the device answered; the model is the one it reported.
        personaSource: res.source ? `${res.source}${res.model ? ` · ${res.model}` : ""}` : p.personaSource,
      }));
    },
    [sig, update],
  );

  const load = useCallback(async () => {
    const live = signal.current;
    if (!s.category) return;
    if (inflight.current && !inflight.current.cancelled) return;
    inflight.current = live;
    setLoading(true);
    setError(null);
    try {
      const chosen = s.scenarios
        .filter((x) => s.chosen.includes(x.id))
        .map(({ _source, _model, ...rest }) => {
          void _source;
          void _model;
          return rest as Scenario;
        });
      const res = await channelApi.persona({
        category: s.category,
        niches: labelsOf(s.niches),
        answers: s.answers,
        followups: followupsOf(s),
        scenarios: chosen,
        channel_public: publicChannel,
        channel_id: s.channelId,
        channel_name: nameRef.current || undefined,
      });
      if (live.cancelled) return;
      apply({ ...res, source: res.source ?? "curated" });
      setAiStatus(res.ai_status ?? null);
      setJobError(null);
      setLoading(false);
      if (res.job_id) {
        setJobStatus("queued");
        const done = await pollJob<PersonaResult>(res.job_id, { signal: live, onStatus: (st) => !live.cancelled && setJobStatus(st) });
        if (live.cancelled) return;
        setJobStatus(null);
        if (done.error) setJobError(done.error);
        // The server merged the model's proposals into EMPTY fields only and
        // tagged them AI_SUGGESTED; `mergeFields` keeps anything typed here.
        if (done.result?.persona) {
          apply({ ...done.result, source: "ai", model: done.result.model ?? done.model ?? null });
          setAiStatus(null);
        }
      }
    } catch (e) {
      if (!live.cancelled) setError(errorText(e, "Could not draft the persona"));
    } finally {
      if (inflight.current === live) inflight.current = null;
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s.category, s.niches, s.answers, s.scenarios, s.chosen, s.questions, publicChannel, apply]);

  useEffect(() => {
    if (!s.persona) void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const nameRef = useRef("");
  const setField = (group: "persona" | "strategy", key: string, value: unknown, provenance: Provenance = "USER_SUPPLIED") =>
    update((p) => ({
      [group]: { ...(p[group] || {}), [key]: { value, provenance } },
    }));

  const planned = s.mode === "new";
  const displayName = planned || s.draft ? s.name.trim() : publicChannel?.display_name || "";
  nameRef.current = displayName;
  const stale = !!s.persona && s.personaSig !== null && s.personaSig !== sig;

  async function save() {
    if (planned && !displayName) {
      setSaveError("Give the planned channel a name.");
      return;
    }
    setSaving(true);
    setSaveError(null);
    const persona = persistFields(s.persona);
    const strategy = persistFields(s.strategy);
    try {
      if (s.channelId) {
        await api.updateChannel(s.channelId, { persona, strategy });
      } else {
        const channel = await channelApi.create({
          ref: planned ? undefined : publicChannel?.resolved_id || s.ref.trim() || undefined,
          display_name: displayName || undefined,
          persona,
          strategy,
          category: s.category || undefined,
          niches: labelsOf(s.niches),
          allow_draft: s.mode === "existing" && s.draft ? true : undefined,
        });
        if (!channel?.id) throw new Error("The channel was not saved.");
        update({ channelId: channel.id });
        try {
          await channelApi.clearDraft();
        } catch {
          /* draft clear is best-effort after a successful save */
        }
      }
      toast(s.channelId ? "Persona updated" : "Channel saved", "success");
      next();
    } catch (e) {
      setSaveError(errorText(e, "Could not save the channel"));
    } finally {
      setSaving(false);
    }
  }

  const groups: { key: "persona" | "strategy"; title: string; fields: Fields | null }[] = [
    { key: "persona", title: "Persona", fields: s.persona },
    { key: "strategy", title: "Strategy", fields: s.strategy },
  ];

  return (
    <StepFrame
      title="Review the persona"
      hint="Edit anything. Nothing is saved until you press Save."
      footer={
        <>
          <Button onClick={() => void save()} disabled={saving || loading || !s.persona}>
            {saving ? "Saving…" : s.channelId ? "Save changes" : "Save channel"}
          </Button>
          <Button variant="outline" onClick={() => void load()} disabled={loading}>
            {loading ? "Drafting…" : "Regenerate"}
          </Button>
          <Button variant="ghost" onClick={back}>
            Back
          </Button>
        </>
      }
    >
      <Card className="flex flex-col gap-2">
        {planned || s.draft ? (
          <label className="flex flex-col gap-2">
            <span className="folio">Channel name</span>
            <Input
              value={s.name}
              onChange={(e) => update({ name: e.target.value })}
              onBlur={() => {
                if (s.name.trim().toLowerCase().replace(/\s+/g, " ") === "breakthrough pulse") void load();
              }}
              placeholder="Name your channel plan"
            />
            <span className="text-xs text-muted">
              {planned ? "A plan inside Clipdesk — no YouTube channel is created." : "Manual draft · unverified."}
            </span>
          </label>
        ) : (
          <div className="flex items-center gap-3">
            <Avatar url={publicChannel?.avatar_url} name={displayName} />
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold">{displayName || s.ref}</p>
              <p className="text-xs text-muted">Public channel · ownership not verified</p>
            </div>
          </div>
        )}
      </Card>

      {s.persona ? (
        <SourceLine
          source={s.personaSource?.startsWith("ai") ? "ai" : "curated"}
          model={s.personaSource?.startsWith("ai") ? s.personaSource.split(" · ")[1] ?? null : null}
          jobStatus={jobStatus}
          jobError={jobError}
          aiStatus={aiStatus}
          what="the empty persona fields"
        />
      ) : null}
      {s.persona && s.personaSource?.startsWith("ai") ? (
        <p className="text-xs text-muted">
          Only fields marked “AI suggested” came from the model. Anything you selected or wrote is unchanged, and
          anything unknown stays “Not set”.
        </p>
      ) : null}
      {stale ? (
        <Notice>Your selections changed since this draft. “Regenerate” updates it and keeps the fields you wrote.</Notice>
      ) : null}
      {error ? <Notice tone="warn">{error}</Notice> : null}

      {!s.persona ? (
        loading ? (
          <Skeleton className="h-64" />
        ) : null
      ) : (
        <div className="grid gap-3 lg:grid-cols-2">
          {groups.map((g) =>
            g.fields && Object.keys(g.fields).length ? (
              <Card key={g.key} className="flex flex-col">
                <h3 className="pb-3 text-base font-semibold">{g.title}</h3>
                {Object.entries(g.fields).map(([k, f]) => (
                  <FieldRow
                    key={k}
                    name={k}
                    field={f}
                    onChange={(v) => setField(g.key, k, v, f.provenance === "AI_SUGGESTED" || f.provenance === "inferred" ? "edited" : "USER_SUPPLIED")}
                    onApprove={() => setField(g.key, k, f.value, "approved")}
                    onReject={() => setField(g.key, k, null, "rejected")}
                  />
                ))}
              </Card>
            ) : null,
          )}
        </div>
      )}
      {saveError ? <Notice tone="warn">{saveError}</Notice> : null}
    </StepFrame>
  );
}

/* ------------------------------------------------------------------ step 6 */

const CONTEXT_SOURCE: Record<string, string> = {
  creator_answer: "your plan",
  youtube_public: "public YouTube",
  research: "research",
  model_inference: "model",
};

function StepInterests({
  s,
  update,
  onDone,
}: {
  s: WizardState;
  update: StepProps["update"];
  onDone: (target: "research" | "later") => void;
}) {
  const channelId = s.channelId as string;
  const [text, setText] = useState("");
  const [busy, setBusy] = useState<"research" | "later" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [suggestNote, setSuggestNote] = useState<string | null>(null);
  const [auditLine, setAuditLine] = useState<string | null>(null);
  const saved = useRef(false);

  // Saving the persona started the bounded channel audit on the server. Follow
  // it here and offer its suggested topics, each labelled with its source.
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const deadline = Date.now() + 240_000;
    const tick = async () => {
      try {
        const res = await channelApi.context(channelId);
        if (cancelled) return;
        const audit = res.audit;
        if (audit?.state === "running" && Date.now() < deadline) {
          setAuditLine(`Auditing your channel context: ${audit.stage || "starting"}…`);
          timer = setTimeout(() => void tick(), 3000);
          return;
        }
        const topics = res.context?.suggested_topics || [];
        if (audit?.state === "failed") setAuditLine(`The channel audit did not finish (${audit.error || "failed"}).`);
        else if (res.context) setAuditLine(`Channel context v${res.version} is ready${topics.length ? `: ${topics.length} topic suggestions added below` : ""}.`);
        else setAuditLine(null);
        if (topics.length) {
          update((p) => {
            const have = new Set(p.suggested.map((x) => x.label.toLowerCase()));
            const extra = topics
              .filter((t) => !have.has(t.label.toLowerCase()))
              .map((t) => ({ label: t.label, question: t.question ?? null, source: `context:${t.provenance}` }));
            return extra.length ? { suggested: [...p.suggested, ...extra] } : {};
          });
        }
      } catch {
        if (!cancelled) setAuditLine(null);
      }
    };
    void tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [channelId]);

  // Persona drafting normally returns suggestions; ask the channel if it did not.
  useEffect(() => {
    if (s.suggested.length) return;
    let cancelled = false;
    channelApi
      .suggestInterests(channelId)
      .then((res) => {
        if (cancelled) return;
        if (res.items?.length) update({ suggested: res.items });
        else setSuggestNote("No suggestions yet — add your own below.");
      })
      .catch((e) => !cancelled && setSuggestNote(errorText(e, "Could not load suggested interests")));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [channelId]);

  const has = (label: string) => s.interests.some((i) => i.label.toLowerCase() === label.toLowerCase());
  const toggle = (item: PickedInterest) =>
    update((p) => ({
      interests: p.interests.some((i) => i.label.toLowerCase() === item.label.toLowerCase())
        ? p.interests.filter((i) => i.label.toLowerCase() !== item.label.toLowerCase())
        : [...p.interests, item],
    }));

  function add(event: React.FormEvent) {
    event.preventDefault();
    const value = text.trim();
    if (!value) return;
    if (!has(value)) {
      toggle({ label: value, question: value.endsWith("?") ? value : undefined, source: "user" });
    }
    setText("");
  }

  async function finish(target: "research" | "later") {
    setBusy(target);
    setError(null);
    try {
      if (s.interests.length && !saved.current) {
        await channelApi.addInterests(channelId, s.interests);
        saved.current = true;
      }
      if (target === "research") await channelApi.research(channelId, {});
      onDone(target);
    } catch (e) {
      setError(errorText(e, target === "research" && saved.current ? "Interests saved, but research could not start" : "Could not save interests"));
      setBusy(null);
    }
  }

  const own = s.interests.filter((i) => !s.suggested.some((x) => x.label.toLowerCase() === i.label.toLowerCase()));

  return (
    <StepFrame
      title="What should we research for this channel?"
      hint="Pick topics, or ask a specific question."
      footer={
        <>
          <Button onClick={() => void finish("research")} disabled={!!busy || s.interests.length === 0}>
            {busy === "research" ? "Starting…" : "Start research"}
          </Button>
          <Button variant="ghost" onClick={() => void finish("later")} disabled={!!busy}>
            {busy === "later" ? "Saving…" : "Later"}
          </Button>
          {s.interests.length === 0 ? <span className="text-xs text-muted">Select at least one interest to start research.</span> : null}
        </>
      }
    >
      {auditLine ? (
        <p className="text-xs text-muted" role="status">
          {auditLine}
        </p>
      ) : null}
      {s.suggested.length ? (
        <div className="flex flex-wrap gap-2" role="group" aria-label="Suggested interests">
          {s.suggested.map((it) => (
            <Chip
              key={it.label}
              selected={has(it.label)}
              title={[it.question, it.source?.startsWith("context:") ? `Source: ${CONTEXT_SOURCE[it.source.slice(8)] ?? it.source.slice(8)}` : null]
                .filter(Boolean)
                .join(" · ") || undefined}
              onClick={() => toggle({ label: it.label, question: it.question || undefined, source: "suggested" })}
            >
              {it.label}
              {it.source?.startsWith("context:") ? (
                <span className="rounded-sm bg-surface-2 px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-[0.12em] text-muted">
                  {CONTEXT_SOURCE[it.source.slice(8)] ?? it.source.slice(8)}
                </span>
              ) : null}
            </Chip>
          ))}
        </div>
      ) : suggestNote ? (
        <Notice>{suggestNote}</Notice>
      ) : (
        <Skeleton className="h-12" />
      )}

      {own.length ? (
        <div className="flex flex-wrap items-center gap-2">
          <span className="folio">Yours</span>
          {own.map((it) => (
            <Chip key={it.label} selected onClick={() => toggle(it)}>
              {it.label}
            </Chip>
          ))}
        </div>
      ) : null}

      <form onSubmit={add} className="flex gap-2">
        <Input
          aria-label="Add a topic or a question"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="A topic, or a question like “Who controls the worldwide money?”"
        />
        <Button type="submit" variant="outline" disabled={!text.trim()} className="shrink-0">
          Add
        </Button>
      </form>
      {error ? <Notice tone="warn">{error}</Notice> : null}
    </StepFrame>
  );
}
