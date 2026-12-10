"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { api, type VideoIdea } from "@/lib/api";
import { researchApi, studioApi, type IdeaSummary } from "@/lib/research-api";
import { Button, Dialog, Field, Select, Status, Textarea, useToast, type StatusKind } from "@/components/ui";

/**
 * Pieces shared by the creator's Today page and the Ideas workspace: the idea
 * detail (lazy, cached), the fields worth reading, and the five actions. Every
 * action calls a route that already exists; nothing here invents data.
 */

export type IdeaDetail = VideoIdea;

/* ------------------------------------------------------------ idea detail */

const cache = new Map<string, IdeaDetail>();

export function forgetIdea(id: string) {
  cache.delete(id);
}

/** `GET /ideas/{id}`, the same read the idea page uses. Cached per session. */
export function useIdeaDetail(id: string | null | undefined) {
  const [detail, setDetail] = useState<IdeaDetail | null>(id ? cache.get(id) ?? null : null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!id) {
      setDetail(null);
      return;
    }
    const hit = cache.get(id);
    setDetail(hit ?? null);
    setError(null);
    if (hit) return;
    let live = true;
    setLoading(true);
    api
      .idea(id)
      .then((d) => {
        cache.set(id, d);
        if (live) setDetail(d);
      })
      .catch((e) => {
        if (live) setError(e instanceof Error ? e.message : "The idea did not load.");
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [id]);

  return { detail, error, loading };
}

/* ----------------------------------------------------------------- status */

const DISPLAY: Record<string, { kind: StatusKind; label: string }> = {
  researching: { kind: "running", label: "Researching" },
  generating_script: { kind: "running", label: "Writing script" },
  ready_to_review: { kind: "live", label: "Ready to review" },
  needs_fact_check: { kind: "preview", label: "Needs fact check" },
  approved: { kind: "done", label: "Approved" },
  assigned: { kind: "done", label: "Assigned" },
  recorded: { kind: "done", label: "Recorded" },
  ready_to_publish: { kind: "done", label: "Ready to publish" },
  rejected: { kind: "paused", label: "Not interested" },
  script_failed: { kind: "failed", label: "Script failed" },
};

export function IdeaStatus({ idea }: { idea: Pick<IdeaSummary, "display_status"> }) {
  const meta = DISPLAY[String(idea.display_status ?? "")];
  if (!meta) return null;
  return <Status kind={meta.kind}>{meta.label}</Status>;
}

/**
 * One readiness vocabulary across every surface, derived from the server's own
 * canonical `display_status` (api/app/dashboard.py) refined by the stored
 * production status. Never a guess: an unmapped state falls back to Exploratory.
 */
export type Readiness = { kind: StatusKind; label: string };

const READINESS: Record<string, Readiness> = {
  ready_to_review: { kind: "done", label: "Narration ready" },
  needs_fact_check: { kind: "preview", label: "Needs fact check" },
  generating_script: { kind: "running", label: "Writing script" },
  script_failed: { kind: "failed", label: "Script failed" },
  researching: { kind: "accent", label: "Idea ready to explore" },
  approved: { kind: "live", label: "Ready to produce" },
  assigned: { kind: "accent", label: "Preparing package" },
  recorded: { kind: "success", label: "Recorded" },
  ready_to_publish: { kind: "success", label: "Ready to publish" },
  rejected: { kind: "paused", label: "Not interested" },
  archived: { kind: "paused", label: "Archived" },
};

/** Production phases that refine what `display_status` can say on its own. */
const PRODUCTION_READINESS: Record<string, Readiness> = {
  preparing: { kind: "accent", label: "Preparing package" },
  ready_to_record: { kind: "live", label: "Ready to record" },
  editing: { kind: "accent", label: "Editing" },
  review_required: { kind: "preview", label: "Needs your review" },
  changes_requested: { kind: "preview", label: "Changes requested" },
  recorded: { kind: "success", label: "Recorded" },
  published: { kind: "success", label: "Published" },
  learning: { kind: "success", label: "Learning from outcome" },
};

export type ReadinessInput = {
  display_status?: string | null;
  status?: string | null;
  has_script?: boolean | null;
  script_state?: string | null;
  production_status?: string | null;
};

export function readinessOf(i: ReadinessInput): Readiness {
  const key = String(i.display_status ?? i.status ?? "");
  // Readiness is only claimed when the stored artifact exists to back it.
  if (i.script_state === "failed") return READINESS.script_failed;
  if ((key === "ready_to_review" || key === "needs_fact_check") && !i.has_script) {
    return { kind: "muted", label: "Exploratory" };
  }
  const productionKey = i.production_status ?? "";
  const production = i.production_status ? PRODUCTION_READINESS[productionKey] : undefined;
  if (production) {
    // A package phase before a narration exists is an approval state, not a
    // prepared package. Keep the two ideas distinct rather than imply a script.
    const packagePhase = new Set(["preparing", "editing", "review_required", "changes_requested", "recorded"]);
    if (i.has_script === false && packagePhase.has(productionKey)) {
      return { kind: "accent", label: "Needs narration first" };
    }
    return production;
  }
  return READINESS[key] ?? (i.has_script ? READINESS.ready_to_review : { kind: "muted", label: "Exploratory" });
}

/** The readiness chip used on rows, panels and briefings. */
export function ReadinessBadge({ idea }: { idea: ReadinessInput }) {
  const r = readinessOf(idea);
  return <Status kind={r.kind}>{r.label}</Status>;
}

/** Qualified = the server's own rule (viable verdict, no failed gate). */
export function QualityLabel({ recommended }: { recommended: boolean }) {
  return recommended ? <Status kind="live">Qualified</Status> : <Status kind="planned">Exploratory</Status>;
}

export const isOpen = (i: Pick<IdeaSummary, "status">) => i.status !== "rejected" && i.status !== "archived";

/* ------------------------------------------------------------------ facts */

const EFFORT: Record<string, string> = { low: "Low effort", medium: "Medium effort", high: "High effort" };

export type Fact = { key: string; label: string; value: string };

/** Only the fields the idea actually has. An empty field is left out. */
export function ideaFacts(d: IdeaDetail): Fact[] {
  const clean = (v: unknown) => (typeof v === "string" && v.trim() ? v.trim() : "");
  const twist =
    clean(d.concept?.unique_contribution) || clean(d.angles?.[0]?.why_original) || clean(d.angles?.[0]?.approach);
  const rows: Fact[] = [
    { key: "why", label: "Why it matters now", value: clean(d.why_now) },
    { key: "premise", label: "Premise", value: clean(d.concept?.premise) },
    { key: "angle", label: "Your angle", value: clean(d.angle) },
    { key: "hook", label: "Hook", value: clean(d.hook) },
    { key: "twist", label: "The twist", value: twist },
    { key: "thumb", label: "Thumbnail direction", value: clean(d.thumbnail_concept) },
    { key: "audience", label: "Who it is for", value: clean(d.audience) },
    { key: "payoff", label: "Viewer payoff", value: clean(d.promise) || clean(d.concept?.viewer_transformation) },
    {
      key: "effort",
      label: "Production effort",
      value: d.production_effort ? EFFORT[d.production_effort] ?? d.production_effort : "",
    },
  ];
  return rows.filter((r) => r.value);
}

export function evidenceLine(summary: Pick<IdeaSummary, "evidence_count">, d?: IdeaDetail | null): string {
  const n = summary.evidence_count ?? (d?.sources ? d.sources.length : null);
  if (n == null) return "Evidence count not recorded";
  if (n === 0) return "No stored evidence yet";
  return `${n} piece${n === 1 ? "" : "s"} of evidence`;
}

export function FactList({ facts, columns = false }: { facts: Fact[]; columns?: boolean }) {
  return (
    <dl className={`grid gap-x-10 gap-y-5 ${columns ? "sm:grid-cols-2" : ""}`}>
      {facts.map((f) => (
        <div key={f.key} className="flex min-w-0 flex-col gap-1.5">
          <dt className="folio">{f.label}</dt>
          <dd className="text-[0.9375rem] leading-[1.55] text-text">{f.value}</dd>
        </div>
      ))}
    </dl>
  );
}

/* ------------------------------------------------------------ script preview */

export type ScriptPreviewData = { scenes: number; first: string; minutes: number | null };

/** The stored script's own spoken lines: scene count and the first thing said. */
export function scriptPreview(d: IdeaDetail): ScriptPreviewData | null {
  const s = d.script;
  if (!s) return null;
  const narrative = Array.isArray(s.narrative) ? s.narrative.filter((b) => b && typeof b.narration === "string") : [];
  const first = narrative.find((b) => b.narration.trim())?.narration.trim() ?? s.hook ?? "";
  if (narrative.length === 0 && !first) return null;
  return { scenes: narrative.length, first, minutes: typeof s.estimated_minutes === "number" ? s.estimated_minutes : null };
}

/** A compact read-off of the real script, never an empty "completed" card. */
export function ScriptPreview({ detail, state }: { detail: IdeaDetail; state?: string | null }) {
  const p = scriptPreview(detail);
  if (!p) return null;
  const writing = state === "generating";
  return (
    <section className="flex flex-col gap-2 border-y border-border py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="folio">
          Narration · {p.scenes} scene{p.scenes === 1 ? "" : "s"}
          {p.minutes ? ` · about ${p.minutes} min` : ""}
        </span>
        <Status kind={writing ? "running" : state === "failed" ? "failed" : "done"}>
          {writing ? "Writing" : state === "failed" ? "Script failed" : "Ready"}
        </Status>
      </div>
      {p.first ? <p className="text-[0.9375rem] leading-[1.55] text-text">{p.first}</p> : null}
    </section>
  );
}

/* ---------------------------------------------------------------- actions */

export const REJECT_REASONS: { id: string; label: string }[] = [
  { id: "not_relevant_to_my_audience", label: "Not relevant to my audience" },
  { id: "already_covered_this", label: "I already covered this" },
  { id: "too_generic", label: "Too generic" },
  { id: "not_original_enough", label: "Not original enough" },
  { id: "too_difficult_to_produce", label: "Too difficult to produce" },
  { id: "wrong_format", label: "Wrong format" },
  { id: "weak_opening", label: "Weak opening" },
  { id: "weak_payoff", label: "Weak payoff" },
  { id: "incorrect_information", label: "Incorrect information" },
  { id: "other", label: "Something else" },
];

export type IdeaActionName = "deepen" | "script" | "approve" | "produce" | "reject" | "hook";

/**
 * The five things a creator can do with an idea. `busy` is `"<action>:<id>"`
 * while a request is in flight. `onChanged` runs after anything that changes
 * what the lists should show.
 */
export function useIdeaActions(onChanged: (id: string, action: IdeaActionName) => void) {
  const toast = useToast();
  const router = useRouter();
  const [busy, setBusy] = useState<string | null>(null);

  const run = useCallback(
    async (action: IdeaActionName, id: string, work: () => Promise<void>, failed: string) => {
      setBusy(`${action}:${id}`);
      try {
        await work();
        forgetIdea(id);
        onChanged(id, action);
        return true;
      } catch (e) {
        toast(e instanceof Error && e.message ? `${failed}: ${e.message}` : failed, "danger");
        return false;
      } finally {
        setBusy(null);
      }
    },
    [onChanged, toast],
  );

  return {
    busy,
    is: (action: IdeaActionName, id: string) => busy === `${action}:${id}`,
    /** `POST /ideas/{id}/deepen`: the durable "research more" run. */
    deepen: (id: string) =>
      run(
        "deepen",
        id,
        async () => {
          await studioApi.deepen(id);
          toast("Researching this idea further. New evidence is added to it when the run ends.", "success");
        },
        "Could not start deeper research",
      ),
    /** `POST /ideas/{id}/regenerate`: writes the script in the background. */
    script: (id: string) =>
      run(
        "script",
        id,
        async () => {
          await researchApi.retryScript(id);
          toast("Writing the script on your computer. It appears on the idea when it is ready.", "success");
        },
        "Could not start the script",
      ),
    /** `PATCH /ideas/{id}` with `status: approved`: saves it for production. */
    approve: (id: string) =>
      run(
        "approve",
        id,
        async () => {
          await api.updateIdea(id, { status: "approved" });
          toast("Saved. It is on your production board.", "success");
        },
        "Could not save the idea",
      ),
    /** `POST /projects/from-idea`, then the project page. */
    produce: (id: string) =>
      run(
        "produce",
        id,
        async () => {
          const project = await api.createProjectFromIdea(id);
          toast(project.duplicate ? "Opening the existing project" : "Production started", "success");
          router.push(`/production/${project.id}`);
        },
        "Could not start production",
      ),
    /** `POST /ideas/{id}/feedback`: rejects and teaches the next round. */
    reject: (id: string, reason: string, note: string) =>
      run(
        "reject",
        id,
        async () => {
          await api.rejectIdea(id, reason, note);
          toast("Removed. Your reason steers the next round of ideas.");
        },
        "Could not remove the idea",
      ),
    /** `POST /ideas/{id}/studio/improve-hook`: a stronger opening, written by the model. */
    hook: (id: string) =>
      run(
        "hook",
        id,
        async () => {
          const res = await studioApi.improveHook(id);
          toast(res.accepted ? "A new opening is on the idea." : "The current opening was kept.", res.accepted ? "success" : undefined);
        },
        "Could not improve the hook",
      ),
  };
}

export type IdeaActions = ReturnType<typeof useIdeaActions>;

export type Reaction = "like" | "dislike";

/**
 * Like / dislike, reversible. A like is a positive evaluation of the idea, not
 * an approval; the selected state comes from the creator's stored preferences
 * and survives a refresh. `aria-pressed` makes the state available to a
 * screen reader; the label changes so it is available to everyone else.
 */
export function ReactionBar({
  reaction,
  busy,
  onReact,
  compact = false,
}: {
  reaction: Reaction | null;
  busy: boolean;
  onReact: (action: "like" | "unlike" | "dislike" | "undislike") => void;
  compact?: boolean;
}) {
  const base =
    "inline-flex items-center justify-center rounded-full border font-medium transition-colors duration-1 ease-out disabled:opacity-50";
  const size = compact ? "min-h-[2.5rem] px-3 text-[0.8125rem]" : "min-h-[2.75rem] px-4 text-[0.8125rem]";
  const on = "border-text bg-text text-bg";
  const off = "border-border bg-surface-2/60 text-text hover:border-text hover:bg-surface-2";
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Your reaction to this idea">
      <button
        type="button"
        aria-pressed={reaction === "like"}
        disabled={busy}
        onClick={() => onReact(reaction === "like" ? "unlike" : "like")}
        className={`${base} ${size} ${reaction === "like" ? on : off}`}
      >
        {reaction === "like" ? "Liked" : "Like"}
      </button>
      <button
        type="button"
        aria-pressed={reaction === "dislike"}
        disabled={busy}
        onClick={() => onReact(reaction === "dislike" ? "undislike" : "dislike")}
        className={`${base} ${size} ${reaction === "dislike" ? on : off}`}
      >
        {reaction === "dislike" ? "Remove dislike" : "Dislike"}
      </button>
    </div>
  );
}

