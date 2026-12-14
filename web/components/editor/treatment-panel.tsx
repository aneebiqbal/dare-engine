"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { draftApi, type TreatmentFormat, type TreatmentLibrary } from "@/lib/draft-api";
import { Icon } from "@/components/icons";
import { Button, Notice, Status } from "@/components/ui";
import type { EditingCommand, EditorPlan } from "./types";

type Props = {
  ideaId: string;
  plan: EditorPlan;
  getPlayhead: () => number;
  busy: boolean;
  onCommit: (commands: EditingCommand[]) => Promise<boolean>;
  onApplied?: () => void;
};

function summarise(commands: EditingCommand[]): string[] {
  return commands.map((c) => {
    switch (c.op) {
      case "set_treatment":
        return `Creative treatment → ${String(
          (c.treatment as Record<string, unknown>)?.label ?? "chosen format",
        )}`;
      case "set_style": {
        const style = (c.style as Record<string, unknown>) ?? {};
        const bg = (style.background as Record<string, unknown>) ?? {};
        return `Canvas ${String(style.aspect)} · ${String(
          bg.kind === "solid" ? bg.color : "gradient",
        )}`;
      }
      case "set_camera_settings":
        return c.enabled === false
          ? "Camera → manual (no automatic zooms)"
          : "Camera behaviour set from the treatment";
      case "clear_zooms":
        return "Clear every automatic zoom";
      case "add_zoom":
        return `Add a ${Number(c.zoom ?? 2).toFixed(1)}× zoom at ${Number(c.start).toFixed(1)}s`;
      case "clear_graphics":
        return "Clear existing overlays";
      case "add_graphic":
        return `Add a ${String(c.kind ?? "graphic").replace(/_/g, " ")} overlay`;
      default:
        return String(c.op);
    }
  });
}

/**
 * The creative treatment picker (Mission 020 §5, §11). Each format is a real,
 * reversible set of plan changes; the preview is a real render of this project's
 * own footage, never a colour swatch.
 */
