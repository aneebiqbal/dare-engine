"use client";

/**
 * Creator persona review (round 4, agent B).
 *
 * Top: the next few contextual questions (never more than three at a time,
 * never one whose answer ClipDesk already has). Below: every persona field,
 * grouped, with a badge saying whether the creator said it (confirmed) or
 * ClipDesk inferred it (with confidence and evidence). Inferred fields can be
 * approved, edited or rejected; rejected ones restored; newer suggestions
 * accepted. Every decision is a new persona version and the history can be
 * reverted to any earlier version.
 *
 * Props:
 *   channelId  the creator channel.
 *   onChanged  optional; called after any change (answer, decision, revert),
 *              e.g. so a playbook view can reload.
 *   compact    optional; hide the version history.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Badge, Button, Card, Input, Notice, Skeleton, Textarea, useToast } from "../ui";
import {
  errorMessage,
  personaApi,
  type Evidence,
  type FieldAction,
  type FieldStatus,
  type PersonaField,
  type PersonaQuestion,
  type PersonaView,
} from "./api";

const STATUS_TONE: Record<FieldStatus, "success" | "accent" | "needs" | "danger" | "muted"> = {
  confirmed: "success",
  approved: "success",
  edited: "accent",
  inferred: "needs",
  rejected: "danger",
  unknown: "muted",
};
const STATUS_LABEL: Record<FieldStatus, string> = {
  confirmed: "you said",
  approved: "approved",
  edited: "your edit",
  inferred: "inferred",
  rejected: "rejected",
  unknown: "unknown",
};
const EVIDENCE_LABEL: Record<string, string> = {
  answer: "your answer",
  persona_answer: "your answer",
  channel: "channel page",
  video: "your video",
  strategy: "strategy",
  model: "local model",
  rule: "rule",
  competitor: "reference creator",
};
const ACTIVE = new Set(["queued", "running"]);

export function StatusBadge({ status, confidence }: { status: FieldStatus; confidence?: number | null }) {
  const pct = status === "inferred" && typeof confidence === "number" ? ` · ${Math.round(confidence * 100)}%` : "";
  return (
    <Badge tone={STATUS_TONE[status]} data-status={status} title={status === "inferred" ? "Inferred by ClipDesk — a hint until you approve it" : undefined}>
      {STATUS_LABEL[status]}
      {pct}
    </Badge>
  );
}

function EvidenceList({ evidence }: { evidence: Evidence[] }) {
  if (!evidence?.length) return <p className="text-[11px] text-muted">No evidence recorded.</p>;
  return (
    <ul className="flex flex-col gap-0.5 border-l border-border pl-3 text-[11px] text-muted">
      {evidence.map((e, i) => (
        <li key={i}>
          <span className="font-mono uppercase tracking-wide">{EVIDENCE_LABEL[e.kind] ?? e.kind}</span> · {e.text}
        </li>
      ))}
    </ul>
  );
}

function show(value: PersonaField["value"]): string {
  if (value == null) return "";
  return Array.isArray(value) ? value.join(" · ") : value;
}

/* ----------------------------------------------------------------- questions */

