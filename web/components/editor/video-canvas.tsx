"use client";

import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
} from "react";
import { Icon } from "@/components/icons";
import type { CursorTelemetry } from "@/lib/execution-api";
import { cameraAt, cursorAt, regionsForContent, timelineWindows, type CameraFrame } from "./camera-math";
import { GraphicsLayer } from "./graphics-layer";
import type { EditorItem, EditorPlan, Selection, StyleBlock, ZoomRegion } from "./types";

const CURSOR_ARROW = "14,4 14,74 30,60 42,88 56,79 44,54 68,54";
const CURSOR_HOTSPOT = { x: 0.14, y: 0.04 };

export type PlayerHandle = {
  play: () => void;
  pause: () => void;
  toggle: () => void;
  seek: (t: number) => void;
  time: () => number;
  duration: () => number;
  playing: () => boolean;
  setRate: (r: number) => void;
};

type Props = {
  plan: EditorPlan;
  sourceUrl: (item: EditorItem) => string | null;
  selection: Selection;
  onSelect: (sel: Selection) => void;
  onFocusTransient: (id: string, x: number, y: number) => void;
  onFocusCommit: (id: string, x: number, y: number) => void;
  captionsOn: boolean;
  volume: number;
  muted: boolean;
  onVolume: (v: number) => void;
  onToggleMute: () => void;
  onTick: (t: number) => void;
  /** Playhead (seconds), already throttled by the workspace. */
  time?: number;
  onPlayingChange?: (playing: boolean) => void;
  /** Aspect used when the plan has no style: the recording's own frame. */
  fallbackAspect?: number;
  compareUrl?: string | null;
  /** Recording-scoped pointer telemetry for the cursor overlay. */
  cursorTelemetry?: CursorTelemetry | null;
  /** Live webcam reposition while dragging; committed on release. */
  onWebcamMove?: (x: number, y: number) => void;
  onWebcamCommit?: (x: number, y: number) => void;
};

type Size = { w: number; h: number };

function canvasAspect(style: StyleBlock, fallback: number): number {
  // An unstyled plan keeps the source aspect in both preview and export.
  if (!style) return fallback || 16 / 9;
  const aspect = style.aspect ?? "9:16";
  if (aspect === "auto") return fallback || 16 / 9;
  const [w, h] = aspect.split(":").map(Number);
  return w && h ? w / h : fallback || 16 / 9;
}

function backgroundCss(style: StyleBlock): string | null {
  const bg = style?.background;
  if (!bg) return null;
  if (bg.kind === "solid") return bg.color;
  if (bg.kind === "gradient") {
    const stops = [...bg.stops]
      .sort((a, b) => a.at - b.at)
      .map((s) => `${s.color} ${Math.round(s.at * 100)}%`)
      .join(", ");
    return `linear-gradient(${bg.angle}deg, ${stops})`;
  }
  return null;
}

