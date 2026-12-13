/**
 * Browser mirror of ``api/app/studio_core.simple_camera_path``.
 *
 * The preview and the export read the same regions and the same cubic easing,
 * so the canvas cannot silently disagree with the rendered file. Kept in sync
 * with ``Easing.apply`` / ``segment_zoom`` / ``simple_camera_path``.
 */
import type { ZoomRegion } from "./types";

export const EASINGS = [
  "ease-in-out-cubic",
  "ease-in-out-quint",
  "ease-out-cubic",
  "smoother",
  "linear",
] as const;

export function ease(name: string, raw: number): number {
  const t = Math.min(1, Math.max(0, raw));
  switch (name) {
    case "linear":
      return t;
    case "ease-in-out-cubic":
      return t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2;
    case "ease-in-out-quint":
      return t < 0.5 ? 16 * t ** 5 : 1 - (-2 * t + 2) ** 5 / 2;
    case "ease-out-cubic":
      return 1 - (1 - t) ** 3;
    case "smoother":
      return t * t * t * (t * (t * 6 - 15) + 10);
    default:
      return t;
  }
}

export function segmentZoom(seg: ZoomRegion, t: number, transition: number, easing: string): number {
  if (seg.end <= seg.start || seg.zoom <= 1) return 1;
  if (t <= seg.start || t >= seg.end) return 1;
  const tr = Math.max(1e-3, Math.min(transition, (seg.end - seg.start) / 2));
  let k: number;
  if (t < seg.start + tr) k = ease(easing, (t - seg.start) / tr);
  else if (t > seg.end - tr) k = ease(easing, (seg.end - t) / tr);
  else k = 1;
  return 1 + (seg.zoom - 1) * k;
}

export type CameraFrame = { x: number; y: number; zoom: number };

/** One camera frame at media time ``t`` (Glide ``simple_camera_path``). */
export function cameraAt(
  regions: ZoomRegion[],
  t: number,
  duration: number,
  transition = 0.8,
  easing = "ease-in-out-cubic",
): CameraFrame {
  let zoom = 1;
  let dom: ZoomRegion | null = null;
  for (const seg of regions) {
    if (seg.start > duration || seg.end > duration + 1e-6) continue;
    const z = segmentZoom(seg, t, transition, easing);
    if (z > zoom + 1e-12) {
      zoom = z;
      dom = seg;
    }
  }
  let x = 0.5;
  let y = 0.5;
  if (dom) {
    // Clamp the *focus* to what the magnification can actually frame, exactly
    // as the exporter does. Clamping the eased centre instead would make the
    // preview and export follow different paths during a transition.
    const margin = 1 / (2 * Math.max(1, dom.zoom));
    const target = {
      x: Math.min(1 - margin, Math.max(margin, dom.focus_x)),
      y: Math.min(1 - margin, Math.max(margin, dom.focus_y)),
    };
    const tr = Math.max(1e-3, Math.min(transition, (dom.end - dom.start) / 2));
    let k: number;
    if (t < dom.start + tr) k = ease(easing, (t - dom.start) / tr);
    else if (t > dom.end - tr) k = ease(easing, (dom.end - t) / tr);
    else k = 1;
    x = 0.5 + (target.x - 0.5) * k;
    y = 0.5 + (target.y - 0.5) * k;
  }
  // Keep the magnified window inside the frame (the API clamps the focus too).
  const half = 0.5 / Math.max(1, zoom);
  x = Math.min(1 - half, Math.max(half, x));
  y = Math.min(1 - half, Math.max(half, y));
  return { x, y, zoom };
}

/** Cumulative timeline windows; the renderer concatenates clips in order. */
export function timelineWindows(items: { source_start: number; source_end: number; speed: number }[]) {
  let cursor = 0;
  return items.map((item, i) => {
    const length = (item.source_end - item.source_start) / (item.speed || 1);
    const start = cursor;
    cursor += length;
    return { index: i + 1, start, end: cursor, length, sourceStart: item.source_start };
  });
}

export function activeWindow(windows: { index: number; start: number; end: number }[], t: number) {
  for (const w of windows) if (t >= w.start && t < w.end) return w;
  return windows[windows.length - 1] ?? null;
}