function QuestionCard({
  q,
  value,
  onChange,
}: {
  q: PersonaQuestion;
  value: string[];
  onChange: (v: string[]) => void;
}) {
  const [custom, setCustom] = useState("");
  const toggle = (id: string) => {
    if (q.multi) onChange(value.includes(id) ? value.filter((v) => v !== id) : [...value, id]);
    else onChange(value.includes(id) ? [] : [id]);
  };
  const extras = value.filter((v) => !q.options.some((o) => o.id === v));
  return (
    <fieldset className="flex flex-col gap-2" data-question={q.id}>
      <legend className="text-sm font-medium">{q.prompt}</legend>
      {q.why ? <p className="text-[11px] text-muted">Why we ask: {q.why}</p> : null}
      {q.known ? <p className="text-[11px] text-muted">Not asked again — {q.known}</p> : null}
      {q.source === "model_inference" ? <Badge tone="accent">suggested by your local model</Badge> : null}
      <div className="flex flex-wrap gap-2">
        {[...q.options, ...extras.map((e) => ({ id: e, label: e }))].map((o) => {
          const on = value.includes(o.id);
          return (
            <button
              key={o.id}
              type="button"
              aria-pressed={on}
              onClick={() => toggle(o.id)}
              className={`rounded-full px-3 py-1.5 text-xs ring-1 transition ${
                on ? "bg-accent text-accent-ink ring-accent" : "bg-surface-2 text-text ring-border hover:ring-text/40"
              }`}
            >
              {o.label}
            </button>
          );
        })}
      </div>
      {q.allow_custom ? (
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const t = custom.trim();
            if (t && !value.includes(t)) onChange(q.multi ? [...value, t] : [t]);
            setCustom("");
          }}
        >
          <Input value={custom} onChange={(e) => setCustom(e.target.value)} placeholder="Or in your own words" aria-label={`Your own answer: ${q.prompt}`} className="!py-2" />
          <Button type="submit" size="sm" variant="outline" disabled={!custom.trim()}>
            Add
          </Button>
        </form>
      ) : null}
    </fieldset>
  );
}

