"use client";

import { useState } from "react";
import { Icon } from "@/components/icons";
import { Button, Input, Notice, Select } from "@/components/ui";
import type { EditorPlan, EditingCommand, Graphic, GraphicKind } from "./types";

type Props = {
  plan: EditorPlan;
  getPlayhead: () => number;
  busy: boolean;
  onCommit: (commands: EditingCommand[]) => Promise<boolean>;
};

const KINDS: { id: GraphicKind; label: string; hint: string }[] = [
  { id: "title", label: "Title", hint: "A large line that introduces the clip." },
  { id: "label", label: "Label", hint: "A short annotation over the screen." },
  { id: "callout", label: "Callout", hint: "A label that points at a detail." },
  { id: "highlight", label: "Highlight", hint: "A rectangle around an important area." },
  { id: "lower_third", label: "Lower third", hint: "A name and role at the lower left." },
  { id: "progress", label: "Progress", hint: "A timeline bar along the bottom." },
  { id: "timer", label: "Timer", hint: "A clock counting the challenge." },
  { id: "counter", label: "Counter", hint: "A number that climbs to a result." },
  { id: "end_card", label: "End card", hint: "A closing title and subtitle." },
];

const ANIMATIONS = ["none", "fade", "rise", "pop"];
const TEXT_KIND: Partial<Record<GraphicKind, string>> = {
  title: "The build",
  label: "step one",
  callout: "look here",
  lower_third: "Clipdesk",
  end_card: "Done",
};

function patchOf(g: Graphic): Record<string, unknown> {
  switch (g.kind) {
    case "highlight":
      return { width: g.width, height: g.height, color: g.color, thickness: g.thickness };
    case "progress":
      return { color: g.color, track: g.track, width: g.width, height: g.height, y: g.y };
    case "timer":
      return { format: g.format, color: g.color, font_size: g.font_size };
    case "counter":
      return { from: g.from, to: g.to, prefix: g.prefix, suffix: g.suffix, color: g.color };
    case "lower_third":
      return { title: g.title, subtitle: g.subtitle, accent: g.accent };
    case "end_card":
      return { title: g.title, subtitle: g.subtitle, color: g.color };
    default:
      return { text: g.text, color: g.color, font_size: g.font_size };
  }
}

