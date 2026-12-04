"use client";

/**
 * Review, edit and approve the channel strategy (Agent D).
 *
 * Shows the approved strategy and, beside it, the open draft a refresh or an
 * edit produced, with a section diff. Nothing replaces the approved strategy
 * until the creator presses Approve. Every item shows its uncertainty and,
 * on demand, its basis (which answer, video, audience question, competitor
 * or model citation it rests on). The intelligence job's live stage, a
 * Cancel button and its deadline are shown while it runs.
 *
 * Props:
 *   channelId            the creator channel.
 *   onOpenQuestionnaire  "Change answers" (the panel wrapper shows the questionnaire).
 *   onChanged            called after approve / discard / edit / refresh.
 *   refreshKey           bump to reload (e.g. after the questionnaire queued a job).
 */
import { useCallback, useEffect, useState } from "react";
import { ago, errorText } from "@/lib/channel-api";
import {
  ACTIVE_AUDIT,
  profileApi,
  type Basis,
  type Proposal,
  type StrategyItem,
  type StrategySection,
  type StrategyView,
  type Uncertainty,
} from "@/lib/channel-profile-api";
import { Badge, Button, Card, Notice, Skeleton, Textarea, useToast } from "./ui";

const UNCERTAINTY_TONE: Record<Uncertainty, "success" | "needs" | "danger"> = {
  low: "success",
  medium: "needs",
  high: "danger",
};
const BASIS_LABEL: Record<string, string> = {
  answer: "your answer",
  edit: "your edit",
  video: "your video",
  demand: "audience question",
  evidence: "research results",
  competitor: "competitor",
  idea: "idea",
  research: "research topic",
  channel: "channel page",
  model: "model",
};

export function UncertaintyBadge({ level }: { level: Uncertainty }) {
  return (
    <Badge tone={UNCERTAINTY_TONE[level]} title={`Uncertainty: ${level}`}>
      {level === "low" ? "sure" : level === "medium" ? "likely" : "unsure"}
    </Badge>
  );
}

function BasisList({ basis }: { basis: Basis[] }) {
  if (!basis.length) return null;
  return (
    <ul className="mt-1 flex flex-col gap-0.5 border-l border-border pl-3 text-[11px] text-muted">
      {basis.map((b, i) => (
        <li key={i}>
          <span className="font-mono uppercase tracking-wide">{BASIS_LABEL[b.kind] ?? b.kind}</span> · {b.text}
          {b.at ? ` (${b.at})` : ""}
        </li>
      ))}
    </ul>
  );
}

function Item({ item }: { item: StrategyItem }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="flex flex-col gap-0.5 py-1.5">
      <div className="flex flex-wrap items-start gap-2">
        <span className={item.feasible === false ? "text-sm text-muted line-through" : "text-sm"}>{item.label}</span>
        <UncertaintyBadge level={item.uncertainty} />
        {item.role === "suggested" ? <Badge>suggested</Badge> : null}
        {item.role === "primary" ? <Badge tone="accent">primary</Badge> : null}
        {item.provenance === "model_inference" ? <Badge>model</Badge> : null}
        <button type="button" className="text-[11px] text-accent hover:underline" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? "Hide basis" : "Why?"}
        </button>
      </div>
      {item.detail ? <span className="text-xs text-muted">{item.detail}</span> : null}
      {open ? <BasisList basis={item.basis} /> : null}
    </li>
  );
}