function Interview({
  view,
  busy,
  onSubmit,
  onInfer,
}: {
  view: PersonaView;
  busy: boolean;
  onSubmit: (answers: Record<string, string[]>, skip: string[]) => void;
  onInfer: () => void;
}) {
  const qs = view.interview.questions;
  const [picked, setPicked] = useState<Record<string, string[]>>({});
  useEffect(() => setPicked({}), [qs.map((q) => q.id).join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  const inf = view.interview.inference;
  const answered = Object.entries(picked).filter(([, v]) => v.length);
  return (
    <Card className="flex flex-col gap-4" >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold">{view.interview.quick_start_done ? "A few questions to know you better" : "Quick start: three taps"}</h3>
          <p className="text-xs text-muted">
            {qs.length
              ? `${view.interview.remaining} question${view.interview.remaining === 1 ? "" : "s"} left; answer any, skip the rest.`
              : "Nothing left to ask right now."}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {ACTIVE.has(inf.state) ? <Badge tone="needs">local model thinking…</Badge> : null}
          {inf.state === "done" ? <Badge tone="success">model suggestions in ({inf.kept ?? 0})</Badge> : null}
          <Button size="sm" variant="outline" disabled={busy || ACTIVE.has(inf.state)} onClick={onInfer}>
            Ask my local model
          </Button>
        </div>
      </div>
      {inf.detail && !ACTIVE.has(inf.state) ? <Notice>{inf.detail}</Notice> : null}
      {view.interview.known.length ? (
        <p className="text-[11px] text-muted" data-known>
          Already known, not asked:{" "}
          {view.interview.known.map((k) => `${k.what} (${k.from})`).join(" · ")}
        </p>
      ) : null}
      {qs.map((q) => (
        <QuestionCard key={q.id} q={q} value={picked[q.id] ?? []} onChange={(v) => setPicked((p) => ({ ...p, [q.id]: v }))} />
      ))}
      {qs.length ? (
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            disabled={busy || !answered.length}
            onClick={() =>
              onSubmit(
                Object.fromEntries(answered),
                qs.filter((q) => !(picked[q.id] ?? []).length).map((q) => q.id),
              )
            }
          >
            Save answers
          </Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => onSubmit({}, qs.map((q) => q.id))}>
            Skip these
          </Button>
        </div>
      ) : null}
    </Card>
  );
}

/* --------------------------------------------------------------------- fields */

function FieldRow({
  f,
  busy,
  onDecide,
}: {
  f: PersonaField;
  busy: boolean;
  onDecide: (key: string, action: FieldAction, value?: string | string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const startEdit = (v?: PersonaField["value"]) => {
    const src = v ?? f.value;
    setDraft(Array.isArray(src) ? src.join("\n") : src ?? "");
    setEditing(true);
  };
  const save = () => {
    const value = f.kind === "list" ? draft.split("\n").map((s) => s.trim()).filter(Boolean) : draft.trim();
    onDecide(f.key, "edit", value);
    setEditing(false);
  };
  return (
    <li className="flex flex-col gap-1.5 border-b border-border py-3 last:border-b-0" data-field={f.key} data-field-status={f.status}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="folio">{f.label}</span>
        <StatusBadge status={f.status} confidence={f.confidence} />
        {f.binding ? <Badge tone="muted" title="Ideas and scripts must respect this">binding</Badge> : null}
      </div>
      {f.present ? (
        <p className={`text-sm ${f.status === "rejected" ? "text-muted line-through" : ""}`}>{show(f.value)}</p>
      ) : (
        <p className="text-sm text-muted">Not known yet.</p>
      )}
      {f.suggestion ? (
        <p className="text-xs text-muted">
          Newer suggestion: <span className="text-text">{show(f.suggestion.value as PersonaField["value"])}</span>{" "}
          <button className="underline" disabled={busy} onClick={() => onDecide(f.key, "accept_suggestion")}>
            use it
          </button>
        </p>
      ) : null}
      {f.alternatives?.length ? (
        <p className="text-xs text-muted">
          Alternative ({f.alternatives[0].source}): <span className="text-text">{f.alternatives[0].value}</span>{" "}
          <button className="underline" disabled={busy} onClick={() => onDecide(f.key, "edit", f.alternatives![0].value)}>
            use this instead
          </button>
        </p>
      ) : null}
      {editing ? (
        <div className="flex flex-col gap-2">
          <Textarea rows={f.kind === "list" ? 4 : 2} value={draft} onChange={(e) => setDraft(e.target.value)} aria-label={`Edit ${f.label}`} />
          {f.kind === "list" ? <p className="text-[11px] text-muted">One item per line.</p> : null}
          <div className="flex gap-2">
            <Button size="sm" disabled={busy || !draft.trim()} onClick={save}>
              Save edit
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : !f.read_only ? (
        <div className="flex flex-wrap gap-2">
          {f.status === "inferred" ? (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => onDecide(f.key, "approve")} aria-label={`Approve ${f.label}`}>
              Approve
            </Button>
          ) : null}
          {f.status !== "rejected" ? (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => startEdit()} aria-label={`Edit ${f.label}`}>
              {f.present ? "Edit" : "Add"}
            </Button>
          ) : null}
          {f.present && f.status !== "rejected" && f.status !== "confirmed" ? (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => onDecide(f.key, "reject")} aria-label={`Reject ${f.label}`}>
              Reject
            </Button>
          ) : null}
          {f.status === "rejected" ? (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => onDecide(f.key, "restore")}>
              Restore
            </Button>
          ) : null}
          {f.evidence?.length ? (
            <Button size="sm" variant="ghost" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
              {open ? "Hide evidence" : `Evidence (${f.evidence.length})`}
            </Button>
          ) : null}
        </div>
      ) : null}
      {open || f.read_only ? <EvidenceList evidence={f.evidence} /> : null}
      {open && f.per_item ? (
        <ul className="flex flex-col gap-1 text-[11px] text-muted">
          {Object.entries(f.per_item).map(([item, ev]) => (
            <li key={item}>
              <span className="text-text">{item}</span> — {ev.map((e) => e.text).join("; ")}
            </li>
          ))}
        </ul>
      ) : null}
    </li>
  );
}

/* ------------------------------------------------------------------------ main */