export const VideoCanvas = forwardRef<PlayerHandle, Props>(function VideoCanvas(props, ref) {
  const { plan, sourceUrl, selection, onSelect, captionsOn, volume, muted, onTick, compareUrl } = props;
  const time = props.time ?? 0;
  const { onVolume } = props;
  const outerRef = useRef<HTMLDivElement>(null);
  const contentRef = useRef<HTMLDivElement>(null);
  const frameRef = useRef<HTMLDivElement>(null);
  const blurRef = useRef<HTMLVideoElement>(null);
  const compareRef = useRef<HTMLVideoElement>(null);
  const compareBoxRef = useRef<HTMLDivElement>(null);
  const natural = useRef(new Map<number, { w: number; h: number }>());
  const activeRef = useRef(0);
  const playingRef = useRef(false);
  const rafRef = useRef(0);
  const lastTick = useRef(-1);
  const [playing, setPlaying] = useState(false);
  const [size, setSize] = useState<Size>({ w: 0, h: 0 });
  const [rate, setRateState] = useState(1);
  const [compareSplit, setCompareSplit] = useState(0.5);
  const [draggingFocus, setDraggingFocus] = useState<string | null>(null);
  const cursorRef = useRef<HTMLDivElement>(null);
  const cursorRingRef = useRef<HTMLDivElement>(null);
  const smoothRef = useRef({ x: 0, y: 0, t: -1 });
  const webcamRef = useRef<HTMLVideoElement>(null);
  const [webcamAspect, setWebcamAspect] = useState(1);
  const dragWebcam = useRef(false);

  const items = plan.items;
  const windows = useMemo(() => timelineWindows(items), [items]);
  // The timeline length is the sum of played clip lengths, computed from the
  // items themselves so a sped or reordered plan can never disagree with it.
  const duration = windows.length ? windows[windows.length - 1].end : plan.planned_duration_seconds || 0;

  const regions = plan.camera?.regions ?? [];
  const transition = plan.camera?.transition ?? 0.8;
  const easing = plan.camera?.easing ?? "ease-in-out-cubic";
  const cameraEnabled = plan.camera?.enabled !== false;
  const style = plan.style ?? null;
  const cursorBlock = plan.cursor ?? null;
  const webcamBlock = plan.webcam ?? null;
  const padding = style?.padding ?? 0.08;
  const fallbackAspect = props.fallbackAspect ?? 16 / 9;
  const aspect = canvasAspect(style, fallbackAspect);

  // Measure the workspace we are given; the canvas keeps its aspect and the
  // composition maths uses real pixels.
  useEffect(() => {
    const el = outerRef.current;
    if (!el) return;
    const measure = () => {
      const rect = el.getBoundingClientRect();
      setSize({ w: Math.max(0, rect.width), h: Math.max(0, rect.height) });
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const canvas = useMemo(() => {
    const { w, h } = size;
    if (!w || !h) return { cw: 0, ch: 0, x: 0, y: 0 };
    let cw: number;
    let ch: number;
    if (w / h > aspect) {
      ch = h;
      cw = h * aspect;
    } else {
      cw = w;
      ch = w / aspect;
    }
    return { cw, ch, x: (w - cw) / 2, y: (h - ch) / 2 };
  }, [size, aspect]);

  const padPx = padding * Math.min(canvas.cw, canvas.ch);
  const contentW = Math.max(2, canvas.cw - 2 * padPx);
  const contentH = Math.max(2, canvas.ch - 2 * padPx);
  const radius = (style?.cornerRadius ?? 14) * (Math.min(contentW, contentH) / 1080 || 1);
  const webcamW = contentW * (webcamBlock?.size ?? 0.22);
  const webcamH = webcamW / (webcamAspect || 1);
  const webcamCx = Math.min(
    Math.max((webcamBlock?.x ?? 0.82) * contentW, webcamW / 2),
    Math.max(webcamW / 2, contentW - webcamW / 2),
  );
  const webcamCy = Math.min(
    Math.max((webcamBlock?.y ?? 0.82) * contentH, webcamH / 2),
    Math.max(webcamH / 2, contentH - webcamH / 2),
  );

  useEffect(() => {
    if (activeRef.current > items.length - 1) activeRef.current = Math.max(0, items.length - 1);
  }, [items.length]);

  const activeIndex = Math.min(activeRef.current, Math.max(0, items.length - 1));
  const activeItem = items[activeIndex];

  // The clip videos are looked up by their stable data-clip index. Inline ref
  // callbacks would detach and re-attach on every render (10–30 Hz here).
  const videoAt = useCallback(
    (i: number) =>
      outerRef.current?.querySelector<HTMLVideoElement>(`video[data-clip="${i}"]`) ?? null,
    [],
  );
  const allVideos = useCallback(
    () => Array.from(outerRef.current?.querySelectorAll<HTMLVideoElement>("video[data-clip]") ?? []),
    [],
  );

  const currentTime = useCallback(() => {
    const v = videoAt(activeRef.current);
    const item = items[activeRef.current];
    const win = windows[activeRef.current];
    if (!v || !item || !win) return 0;
    const t = win.start + (v.currentTime - item.source_start) * (item.speed || 1);
    return Math.max(0, Math.min(duration, t));
  }, [items, windows, duration, videoAt]);

  // A reordered or trimmed plan may start at a non-zero source time. Park each
  // clip at its own source start so the paused frame and the clock are valid
  // from the first render instead of showing a negative playhead.
  useEffect(() => {
    items.forEach((item, i) => {
      const el = videoAt(i);
      if (el && Math.abs(el.currentTime - item.source_start) > 0.05) {
        el.currentTime = item.source_start;
      }
    });
  }, [items, videoAt]);

  const applyMediaProps = useCallback(
    (el: HTMLVideoElement, index: number) => {
      el.playbackRate = rate;
      el.volume = volume;
      el.muted = muted;
      if (index !== activeRef.current) el.pause();
    },
    [rate, volume, muted],
  );

  // The render loop: map media time to the timeline, move the camera, swap clips.
  const frame = useCallback(() => {
    rafRef.current = requestAnimationFrame(frame);
    const v = videoAt(activeRef.current);
    if (!v) return;
    const item = items[activeRef.current];
    const win = windows[activeRef.current];
    if (!item || !win) return;
    let t = win.start + (v.currentTime - item.source_start) * (item.speed || 1);

    // A clip ends at its own window, not at the timeline's end: sources may be
    // reordered or start at a non-zero time, so compare against ``win.end``.
    if (v.ended || t >= win.end - 0.02) {
      if (activeRef.current < items.length - 1) {
        const next = activeRef.current + 1;
        const nv = videoAt(next);
        const nItem = items[next];
        if (nv && nItem) {
          v.pause();
          activeRef.current = next;
          nv.currentTime = nItem.source_start;
          applyMediaProps(nv, next);
          void nv.play().catch(() => {});
          t = windows[next].start;
        }
      } else if (t >= duration - 0.02 || v.ended) {
        setPlaying(false);
        props.onPlayingChange?.(false);
        t = duration;
      }
    }

    if (Math.abs(t - lastTick.current) > 1 / 30) {
      lastTick.current = t;
      onTick(t);
    }

    // Camera + crop. The camera is evaluated in *content* coordinates, the same
    // space the exporter clamps and eases in, so a portrait or square canvas
    // frames the same point in both.
    const nat = natural.current.get(activeRef.current) ?? { w: 16, h: 9 };
    const scale = Math.max(contentW / nat.w, contentH / nat.h) || 1;
    const rw = nat.w * scale;
    const rh = nat.h * scale;
    // The content box shows the *centred* cover crop, exactly as the exporter's
    // force_original_aspect_ratio=increase + crop does. The element is offset by
    // half the overflow and the transform origin is its top-left, so the
    // translate is the exact crop window and the content-mapped focus lands on
    // the content centre.
    const ox = (rw - contentW) / 2;
    const oy = (rh - contentH) / 2;
    const cam: CameraFrame = cameraEnabled
      ? cameraAt(
          regionsForContent(regions, nat.w, nat.h, contentW, contentH),
          t,
          duration,
          transition,
          easing,
          { x: 0.5, y: 0.5 },
        )
      : { x: 0.5, y: 0.5, zoom: 1 };
    const frameEl = frameRef.current;
    if (frameEl) {
      const tx = contentW / 2 + ox - (ox + cam.x * contentW) * cam.zoom;
      const ty = contentH / 2 + oy - (oy + cam.y * contentH) * cam.zoom;
      frameEl.style.left = `${-ox}px`;
      frameEl.style.top = `${-oy}px`;
      frameEl.style.width = `${rw}px`;
      frameEl.style.height = `${rh}px`;
      frameEl.style.transformOrigin = "0 0";
      frameEl.style.transform = `translate3d(${tx}px, ${ty}px, 0) scale(${cam.zoom})`;
    }

    // Cursor overlay: the same camera rectangle places the pointer, so the
    // preview and the export put it on the same pixel. A pointer outside the
    // crop is hidden, never clamped to the edge.
    const cursorEl = cursorRef.current;
    const ringEl = cursorRingRef.current;
    const tele = props.cursorTelemetry;
    if (cursorEl && ringEl) {
      const pos = cursorBlock?.visible && !cursorBlock.baked_in && tele
        ? cursorAt(tele.samples ?? [], t)
        : null;
      if (pos && pos.v !== false) {
        if (Math.abs(t - smoothRef.current.t) > 0.25) {
          smoothRef.current = { x: pos.x, y: pos.y, t };
        } else {
          const tau = Math.max(1e-3, (cursorBlock?.smoothing ?? 0.45) * 0.25);
          const k = 1 - Math.exp(-Math.max(0, t - smoothRef.current.t) / tau);
          smoothRef.current = {
            x: smoothRef.current.x + (pos.x - smoothRef.current.x) * k,
            y: smoothRef.current.y + (pos.y - smoothRef.current.y) * k,
            t,
          };
        }
        const wx0 = (rw - contentW) / 2 / rw;
        const wx1 = (rw + contentW) / 2 / rw;
        const wy0 = (rh - contentH) / 2 / rh;
        const wy1 = (rh + contentH) / 2 / rh;
        const srcX = wx0 + cam.x * (wx1 - wx0);
        const srcY = wy0 + cam.y * (wy1 - wy0);
        const u = 0.5 + (smoothRef.current.x - srcX) * cam.zoom / (wx1 - wx0);
        const v = 0.5 + (smoothRef.current.y - srcY) * cam.zoom / (wy1 - wy0);
        const px = u * contentW - (contentH * 0.035 * (cursorBlock?.size ?? 1)) * CURSOR_HOTSPOT.x;
        const py = v * contentH - (contentH * 0.035 * (cursorBlock?.size ?? 1)) * CURSOR_HOTSPOT.y;
        cursorEl.style.display = u >= 0 && u <= 1 && v >= 0 && v <= 1 ? "block" : "none";
        cursorEl.style.width = `${contentH * 0.035 * (cursorBlock?.size ?? 1)}px`;
        cursorEl.style.height = `${contentH * 0.035 * (cursorBlock?.size ?? 1)}px`;
        cursorEl.style.transform = `translate3d(${px}px, ${py}px, 0)`;
        const rippleS = (cursorBlock?.ripple_ms ?? 450) / 1000;
        const click = (tele?.clicks ?? []).find((c) => t >= c.t && t - c.t <= rippleS);
        if (click && cursorBlock?.click_ripple) {
          const kk = Math.min(1, (t - click.t) / rippleS);
          const cu = 0.5 + (click.x - srcX) * cam.zoom / (wx1 - wx0);
          const cv = 0.5 + (click.y - srcY) * cam.zoom / (wy1 - wy0);
          const base = contentH * 0.035 * (cursorBlock?.size ?? 1);
          const dim = base * (0.5 + 1.6 * kk);
          ringEl.style.display = "block";
          ringEl.style.width = `${dim}px`;
          ringEl.style.height = `${dim}px`;
          ringEl.style.transform = `translate3d(${cu * contentW - dim / 2}px, ${cv * contentH - dim / 2}px, 0)`;
          ringEl.style.opacity = `${1 - kk}`;
        } else {
          ringEl.style.display = "none";
        }
      } else {
        cursorEl.style.display = "none";
        ringEl.style.display = "none";
      }
    }

    // Webcam overlay: real playback synchronised to the canonical timeline
    // clock. Unavailable ranges are hidden, never frozen or stretched.
    const webcamEl = webcamRef.current;
    const webcamBlock = plan.webcam ?? null;
    if (webcamEl && webcamBlock?.visible && webcamBlock.recording_id) {
      const ws = Number(webcamBlock.source_start ?? 0);
      const we = Number(webcamBlock.source_end ?? 0);
      const ts = Number(webcamBlock.timeline_start ?? 0);
      const off = Number(webcamBlock.offset ?? 0);
      const active = t >= ts && t <= ts + Math.max(0, we - ws);
      if (active) {
        const wt = ws + off + (t - ts);
        if (Math.abs(webcamEl.currentTime - wt) > 0.12) webcamEl.currentTime = wt;
        if (playingRef.current && webcamEl.paused) void webcamEl.play().catch(() => {});
        else if (!playingRef.current && !webcamEl.paused) webcamEl.pause();
        webcamEl.style.display = "block";
      } else {
        webcamEl.style.display = "none";
        if (!webcamEl.paused) webcamEl.pause();
      }
    } else if (webcamEl) {
      webcamEl.style.display = "none";
    }

    // Blurred-source background follows the same clock.
    const blur = blurRef.current;
    if (blur && Math.abs(blur.currentTime - v.currentTime) > 0.4) {
      blur.currentTime = v.currentTime;
    }
    const cmp = compareRef.current;
    if (cmp && Math.abs(cmp.currentTime - t) > 0.3) cmp.currentTime = t;

    // Show the active clip only (by its data-clip index, so a missing source
    // cannot shift the mapping).
    allVideos().forEach((el) => {
      const i = Number(el.dataset.clip);
      const show = i === activeRef.current;
      if ((el.style.display !== "none") !== show) el.style.display = show ? "block" : "none";
    });
  }, [items, windows, duration, cameraEnabled, regions, transition, easing, contentW, contentH,
      onTick, applyMediaProps, muted, props.onPlayingChange, props.cursorTelemetry,
      cursorBlock, plan.webcam, videoAt, allVideos]);

  useEffect(() => {
    rafRef.current = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(rafRef.current);
  }, [frame]);

  const seek = useCallback(
    (t: number) => {
      const clamped = Math.max(0, Math.min(duration, t));
      let idx = windows.findIndex((w) => clamped >= w.start && clamped < w.end);
      if (idx < 0) idx = windows.length - 1;
      const item = items[idx];
      const el = videoAt(idx);
      if (!item || !el || !windows[idx]) return;
      activeRef.current = idx;
      el.currentTime = item.source_start + (clamped - windows[idx].start) / (item.speed || 1);
      if (playing) {
        void el.play().catch(() => {});
      } else {
        // A paused seek into an unbuffered region otherwise leaves a black
        // frame: play for a beat to force the decoder to present it, then pause.
        el.play().then(() => {
          window.setTimeout(() => {
            if (!playingRef.current) el.pause();
          }, 180);
        }).catch(() => {});
      }
      lastTick.current = clamped;
      onTick(clamped);
    },
    [duration, windows, items, playing, onTick, videoAt],
  );

  const play = useCallback(() => {
    const el = videoAt(activeRef.current);
    if (!el) return;
    // Reflect the real transport: autoplay can be refused, and the UI must not
    // claim it is playing when the media never started.
    const pending = el.play();
    if (pending) {
      pending.then(() => {
        playingRef.current = true;
        setPlaying(true);
        props.onPlayingChange?.(true);
      }).catch(() => {
        playingRef.current = false;
        setPlaying(false);
        props.onPlayingChange?.(false);
      });
    }
  }, [props.onPlayingChange, videoAt]);

  const pause = useCallback(() => {
    playingRef.current = false;
    allVideos().forEach((el) => el.pause());
    setPlaying(false);
    props.onPlayingChange?.(false);
  }, [props.onPlayingChange, allVideos]);

  useImperativeHandle(
    ref,
    () => ({
      play,
      pause,
      toggle: () => (playing ? pause() : play()),
      seek,
      time: currentTime,
      duration: () => duration,
      playing: () => playing,
      setRate: (r: number) => {
        setRateState(r);
        allVideos().forEach((el) => (el.playbackRate = r));
      },
    }),
    [play, pause, playing, seek, currentTime, duration, allVideos],
  );

  useEffect(() => {
    allVideos().forEach((el) => applyMediaProps(el, Number(el.dataset.clip)));
  }, [applyMediaProps, allVideos]);

  const selectedRegion: ZoomRegion | null =
    selection?.kind === "zoom" ? regions.find((r) => r.id === selection.id) ?? null : null;

  const activeCaption =
    captionsOn && activeItem?.caption ? activeItem.caption : null;

  const onFocusPointerDown = (e: React.PointerEvent) => {
    if (!selectedRegion) return;
    e.preventDefault();
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
    setDraggingFocus(selectedRegion.id);
  };
  const onFocusPointerMove = (e: React.PointerEvent) => {
    if (!draggingFocus || !contentRef.current) return;
    const rect = contentRef.current.getBoundingClientRect();
    const x = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    const y = Math.min(1, Math.max(0, (e.clientY - rect.top) / rect.height));
    props.onFocusTransient(draggingFocus, x, y);
  };
  const onFocusPointerUp = () => {
    if (!draggingFocus) return;
    const region = (plan.camera?.regions ?? []).find((r) => r.id === draggingFocus);
    setDraggingFocus(null);
    if (region) props.onFocusCommit(region.id, region.focus_x, region.focus_y);
  };

  if (!items.length) {
    return (
      <div className="flex h-full w-full items-center justify-center bg-surface-2 p-8 text-center text-sm text-muted">
        This plan has no clips. Import or record a demonstration first.
      </div>
    );
  }

  return (
    <div ref={outerRef} data-testid="preview-canvas" className="relative h-full w-full overflow-hidden bg-black">
      {/* Background treatment (solid / gradient). Image backgrounds need an
          API-served key; the inspector says so instead of guessing. */}
      <div
        className="absolute inset-0"
        style={{ background: backgroundCss(style) ?? "#151515" }}
        aria-hidden
      />
      {style?.backgroundBlur ? (
        <video
          ref={blurRef}
          className="absolute inset-0 h-full w-full object-cover opacity-70"
          style={{ filter: "blur(28px) saturate(1.1)" }}
          src={sourceUrl(activeItem) ?? undefined}
          muted
          playsInline
          aria-hidden
        />
      ) : null}

      <div
        className="absolute"
        style={{
          left: canvas.x,
          top: canvas.y,
          width: canvas.cw,
          height: canvas.ch,
        }}
      >
        <div
          ref={contentRef}
          className="absolute overflow-hidden bg-black"
          style={{
            left: padPx,
            top: padPx,
            width: contentW,
            height: contentH,
            borderRadius: radius,
            touchAction: "none",
          }}
          onPointerDown={selectedRegion ? onFocusPointerDown : undefined}
          onPointerMove={selectedRegion ? onFocusPointerMove : undefined}
          onPointerUp={selectedRegion ? onFocusPointerUp : undefined}
          role="img"
          aria-label="Composed video preview"
        >
          <div ref={frameRef} data-testid="camera-frame" className="absolute left-0 top-0 will-change-transform">
            {items.map((item, i) => {
              const url = sourceUrl(item);
              if (!url) return null;
              return (
                <video
                  key={`${item.index}-${url}`}
                  data-clip={i}
                  className="absolute left-0 top-0 h-full w-full object-fill"
                  style={{ display: i === activeIndex ? "block" : "none" }}
                  src={url}
                  playsInline
                  preload="auto"
                  onLoadedMetadata={(e) => {
                    const v = e.currentTarget;
                    natural.current.set(i, { w: v.videoWidth || 16, h: v.videoHeight || 9 });
                  }}
                />
              );
            })}
          </div>

          <div
            ref={cursorRef}
            data-testid="cursor-overlay"
            className="pointer-events-none absolute left-0 top-0"
            style={{ display: "none" }}
            aria-hidden
          >
            <svg viewBox="0 0 100 100" width="100%" height="100%" style={{ overflow: "visible" }}>
              <polygon
                points={CURSOR_ARROW}
                fill={cursorBlock?.style === "minimal"
                  ? "#141416"
                  : cursorBlock?.style === "high-contrast" ? "#101012" : "#ffffff"}
                stroke={cursorBlock?.style === "high-contrast" ? "#ffffff" : "#141416"}
                strokeWidth={cursorBlock?.style === "minimal" ? 9 : 7}
                strokeLinejoin="round"
              />
            </svg>
          </div>
          <div
            ref={cursorRingRef}
            data-testid="cursor-ripple"
            className="pointer-events-none absolute left-0 top-0 rounded-full border-2 border-white"
            style={{ display: "none" }}
            aria-hidden
          />

          {webcamBlock?.visible && webcamBlock.recording_id ? (
            <video
              ref={webcamRef}
              data-testid="webcam-overlay"
              src={`/api/execution/recordings/${webcamBlock.recording_id}/file`}
              muted
              playsInline
              preload="auto"
              onLoadedMetadata={(e) => {
                const v = e.currentTarget;
                if (v.videoWidth && v.videoHeight) {
                  setWebcamAspect(v.videoWidth / v.videoHeight);
                }
              }}
              onPointerDown={(e) => {
                e.preventDefault();
                (e.target as HTMLElement).setPointerCapture(e.pointerId);
                dragWebcam.current = true;
              }}
              onPointerMove={(e) => {
                if (!dragWebcam.current || !contentRef.current) return;
                const r = contentRef.current.getBoundingClientRect();
                props.onWebcamMove?.(
                  Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)),
                  Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)),
                );
              }}
              onPointerUp={(e) => {
                if (!dragWebcam.current) return;
                dragWebcam.current = false;
                const r = contentRef.current?.getBoundingClientRect();
                if (r) {
                  props.onWebcamCommit?.(
                    Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)),
                    Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)),
                  );
                }
              }}
              className="absolute touch-none"
              style={{
                display: "none",
                left: `${webcamCx - webcamW / 2}px`,
                top: `${webcamCy - webcamH / 2}px`,
                width: `${webcamW}px`,
                height: `${webcamH}px`,
                objectFit: "cover",
                borderRadius: webcamBlock.shape === "circle" ? "50%" : "12%",
                overflow: "hidden",
                transform: `scaleX(${webcamBlock.mirror === false ? 1 : -1}) scale(${webcamBlock.crop ?? 1})`,
                boxShadow: "0 10px 34px rgba(0,0,0,0.5)",
              }}
            />
          ) : null}

          {selection?.kind === "clip" ? (
            <div
              className="pointer-events-none absolute inset-0 ring-2 ring-inset ring-text"
              style={{ borderRadius: radius }}
              aria-hidden
            />
          ) : null}

          {selectedRegion && cameraEnabled ? (
            <div
              className="pointer-events-none absolute border-[1.5px] border-hi"
              style={{
                left: `${(1 - 1 / selectedRegion.zoom) * 50}%`,
                top: `${(1 - 1 / selectedRegion.zoom) * 50}%`,
                width: `${(1 / selectedRegion.zoom) * 100}%`,
                height: `${(1 / selectedRegion.zoom) * 100}%`,
                borderRadius: Math.max(4, radius * 0.5),
              }}
              aria-hidden
            />
          ) : null}
        </div>
      </div>

      {/* Motion graphics: the same normalised coordinates, windows and timing
          the exporter renders, drawn on the canvas under the captions. */}
      {plan.graphics?.items?.length ? (
        <div className="absolute" style={{ left: canvas.x, top: canvas.y, width: canvas.cw, height: canvas.ch }}>
          <GraphicsLayer items={plan.graphics.items} time={time} width={canvas.cw} height={canvas.ch} />
        </div>
      ) : null}

      {/* The exporter burns captions onto the full canvas after styling, so the
          preview draws them on the canvas too — one shared placement. */}
      {activeCaption ? (
        <div
          className="pointer-events-none absolute flex justify-center"
          style={{ left: canvas.x, width: canvas.cw, top: canvas.y + canvas.ch * 0.86 }}
        >
          <span className="max-w-[88%] rounded-md bg-black/75 px-3 py-1.5 text-center text-[clamp(0.7rem,1.6vw,1rem)] font-medium leading-snug text-white">
            {activeCaption}
          </span>
        </div>
      ) : null}

      {compareUrl ? (
        <div
          ref={compareBoxRef}
          className="absolute inset-y-0 overflow-hidden"
          style={{ left: 0, width: `${compareSplit * 100}%` }}
          aria-hidden
        >
          <video
            ref={compareRef}
            className="absolute inset-0 h-full w-full object-contain bg-black"
            src={compareUrl}
            playsInline
            muted
          />
          <span className="absolute left-3 top-10 rounded-full bg-black/70 px-2.5 py-1 font-mono text-[0.66rem] uppercase tracking-[0.1em] text-white">
            Preview
          </span>
        </div>
      ) : null}
      {compareUrl ? (
        <>
          <div
            className="absolute inset-y-0 w-[2px] cursor-ew-resize bg-hi"
            style={{ left: `${compareSplit * 100}%` }}
            onPointerDown={(e) => {
              (e.target as HTMLElement).setPointerCapture(e.pointerId);
              const move = (ev: PointerEvent) => {
                const rect = outerRef.current?.getBoundingClientRect();
                if (rect) setCompareSplit(Math.min(0.95, Math.max(0.05, (ev.clientX - rect.left) / rect.width)));
              };
              const up = () => {
                window.removeEventListener("pointermove", move);
                window.removeEventListener("pointerup", up);
              };
              window.addEventListener("pointermove", move);
              window.addEventListener("pointerup", up);
            }}
          />
          <span className="absolute right-3 top-3 rounded-full bg-black/70 px-2.5 py-1 font-mono text-[0.66rem] uppercase tracking-[0.1em] text-white">
            Export
          </span>
        </>
      ) : null}

      {!playing ? (
        <button
          type="button"
          onClick={play}
          aria-label="Play preview"
          className="absolute left-1/2 top-1/2 flex h-16 w-16 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border-[1.5px] border-text bg-surface text-text transition-transform hover:scale-105 active:scale-95"
        >
          <Icon name="play" size={22} />
        </button>
      ) : null}

      <div className="absolute bottom-3 right-3 flex items-center gap-2">
        <label className="flex items-center gap-2 rounded-full bg-black/60 px-3 py-1.5 text-xs text-white">
          <span className="font-mono text-[0.66rem] uppercase tracking-[0.1em]">Vol</span>
          <input
            type="range"
            min={0}
            max={1}
            step={0.01}
            value={volume}
            onChange={(e) => onVolume(Number(e.target.value))}
            aria-label="Preview volume"
            className="h-1 w-20 accent-[#D4FF45]"
          />
        </label>
        <button
          type="button"
          onClick={props.onToggleMute}
          aria-label={muted ? "Unmute preview" : "Mute preview"}
          className={`flex h-8 w-8 items-center justify-center rounded-full bg-black/60 hover:bg-black/80 ${
            muted ? "text-white/50" : "text-white"
          }`}
        >
          <Icon name="volume" size={15} />
        </button>
      </div>
    </div>
  );
});
