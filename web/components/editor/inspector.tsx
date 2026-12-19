"use client";

import { useEffect, useState } from "react";
import { Icon } from "@/components/icons";
import { Button, Input, Select } from "@/components/ui";
import { draftApi } from "@/lib/draft-api";
import { EASINGS } from "./camera-math";
import { PRESETS } from "./presets";
import type { EditingCommand, EditorPlan, Selection, StyleBlock, ZoomRegion } from "./types";

type Props = {
  plan: EditorPlan;
  ideaId?: string;
  selection: Selection;
  advanced: boolean;
  busy: boolean;
  captionsOn: boolean;
  forceStyle?: boolean;
  cursorRecordingId?: string | null;
  cursorTelemetryCount?: number;
  onToggleCaptions: (on: boolean) => void;
  onCommit: (commands: EditingCommand[]) => Promise<boolean>;
  onPreviewPlan: (plan: EditorPlan) => void;
  getPlayhead: () => number;
};

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="folio">{label}</span>
      {children}
    </label>
  );
}

function SectionTitle({ children }: { children: React.ReactNode }) {
  return <h3 className="app-h3 text-[0.95rem]">{children}</h3>;
}

/** A real rendered frame of the recording in this style, from the export composer. */
function PresetPreview({ ideaId, style }: { ideaId?: string; style: StyleBlock }) {
  const [objectUrl, setObjectUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!ideaId) return;
    let alive = true;
    let url: string | null = null;
    (async () => {
      try {
        const res = await fetch(draftApi.presetPreviewUrl(ideaId, style as unknown as Record<string, unknown>), {
          credentials: "same-origin",
          cache: "no-store",
        });
        if (!res.ok) throw new Error("preview failed");
        url = URL.createObjectURL(await res.blob());
        if (alive) setObjectUrl(url);
      } catch {
        if (alive) setFailed(true);
      }
    })();
    return () => {
      alive = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [ideaId, style]);

  if (objectUrl) {
    // A real frame, with a fixed box so the grid never shifts while it loads.
    return (
      <img
        src={objectUrl}
        alt={`Rendered preview of ${style?.aspect ?? "auto"} style`}
        className="absolute inset-0 h-full w-full rounded-[9px] object-cover"
      />
    );
  }
  const background =
    style?.background?.kind === "solid"
      ? style.background.color
      : style?.background?.kind === "gradient"
        ? `linear-gradient(135deg, ${style.background.stops.map((s) => s.color).join(", ")})`
        : "transparent";
  return (
    <span
      aria-hidden
      className="absolute inset-0 rounded-[9px] border border-border"
      style={{ background }}
    >
      {failed ? (
        <span className="absolute inset-0 flex items-center justify-center px-2 text-center font-mono text-[0.6rem] uppercase tracking-[0.1em] text-muted">
          no recording to preview
        </span>
      ) : null}
    </span>
  );
}

