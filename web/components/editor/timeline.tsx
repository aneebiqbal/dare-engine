"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Icon } from "@/components/icons";
import type { PlayerHandle } from "./video-canvas";
import { timelineWindows } from "./camera-math";
import type { EditingCommand, EditorItem, EditorPlan, Selection } from "./types";

type Props = {
  plan: EditorPlan;
  player: React.RefObject<PlayerHandle | null>;
  selection: Selection;
  advanced: boolean;
  sourceUrl: (item: EditorItem) => string | null;
  recordingId: string | null;
  sourceDuration: number;
  voiceoverCount: number;
  cursorSamples: { t: number; x: number; y: number }[];
  onSelect: (sel: Selection) => void;
  onCommit: (commands: EditingCommand[]) => Promise<boolean>;
  onPreviewPlan: (plan: EditorPlan) => void;
  pxPerSec: number;
  onZoomScale: (delta: number) => void;
  onFit: () => void;
};

/** One real frame decoded from the source at a media time, drawn once. */
function Thumb({ url, at }: { url: string; at: number }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const video = document.createElement("video");
    video.src = url;
    video.muted = true;
    video.preload = "auto";
    const draw = () => {
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      const scale = Math.max(canvas.width / (video.videoWidth || 1),
                             canvas.height / (video.videoHeight || 1));
      const w = (video.videoWidth || 1) * scale;
      const h = (video.videoHeight || 1) * scale;
      ctx.drawImage(video, (canvas.width - w) / 2, (canvas.height - h) / 2, w, h);
    };
    video.addEventListener("seeked", draw, { once: true });
    video.currentTime = Math.max(0, at);
    return () => {
      video.removeEventListener("seeked", draw);
      video.src = "";
    };
  }, [url, at]);
  return (
    <canvas
      ref={canvasRef}
      width={72}
      height={40}
      className="h-6 w-12 shrink-0 rounded-sm bg-black ring-1 ring-border"
      aria-hidden
    />
  );
}