/** One idea's like/dislike, from the creator's stored preferences. */
export function useIdeaReaction(ideaId: string | null) {
  const toast = useToast();
  const [reaction, setReaction] = useState<Reaction | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!ideaId) return;
    api
      .profile()
      .then((res) => {
        const r = (res.profile?.preferences?.reactions as Record<string, unknown> | undefined)?.[ideaId];
        setReaction(r === "like" || r === "dislike" ? r : null);
      })
      .catch(() => {});
  }, [ideaId]);
  const react = useCallback(
    async (action: "like" | "unlike" | "dislike" | "undislike") => {
      if (!ideaId) return;
      const prev = reaction;
      const next = action === "like" ? "like" : action === "dislike" ? "dislike" : null;
      setReaction(next);
      setBusy(true);
      try {
        const res = await api.reactIdea(ideaId, action);
        const r = (res.preferences?.reactions as Record<string, unknown> | undefined)?.[ideaId];
        setReaction(r === "like" || r === "dislike" ? r : null);
      } catch (e) {
        setReaction(prev);
        toast(e instanceof Error && e.message ? e.message : "Could not save that reaction", "danger");
      } finally {
        setBusy(false);
      }
    },
    [ideaId, reaction, toast],
  );
  return { reaction, busy, react };
}

/** Confirms "Not interested" and collects the reason the server requires. */
export function RejectDialog({
  idea,
  actions,
  onClose,
}: {
  idea: Pick<IdeaSummary, "id" | "title"> | null;
  actions: IdeaActions;
  onClose: () => void;
}) {
  const [reason, setReason] = useState(REJECT_REASONS[0].id);
  const [note, setNote] = useState("");
  useEffect(() => {
    if (idea) {
      setReason(REJECT_REASONS[0].id);
      setNote("");
    }
  }, [idea]);
  const sending = idea ? actions.is("reject", idea.id) : false;
  return (
    <Dialog open={!!idea} onClose={onClose} title="Not interested?">
      {idea ? (
        <form
          className="flex flex-col gap-5"
          onSubmit={(e) => {
            e.preventDefault();
            void actions.reject(idea.id, reason, note.trim()).then((ok) => ok && onClose());
          }}
        >
          <p className="text-[0.9375rem] leading-[1.55] text-muted">
            <span className="font-medium text-text">{idea.title}</span> leaves your recommendations. The reason is
            remembered, so the next ideas move away from it.
          </p>
          <Field label="Why not">
            <Select value={reason} onChange={(e) => setReason(e.target.value)}>
              {REJECT_REASONS.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Anything to add (optional)">
            <Textarea rows={3} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <div className="flex flex-wrap justify-end gap-2">
            <Button type="button" variant="ghost" size="sm" onClick={onClose}>
              Keep it
            </Button>
            <Button type="submit" variant="danger" size="sm" disabled={sending}>
              {sending ? "Removing…" : "Remove this idea"}
            </Button>
          </div>
        </form>
      ) : null}
    </Dialog>
  );
}

/* --------------------------------------------------------- channel switch */

export type ChannelOption = { id: string; name: string; handle?: string | null };

/** Pills for choosing whose ideas are shown. Hidden when there is one channel. */
export function ChannelSwitch({
  channels,
  value,
  onChange,
  all = false,
}: {
  channels: ChannelOption[];
  value: string | null;
  onChange: (id: string | null) => void;
  all?: boolean;
}) {
  if (channels.length < 2) return null;
  const options: { id: string | null; name: string; handle?: string | null }[] = all
    ? [{ id: null, name: "All channels", handle: null }, ...channels]
    : channels;
  // Two channels can share a display name; the handle disambiguates them.
  const duplicateNames = new Set(
    channels.map((c) => c.name).filter((n, i, allNames) => allNames.indexOf(n) !== i),
  );
  return (
    <div role="group" aria-label="Channel" className="flex flex-wrap gap-2">
      {options.map((c) => (
        <Pill key={c.id ?? "all"} active={value === c.id} onClick={() => onChange(c.id)}>
          {c.name}
          {c.handle && duplicateNames.has(c.name) ? (
            <span className="opacity-60"> · {c.handle}</span>
          ) : null}
        </Pill>
      ))}
    </div>
  );
}

export function Pill({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={`inline-flex min-h-[2.75rem] max-w-full items-center rounded-full border px-4 text-[0.8125rem] font-medium transition-colors duration-1 ease-out ${
        active ? "border-text bg-text text-bg" : "border-border bg-surface text-muted hover:border-text hover:text-text"
      }`}
    >
      <span className="truncate">{children}</span>
    </button>
  );
}

const KEY = "clipdesk.creator.channel";

/** The creator's chosen channel, remembered across Today and Ideas. */
export function useChannelChoice(channels: ChannelOption[], fallback: string | null) {
  const [choice, setChoice] = useState<string | null>(null);
  useEffect(() => {
    try {
      setChoice(window.localStorage.getItem(KEY));
    } catch {
      /* private mode: keep the default */
    }
  }, []);
  const valid = choice && channels.some((c) => c.id === choice) ? choice : fallback;
  const choose = (id: string | null) => {
    setChoice(id);
    try {
      if (id) window.localStorage.setItem(KEY, id);
      else window.localStorage.removeItem(KEY);
    } catch {
      /* ignore */
    }
  };
  return [valid, choose] as const;
}