export function Inspector(props: Props) {
  const { plan, selection, advanced, busy, onCommit } = props;

  if (!props.forceStyle && selection?.kind === "clip") {
    const item = plan.items.find((i) => i.index === selection.index);
    if (!item) return null;
    const speed = item.speed ?? 1;
    const move = (dir: -1 | 1) => {
      const order = plan.items.map((i) => i.index);
      const at = order.indexOf(item.index);
      const to = at + dir;
      if (to < 0 || to >= order.length) return;
      [order[at], order[to]] = [order[to], order[at]];
      void onCommit([{ op: "reorder_clips", order }]);
    };
    return (
      <div className="flex flex-col gap-4 p-4">
        <SectionTitle>Clip {String(item.index).padStart(2, "0")}</SectionTitle>
        <Row label="Scene">
          <Input value={item.scene} readOnly aria-label="Scene name" />
        </Row>
        <Row label={`Source window · ${(item.source_end - item.source_start).toFixed(2)}s`}>
          <div className="flex items-center gap-2 font-mono text-xs text-muted">
            <span>{item.source_start.toFixed(2)}s</span>
            <span>→</span>
            <span>{item.source_end.toFixed(2)}s</span>
          </div>
        </Row>
        <Row label="Caption (the spoken line)">
          <Input
            value={item.caption}
            placeholder="Add the line that was actually said"
            onChange={(e) =>
              props.onPreviewPlan({
                ...plan,
                items: plan.items.map((i) => (i.index === item.index ? { ...i, caption: e.target.value } : i)),
              })
            }
            onBlur={(e) => {
              if (e.target.value !== item.caption) {
                void onCommit([{ op: "set_caption", index: item.index, caption: e.target.value }]);
              }
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter") (e.target as HTMLInputElement).blur();
            }}
          />
        </Row>
        <Row label={`Speed · ${speed.toFixed(2)}×`}>
          <input
            type="range"
            min={0.5}
            max={2}
            step={0.05}
            value={speed}
            aria-label="Playback speed"
            onChange={(e) =>
              props.onPreviewPlan({
                ...plan,
                items: plan.items.map((i) => (i.index === item.index ? { ...i, speed: Number(e.target.value) } : i)),
              })
            }
            onPointerUp={() => void onCommit([{ op: "set_speed", index: item.index, speed }])}
            className="h-1.5 w-full accent-accent"
          />
        </Row>
        <div className="grid grid-cols-2 gap-2">
          <Button variant="outline" size="sm" disabled={busy || item.index === plan.items[0]?.index} onClick={() => move(-1)}>
            Move up
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={busy || item.index === plan.items[plan.items.length - 1]?.index}
            onClick={() => move(1)}
          >
            Move down
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={busy}
            onClick={() => void onCommit([{ op: "split_clip", index: item.index, at: props.getPlayhead() }])}
          >
            Split at playhead
          </Button>
          <Button
            variant="danger"
            size="sm"
            disabled={busy || plan.items.length <= 1}
            onClick={() => void onCommit([{ op: "remove_clip", index: item.index }])}
          >
            Remove
          </Button>
        </div>
      </div>
    );
  }

  if (!props.forceStyle && selection?.kind === "zoom") {
    const region = plan.camera?.regions.find((r) => r.id === selection.id);
    if (!region) return null;
    const zoomLevel = region.zoom ?? 1;
    const patch = (p: Partial<ZoomRegion>) =>
      props.onPreviewPlan({
        ...plan,
        camera: {
          ...plan.camera,
          regions: plan.camera.regions.map((r) => (r.id === region.id ? { ...r, ...p } : r)),
        },
      });
    const commitPatch = (p: Partial<ZoomRegion>) =>
      void onCommit([{ op: "modify_zoom", id: region.id, ...p }]);
    return (
      <div className="flex flex-col gap-4 p-4">
        <SectionTitle>Zoom region</SectionTitle>
        <p className="text-xs leading-relaxed text-muted">
          Drag the focus point on the video to reframe. The crop outline shows what stays in frame.
        </p>
        <Row label={`Magnification · ${zoomLevel.toFixed(2)}×`}>
          <input
            type="range"
            min={1.2}
            max={2.5}
            step={0.05}
            value={zoomLevel}
            aria-label="Magnification"
            onChange={(e) => patch({ zoom: Number(e.target.value) })}
            onPointerUp={() => commitPatch({ zoom: zoomLevel })}
            className="h-1.5 w-full accent-accent"
          />
        </Row>
        <div className="grid grid-cols-2 gap-3">
          <Row label="Focus X">
            <Input
              type="number"
              min={0}
              max={1}
              step={0.01}
              value={region.focus_x}
              onChange={(e) => patch({ focus_x: Number(e.target.value) })}
              onBlur={() => commitPatch({ focus_x: region.focus_x, focus_y: region.focus_y })}
            />
          </Row>
          <Row label="Focus Y">
            <Input
              type="number"
              min={0}
              max={1}
              step={0.01}
              value={region.focus_y}
              onChange={(e) => patch({ focus_y: Number(e.target.value) })}
              onBlur={() => commitPatch({ focus_x: region.focus_x, focus_y: region.focus_y })}
            />
          </Row>
          <Row label="Start (s)">
            <Input
              type="number"
              min={0}
              step={0.1}
              value={region.start}
              onChange={(e) => patch({ start: Number(e.target.value) })}
              onBlur={() => commitPatch({ start: region.start, end: region.end })}
            />
          </Row>
          <Row label="End (s)">
            <Input
              type="number"
              min={0}
              step={0.1}
              value={region.end}
              onChange={(e) => patch({ end: Number(e.target.value) })}
              onBlur={() => commitPatch({ start: region.start, end: region.end })}
            />
          </Row>
        </div>
        <Row label="Transition (s)">
          <Input
            type="number"
            min={0.05}
            max={3}
            step={0.05}
            value={plan.camera.transition ?? 0.8}
            onChange={(e) =>
              props.onPreviewPlan({ ...plan, camera: { ...plan.camera, transition: Number(e.target.value) } })
            }
            onBlur={() =>
              void onCommit([
                { op: "set_camera_settings", transition: plan.camera.transition ?? 0.8 },
              ])
            }
          />
        </Row>
        <Row label="Easing">
          <Select
            value={plan.camera.easing ?? "ease-in-out-cubic"}
            onChange={(e) =>
              props.onPreviewPlan({ ...plan, camera: { ...plan.camera, easing: e.target.value } })
            }
            onBlur={() =>
              void onCommit([{ op: "set_camera_settings", easing: plan.camera.easing ?? "ease-in-out-cubic" }])
            }
          >
            {EASINGS.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </Select>
        </Row>
        {region.reason ? (
          <p className="rounded-md bg-surface-2 px-3 py-2 text-xs text-muted">
            <span className="folio mr-1">Why</span>
            {region.reason}
          </p>
        ) : null}
        <div className="grid grid-cols-2 gap-2">
          <Button
            variant="outline"
            size="sm"
            disabled={busy}
            onClick={() => {
              const t = props.getPlayhead();
              const len = region.end - region.start;
              void onCommit([
                {
                  op: "add_zoom",
                  start: Math.min(plan.planned_duration_seconds - len, t),
                  end: Math.min(plan.planned_duration_seconds, t + len),
                  focus_x: region.focus_x,
                  focus_y: region.focus_y,
                  zoom: region.zoom,
                  reason: "duplicate",
                },
              ]);
            }}
          >
            Duplicate
          </Button>
          <Button
            variant="danger"
            size="sm"
            disabled={busy}
            onClick={() => void onCommit([{ op: "remove_zoom", id: region.id }])}
          >
            Delete zoom
          </Button>
        </div>
        <p className="font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted">
          Easing refines the preview; the export uses the shared cubic envelope.
        </p>
      </div>
    );
  }

  return <StyleInspector {...props} />;
}

function StyleInspector({ plan, ideaId, advanced, busy, captionsOn, onToggleCaptions, onCommit,
                         onPreviewPlan, cursorRecordingId,
                         cursorTelemetryCount }: Props) {
  const style = plan.style ?? {};
  const gradient =
    style.background && style.background.kind === "gradient" ? style.background : null;
  return (
    <div className="flex flex-col gap-5 p-4">
      <div>
        <SectionTitle>Presets</SectionTitle>
        <p className="mt-1 text-xs text-muted">One tap applies a real, reversible plan change.</p>
        <div className="mt-3 grid grid-cols-1 gap-2">
          {PRESETS.map((preset) => (
            <button
              key={preset.id}
              type="button"
              disabled={busy}
              onClick={() => void onCommit([{ op: "set_style", style: preset.style }])}
              className="group flex flex-col gap-2 overflow-hidden rounded-[10px] border border-border bg-surface-2 p-3 text-left transition-colors hover:bg-surface-3 disabled:opacity-50"
            >
              <span aria-hidden className="relative block h-24 w-full overflow-hidden rounded-[6px] border border-border">
                <PresetPreview ideaId={ideaId} style={preset.style} />
              </span>
              <span className="flex items-center justify-between gap-2">
                <span className="text-sm font-medium">{preset.label}</span>
                <span className="rounded-full border border-border bg-surface px-2 py-0.5 font-mono text-[0.62rem] uppercase tracking-[0.08em] text-muted">
                  {preset.style.aspect ?? "auto"}
                </span>
              </span>
              <span className="block text-xs text-muted">{preset.hint}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="flex flex-col gap-4 border-t border-border pt-4">
        <SectionTitle>Cursor</SectionTitle>
        <p className="text-xs text-muted">
          {cursorTelemetryCount
            ? `${cursorTelemetryCount} recorded pointer samples.`
            : "No pointer telemetry for this recording."}
        </p>
        {(() => {
          const cursor = plan.cursor ?? {
            version: 1, visible: true, size: 1, smoothing: 0.45,
            click_emphasis: true, click_ripple: true, ripple_ms: 450,
            spotlight: false, style: "standard", baked_in: false,
            recording_id: cursorRecordingId ?? null,
          };
          const apply = (patch: Record<string, unknown>, commit: boolean) => {
            const next = { ...cursor, ...patch, version: 1,
              recording_id: cursorRecordingId ?? cursor.recording_id ?? null };
            onPreviewPlan({ ...plan, cursor: next });
            if (commit) void onCommit([{ op: "set_cursor_effects", cursor: next }]);
            return next;
          };
          const toggle = (key: string, value: unknown) => apply({ [key]: value }, true);
          return (
            <>
              <Row label={cursor.visible ? "Overlay on" : "Overlay off"}>
                <button
                  type="button"
                  disabled={busy}
                  aria-pressed={cursor.visible}
                  onClick={() => toggle("visible", !cursor.visible)}
                  className="min-h-[2.25rem] rounded-full bg-surface-2 px-3 text-xs font-medium text-text ring-1 ring-border transition-colors hover:bg-surface-3 disabled:opacity-50"
                >
                  {cursor.visible ? "Shown" : "Hidden"}
                </button>
              </Row>
              <Row label={`Size · ${(cursor.size ?? 1).toFixed(2)}×`}>
                <input
                  type="range" min={0.5} max={3} step={0.05} value={cursor.size ?? 1}
                  disabled={busy}
                  onChange={(e) => apply({ size: Number(e.target.value) }, false)}
                  onPointerUp={() => apply({}, true)}
                  aria-label="Cursor size"
                />
              </Row>
              <Row label={`Smoothing · ${Math.round((cursor.smoothing ?? 0) * 100)}%`}>
                <input
                  type="range" min={0} max={1} step={0.05} value={cursor.smoothing ?? 0}
                  disabled={busy}
                  onChange={(e) => apply({ smoothing: Number(e.target.value) }, false)}
                  onPointerUp={() => apply({}, true)}
                  aria-label="Cursor smoothing"
                />
              </Row>
              <Row label="Style">
                <Select
                  value={cursor.style ?? "standard"}
                  disabled={busy}
                  onChange={(e) => toggle("style", e.target.value)}
                >
                  {["standard", "minimal", "high-contrast"].map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </Select>
              </Row>
              {([
                ["click_emphasis", "Click emphasis"],
                ["click_ripple", "Click ripple"],
                ["spotlight", "Spotlight"],
              ] as const).map(([key, label]) => (
                <label key={key} className="flex items-center justify-between gap-2 text-xs">
                  <span>{label}</span>
                  <input
                    type="checkbox"
                    checked={Boolean(cursor[key])}
                    disabled={busy}
                    onChange={(e) => toggle(key, e.target.checked)}
                  />
                </label>
              ))}
              <label className="flex items-start justify-between gap-2 text-xs">
                <span className="text-muted">
                  Source already shows a pointer — do not draw a second one
                </span>
                <input
                  type="checkbox"
                  checked={Boolean(cursor.baked_in)}
                  disabled={busy}
                  onChange={(e) => toggle("baked_in", e.target.checked)}
                />
              </label>
            </>
          );
        })()}
      </div>

      <div className="flex flex-col gap-4 border-t border-border pt-4">
        <SectionTitle>Webcam</SectionTitle>
        {(() => {
          const wc = plan.webcam ?? {
            version: 1, visible: true, x: 0.82, y: 0.82, size: 0.22,
            shape: "circle", crop: 1, mirror: true, margin: 0.04,
            source_start: 0, source_end: plan.planned_duration_seconds || 0,
            timeline_start: 0, offset: 0, recording_id: cursorRecordingId ?? null,
          };
          const apply = (patch: Record<string, unknown>, commit: boolean) => {
            const next = { ...wc, ...patch, version: 1 };
            onPreviewPlan({ ...plan, webcam: next });
            if (commit) void onCommit([{ op: "set_webcam", webcam: next }]);
            return next;
          };
          const corners: { label: string; x: number; y: number }[] = [
            { label: "Top left", x: 0.16, y: 0.16 },
            { label: "Top right", x: 0.84, y: 0.16 },
            { label: "Bottom left", x: 0.16, y: 0.84 },
            { label: "Bottom right", x: 0.84, y: 0.84 },
            { label: "Centre", x: 0.5, y: 0.5 },
          ];
          return (
            <>
              <Row label={wc.visible ? "Overlay on" : "Overlay off"}>
                <button
                  type="button"
                  disabled={busy}
                  aria-pressed={wc.visible}
                  onClick={() => apply({ visible: !wc.visible }, true)}
                  className="min-h-[2.25rem] rounded-full bg-surface-2 px-3 text-xs font-medium text-text ring-1 ring-border transition-colors hover:bg-surface-3 disabled:opacity-50"
                >
                  {wc.visible ? "Shown" : "Hidden"}
                </button>
              </Row>
              <Row label={`Size · ${Math.round((wc.size ?? 0.22) * 100)}%`}>
                <input
                  type="range" min={0.05} max={0.6} step={0.01} value={wc.size ?? 0.22}
                  disabled={busy}
                  onChange={(e) => apply({ size: Number(e.target.value) }, false)}
                  onPointerUp={() => apply({}, true)}
                  aria-label="Webcam size"
                />
              </Row>
              <Row label="Shape">
                <Select
                  value={wc.shape ?? "circle"}
                  disabled={busy}
                  onChange={(e) => apply({ shape: e.target.value }, true)}
                >
                  <option value="circle">circle</option>
                  <option value="rounded">rounded</option>
                </Select>
              </Row>
              <Row label={`Mirror · ${wc.mirror === false ? "off" : "on"}`}>
                <input
                  type="checkbox"
                  checked={wc.mirror !== false}
                  disabled={busy}
                  onChange={(e) => apply({ mirror: e.target.checked }, true)}
                />
              </Row>
              <Row label={`Crop · ${(wc.crop ?? 1).toFixed(2)}×`}>
                <input
                  type="range" min={1} max={3} step={0.05} value={wc.crop ?? 1}
                  disabled={busy}
                  onChange={(e) => apply({ crop: Number(e.target.value) }, false)}
                  onPointerUp={() => apply({}, true)}
                  aria-label="Webcam crop"
                />
              </Row>
              <Row label="Position">
                <div className="grid grid-cols-5 gap-1">
                  {corners.map((c) => (
                    <button
                      key={c.label}
                      type="button"
                      disabled={busy}
                      aria-label={c.label}
                      onClick={() => apply({ x: c.x, y: c.y }, true)}
                      className="h-7 rounded-md text-[0.65rem] text-muted ring-1 ring-border transition-colors hover:bg-surface-2 hover:text-text disabled:opacity-50"
                    >
                      {c.label.split(" ")[1]?.[0] ?? c.label[0]}
                    </button>
                  ))}
                </div>
              </Row>
              <p className="text-[0.72rem] text-muted">
                Drag the overlay on the canvas to reposition it.
              </p>
            </>
          );
        })()}
      </div>

      <div className="flex flex-col gap-4 border-t border-border pt-4">
        <SectionTitle>Canvas</SectionTitle>
        <Row label="Aspect ratio">
          <Select value={style.aspect ?? "9:16"} onChange={(e) => void onCommit([{ op: "set_aspect", aspect: e.target.value }])}>
            {["9:16", "16:9", "1:1", "4:5", "auto"].map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </Select>
        </Row>
        <Row label={`Padding · ${Math.round((style.padding ?? 0.08) * 100)}%`}>
          <input
            type="range"
            min={0}
            max={0.3}
            step={0.01}
            value={style.padding ?? 0.08}
            aria-label="Padding"
            onChange={(e) =>
              onPreviewPlan({
                ...plan,
                style: { ...style, padding: Number(e.target.value) },
              })
            }
            onPointerUp={() => {
              if (plan.style) void onCommit([{ op: "set_style", style: { ...plan.style } }]);
            }}
            className="h-1.5 w-full accent-accent"
          />
        </Row>
        <Row label={`Corner radius · ${style.cornerRadius ?? 14}px`}>
          <input
            type="range"
            min={0}
            max={60}
            step={1}
            value={style.cornerRadius ?? 14}
            aria-label="Corner radius"
            onChange={(e) =>
              onPreviewPlan({
                ...plan,
                style: { ...style, cornerRadius: Number(e.target.value) },
              })
            }
            onPointerUp={() => {
              if (plan.style) void onCommit([{ op: "set_style", style: { ...plan.style } }]);
            }}
            className="h-1.5 w-full accent-accent"
          />
        </Row>
      </div>

      <div className="flex flex-col gap-3 border-t border-border pt-4">
        <SectionTitle>Background</SectionTitle>
        <Row label="Kind">
          <Select
            value={style.background?.kind ?? "gradient"}
            onChange={(e) => {
              const kind = e.target.value;
              if (kind === "solid") void onCommit([{ op: "set_background", background: { kind, color: "#151515" } }]);
              if (kind === "gradient")
                void onCommit([
                  {
                    op: "set_background",
                    background: {
                      kind,
                      angle: 135,
                      stops: [
                        { color: "#151515", at: 0 },
                        { color: "#2B2A27", at: 1 },
                      ],
                    },
                  },
                ]);
              if (kind === "image") void onCommit([{ op: "set_background", background: { kind, key: "" } }]);
            }}
          >
            <option value="solid">Solid colour</option>
            <option value="gradient">Gradient</option>
            <option value="image">Image (storage key)</option>
          </Select>
        </Row>
        {style.background?.kind === "solid" ? (
          <Row label="Colour">
            <Input
              type="color"
              value={style.background.color}
              onChange={(e) => void onCommit([{ op: "set_background", background: { kind: "solid", color: e.target.value } }])}
              aria-label="Background colour"
            />
          </Row>
        ) : null}
        {gradient ? (
          <>
            <Row label={`Angle · ${gradient.angle}°`}>
              <input
                type="range"
                min={0}
                max={360}
                step={5}
                value={gradient.angle}
                aria-label="Gradient angle"
                onChange={(e) =>
                  onPreviewPlan({
                    ...plan,
                    style: {
                      ...style,
                      background: { ...gradient, angle: Number(e.target.value) },
                    },
                  })
                }
                onPointerUp={() => {
                  if (plan.style?.background) {
                    void onCommit([{ op: "set_background", background: { ...plan.style.background } }]);
                  }
                }}
                className="h-1.5 w-full accent-accent"
              />
            </Row>
            {gradient.stops.map((stop, i) => (
              <Row key={i} label={`Stop ${i + 1}`}>
                <div className="flex items-center gap-2">
                  <Input
                    type="color"
                    value={stop.color}
                    aria-label={`Gradient stop ${i + 1} colour`}
                    onChange={(e) => {
                      const stops = gradient.stops.map((s, n) =>
                        n === i ? { ...s, color: e.target.value } : s,
                      );
                      void onCommit([{ op: "set_background", background: { ...gradient, stops } }]);
                    }}
                  />
                  <Input
                    type="number"
                    min={0}
                    max={1}
                    step={0.05}
                    value={stop.at}
                    aria-label={`Gradient stop ${i + 1} position`}
                    onChange={(e) => {
                      const stops = gradient.stops.map((s, n) =>
                        n === i ? { ...s, at: Number(e.target.value) } : s,
                      );
                      void onCommit([{ op: "set_background", background: { ...gradient, stops } }]);
                    }}
                  />
                </div>
              </Row>
            ))}
          </>
        ) : null}
        {style.background?.kind === "image" ? (
          <p className="rounded-md bg-needs-soft px-3 py-2 text-xs text-needs">
            Image backgrounds need an API-served storage key. No image is fetched or invented here.
          </p>
        ) : null}
        <label className="flex items-center justify-between gap-3 text-sm">
          Blurred source background
          <input
            type="checkbox"
            checked={!!style.backgroundBlur}
            onChange={(e) => void onCommit([{ op: "set_style", style: { ...style, backgroundBlur: e.target.checked } }])}
            className="h-4 w-4 accent-accent"
          />
        </label>
      </div>

      {advanced ? (
        <div className="flex flex-col gap-3 border-t border-border pt-4">
          <SectionTitle>Captions</SectionTitle>
          <label className="flex items-center justify-between gap-3 text-sm">
            Show captions in the preview
            <input
              type="checkbox"
              checked={captionsOn}
              onChange={(e) => onToggleCaptions(e.target.checked)}
              className="h-4 w-4 accent-accent"
            />
          </label>
          <p className="text-xs text-muted">
            The export always includes every clip&apos;s caption line, burned into the MP4 and
            written to the SRT beside it.
          </p>
        </div>
      ) : null}

      <div className="flex items-center gap-2 border-t border-border pt-4 text-xs text-muted">
        <Icon name="spark" size={14} />
        Changes persist as plan versions. Undo restores the previous plan.
      </div>
    </div>
  );
}
