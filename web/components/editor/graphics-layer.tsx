"use client";

import type { CSSProperties } from "react";
import type { Graphic } from "./types";

/** The preview mirrors the exporter's overlay geometry.
 *
 * The export renders text with FFmpeg/libass and rectangles with drawbox, both
 * on the styled canvas. This layer uses the same normalised coordinates, the
 * same timeline windows and the same animation timing, so what the creator
 * scrubs is what the draft renders.
 */

const LATIN = '"Avenir Next", "Helvetica Neue", Arial, sans-serif';
const RTL = '"Noto Naskh Arabic", "Geeza Pro", "Helvetica Neue", serif';

const RTL_RE = /[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]/;

function alignTransform(x: number, y: number): string {
  const col = x < 0.33 ? 0 : x > 0.67 ? 2 : 1;
  const row = y < 0.33 ? 0 : y > 0.67 ? 2 : 1;
  // numpad 7 8 9 / 4 5 6 / 1 2 3 → translate percentages
  const map = [
    ["0%", "0%"],
    ["-50%", "0%"],
    ["-100%", "0%"],
    ["0%", "-50%"],
    ["-50%", "-50%"],
    ["-100%", "-50%"],
    ["0%", "-100%"],
    ["-50%", "-100%"],
    ["-100%", "-100%"],
  ];
  return `translate(${map[row * 3 + col][0]}, ${map[row * 3 + col][1]})`;
}

function alignment(x: number, y: number): 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 {
  const col = x < 0.33 ? 1 : x > 0.67 ? 3 : 2;
  const row = y < 0.33 ? 7 : y > 0.67 ? 9 : 8;
  return ({ 7: { 1: 7, 2: 8, 3: 9 }, 8: { 1: 4, 2: 5, 3: 6 }, 9: { 1: 1, 2: 2, 3: 3 } } as const)[row][col];
}

function textStyle(g: Graphic, height: number): CSSProperties {
  const size = (g.font_size ?? 0.05) * height;
  const rtl = RTL_RE.test(g.text ?? g.title ?? "");
  return {
    fontFamily: rtl ? RTL : LATIN,
    fontSize: `${size}px`,
    lineHeight: 1.12,
    color: g.color ?? "#FFFFFF",
    fontWeight: g.bold === false ? 500 : 800,
    letterSpacing: "0.01em",
    textAlign: alignment(g.x, g.y) % 3 === 1 ? "left" : alignment(g.x, g.y) % 3 === 0 ? "right" : "center",
    textShadow: "0 2px 12px rgba(0,0,0,0.55)",
    WebkitTextStroke: "1px rgba(0,0,0,0.30)",
    whiteSpace: "pre-line",
  };
}

function animationStyle(g: Graphic, t: number): CSSProperties {
  const fi = g.fade_in ?? 0.3;
  const fo = g.fade_out ?? 0.3;
  const inP = fi > 0 ? Math.min(1, Math.max(0, (t - g.start) / fi)) : 1;
  const outP = fo > 0 ? Math.min(1, Math.max(0, (g.end - t) / fo)) : 1;
  const opacity = Math.min(inP, outP);
  let transform = "";
  if (g.animation === "rise") {
    const dy = (1 - inP) * 0.06 * 1080;
    transform = `translateY(${dy}px)`;
  } else if (g.animation === "pop") {
    const p = Math.min(1, Math.max(0, (t - g.start) / 0.22));
    const scale = p < 1 ? 1.18 - 0.18 * p : 1;
    transform = `scale(${scale})`;
  }
  return { opacity, transform };
}

function timerText(g: Graphic, t: number): string {
  const elapsed = Math.max(0, t - (g.since ?? 0));
  if (g.format === "ss") return `${elapsed.toFixed(1)}s`;
  const total = Math.floor(elapsed);
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

function counterText(g: Graphic, t: number): string {
  const span = Math.max(1e-6, g.end - g.start);
  const p = Math.min(1, Math.max(0, (t - g.start) / span));
  const from = g.from ?? 0;
  const to = g.to ?? 100;
  const value = from + (to - from) * p;
  const body = Number.isInteger(from) && Number.isInteger(to) ? String(Math.round(value)) : value.toFixed(1);
  return `${g.prefix ?? ""}${body}${g.suffix ?? ""}`;
}

export function GraphicsLayer({
  items, time, width, height,
}: {
  items: Graphic[];
  time: number;
  width: number;
  height: number;
}) {
  const active = items.filter((g) => g.visible !== false && time >= g.start && time <= g.end);
  if (!width || !height || !active.length) return null;
  return (
    <div className="pointer-events-none absolute overflow-hidden" style={{ width, height }}>
      {active.map((g) => {
        if (g.kind === "highlight") {
          return (
            <div
              key={g.id}
              data-testid={`graphic-${g.kind}`}
              className="absolute"
              style={{
                left: g.x * width,
                top: g.y * height,
                width: (g.width ?? 0.3) * width,
                height: (g.height ?? 0.3) * height,
                transform: "translate(-50%, -50%)",
                border: `${Math.max(1, (g.thickness ?? 0.006) * height)}px solid ${g.color ?? "#D7FF3E"}`,
                borderRadius: 8,
                opacity: animationStyle(g, time).opacity,
              }}
            />
          );
        }
        if (g.kind === "progress") {
          const span = Math.max(1e-6, g.end - g.start);
          const p = Math.min(1, Math.max(0, (time - g.start) / span));
          const w = (g.width ?? 0.84) * width;
          const h = Math.max(2, (g.height ?? 0.008) * height);
          return (
            <div key={g.id} data-testid={`graphic-${g.kind}`}
              className="absolute"
              style={{ left: g.x * width, top: g.y * height, width: w, height: h }}>
              <div className="absolute inset-0" style={{ background: g.track ?? "#3A3A38", opacity: 0.55 }} />
              <div className="absolute inset-y-0 left-0" style={{ width: `${p * 100}%`, background: g.color ?? "#D7FF3E" }} />
            </div>
          );
        }
        const text =
          g.kind === "timer" ? timerText(g, time)
          : g.kind === "counter" ? counterText(g, time)
          : g.kind === "lower_third" ? `${g.title ?? ""}\n${g.subtitle ?? ""}`
          : g.kind === "end_card" ? `${g.title ?? ""}\n${g.subtitle ?? ""}`
          : (g.text ?? "");
        return (
          <div
            key={g.id}
            data-testid={`graphic-${g.kind}`}
            className="absolute"
            style={{
              left: g.x * width,
              top: g.y * height,
              transform: alignTransform(g.x, g.y),
            }}
          >
            <div style={{ ...textStyle(g, height), ...animationStyle(g, time) }}>
              {text}
            </div>
          </div>
        );
      })}
    </div>
  );
}
