"use client";

import { useMemo, useRef, useState } from "react";
import {
  draftApi,
  type DirectorChange,
  type DirectorResult,
  type ProfessionalProposal,
  type Treatment,
} from "@/lib/draft-api";
import { Icon } from "@/components/icons";
import { Button, Notice, Status } from "@/components/ui";
import type { EditorPlan, EditingCommand, ZoomRegion } from "./types";

type Props = {
  ideaId: string;
  plan: EditorPlan;
  getPlayhead: () => number;
  busy: boolean;
  onApplyPlan: (plan: EditorPlan) => void;
  onCommit: (commands: EditingCommand[]) => Promise<boolean>;
  onApplied?: () => void;
};

const SUGGESTIONS = [
  "Make this a vertical Short",
  "Make the background darker",
  "Zoom into this part",
  "Make the camera movement smoother",
  "Remove the zoom",
  "Make this more cinematic",
  "Remove this boring section",
  "Make the captions simpler",
  "Make the graphics more subtle",
  "Move the webcam away from the important part",
  "Make the opening more interesting",
];

const CAMERA_STYLES = [
  { id: "subtle", label: "Subtle", hint: "fewer zooms, longer holds" },
  { id: "natural", label: "Natural", hint: "follow what matters" },
  { id: "dynamic", label: "Dynamic", hint: "energetic, short holds" },
  { id: "presentation", label: "Presentation", hint: "stable and readable" },
  { id: "manual", label: "Manual", hint: "no automatic zooms" },
] as const;

function summarise(commands: EditingCommand[]): string[] {
  return commands.map((c) => {
    switch (c.op) {
      case "set_aspect":
        return `Aspect ratio → ${String(c.aspect)}`;
      case "add_zoom":
        return `Add a ${Number(c.zoom ?? 2).toFixed(1)}× zoom at ${Number(c.start).toFixed(1)}s`;
      case "modify_zoom":
        return `Adjust zoom ${String(c.id)}`;
      case "remove_zoom":
        return `Remove zoom ${String(c.id)}`;
      case "clear_zooms":
        return "Clear every zoom region";
      case "trim_clip":
        return `Trim clip ${String(c.index)}`;
      case "split_clip":
        return `Split clip ${String(c.index)} at ${Number(c.at).toFixed(1)}s`;
      case "reorder_clips":
        return "Reorder clips";
      case "remove_clip":
        return `Remove clip ${String(c.index)}`;
      case "set_speed":
        return `Set clip ${String(c.index)} speed to ${String(c.speed)}×`;
      case "set_style":
        return `Apply a ${String((c.style as Record<string, unknown>)?.aspect ?? "styled")} canvas`;
      case "set_background":
        return "Change the background";
      case "set_padding":
        return `Set padding to ${Math.round(Number(c.padding) * 100)}%`;
      case "set_corner_radius":
        return `Set corner radius to ${String(c.cornerRadius)}px`;
      case "set_camera_settings":
        return c.enabled === false ? "Disable automatic zoom" : "Smooth the camera motion";
      case "add_graphic":
        return `Add a ${String(c.kind ?? "graphic").replace(/_/g, " ")} overlay`;
      case "modify_graphic":
        return `Adjust the ${String(c.kind ?? "graphic").replace(/_/g, " ")} overlay`;
      case "remove_graphic":
        return "Remove a graphic overlay";
      case "clear_graphics":
        return "Clear every graphic overlay";
      default:
        return String(c.op);
    }
  });
}