export function PersonaReview({
  channelId,
  onChanged,
  compact = false,
}: {
  channelId: string;
  onChanged?: () => void;
  compact?: boolean;
}) {
  const toast = useToast();
  const [view, setView] = useState<PersonaView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setView(await personaApi.get(channelId));
      setError(null);
    } catch (e) {
      setError(errorMessage(e, "Could not load the persona"));
    }
  }, [channelId]);
  useEffect(() => {
    void load();
  }, [load]);

  // Poll while the optional model call runs (the server settles it on read).
  const inferring = view ? ACTIVE.has(view.interview.inference.state) : false;
  useEffect(() => {
    if (!inferring) return;
    const t = window.setInterval(() => void load(), 5000);
    return () => window.clearInterval(t);
  }, [inferring, load]);

  const run = async (fn: () => Promise<PersonaView>, ok?: string) => {
    setBusy(true);
    try {
      setView(await fn());
      setError(null);
      if (ok) toast(ok);
      onChanged?.();
    } catch (e) {
      setError(errorMessage(e, "That did not work"));
    } finally {
      setBusy(false);
    }
  };

  const grouped = useMemo(() => {
    const out: Record<string, PersonaField[]> = {};
    for (const f of view?.fields ?? []) (out[f.group] ??= []).push(f);
    return out;
  }, [view]);

  if (error && !view) return <Notice tone="warn">{error}</Notice>;
  if (!view) return <Skeleton className="h-64" />;
  if (!view.migrated) return <Notice>The persona store is not set up on this server yet (migration 0088).</Notice>;
  const identity = view.fields.find((f) => f.key === "identity");

  return (
    <section className="flex flex-col gap-4" aria-label="Creator persona" data-persona-version={view.version ?? undefined}>
      <header className="flex flex-col gap-1">
        <span className="folio">Creator persona · v{view.version}</span>
        <h2 className="text-lg font-semibold">{identity?.present ? show(identity.value) : "Who is this channel?"}</h2>
        {identity?.present ? (
          <div className="flex items-center gap-2">
            <StatusBadge status={identity.status} confidence={identity.confidence} />
            {identity.status === "inferred" ? <span className="text-xs text-muted">A proposal from your answers — approve, edit or reject it below.</span> : null}
          </div>
        ) : null}
        {view.counts ? (
          <p className="text-xs text-muted">
            {view.counts.confirmed ?? 0} said by you · {(view.counts.approved ?? 0) + (view.counts.edited ?? 0)} approved or edited ·{" "}
            {view.counts.inferred ?? 0} inferred · {view.counts.rejected ?? 0} rejected
          </p>
        ) : null}
      </header>
      {error ? <Notice tone="warn">{error}</Notice> : null}
      <Interview
        view={view}
        busy={busy}
        onSubmit={(answers, skip) => void run(() => personaApi.answer(channelId, answers, skip), "Saved")}
        onInfer={() => void run(() => personaApi.infer(channelId))}
      />
      {view.groups.map((g) => (
        <Card key={g}>
          <h3 className="mb-1 text-sm font-semibold">{g}</h3>
          <ul>
            {(grouped[g] ?? []).map((f) => (
              <FieldRow key={f.key} f={f} busy={busy} onDecide={(key, action, value) => void run(() => personaApi.decide(channelId, key, action, value))} />
            ))}
          </ul>
        </Card>
      ))}
      {!compact && view.history.length ? (
        <Card>
          <h3 className="mb-2 text-sm font-semibold">History</h3>
          <ol className="flex flex-col gap-1 text-xs">
            {view.history.map((h) => (
              <li key={h.version} className="flex flex-wrap items-center gap-2">
                <span className="font-mono">v{h.version}</span>
                <span className="text-muted">
                  {h.change.action ?? "change"}
                  {h.change.fields?.length ? `: ${h.change.fields.join(", ")}` : ""}
                  {h.change.to ? ` → v${h.change.to}` : ""} · {h.by}
                </span>
                {h.version !== view.version ? (
                  <button className="underline" disabled={busy} onClick={() => void run(() => personaApi.revert(channelId, h.version), `Restored v${h.version}`)}>
                    restore this version
                  </button>
                ) : (
                  <Badge>current</Badge>
                )}
              </li>
            ))}
          </ol>
        </Card>
      ) : null}
    </section>
  );
}
