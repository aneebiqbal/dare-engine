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
  else if (t > seg.end - tr) k = 1 - ease(easing, (t - (seg.end - tr)) / tr);
  else k = 1;
  return 1 + (seg.zoom - 1) * k;
}

export type CameraFrame = { x: number; y: number; zoom: number };

/**
 * Mirror of ``api/app/camera.regions_for_content``: re-express source-normalised
 * focus points in content-frame coordinates. The exporter clamps the focus in
 * *content* space, so the preview must too, or a portrait/square canvas (which
 * crops the source sides) frames a different point than the export.
 */
export function regionsForContent(
  regions: ZoomRegion[],
  srcW: number,
  srcH: number,
  outW: number,
  outH: number,
): ZoomRegion[] {
  if (srcW <= 0 || srcH <= 0 || outW <= 0 || outH <= 0) return regions;
  const scale = Math.max(outW / srcW, outH / srcH);
  const rw = srcW * scale;
  const rh = srcH * scale;
  const ox = (rw - outW) / 2;
  const oy = (rh - outH) / 2;
  return regions.map((r) => {
    const zoom = Math.max(1, Math.min(2.5, r.zoom || 1));
    const margin = 1 / (2 * zoom);
    return {
      ...r,
      focus_x: Math.min(1 - margin, Math.max(margin, (r.focus_x * rw - ox) / outW)),
      focus_y: Math.min(1 - margin, Math.max(margin, (r.focus_y * rh - oy) / outH)),
    };
  });
}

/**
 * One camera frame at media time ``t`` in *content-normalised* coordinates.
 * ``regions`` must already be mapped through :func:`regionsForContent` and
 * ``center`` is the content-mapped source centre the camera eases away from.
 */
export function cameraAt(
  regions: ZoomRegion[],
  t: number,
  duration: number,
  transition = 0.8,
  easing = "ease-in-out-cubic",
  center: { x: number; y: number } = { x: 0.5, y: 0.5 },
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
  let x = center.x;
  let y = center.y;
  if (dom) {
    const tr = Math.max(1e-3, Math.min(transition, (dom.end - dom.start) / 2));
    let k: number;
    if (t < dom.start + tr) k = ease(easing, (t - dom.start) / tr);
    else if (t > dom.end - tr) k = 1 - ease(easing, (t - (dom.end - tr)) / tr);
    else k = 1;
    x = center.x + (dom.focus_x - center.x) * k;
    y = center.y + (dom.focus_y - center.y) * k;
  }
  return { x, y, zoom };
}

/** Position on a cursor track at ``t``: interpolate short gaps, hold long ones. */
export function cursorAt(
  samples: { t: number; x: number; y: number; v?: boolean }[],
  t: number,
): { x: number; y: number; v: boolean } | null {
  if (!samples.length) return null;
  let lo = 0;
  let hi = samples.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (samples[mid].t <= t) lo = mid;
    else hi = mid - 1;
  }
  const a = samples[lo];
  const b = samples[lo + 1];
  if (b && b.t - a.t < 0.1) {
    const k = (t - a.t) / (b.t - a.t);
    return { x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k, v: a.v !== false };
  }
  return { x: a.x, y: a.y, v: a.v !== false };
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