export function GraphicsPanel({ plan, getPlayhead, busy, onCommit }: Props) {
  const [kind, setKind] = useState<GraphicKind>("title");
  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const items = plan.graphics?.items ?? [];
  const current = items.find((g) => g.id === selected) ?? null;

  const add = async () => {
    setError(null);
    const t = getPlayhead();
    const end = Math.min(plan.planned_duration_seconds, t + 2.0);
    const cmd: EditingCommand = {
      op: "add_graphic",
      kind,
      start: Math.max(0, Math.min(t, plan.planned_duration_seconds - 0.4)),
      end: Math.max(end, Math.min(t + 2.0, plan.planned_duration_seconds)),
      x: 0.5,
      y: kind === "lower_third" ? 0.8 : 0.4,
      ...(TEXT_KIND[kind] ? { text: TEXT_KIND[kind] } : {}),
      ...(kind === "callout" ? { text: "look here", target_x: 0.5, target_y: 0.5 } : {}),
      ...(kind === "highlight" ? { width: 0.35, height: 0.35 } : {}),
      ...(kind === "counter" ? { from: 0, to: 100, suffix: "%" } : {}),
    };
    const ok = await onCommit([cmd]);
    if (!ok) setError("That graphic could not be added.");
  };

  const patch = async (id: string, p: Record<string, unknown>) => {
    setError(null);
    const ok = await onCommit([{ op: "modify_graphic", id, ...p }]);
    if (!ok) setError("That change could not be applied.");
  };

  const remove = async (id: string) => {
    setError(null);
    await onCommit([{ op: "remove_graphic", id }]);
    if (selected === id) setSelected(null);
  };

  return (
    <div className="flex flex-col gap-4 p-4">
      <div>
        <h3 className="app-h3">Graphics</h3>
        <p className="mt-1 text-xs leading-relaxed text-muted">
          Titles, labels, highlights and counters, each with a real timeline window. The preview and
          the export read the same plan.
        </p>
      </div>

      <div className="rounded-[10px] border border-border bg-surface-2 p-3">
        <span className="folio">Add an overlay</span>
        <div className="mt-2 flex flex-col gap-2">
          <Select
            aria-label="Graphic kind"
            value={kind}
            onChange={(e) => setKind(e.target.value as GraphicKind)}
          >
            {KINDS.map((k) => (
              <option key={k.id} value={k.id}>{k.label}</option>
            ))}
          </Select>
          <span className="text-xs text-muted">{KINDS.find((k) => k.id === kind)?.hint}</span>
          <Button variant="primary" size="sm" disabled={busy} onClick={() => void add()}>
            <Icon name="plus" size={13} /> Add at {getPlayhead().toFixed(1)}s
          </Button>
        </div>
      </div>

      {error ? <Notice tone="warn">{error}</Notice> : null}

      {items.length ? (
        <div className="flex flex-col gap-2">
          {items.map((g) => (
            <button
              key={g.id}
              type="button"
              onClick={() => setSelected(g.id === selected ? null : g.id)}
              className={`flex items-center justify-between gap-2 rounded-[10px] border p-2.5 text-left transition-colors ${
                selected === g.id ? "border-text bg-surface-2" : "border-border hover:bg-surface-2"
              }`}
            >
              <span className="min-w-0">
                <span className="block text-sm font-medium capitalize">
                  {KINDS.find((k) => k.id === g.kind)?.label ?? g.kind}
                </span>
                <span className="block truncate text-xs text-muted">
                  {g.start.toFixed(1)}s–{g.end.toFixed(1)}s
                  {g.text ? ` · ${g.text}` : g.title ? ` · ${g.title}` : ""}
                </span>
              </span>
              <Icon name="arrow" size={13} className="shrink-0 text-muted" />
            </button>
          ))}
        </div>
      ) : (
        <p className="text-xs text-muted">No overlays yet.</p>
      )}

      {current ? (
        <div className="flex flex-col gap-3 rounded-[10px] border border-border p-3">
          <div className="flex items-center justify-between">
            <span className="folio">Edit</span>
            <Button variant="ghost" size="sm" onClick={() => void remove(current.id)}>
              Remove
            </Button>
          </div>

          {"text" in patchOf(current) || current.kind === "lower_third" || current.kind === "end_card" ? (
            <>
              {current.kind === "lower_third" || current.kind === "end_card" ? (
                <>
                  <label className="flex flex-col gap-1">
                    <span className="folio">Title</span>
                    <Input
                      value={current.title ?? ""}
                      onChange={(e) => void patch(current.id, { title: e.target.value })}
                      aria-label="Graphic title"
                    />
                  </label>
                  <label className="flex flex-col gap-1">
                    <span className="folio">Subtitle</span>
                    <Input
                      value={current.subtitle ?? ""}
                      onChange={(e) => void patch(current.id, { subtitle: e.target.value })}
                      aria-label="Graphic subtitle"
                    />
                  </label>
                </>
              ) : (
                <label className="flex flex-col gap-1">
                  <span className="folio">Text</span>
                  <Input
                    value={current.text ?? ""}
                    onChange={(e) => void patch(current.id, { text: e.target.value })}
                    aria-label="Graphic text"
                  />
                </label>
              )}
            </>
          ) : null}

          {current.kind === "counter" ? (
            <div className="grid grid-cols-3 gap-2">
              <label className="flex flex-col gap-1">
                <span className="folio">From</span>
                <Input
                  type="number"
                  value={String(current.from ?? 0)}
                  onChange={(e) => void patch(current.id, { from: Number(e.target.value) })}
                  aria-label="Counter from"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="folio">To</span>
                <Input
                  type="number"
                  value={String(current.to ?? 100)}
                  onChange={(e) => void patch(current.id, { to: Number(e.target.value) })}
                  aria-label="Counter to"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="folio">Suffix</span>
                <Input
                  value={current.suffix ?? ""}
                  onChange={(e) => void patch(current.id, { suffix: e.target.value })}
                  aria-label="Counter suffix"
                />
              </label>
            </div>
          ) : null}

          <div className="grid grid-cols-2 gap-2">
            <label className="flex flex-col gap-1">
              <span className="folio">Start · {current.start.toFixed(1)}s</span>
              <input
                type="range" min={0} max={plan.planned_duration_seconds} step={0.1}
                value={current.start}
                onChange={(e) => void patch(current.id, { start: Number(e.target.value) })}
                aria-label="Graphic start"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="folio">End · {current.end.toFixed(1)}s</span>
              <input
                type="range" min={0} max={plan.planned_duration_seconds} step={0.1}
                value={current.end}
                onChange={(e) => void patch(current.id, { end: Number(e.target.value) })}
                aria-label="Graphic end"
              />
            </label>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <label className="flex flex-col gap-1">
              <span className="folio">X · {Math.round(current.x * 100)}%</span>
              <input
                type="range" min={0} max={1} step={0.01} value={current.x}
                onChange={(e) => void patch(current.id, { x: Number(e.target.value) })}
                aria-label="Graphic X"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="folio">Y · {Math.round(current.y * 100)}%</span>
              <input
                type="range" min={0} max={1} step={0.01} value={current.y}
                onChange={(e) => void patch(current.id, { y: Number(e.target.value) })}
                aria-label="Graphic Y"
              />
            </label>
          </div>

          <label className="flex flex-col gap-1">
            <span className="folio">Animation</span>
            <Select
              value={current.animation ?? "fade"}
              onChange={(e) => void patch(current.id, { animation: e.target.value })}
              aria-label="Graphic animation"
            >
              {ANIMATIONS.map((a) => (
                <option key={a} value={a}>{a}</option>
              ))}
            </Select>
          </label>
        </div>
      ) : null}
    </div>
  );
}