function Section({
  section,
  editable,
  onSave,
  changed,
}: {
  section: StrategySection;
  editable: boolean;
  onSave: (key: string, value: string | string[]) => Promise<boolean>;
  changed: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  function start() {
    setText(section.kind === "text" ? section.value ?? "" : section.items.map((i) => i.label).join("\n"));
    setEditing(true);
  }
  async function save() {
    setSaving(true);
    const value = section.kind === "text" ? text.trim() : text.split("\n").map((l) => l.trim()).filter(Boolean);
    if (await onSave(section.key, value)) setEditing(false);
    setSaving(false);
  }

  const empty = section.kind === "text" ? !section.value : !section.items.length;
  return (
    <section className={`flex flex-col gap-2 rounded-md p-4 ring-1 ${changed ? "ring-accent/50" : "ring-border"}`} aria-label={section.label}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-sm font-semibold">{section.label}</h3>
          {!empty ? <UncertaintyBadge level={section.uncertainty} /> : null}
          {section.edited ? <Badge tone="accent">edited by you</Badge> : null}
          {changed ? <Badge tone="needs">changed</Badge> : null}
        </div>
        {editable && !editing ? (
          <Button size="sm" variant="ghost" onClick={start}>
            Edit
          </Button>
        ) : null}
      </div>
      {editing ? (
        <div className="flex flex-col gap-2">
          <Textarea
            rows={section.kind === "text" ? 3 : Math.min(10, Math.max(3, section.items.length + 1))}
            value={text}
            onChange={(e) => setText(e.target.value)}
            aria-label={`Edit ${section.label}`}
          />
          {section.kind === "items" ? <p className="text-[11px] text-muted">One per line. Unchanged lines keep their basis.</p> : null}
          <div className="flex gap-2">
            <Button size="sm" onClick={() => void save()} disabled={saving}>
              {saving ? "Saving…" : "Save to draft"}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : section.kind === "text" ? (
        <div className="flex flex-col gap-1">
          <p className="text-sm">{section.value || <span className="text-muted">Not enough information yet.</span>}</p>
          {section.alternative ? <p className="text-[11px] text-muted">From your answers alone: {section.alternative}</p> : null}
          {section.basis.length ? (
            <button type="button" className="self-start text-[11px] text-accent hover:underline" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
              {open ? "Hide basis" : "Why?"}
            </button>
          ) : null}
          {open ? <BasisList basis={section.basis} /> : null}
        </div>
      ) : empty ? (
        <p className="text-sm text-muted">Nothing yet.</p>
      ) : (
        <ul className="flex flex-col divide-y divide-border/40">
          {section.items.map((item, i) => (
            <Item key={`${item.label}-${i}`} item={item} />
          ))}
        </ul>
      )}
    </section>
  );
}

function Diff({ proposal }: { proposal: Proposal }) {
  const changes = proposal.diff.changes ?? [];
  if (!changes.length) return <p className="text-xs text-muted">No section differs.</p>;
  return (
    <ul className="flex flex-col gap-2 text-xs" aria-label="What changes if you approve">
      {changes.map((c) => (
        <li key={c.key} className="flex flex-col gap-0.5">
          <span className="font-semibold">{c.label}</span>
          {c.before !== undefined || c.after !== undefined ? (
            <>
              {c.before ? <span className="text-danger">− {c.before}</span> : null}
              {c.after ? <span className="text-success">+ {c.after}</span> : null}
            </>
          ) : null}
          {(c.removed ?? []).map((x) => (
            <span key={`r-${x}`} className="text-danger">
              − {x}
            </span>
          ))}
          {(c.added ?? []).map((x) => (
            <span key={`a-${x}`} className="text-success">
              + {x}
            </span>
          ))}
        </li>
      ))}
    </ul>
  );
}

export function ChannelStrategyReview({
  channelId,
  onOpenQuestionnaire,
  onChanged,
  refreshKey = 0,
}: {
  channelId: string;
  onOpenQuestionnaire?: () => void;
  onChanged?: () => void;
  refreshKey?: number;
}) {
  const toast = useToast();
  const [view, setView] = useState<StrategyView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showing, setShowing] = useState<"draft" | "approved">("draft");
  const [busy, setBusy] = useState<string | null>(null);
  const running = ACTIVE_AUDIT.has(view?.audit?.state ?? "");

  const load = useCallback(async () => {
    try {
      setView(await profileApi.strategy(channelId));
      setError(null);
    } catch (e) {
      setError(errorText(e, "Could not load the strategy"));
    }
  }, [channelId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => void load(), 3000);
    return () => clearInterval(timer);
  }, [running, load]);

  // A job that just finished: tell the creator what it produced, once.
  const [wasRunning, setWasRunning] = useState(false);
  useEffect(() => {
    if (running) setWasRunning(true);
    else if (wasRunning && view) {
      setWasRunning(false);
      const s = view.audit.strategy;
      if (view.audit.state === "done") {
        toast(s?.stored === false ? "Nothing changed since the last proposal" : "A new strategy proposal is ready to review", "success");
        setShowing("draft");
        onChanged?.();
      }
    }
  }, [running]); // eslint-disable-line react-hooks/exhaustive-deps

  async function act(name: string, fn: () => Promise<StrategyView | { audit: StrategyView["audit"] }>, ok: string) {
    setBusy(name);
    try {
      const res = await fn();
      if ("approved" in res) setView(res);
      else await load();
      if ("audit" in res && !("approved" in res) && res.audit.limited) toast(res.audit.detail || "The daily limit is reached", "danger");
      else toast(ok, "success");
      onChanged?.();
      return true;
    } catch (e) {
      toast(errorText(e, "That did not work"), "danger");
      return false;
    } finally {
      setBusy(null);
    }
  }

  if (error && !view) return <Notice tone="warn">{error}</Notice>;
  if (!view) return <Skeleton className="h-64" />;
  if (!view.migrated) return <Notice tone="warn">The strategy needs database migration 0082.</Notice>;

  const { approved, draft, audit } = view;
  const current = showing === "approved" ? approved ?? draft : draft ?? approved;
  const changed = new Set(current === draft ? draft?.diff.changed_sections ?? [] : []);
  const strategy = current?.strategy;

  return (
    <Card className="flex flex-col gap-4 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="text-base font-semibold">Channel strategy</h2>
          <p className="text-xs text-muted">
            {approved ? `Approved v${approved.version}${approved.approved_at ? ` · ${ago(approved.approved_at)}` : ""}` : "Nothing approved yet"}
            {draft ? ` · proposal v${draft.version} waiting for review` : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {onOpenQuestionnaire ? (
            <Button size="sm" variant="ghost" onClick={onOpenQuestionnaire}>
              {view.profile.complete ? "Change answers" : "Answer questions"}
            </Button>
          ) : null}
          {running ? (
            <Button size="sm" variant="ghost" disabled={!!busy || !!audit.cancel_requested} onClick={() => void act("cancel", () => profileApi.cancel(channelId), "Stopped. Nothing was replaced.")}>
              {audit.cancel_requested ? "Stopping…" : "Cancel"}
            </Button>
          ) : null}
          <Button size="sm" variant="outline" disabled={running || !!busy || !view.profile.answered} onClick={() => void act("generate", () => profileApi.generate(channelId), "Re-evaluating the channel")} title="Re-run channel intelligence and propose strategy updates. Your approved strategy is never overwritten until you approve.">
            {running ? "Working…" : approved || draft ? "Re-evaluate channel" : "Generate strategy"}
          </Button>
        </div>
      </div>

      {running ? (
        <Notice>
          {audit.stage || "Queued"}
          {audit.deadline_at ? ` · stops by ${new Date(audit.deadline_at).toLocaleTimeString()}` : ""}. It reads your answers and
          stored channel data; only what changed since the last proposal goes to the model.
        </Notice>
      ) : null}
      {audit.state === "failed" || audit.state === "interrupted" ? <Notice tone="warn">The last run stopped: {audit.error || audit.state}.</Notice> : null}

      {!approved && !draft && !running ? (
        <div className="flex flex-col gap-2">
          <p className="text-sm text-muted">
            {view.profile.complete
              ? "Your answers are in. Generate a strategy to review."
              : "Answer the 2-minute questionnaire and ClipDesk proposes a strategy from your answers, your channel and its research."}
          </p>
          {!view.profile.complete && onOpenQuestionnaire ? (
            <Button size="sm" className="self-start" onClick={onOpenQuestionnaire}>
              Start the questionnaire
            </Button>
          ) : null}
        </div>
      ) : null}

      {draft ? (
        <div className="flex flex-col gap-3 rounded-md bg-surface-2 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-col gap-0.5">
              <span className="text-sm font-semibold">
                Proposal v{draft.version} {draft.source === "creator_edit" ? "(your edits)" : ""}
              </span>
              <span className="text-xs text-muted">
                {approved
                  ? `${draft.diff.changes?.length ?? 0} section(s) differ from approved v${approved.version}. Approving replaces it; until then it stays in force.`
                  : "The first proposal. Review it, edit any section, then approve."}
              </span>
            </div>
            <div className="flex gap-2">
              <Button size="sm" disabled={!!busy} onClick={() => void act("approve", () => profileApi.approve(channelId, draft.id), "Strategy approved")}>
                {busy === "approve" ? "Approving…" : "Approve"}
              </Button>
              <Button size="sm" variant="ghost" disabled={!!busy} onClick={() => void act("discard", () => profileApi.discard(channelId, draft.id), "Proposal discarded")}>
                Discard
              </Button>
            </div>
          </div>
          {approved ? <Diff proposal={draft} /> : null}
          {approved ? (
            <div className="flex gap-1" role="tablist" aria-label="Which strategy to show">
              {(["draft", "approved"] as const).map((k) => (
                <button
                  key={k}
                  type="button"
                  role="tab"
                  aria-selected={showing === k}
                  onClick={() => setShowing(k)}
                  className={showing === k ? "rounded-md bg-surface px-3 py-1 text-xs font-medium" : "rounded-md px-3 py-1 text-xs text-muted hover:text-text"}
                >
                  {k === "draft" ? `Proposal v${draft.version}` : `Approved v${approved.version}`}
                </button>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      {strategy ? (
        <>
          {strategy.notes.map((n) => (
            <Notice key={n.kind} tone="warn">
              {n.text}
            </Notice>
          ))}
          <div className="grid gap-3 md:grid-cols-2">
            {view.sections.map((s) =>
              strategy.sections[s.key] ? (
                <div key={s.key} className={s.kind === "text" || s.key === "recommended_strategy" ? "md:col-span-2" : ""}>
                  <Section
                    section={strategy.sections[s.key]}
                    editable={!running}
                    changed={changed.has(s.key)}
                    onSave={(key, value) => act(`edit:${key}`, () => profileApi.editSection(channelId, key, value), "Saved to the draft")}
                  />
                </div>
              ) : null,
            )}
          </div>
          <p className="text-[11px] text-muted">
            Built {ago(strategy.generated_at)} from {strategy.inputs_summary?.answers ?? 0} answers,{" "}
            {strategy.inputs_summary?.videos ?? 0} stored video titles, {strategy.inputs_summary?.audience_questions ?? 0} audience
            questions, {strategy.inputs_summary?.evidence_items ?? 0} research results and {strategy.inputs_summary?.competitors ?? 0}{" "}
            saved competitors.{" "}
            {strategy.model?.used ? "One model call refined it." : `No model suggestions${strategy.model?.detail ? ` (${strategy.model.detail})` : ""}.`}
            {strategy.unavailable.length ? ` Not available: ${strategy.unavailable.map((u) => u.reason).join("; ")}.` : ""}
          </p>
        </>
      ) : null}
    </Card>
  );
}