/** Real decoded-audio peaks, sliced to the clip's own source window. */
function Waveform({ peaks, from, to }: { peaks: number[] | null; from: number; to: number }) {
  if (peaks === null) {
    return <div className="h-4 flex-1 animate-pulse rounded-sm bg-surface-3" aria-label="Loading waveform" />;
  }
  if (!peaks.length) {
    return <span className="text-[0.72rem] text-muted">No audio</span>;
  }
  const points = peaks.slice(
    Math.max(0, Math.floor(from * peaks.length)),
    Math.min(peaks.length, Math.ceil(to * peaks.length)),
  );
  if (points.length < 2 || Math.max(...points) < 0.01) {
    return <span className="text-[0.72rem] text-muted">Silent source</span>;
  }
  const path = points
    .map((p, i) => `${((i + 0.5) / points.length) * 100},${(1 - Math.min(1, p) * 0.92) * 50}`)
    .join(" ");
  return (
    <svg
      viewBox="0 0 100 50"
      preserveAspectRatio="none"
      className="h-4 flex-1 text-accent"
      aria-hidden
    >
      <polyline points={path} fill="none" stroke="currentColor" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

function ClipThumbnails({ url, item }: { url: string | null; item: EditorItem }) {
  if (!url) {
    return <div className="flex h-6 flex-1 items-center text-[0.72rem] text-muted">No thumbnail</div>;
  }
  const span = item.source_end - item.source_start;
  const speed = item.speed || 1;
  return (
    <div className="flex flex-1 items-center gap-1 overflow-hidden">
      {[0.2, 0.5, 0.8].map((f) => (
        <Thumb key={f} url={url} at={item.source_start + (span * f) / speed} />
      ))}
    </div>
  );
}

const LANE = 92;
const RULER = 20;

function stepFor(pxPerSec: number): number {
  const targets = [0.25, 0.5, 1, 2, 5, 10, 30, 60];
  for (const t of targets) if (t * pxPerSec >= 48) return t;
  return 60;
}

export function Timeline({
  plan,
  player,
  selection,
  advanced,
  sourceUrl,
  recordingId,
  sourceDuration,
  voiceoverCount,
  cursorSamples,
  onSelect,
  onCommit,
  onPreviewPlan,
  pxPerSec,
  onZoomScale,
  onFit,
}: Props) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const playheadRef = useRef<HTMLDivElement>(null);
  const [scrubbing, setScrubbing] = useState(false);
  const windows = useMemo(() => timelineWindows(plan.items), [plan.items]);
  const duration = windows.length ? windows[windows.length - 1].end : 0;
  const regions = plan.camera?.regions ?? [];
  const captions = plan.items.filter((i) => i.caption);

  // Smooth playhead without re-rendering the tree every frame.
  useEffect(() => {
    let raf = 0;
    const loop = () => {
      raf = requestAnimationFrame(loop);
      const el = playheadRef.current;
      const p = player.current;
      if (!el || !p) return;
      const t = p.time();
      el.style.transform = `translate3d(${t * pxPerSec}px, 0, 0)`;
      const scroller = scrollRef.current;
      if (scroller && !scrubbing) {
        const x = t * pxPerSec;
        const view = scroller.clientWidth;
        if (x < scroller.scrollLeft || x > scroller.scrollLeft + view - 80) {
          scroller.scrollLeft = Math.max(0, x - view / 2);
        }
      }
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [player, pxPerSec, scrubbing]);

  const timeAt = (clientX: number) => {
    const scroller = scrollRef.current;
    if (!scroller) return 0;
    const rect = scroller.getBoundingClientRect();
    return Math.max(0, Math.min(duration, (clientX - rect.left + scroller.scrollLeft) / pxPerSec));
  };

  const scrubTo = (clientX: number) => {
    player.current?.seek(timeAt(clientX));
  };

  const onScrubDown = (e: React.PointerEvent) => {
    if (e.button !== 0) return;
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    setScrubbing(true);
    scrubTo(e.clientX);
  };
  const onScrubMove = (e: React.PointerEvent) => {
    if (scrubbing) scrubTo(e.clientX);
  };
  const onScrubUp = () => setScrubbing(false);

  const trimClip = (index: number, edge: "start" | "end", dx: number) => {
    const item = plan.items.find((i) => i.index === index);
    if (!item) return;
    const delta = dx / pxPerSec;
    const start = edge === "start" ? Math.min(item.source_start + delta, item.source_end - 0.4) : item.source_start;
    const end = edge === "end" ? Math.max(item.source_end + delta, item.source_start + 0.4) : item.source_end;
    onPreviewPlan({
      ...plan,
      items: plan.items.map((i) =>
        i.index === index
          ? { ...i, source_start: Math.max(0, start), source_end: end }
          : i,
      ),
    });
  };

  const commitTrim = (index: number, edge: "start" | "end", dx: number) => {
    const item = plan.items.find((i) => i.index === index);
    if (!item) return;
    const delta = dx / pxPerSec;
    const start = edge === "start" ? Math.min(item.source_start + delta, item.source_end - 0.4) : item.source_start;
    const end = edge === "end" ? Math.max(item.source_end + delta, item.source_start + 0.4) : item.source_end;
    void onCommit([{ op: "trim_clip", index, source_start: Math.max(0, start), source_end: end }]);
  };

  const dragStart = (e: React.PointerEvent, index: number, edge: "start" | "end") => {
    e.stopPropagation();
    const startX = e.clientX;
    const move = (ev: PointerEvent) => trimClip(index, edge, ev.clientX - startX);
    const up = (ev: PointerEvent) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      commitTrim(index, edge, ev.clientX - startX);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };

  const dragRegion = (e: React.PointerEvent, id: string, mode: "move" | "start" | "end") => {
    e.stopPropagation();
    const startX = e.clientX;
    const original = regions.find((r) => r.id === id);
    if (!original) return;
    const move = (ev: PointerEvent) => {
      const dt = (ev.clientX - startX) / pxPerSec;
      const next = regions.map((r) => {
        if (r.id !== id) return r;
        if (mode === "move") {
          const len = r.end - r.start;
          const s = Math.max(0, Math.min(duration - len, r.start + dt));
          return { ...r, start: s, end: s + len };
        }
        if (mode === "start") return { ...r, start: Math.min(r.end - 0.8, Math.max(0, r.start + dt)) };
        return { ...r, end: Math.max(r.start + 0.8, Math.min(duration, r.end + dt)) };
      });
      onPreviewPlan({ ...plan, camera: { ...plan.camera, regions: next } });
    };
    const up = (ev: PointerEvent) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      const dt = (ev.clientX - startX) / pxPerSec;
      const patch: Record<string, number> = {};
      if (mode === "move") {
        const len = original.end - original.start;
        const s = Math.max(0, Math.min(duration - len, original.start + dt));
        patch.start = s;
        patch.end = s + len;
      } else if (mode === "start") {
        patch.start = Math.min(original.end - 0.8, Math.max(0, original.start + dt));
      } else {
        patch.end = Math.max(original.start + 0.8, Math.min(duration, original.end + dt));
      }
      void onCommit([{ op: "modify_zoom", id, ...patch }]);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };

  // One decode per recording, then each clip slices its own source window.
  const [peaks, setPeaks] = useState<number[] | null>(null);
  useEffect(() => {
    if (!recordingId) {
      setPeaks([]);
      return;
    }
    let live = true;
    fetch(`/api/execution/recordings/${recordingId}/waveform?buckets=400`)
      .then((res) => (res.ok ? res.json() : { peaks: [] }))
      .then((data) => {
        if (live) setPeaks(Array.isArray(data?.peaks) ? data.peaks : []);
      })
      .catch(() => {
        if (live) setPeaks([]);
      });
    return () => {
      live = false;
    };
  }, [recordingId]);

  const step = stepFor(pxPerSec);
  const ticks: number[] = [];
  for (let t = 0; t <= duration + 1e-6; t += step) ticks.push(Math.round(t * 100) / 100);

  const block = (start: number, end: number) => ({
    left: start * pxPerSec,
    width: Math.max(6, (end - start) * pxPerSec),
  });

  return (
    <div className="flex h-full min-h-0 flex-col border-t border-border bg-surface">
      <div className="flex h-8 shrink-0 items-center justify-between gap-3 border-b border-border px-3">
        <div className="flex items-center gap-1">
          <span className="folio mr-1">Timeline</span>
          <button
            type="button"
            onClick={onFit}
            className="min-h-[2rem] rounded-md px-2 text-xs text-muted ring-1 ring-border hover:text-text"
          >
            Fit project
          </button>
          <button
            type="button"
            onClick={() => onZoomScale(-1)}
            aria-label="Zoom timeline out"
            className="flex h-8 w-8 items-center justify-center rounded-md text-muted ring-1 ring-border hover:text-text"
          >
            −
          </button>
          <button
            type="button"
            onClick={() => onZoomScale(1)}
            aria-label="Zoom timeline in"
            className="flex h-8 w-8 items-center justify-center rounded-md text-muted ring-1 ring-border hover:text-text"
          >
            +
          </button>
        </div>
        <p data-testid="timeline-summary" className="truncate font-mono text-[0.72rem] text-muted">
          {duration.toFixed(2)}s · {plan.items.length} clips · {regions.length} zooms
        </p>
      </div>

      <div className="flex min-h-0 flex-1">
        {/* Lane labels */}
        <div className="shrink-0 border-r border-border" style={{ width: LANE }}>
          <div style={{ height: RULER }} />
          {(
            [
              { label: "Video", icon: "film" },
              { label: "Zoom", icon: "target", advanced: true },
              { label: "Cursor", icon: "arrow", advanced: true },
              { label: "Captions", icon: "scroll" },
              { label: "Voiceover", icon: "radio", advanced: true, when: voiceoverCount > 0 },
              { label: "Audio", icon: "radio", advanced: true },
            ] as { label: string; icon: string; advanced?: boolean; when?: boolean }[]
          )
            .filter((lane) => (!lane.advanced || advanced) && lane.when !== false)
            .map((lane) => (
            <div
              key={lane.label}
              className="flex items-center gap-1.5 border-b border-border px-2.5 text-muted"
              style={{ height: 28 }}
            >
              <Icon name={lane.icon} size={13} />
              <span className="font-mono text-[0.72rem] uppercase tracking-[0.1em]">{lane.label}</span>
            </div>
          ))}
        </div>

        {/* Scrollable track area */}
        <div
          ref={scrollRef}
          className="relative min-w-0 flex-1 overflow-x-auto overflow-y-hidden bg-surface-2/40"
          onPointerDown={onScrubDown}
          onPointerMove={onScrubMove}
          onPointerUp={onScrubUp}
          role="group"
          aria-label="Timeline"
        >
          <div style={{ width: Math.max(1, duration * pxPerSec), minHeight: "100%" }}>
            {/* Ruler */}
            <div className="relative border-b border-border" style={{ width: duration * pxPerSec, height: RULER }}>
              {ticks.map((t) => (
                <div
                  key={t}
                  className="absolute top-0 h-full border-l border-border pl-1 pt-1 font-mono text-[0.72rem] text-muted"
                  style={{ left: t * pxPerSec }}
                >
                  {t}s
                </div>
              ))}
            </div>

            {/* Video lane */}
            <div className="relative border-b border-border" style={{ height: 28, width: duration * pxPerSec }}>
              {windows.map((w, i) => {
                const item = plan.items[i];
                const sel = selection?.kind === "clip" && selection.index === item.index;
                const style = block(w.start, w.end);
                return (
                  <div
                    key={item.index}
                    role="button"
                    tabIndex={0}
                    aria-label={`Clip ${item.index}: ${item.scene}`}
                    aria-selected={sel}
                    onClick={(e) => {
                      e.stopPropagation();
                      onSelect({ kind: "clip", index: item.index });
                      player.current?.seek(w.start);
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        onSelect({ kind: "clip", index: item.index });
                      }
                    }}
                    className={`absolute top-1.5 flex h-7 cursor-pointer items-center overflow-hidden rounded-md border px-2 text-xs ${
                      sel
                        ? "border-text bg-surface-2 text-text ring-2 ring-text"
                        : "border-border bg-surface text-text hover:bg-surface-2"
                    }`}
                    style={style}
                  >
                    <ClipThumbnails url={sourceUrl(item)} item={item} />
                    <span className="truncate font-medium">
                      {String(item.index).padStart(2, "0")} · {item.scene}
                    </span>
                    {item.speed !== 1 ? (
                      <span className="ml-1 font-mono text-[0.72rem]">{item.speed}×</span>
                    ) : null}
                    <span
                      role="button"
                      tabIndex={-1}
                      aria-label="Trim start"
                      onPointerDown={(e) => dragStart(e, item.index, "start")}
                      className="absolute left-0 top-0 h-full w-2 cursor-ew-resize bg-black/10 opacity-0 hover:opacity-100"
                    />
                    <span
                      role="button"
                      tabIndex={-1}
                      aria-label="Trim end"
                      onPointerDown={(e) => dragStart(e, item.index, "end")}
                      className="absolute right-0 top-0 h-full w-2 cursor-ew-resize bg-black/10 opacity-0 hover:opacity-100"
                    />
                  </div>
                );
              })}
            </div>

            {/* Camera lane */}
            {advanced ? (
            <div className="relative border-b border-border" style={{ height: 28, width: duration * pxPerSec }}>
              {regions.map((r) => {
                const sel = selection?.kind === "zoom" && selection.id === r.id;
                const style = block(r.start, r.end);
                return (
                  <div
                    key={r.id}
                    role="button"
                    tabIndex={0}
                    aria-label={`Zoom ${r.zoom.toFixed(1)}× from ${r.start.toFixed(1)} to ${r.end.toFixed(1)} seconds`}
                    aria-selected={sel}
                    onClick={(e) => {
                      e.stopPropagation();
                      onSelect({ kind: "zoom", id: r.id });
                      player.current?.seek(r.start);
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        onSelect({ kind: "zoom", id: r.id });
                      }
                    }}
                    className={`absolute top-1.5 flex h-7 cursor-pointer items-center gap-1 overflow-hidden rounded-md border px-2 text-xs ${
                      sel
                        ? "border-text bg-text text-bg"
                        : "border-border bg-surface-2 text-text hover:bg-surface-3"
                    }`}
                    style={style}
                    onPointerDown={(e) => dragRegion(e, r.id, "move")}
                  >
                    <Icon name="target" size={12} />
                    <span className="font-mono text-[0.72rem]">{r.zoom.toFixed(1)}×</span>
                    <span
                      role="button"
                      aria-label="Resize zoom start"
                      onPointerDown={(e) => dragRegion(e, r.id, "start")}
                      className="absolute left-0 top-0 h-full w-2 cursor-ew-resize bg-black/10 opacity-0 hover:opacity-100"
                    />
                    <span
                      role="button"
                      aria-label="Resize zoom end"
                      onPointerDown={(e) => dragRegion(e, r.id, "end")}
                      className="absolute right-0 top-0 h-full w-2 cursor-ew-resize bg-black/10 opacity-0 hover:opacity-100"
                    />
                  </div>
                );
              })}
              {!regions.length ? (
                <p className="pointer-events-none absolute left-2 top-1/2 -translate-y-1/2 text-xs text-muted">
                  No zoom regions. Add one or ask the Director.
                </p>
              ) : null}
            </div>
            ) : null}

            {/* Cursor lane: the real recorded path, or an honest empty note */}
            {advanced ? (
              <div className="relative border-b border-border" style={{ height: 28, width: duration * pxPerSec }}>
                {cursorSamples.length ? (
                  <svg
                    className="pointer-events-none absolute inset-0 h-full"
                    viewBox={`0 0 ${Math.max(1, duration)} 1`}
                    preserveAspectRatio="none"
                    aria-hidden
                  >
                    <polyline
                      points={cursorSamples
                        .map((s) => `${Math.max(0, Math.min(duration, s.t))},${1 - Math.max(0, Math.min(1, s.y))}`)
                        .join(" ")}
                      fill="none"
                      stroke="currentColor"
                      strokeWidth={1.5}
                      className="text-muted"
                      vectorEffect="non-scaling-stroke"
                    />
                  </svg>
                ) : (
                  <p className="pointer-events-none absolute left-2 top-1/2 -translate-y-1/2 text-[0.72rem] text-muted">
                    No cursor telemetry recorded for this take.
                  </p>
                )}
              </div>
            ) : null}

            {/* Captions lane */}
            <div className="relative border-b border-border" style={{ height: 28, width: duration * pxPerSec }}>
              {captions.map((item) => {
                const w = windows.find((x) => x.index === item.index);
                if (!w) return null;
                const style = block(w.start, w.end);
                return (
                  <div
                    key={`cap-${item.index}`}
                    className="absolute top-1.5 flex h-7 cursor-pointer items-center overflow-hidden rounded-md border border-dashed border-border bg-surface px-2 text-[0.68rem] text-muted"
                    style={style}
                    title={item.caption}
                    onClick={(e) => {
                      e.stopPropagation();
                      onSelect({ kind: "clip", index: item.index });
                    }}
                  >
                    <span className="truncate">{item.caption}</span>
                  </div>
                );
              })}
            </div>

            {/* Voiceover lane: only when real takes exist */}
            {advanced && voiceoverCount > 0 ? (
              <div className="relative border-b border-border" style={{ height: 28, width: duration * pxPerSec }}>
                <p className="pointer-events-none absolute left-2 top-1/2 -translate-y-1/2 text-[0.68rem] text-muted">
                  {voiceoverCount} narration take{voiceoverCount === 1 ? "" : "s"} are mixed at export.
                </p>
              </div>
            ) : null}

            {/* Audio lane: real decoded audio */}
            {advanced ? (
            <div className="relative border-b border-border" style={{ height: 28, width: duration * pxPerSec }}>
              {plan.items.map((item, i) => {
                const w = windows[i];
                if (!w) return null;
                return (
                  <div
                    key={`aud-${item.index}`}
                    className="absolute top-1.5 flex h-7 items-center overflow-hidden rounded-md border border-border bg-surface px-2"
                    style={block(w.start, w.end)}
                    title="Source audio"
                  >
                    <span className="sr-only">Source audio waveform</span>
                    <Waveform
                      peaks={peaks}
                      from={sourceDuration ? item.source_start / sourceDuration : 0}
                      to={sourceDuration ? item.source_end / sourceDuration : 1}
                    />
                  </div>
                );
              })}
            </div>
            ) : null}

            {/* Playhead */}
            <div
              ref={playheadRef}
              className="pointer-events-none absolute inset-y-0 left-0 w-[1.5px] bg-coral will-change-transform"
              style={{ transform: "translate3d(0,0,0)" }}
              aria-hidden
            />
          </div>
        </div>
      </div>
    </div>
  );
}
