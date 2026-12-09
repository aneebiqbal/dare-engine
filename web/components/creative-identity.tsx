"use client";

import { useCallback, useEffect, useState } from "react";
import { channelApi, errorText, type CreativeBrief } from "@/lib/channel-api";
import { Badge, Button, Input, Textarea } from "./ui";

const STATUS_LABEL: Record<string, string> = {
  confirmed: "You confirmed",
  approved: "You approved",
  edited: "You edited",
  inferred: "Proposed",
};

const FIELDS: { key: string; label: string; lines?: boolean }[] = [
  { key: "identity", label: "Creative identity" },
  { key: "personality", label: "Personality", lines: true },
  { key: "humor_style", label: "Humor" },
  { key: "interests", label: "Topics", lines: true },
  { key: "positioning", label: "Positioning" },
  { key: "audience_segments", label: "Audience" },
  { key: "narration_style", label: "Narration" },
  { key: "preferred_duration", label: "Length" },
  { key: "dislikes", label: "Avoid", lines: true },
  { key: "boundaries", label: "Boundaries", lines: true },
  { key: "growth_objectives", label: "Goals", lines: true },
];

function show(value: unknown): string {
  if (Array.isArray(value)) return value.map(String).join(", ");
  return value == null ? "" : String(value);
}

function FieldActions({
  field,
  value,
  status,
  busy,
  onDecide,
}: {
  field: string;
  value: unknown;
  status: string;
  busy: boolean;
  onDecide: (field: string, action: "approve" | "edit" | "reject", value?: unknown) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(show(value));
  const lines = Array.isArray(value) || show(value).length > 80;
  const proposed = status === "inferred";

  function save() {
    const next = lines ? draft.split("\n").map((line) => line.trim()).filter(Boolean) : draft.trim();
    onDecide(field, "edit", next);
    setEditing(false);
  }

  if (editing) {
    return (
      <div className="flex flex-col gap-2">
        {lines ? (
          <Textarea aria-label={field} rows={3} value={draft} onChange={(e) => setDraft(e.target.value)} />
        ) : (
          <Input aria-label={field} value={draft} onChange={(e) => setDraft(e.target.value)} />
        )}
        {lines ? <span className="text-xs text-muted">One per line.</span> : null}
        <div className="flex gap-2">
          <Button size="sm" disabled={busy} onClick={save}>
            Save
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
            Cancel
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      {proposed ? (
        <Button size="sm" disabled={busy} onClick={() => onDecide(field, "approve")}>
          Approve
        </Button>
      ) : null}
      <Button
        size="sm"
        variant="outline"
        disabled={busy}
        onClick={() => {
          setDraft(Array.isArray(value) ? value.map(String).join("\n") : show(value));
          setEditing(true);
        }}
      >
        Edit
      </Button>
      {proposed ? (
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => onDecide(field, "reject")}>
          Reject
        </Button>
      ) : null}
    </div>
  );
}

export function CreativeIdentity({ channelId, compact = false }: { channelId: string; compact?: boolean }) {
  const [brief, setBrief] = useState<CreativeBrief | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setBrief(await channelApi.creativeBrief(channelId));
      setError(null);
    } catch (e) {
      setError(errorText(e, "Could not load the creative identity"));
    }
  }, [channelId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function decide(field: string, action: "approve" | "edit" | "reject", value?: unknown) {
    setBusy(true);
    setError(null);
    try {
      setBrief(await channelApi.decideCreative(channelId, { field, action, value }));
    } catch (e) {
      setError(errorText(e, "Could not save that decision"));
    } finally {
      setBusy(false);
    }
  }

  if (!brief && !error) return null;
  const identity = typeof brief?.identity === "string" ? brief.identity : "";
  const status = brief?.provenance?.identity;

  if (compact) {
    if (!identity) return error ? <p className="text-xs text-danger">{error}</p> : null;
    return (
      <p className="flex flex-wrap items-center gap-2 text-sm">
        <span>{identity}</span>
        {status ? <Badge tone={status === "inferred" ? "accent" : "muted"}>{STATUS_LABEL[status] ?? status}</Badge> : null}
        <a
          href="#strategy"
          className="inline-flex min-h-[2.75rem] items-center -my-3 px-1 text-xs text-accent hover:underline"
        >
          Edit identity
        </a>
      </p>
    );
  }

  const present = FIELDS.filter((field) => brief && brief[field.key] != null && brief[field.key] !== "");
  const aside = brief?.set_aside ?? [];
  if (!present.length && !aside.length && !error) {
    return <p className="text-sm text-muted">No creative identity yet. It appears here when you or a proposal sets one.</p>;
  }

  return (
    <section className="flex flex-col gap-4 rounded-md bg-surface p-4 ring-surface sm:p-5" aria-labelledby="creative-identity">
      <div className="flex flex-col gap-1">
        <h2 id="creative-identity" className="text-[15px] font-semibold">
          Creative identity
        </h2>
        <p className="text-xs text-muted">
          Proposed lines are a hint until you approve, edit, or reject them. Confirmed lines are not asked again.
        </p>
      </div>
      {error ? <p className="text-sm text-danger">{error}</p> : null}
      <ul className="flex flex-col gap-4">
        {present.map((field) => {
          const value = brief?.[field.key];
          const fieldStatus = String(brief?.provenance?.[field.key] ?? "");
          return (
            <li key={field.key} className="flex flex-col gap-2 border-t border-border pt-3 first:border-t-0 first:pt-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="folio">{field.label}</span>
                {fieldStatus ? (
                  <Badge tone={fieldStatus === "inferred" ? "accent" : "muted"}>{STATUS_LABEL[fieldStatus] ?? fieldStatus}</Badge>
                ) : null}
              </div>
              <p className="text-sm">{show(value)}</p>
              <FieldActions field={field.key} value={value} status={fieldStatus} busy={busy} onDecide={decide} />
            </li>
          );
        })}
      </ul>
      {Array.isArray(brief?.open_topics) && brief.open_topics.length ? (
        <p className="text-xs text-muted">Open to other topics: {brief.open_topics.join(", ")}.</p>
      ) : null}
      {aside.length ? (
        <ul className="flex flex-col gap-2 text-sm">
          {aside.map((item) => (
            <li key={item.field} className="flex flex-wrap items-center gap-2 text-muted">
              <span>You set {item.field.replace(/_/g, " ")} aside.</span>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => void decide(item.field, "edit", item.value)}>
                Use the proposal
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
