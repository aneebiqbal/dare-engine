"use client";

import { useMemo, useRef, useState } from "react";
import { draftApi, type DirectorResult } from "@/lib/draft-api";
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
  "Make this look professional",
  "Make this a product demo",
  "Turn this into a tutorial",
  "Make this more cinematic",
  "Make the graphics more subtle",
  "Zoom into the important result",
];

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
        return c.enabled === false
          ? "Disable automatic zoom"
          : c.settings
            ? "Set the camera behaviour for this treatment"
            : "Smooth the camera motion";
      case "set_treatment":
        return `Creative treatment → ${String(
          (c.treatment as Record<string, unknown>)?.label ?? "chosen format",
        )}`;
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
    <div className="flex flex-col gap-4 p-4">
      <div>
        <h3 className="app-h3">Director</h3>
        <p className="mt-1 text-xs leading-relaxed text-muted">
          One request, validated against this project. Nothing is applied until you approve it.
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
        <Button variant="primary" size="sm" disabled={busy || !text.trim()} onClick={() => void send(true)}>
          Review request
        </Button>
        {proposal.length ? (
          <>
            <Button
              variant="secondary"
              size="sm"
              disabled={busy}
              onClick={() => {
                // Apply exactly the commands that were reviewed, not a fresh
                // parse at a possibly-moved playhead.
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

      <div className="border-t border-border pt-4">
        <h4 className="folio">Automatic zoom</h4>
        <p className="mt-1 text-xs leading-relaxed text-muted">
          Camera suggestions come only from recorded cursor telemetry. This build has no stored
          telemetry sidecar, so import one to generate real regions — nothing is invented.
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
                // Apply the chosen suggestions directly through the editing
                // command layer; the Director route is for language requests.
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
