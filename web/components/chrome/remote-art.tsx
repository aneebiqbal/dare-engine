"use client";

/**
 * Generative cover art for tasks and deliverables.
 *
 * The launch page draws its thumbnails by hand; the remote cannot ship an
 * illustrator per task, so it derives a stable abstract composition from the
 * task's own identity. Same language: flat brand blocks, ink lines, one lime
 * detail. Nothing here is random per render — the seed is the title.
 */

import type { ReactNode } from "react";

const INK = "#151515";
const PAPER = "#F5F2EA";
const LIME = "#D4FF45";
const CORAL = "#FF725E";
const LAVENDER = "#B9A7FF";
const SAND = "#EBE6DA";

export function hashSeed(seed: string): number {
  let h = 2166136261;
  for (let i = 0; i < seed.length; i += 1) {
    h ^= seed.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return Math.abs(h);
}

function art(v: number, seed: string): ReactNode {
  switch (v % 5) {
    case 0:
      return (
        <>
          <rect width="160" height="90" fill={INK} />
          <circle cx={48 + (hashSeed(seed) % 8) * 6} cy="46" r="30" fill={LIME} />
          <rect x="92" y="22" width="52" height="9" rx="2" fill={PAPER} />
          <rect x="92" y="38" width="38" height="9" rx="2" fill={PAPER} />
          <rect x="92" y="58" width="28" height="12" rx="6" fill={CORAL} />
        </>
      );
    case 1:
      return (
        <>
          <rect width="80" height="90" fill={LAVENDER} />
          <rect x="80" width="80" height="90" fill={CORAL} />
          <path d="M80 0v90" stroke={INK} strokeWidth="3" />
          <rect x="20" y="30" width="40" height="30" rx="3" fill={INK} />
          <circle cx="120" cy="45" r="17" fill={INK} />
          <circle cx="80" cy="45" r="13" fill={PAPER} stroke={INK} strokeWidth="3" />
        </>
      );
    case 2:
      return (
        <>
          <rect width="160" height="90" fill={LIME} />
          <path d={`M${34 + (hashSeed(seed) % 8)} 74 L80 22 L${126 - (hashSeed(seed) % 8)} 74 Z`} fill={INK} />
          <rect x="26" y="78" width="108" height="7" rx="2" fill={INK} />
          <circle cx="138" cy="24" r="9" fill={CORAL} />
        </>
      );
    case 3:
      return (
        <>
          <rect width="160" height="90" fill={SAND} />
          <path d="M12 74 52 36l22 20 26-32 48 50z" fill={INK} />
          <circle cx="128" cy="24" r="10" fill={CORAL} />
          <path d="m22 20 14 14m0-14L22 34" stroke={INK} strokeWidth="4" strokeLinecap="round" />
        </>
      );
    default:
      return (
        <>
          <rect width="160" height="90" fill={INK} />
          <circle cx="80" cy="45" r="24" fill="none" stroke={LAVENDER} strokeWidth="6" />
          <path d="M80 69v10" stroke={LAVENDER} strokeWidth="6" strokeLinecap="round" />
          <rect x="22" y="76" width="66" height="8" rx="2" fill={PAPER} />
          <rect x="96" y="76" width="42" height="8" rx="2" fill={LIME} />
        </>
      );
  }
}

/** A task's cover. `label` describes it for assistive tech. */
export function TaskArt({
  seed,
  label,
  className = "",
  wide = false,
}: {
  seed: string;
  label: string;
  className?: string;
  wide?: boolean;
}) {
  const v = hashSeed(seed);
  return (
    <svg
      viewBox={wide ? "0 0 320 180" : "0 0 160 90"}
      preserveAspectRatio="xMidYMid slice"
      role="img"
      aria-label={label}
      className={`block h-full w-full ${className}`}
    >
      <g>{art(v, seed)}</g>
    </svg>
  );
}

/** Small square identity mark used on queue tickets and delivered rows. */
export function ArtMark({ seed, label }: { seed: string; label: string }) {
  return (
    <svg viewBox="0 0 160 90" preserveAspectRatio="xMidYMid slice" role="img" aria-label={label} className="block h-full w-full">
      {art(hashSeed(seed), seed)}
    </svg>
  );
}