function Evidence({ items }: { items: Record<string, unknown>[] }) {
  if (!items?.length) return null;
  return (
    <details className="mt-2">
      <summary className="cursor-pointer select-none font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted hover:text-text">
        Evidence
      </summary>
      <ul className="mt-1.5 flex flex-col gap-1">
        {items.map((e, i) => (
          <li key={i} className="font-mono text-[0.66rem] leading-relaxed text-muted">
            {Object.entries(e)
              .map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`)
              .join(" · ")}
          </li>
        ))}
      </ul>
    </details>
  );
}

function ProposalReview({ proposal, busy, onApply, onReject, onApplyChange }: {
  proposal: ProfessionalProposal;
  busy: boolean;
  onApply: () => void;
  onReject: () => void;
  onApplyChange: (change: DirectorChange) => void;
}) {
  const t = proposal.treatment;
  return (
    <div className="mt-4 flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="folio">Proposed · {t.label}</span>
        <Status kind="preview">
          {t.confidence != null ? `${Math.round(t.confidence * 100)}% confidence` : "treatment"}
        </Status>
      </div>
      {t.rationale ? <p className="text-xs leading-relaxed text-muted">{t.rationale}</p> : null}

      <ul className="flex flex-col gap-2">
        {proposal.changes.map((change, i) => (
          <li key={i} className="rounded-[10px] border border-border bg-surface-2 p-3">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="text-sm font-medium">{change.title}</p>
                <p className="mt-0.5 text-xs leading-relaxed text-muted">{change.effect}</p>
                <p className="mt-1 font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted">
                  {change.range[0].toFixed(1)}s – {change.range[1].toFixed(1)}s
                </p>
              </div>
              {change.commands.length ? (
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={busy}
                  onClick={() => onApplyChange(change)}
                >
                  Apply
                </Button>
              ) : null}
            </div>
            <Evidence items={change.evidence} />
          </li>
        ))}
      </ul>

      <div className="flex flex-wrap gap-2">
        <Button variant="primary" size="sm" disabled={busy || !proposal.commands.length} onClick={onApply}>
          Apply {proposal.commands.length} change{proposal.commands.length === 1 ? "" : "s"}
        </Button>
        <Button variant="ghost" size="sm" onClick={onReject}>
          Reject
        </Button>
      </div>
      <p className="font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted">
        {proposal.before.toFixed(1)}s → {proposal.after.toFixed(1)}s
        {proposal.delta_seconds !== 0
          ? ` (${proposal.delta_seconds > 0 ? "+" : ""}${proposal.delta_seconds.toFixed(1)}s)`
          : ""}
        {" · "}every change is one reversible plan version
      </p>

      {proposal.story?.beats?.length ? (
        <details className="rounded-[10px] border border-border bg-surface-2 p-3">
          <summary className="cursor-pointer select-none font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted hover:text-text">
            Story read from the footage
          </summary>
          <ul className="mt-2 flex flex-col gap-1.5">
            {proposal.story.beats.map((b, i) => (
              <li key={i} className="text-xs">
                <span className="font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted">
                  {b.role} · {b.at.toFixed(1)}s
                </span>
                <span className="ml-2 text-text">{b.text}</span>
              </li>
            ))}
          </ul>
        </details>
      ) : null}

      {proposal.story?.missing?.length ? (
        <Notice tone="warn">
          {proposal.story.missing.map((m) => m.shot).join(" · ")}
        </Notice>
      ) : null}

      {proposal.narration?.length ? (
        <details className="rounded-[10px] border border-border bg-surface-2 p-3">
          <summary className="cursor-pointer select-none font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted hover:text-text">
            Shorter lines you could say
          </summary>
          <ul className="mt-2 flex flex-col gap-1.5">
            {proposal.narration.map((line) => (
              <li key={line.index} className="text-xs">
                <span className="text-text">{line.suggested}</span>
                {line.talking_points?.length ? (
                  <span className="block text-muted">{line.talking_points.join(" · ")}</span>
                ) : null}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </div>
  );
}

export function DirectorPanel({ ideaId, plan, getPlayhead, busy, onApplyPlan, onCommit, onApplied }: Props) {
  const [text, setText] = useState("");
  const [result, setResult] = useState<DirectorResult | null>(null);
  const [proposal, setProposal] = useState<EditingCommand[]>([]);
  const [summary, setSummary] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [telemetry, setTelemetry] = useState<Record<string, unknown> | null>(null);
  const [suggestions, setSuggestions] = useState<ZoomRegion[]>([]);
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const fileRef = useRef<HTMLInputElement>(null);

  const [treatment, setTreatment] = useState<Treatment | null>(null);
  const [professional, setProfessional] = useState<ProfessionalProposal | null>(null);
  const [cameraStyle, setCameraStyle] = useState<string>("natural");
  const [composing, setComposing] = useState(false);

  const context = useMemo(() => {
    const t = getPlayhead();
    const clip = plan.items.find((i) => t >= i.timeline_start && t < i.timeline_end);
    return {
      clip: clip?.scene ?? "no clip",
      aspect: plan.style?.aspect ?? "9:16",
      zooms: plan.camera?.regions.length ?? 0,
      captions: plan.items.filter((i) => i.caption).length,
    };
  }, [plan, getPlayhead]);

  const compose = async () => {
    setError(null);
    setComposing(true);
    try {
      const res = await draftApi.professional(ideaId, { dry_run: true, camera_style: cameraStyle });
      setProfessional(res);
      setTreatment(res.treatment);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The Director could not compose this project.");
    } finally {
      setComposing(false);
    }
  };

  const applyProfessional = async () => {
    if (!professional) return;
    setError(null);
    setComposing(true);
    try {
      const res = await draftApi.professional(ideaId, { dry_run: false, camera_style: cameraStyle });
      onApplyPlan(res.plan as unknown as EditorPlan);
      setProfessional(null);
      onApplied?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The proposal could not be applied.");
    } finally {
      setComposing(false);
    }
  };

  const applyChange = async (change: DirectorChange) => {
    const ok = await onCommit(change.commands as EditingCommand[]);
    if (ok) {
      setProfessional((prev) =>
        prev
          ? { ...prev, changes: prev.changes.filter((c) => c !== change) }
          : prev,
      );
      onApplied?.();
    }
  };

  const applyTreatmentOnly = async () => {
    setError(null);
    try {
      const res = await draftApi.treatment(ideaId, { apply: true });
      onApplyPlan(res.plan as unknown as EditorPlan);
      setTreatment(res.treatment ?? null);
      onApplied?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The treatment could not be applied.");
    }
  };

  const applyCameraStyle = async (style: string) => {
    setCameraStyle(style);
    setError(null);
    try {
      const res = await draftApi.director(ideaId, {
        text: style === "manual" ? "manual camera" : `${style} camera`,
        playhead: getPlayhead(),
        duration: plan.planned_duration_seconds,
        dry_run: false,
      });
      if (res.needs_review) {
        setError(res.reason ?? "That camera style could not be applied.");
        return;
      }
      onApplyPlan(res.plan as unknown as EditorPlan);
      onApplied?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That camera style could not be applied.");
    }
  };

  const send = async (dryRun: boolean) => {
    if (!text.trim()) return;
    setError(null);
    try {
      const res = await draftApi.director(ideaId, {
        text,
        playhead: getPlayhead(),
        duration: plan.planned_duration_seconds,
        telemetry,
        dry_run: dryRun,
      });
      setResult(res);
      if (res.needs_review) {
        setProposal([]);
        return;
      }
      const commands = (res as DirectorResult & { commands?: EditingCommand[] }).commands ?? [];
      if (dryRun) {
        setProposal(commands);
        setSummary(summarise(commands));
      } else {
        setProposal([]);
        setSummary([]);
        onApplyPlan(res.plan as unknown as EditorPlan);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "The Director could not handle that request.");
    }
  };

  const loadSidecar = async (file: File | undefined) => {
    if (!file) return;
    try {
      const data = JSON.parse(await file.text());
      if (!Array.isArray(data?.events)) throw new Error("expected an events array");
      setTelemetry(data);
      const res = await draftApi.cameraSuggest(ideaId, {
        duration: plan.planned_duration_seconds,
        telemetry: data,
      });
      const regions = (res.regions as unknown as ZoomRegion[]) ?? [];
      setSuggestions(regions);
      setChosen(new Set(regions.map((r) => r.id)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "That cursor sidecar could not be read.");
    }
  };

  const applySuggestions = async () => {
    const picked = suggestions.filter((r) => chosen.has(r.id));
    if (!picked.length) return;
    const commands: EditingCommand[] = picked.map((r) => ({
      op: "add_zoom",
      id: r.id,
      start: r.start,
      end: r.end,
      focus_x: r.focus_x,
      focus_y: r.focus_y,
      zoom: r.zoom,
      reason: r.reason,
    }));
    const ok = await onCommit(commands);
    if (ok) {
      setSuggestions([]);
      setChosen(new Set());
    }
  };

  return (
    <div className="flex flex-col gap-5 p-4">
      <div>
        <h3 className="app-h3">Director</h3>
        <p className="mt-1 text-xs leading-relaxed text-muted">
          One decision at a time. Every proposal is grounded in this project&apos;s real
          recording, transcript and cursor evidence — and every change is reversible.
        </p>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {[`Clip: ${context.clip}`, `Canvas ${context.aspect}`, `${context.zooms} zooms`, `${context.captions} captions`].map(
          (chip) => (
            <span key={chip} className="rounded-full border border-border px-2 py-0.5 font-mono text-[0.64rem] uppercase tracking-[0.08em] text-muted">
              {chip}
            </span>
          ),
        )}
      </div>

      {/* The primary action: a complete, reversible professional proposal. */}
      <div className="rounded-[14px] border border-border bg-surface p-4">
        <span className="folio">Creative treatment</span>
        <p className="mt-1 text-xs leading-relaxed text-muted">
          {treatment
            ? `${treatment.label} — chosen from your idea, transcript and recording length.`
            : "Choose what the video should be, then let the Director cut, frame, pace and finish it."}
        </p>
        {treatment ? (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Status kind="done">{treatment.label}</Status>
            {treatment.confidence != null ? (
              <span className="font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted">
                {Math.round(treatment.confidence * 100)}% confidence
              </span>
            ) : null}
            <Button variant="ghost" size="sm" disabled={busy} onClick={() => void applyTreatmentOnly()}>
              Apply treatment only
            </Button>
          </div>
        ) : null}
        <div className="mt-3 flex flex-wrap gap-2">
          <Button variant="primary" size="sm" disabled={busy || composing} onClick={() => void compose()}>
            <Icon name="spark" size={15} />
            {composing ? "Composing…" : "Make my video professional"}
          </Button>
        </div>
        {professional ? (
          <ProposalReview
            proposal={professional}
            busy={busy}
            onApply={() => void applyProfessional()}
            onReject={() => setProfessional(null)}
            onApplyChange={(c) => void applyChange(c)}
          />
        ) : null}
      </div>

      {/* Camera style: a real configuration, not a cosmetic label. */}
      <div className="flex flex-col gap-2">
        <span className="folio">Camera style</span>
        <div className="flex flex-wrap gap-1.5">
          {CAMERA_STYLES.map((style) => (
            <button
              key={style.id}
              type="button"
              disabled={busy}
              onClick={() => void applyCameraStyle(style.id)}
              title={style.hint}
              aria-pressed={cameraStyle === style.id}
              className={`min-h-[2.75rem] rounded-full border px-3 text-[0.8125rem] transition-colors disabled:opacity-50 ${
                cameraStyle === style.id
                  ? "border-text bg-text text-bg"
                  : "border-border bg-surface-2 text-text hover:bg-surface-3"
              }`}
            >
              {style.label}
            </button>
          ))}
        </div>
        <p className="text-xs leading-relaxed text-muted">
          {CAMERA_STYLES.find((s) => s.id === cameraStyle)?.hint}. Applied to the current plan as a
          reversible change.
        </p>
      </div>

      {/* Natural-language request: secondary to the primary proposal. */}
      <div className="flex flex-col gap-3 border-t border-border pt-5">
        <span className="folio">Ask for a specific edit</span>
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={3}
          placeholder="Describe the edit you want…"
          aria-label="Director request"
          className="w-full rounded-[10px] border border-border bg-surface-2 px-3 py-2.5 text-sm text-text placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-text"
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) void send(true);
          }}
        />
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" size="sm" disabled={busy || !text.trim()} onClick={() => void send(true)}>
            Review request
          </Button>
          {proposal.length ? (
            <>
              <Button
                variant="ghost"
                size="sm"
                disabled={busy}
                onClick={() => {
                  void onCommit(proposal).then((ok) => {
                    if (ok) {
                      setProposal([]);
                      setSummary([]);
                      onApplied?.();
                    }
                  });
                }}
              >
                Apply {proposal.length} change{proposal.length === 1 ? "" : "s"}
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setProposal([])}>
                Discard
              </Button>
            </>
          ) : null}
        </div>

        <div className="flex flex-wrap gap-1.5">
          {SUGGESTIONS.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setText(s)}
              className="rounded-full border border-border px-2.5 py-1 text-[0.72rem] text-muted hover:bg-surface-2 hover:text-text"
            >
              {s}
            </button>
          ))}
        </div>

        {result?.needs_review ? (
          <Notice tone="warn">
            {result.reason ?? "That request needs a creator decision."} Nothing was changed.
          </Notice>
        ) : null}
        {error ? <Notice tone="warn">{error}</Notice> : null}

        {proposal.length ? (
          <div className="rounded-[10px] border border-border bg-surface-2 p-3">
            <span className="folio">Proposed</span>
            <ul className="mt-2 flex flex-col gap-1.5">
              {summary.map((line, i) => (
                <li key={i} className="flex items-start gap-2 text-sm">
                  <Icon name="arrow" size={13} className="mt-0.5 shrink-0 text-muted" />
                  {line}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>

      <div className="border-t border-border pt-4">
        <h4 className="folio">Automatic zoom from recorded evidence</h4>
        <p className="mt-1 text-xs leading-relaxed text-muted">
          Camera suggestions come from recorded cursor telemetry, the moments you marked and what you
          said. No telemetry is invented.
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => fileRef.current?.click()}>
            Import cursor sidecar
          </Button>
          {telemetry ? <Status kind="done">Telemetry loaded</Status> : <Status kind="planned">No telemetry</Status>}
          <input
            ref={fileRef}
            type="file"
            accept="application/json"
            className="hidden"
            onChange={(e) => void loadSidecar(e.target.files?.[0])}
          />
        </div>

        {suggestions.length ? (
          <div className="mt-3 flex flex-col gap-2">
            {suggestions.map((r) => (
              <label key={r.id} className="flex items-start gap-2 rounded-md border border-border p-2.5">
                <input
                  type="checkbox"
                  checked={chosen.has(r.id)}
                  onChange={(e) =>
                    setChosen((prev) => {
                      const next = new Set(prev);
                      if (e.target.checked) next.add(r.id);
                      else next.delete(r.id);
                      return next;
                    })
                  }
                  className="mt-1 h-4 w-4 accent-accent"
                />
                <span className="min-w-0">
                  <span className="block text-sm font-medium">
                    {r.zoom.toFixed(1)}× · {r.start.toFixed(1)}s–{r.end.toFixed(1)}s
                  </span>
                  <span className="block truncate text-xs text-muted">{r.reason}</span>
                </span>
              </label>
            ))}
            <Button
              variant="secondary"
              size="sm"
              disabled={busy || chosen.size === 0}
              onClick={() => {
                void applySuggestions();
              }}
            >
              Add {chosen.size} selected zoom{chosen.size === 1 ? "" : "s"}
            </Button>
          </div>
        ) : null}
      </div>
    </div>
  );
}