export function TreatmentPanel({ ideaId, plan, getPlayhead, busy, onCommit, onApplied }: Props) {
  const [library, setLibrary] = useState<TreatmentLibrary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewState, setPreviewState] = useState<"idle" | "loading" | "ready" | "failed">("idle");
  const [proposal, setProposal] = useState<EditingCommand[]>([]);
  const [summary, setSummary] = useState<string[]>([]);
  const [showHow, setShowHow] = useState(false);
  const objectUrl = useRef<string | null>(null);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    let alive = true;
    draftApi
      .treatments()
      .then((data) => alive && setLibrary(data))
      .catch((e) => alive && setError(e instanceof Error ? e.message : "The treatment library could not be loaded."));
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    return () => {
      if (objectUrl.current) URL.revokeObjectURL(objectUrl.current);
    };
  }, []);

  const current = plan.treatment as { format?: string; label?: string } | undefined;

  const choose = async (fmt: TreatmentFormat) => {
    setSelected(fmt.id);
    setError(null);
    setProposal([]);
    setSummary([]);
    setShowHow(false);
    setPreviewState("loading");
    if (objectUrl.current) {
      URL.revokeObjectURL(objectUrl.current);
      objectUrl.current = null;
    }
    setPreviewUrl(null);
    try {
      const [blob, proposalResult] = await Promise.all([
        draftApi.treatmentPreview(ideaId, fmt.id),
        draftApi.director(ideaId, {
          treatment: fmt.id,
          dry_run: true,
          playhead: getPlayhead(),
          duration: plan.planned_duration_seconds,
          expected_revision: plan.revision ?? 0,
        }),
      ]);
      if (!mounted.current) return;
      objectUrl.current = URL.createObjectURL(blob);
      setPreviewUrl(objectUrl.current);
      setPreviewState("ready");
      const commands = (proposalResult as { commands?: EditingCommand[] }).commands ?? [];
      setProposal(commands);
      setSummary(summarise(commands));
    } catch (e) {
      if (!mounted.current) return;
      setPreviewState("failed");
      setError(e instanceof Error ? e.message : "That treatment could not be previewed.");
    }
  };

  // A new plan (after apply or undo) invalidates the proposal.
  const revision = plan.revision ?? 0;
  const lastRevision = useRef(revision);
  useEffect(() => {
    if (lastRevision.current !== revision) {
      lastRevision.current = revision;
      setProposal([]);
      setSummary([]);
      setShowHow(false);
    }
  }, [revision]);

  const apply = async () => {
    if (!proposal.length) return;
    const ok = await onCommit(proposal);
    if (ok) {
      setProposal([]);
      setSummary([]);
      setShowHow(false);
      onApplied?.();
    }
  };

  const formats = useMemo(() => library?.formats ?? [], [library]);

  return (
    <div className="flex flex-col gap-4 p-4">
      <div>
        <h3 className="app-h3">Creative treatment</h3>
        <p className="mt-1 text-xs leading-relaxed text-muted">
          Choose how this video should look and behave. The preview is a real render of your own
          footage; nothing is applied until you approve it.
        </p>
      </div>

      {current?.label ? (
        <div className="flex items-center gap-2">
          <span className="folio">Current</span>
          <Status kind="done">{current.label}</Status>
        </div>
      ) : null}

      {error ? <Notice tone="warn">{error}</Notice> : null}

      {library === null && !error ? (
        <p className="text-xs text-muted">Loading the treatment library…</p>
      ) : null}

      <div className="flex flex-col">
        {formats.map((fmt) => {
          const active = selected === fmt.id;
          return (
            <button
              key={fmt.id}
              type="button"
              onClick={() => void choose(fmt)}
              aria-pressed={active}
              className={`flex flex-col gap-1 border-b border-border px-1 py-3 text-left transition-colors hover:bg-surface-2 ${
                active ? "bg-surface-2" : ""
              }`}
            >
              <span className="flex items-baseline justify-between gap-2">
                <span className="text-sm font-medium">{fmt.label}</span>
                <span className="font-mono text-[0.64rem] uppercase tracking-[0.08em] text-muted">
                  {fmt.aspect} · {fmt.camera_style}
                </span>
              </span>
              <span className="text-xs leading-relaxed text-muted">{fmt.experience}</span>
            </button>
          );
        })}
      </div>

      {previewState === "loading" && selected ? (
        <p className="text-xs text-muted">Rendering a real sample from your recording…</p>
      ) : null}

      {previewUrl && selected ? (
        <div className="flex flex-col gap-2">
          <video
            src={previewUrl}
            controls
            autoPlay
            muted
            loop
            playsInline
            className="w-full rounded-[10px] border border-border bg-black"
          />
          <div className="flex items-center justify-between gap-2">
            <span className="folio">Real preview</span>
            <button
              type="button"
              onClick={() => setShowHow((v) => !v)}
              aria-expanded={showHow}
              className="text-[0.72rem] text-muted underline-offset-2 hover:text-text hover:underline"
            >
              {showHow ? "Hide the treatment" : "What this changes"}
            </button>
          </div>
          {showHow ? (
            <dl className="flex flex-col gap-1.5 rounded-[10px] border border-border bg-surface-2 p-3 text-xs">
              <div className="flex gap-2">
                <dt className="folio shrink-0">Tone</dt>
                <dd className="text-muted">{fmt(formats, selected).tone}</dd>
              </div>
              <div className="flex gap-2">
                <dt className="folio shrink-0">Opening</dt>
                <dd className="text-muted">{fmt(formats, selected).opening}</dd>
              </div>
              <div className="flex gap-2">
                <dt className="folio shrink-0">Pacing</dt>
                <dd className="text-muted">{fmt(formats, selected).pacing}</dd>
              </div>
              <div className="flex gap-2">
                <dt className="folio shrink-0">Ending</dt>
                <dd className="text-muted">{fmt(formats, selected).ending}</dd>
              </div>
            </dl>
          ) : null}
        </div>
      ) : null}

      {previewState === "failed" && selected ? (
        <Notice tone="warn">
          The preview could not be rendered — this project may have no recording yet. The treatment
          itself can still be applied.
        </Notice>
      ) : null}

      {proposal.length ? (
        <div className="flex flex-col gap-2 rounded-[10px] border border-border bg-surface-2 p-3">
          <span className="folio">Proposed</span>
          <ul className="flex flex-col gap-1.5">
            {summary.map((line, i) => (
              <li key={i} className="flex items-start gap-2 text-sm">
                <Icon name="arrow" size={13} className="mt-0.5 shrink-0 text-muted" />
                {line}
              </li>
            ))}
          </ul>
          <div className="mt-1 flex flex-wrap gap-2">
            <Button variant="primary" size="sm" disabled={busy} onClick={() => void apply()}>
              Apply {proposal.length} change{proposal.length === 1 ? "" : "s"}
            </Button>
            <Button variant="ghost" size="sm" onClick={() => { setProposal([]); setSummary([]); }}>
              Discard
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function fmt(formats: TreatmentFormat[], id: string): TreatmentFormat {
  return formats.find((f) => f.id === id) ?? ({} as TreatmentFormat);
}
