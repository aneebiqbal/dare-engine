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
import { cameraAt, timelineWindows, type CameraFrame } from "./camera-math";
import type { EditorItem, EditorPlan, Selection, StyleBlock, ZoomRegion } from "./types";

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
  onPlayingChange?: (playing: boolean) => void;
  /** Aspect used when the plan has no style: the recording's own frame. */
  fallbackAspect?: number;
  compareUrl?: string | null;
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

    // Camera + crop.
    const cam: CameraFrame = cameraEnabled
      ? cameraAt(regions, t, duration, transition, easing)
      : { x: 0.5, y: 0.5, zoom: 1 };
    const nat = natural.current.get(activeRef.current) ?? { w: 16, h: 9 };
    const scale = Math.max(contentW / nat.w, contentH / nat.h) || 1;
    const rw = nat.w * scale;
    const rh = nat.h * scale;
    const ox = (contentW - rw) / 2;
    const oy = (contentH - rh) / 2;
    // The region focus is recorded in source coordinates; the content frame is
    // a cover crop of the source, so map it through the same crop the renderer
    // uses or an off-centre zoom lands on a different pixel than the export.
    const margin = 1 / (2 * cam.zoom);
    const cx = Math.min(1 - margin, Math.max(margin, (cam.x * rw - ox) / contentW));
    const cy = Math.min(1 - margin, Math.max(margin, (cam.y * rh - oy) / contentH));
    const frameEl = frameRef.current;
    if (frameEl) {
      const tx = contentW / 2 - cx * contentW * cam.zoom;
      const ty = contentH / 2 - cy * contentH * cam.zoom;
      frameEl.style.width = `${rw}px`;
      frameEl.style.height = `${rh}px`;
      frameEl.style.transform = `translate3d(${tx}px, ${ty}px, 0) scale(${cam.zoom})`;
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
      onTick, applyMediaProps, muted, props.onPlayingChange, videoAt, allVideos]);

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
