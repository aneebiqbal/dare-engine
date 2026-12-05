"use client";

import { BRAIN_META, type BrainState } from "./remote-model";

/**
 * The remote's organism: an instrument, not a blob.
 *
 * A measuring ring of ticks, a real stage arc (filled from the server's own
 * stage index), three tilted orbits with travelling nodes, and a core whose
 * glyph changes with the state. Motion is CSS-only behind one `data-brain`
 * attribute; `playing` holds every animation when the panel is hidden.
 */
export function RemoteBrain({
  state,
  size = 96,
  playing = true,
  done,
  total,
  className = "",
}: {
  state: BrainState;
  size?: number;
  playing?: boolean;
  done?: number;
  total?: number;
  className?: string;
}) {
  const meta = BRAIN_META[state];
  const frac = done != null && total ? Math.max(0, Math.min(1, done / total)) : null;
  const C = 2 * Math.PI * 47;
  return (
    <svg
      viewBox="0 0 120 120"
      width={size}
      height={size}
      role="img"
      aria-label={`Brain: ${meta.label}. ${meta.detail}`}
      data-brain={state}
      className={`remote-brain ${className}`}
      style={{ ["--rb-play" as string]: playing ? "running" : "paused" }}
    >
      {/* measuring ring */}
      <g className="rb-ring">
        {Array.from({ length: 48 }).map((_, i) => (
          <line
            key={i}
            x1="60"
            y1="3"
            x2="60"
            y2={i % 6 === 0 ? "9" : "6.5"}
            transform={`rotate(${i * 7.5} 60 60)`}
            stroke="var(--muted)"
            strokeWidth={i % 6 === 0 ? 1.4 : 0.8}
            opacity={i % 6 === 0 ? 0.7 : 0.4}
          />
        ))}
      </g>
      <circle cx="60" cy="60" r="47" fill="none" stroke="var(--surface-3)" strokeWidth="1.5" />
      {frac != null ? (
        <circle
          className="rb-arc"
          cx="60"
          cy="60"
          r="47"
          fill="none"
          stroke="var(--hi)"
          strokeWidth="2.5"
          strokeLinecap="round"
          strokeDasharray={`${(C * frac).toFixed(1)} ${C.toFixed(1)}`}
          transform="rotate(-90 60 60)"
        />
      ) : null}

      {/* three tilted orbits */}
      {[0, 60, 120].map((tilt) => (
        <g key={tilt} transform={`rotate(${tilt} 60 60)`} opacity="var(--rb-orbit-opacity)">
          <ellipse
            cx="60"
            cy="60"
            rx="40"
            ry="40"
            transform="translate(60 60) scale(1 0.32) translate(-60 -60)"
            fill="none"
            stroke="var(--rb-line)"
            strokeWidth="1"
          />
          <g className="rb-spin">
            <circle cx="100" cy="60" r="2.6" fill="var(--text)" />
          </g>
        </g>
      ))}

      {/* recovering: a band sweeping the measure */}
      <circle className="rb-band" cx="60" cy="60" r="47" fill="none" stroke="var(--hi)" strokeWidth="2" />

      {/* learning: four nodes reaching the core */}
      <g fill="var(--hi)">
        <circle className="rb-node" cx="60" cy="40" r="2.4" />
        <circle className="rb-node" cx="80" cy="60" r="2.4" />
        <circle className="rb-node" cx="60" cy="80" r="2.4" />
        <circle className="rb-node" cx="40" cy="60" r="2.4" />
      </g>

      {/* verifying: a check draws itself */}
      <path
        className="rb-check"
        d="M52 60.5 58 66.5 69 54"
        fill="none"
        stroke="var(--hi)"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />

      {/* writing: typed lines and a live cursor */}
      <g className="rb-lines" fill="var(--text)">
        <rect x="44" y="78" width="32" height="2" rx="1" />
        <rect x="44" y="83" width="23" height="2" rx="1" />
        <rect x="44" y="88" width="28" height="2" rx="1" />
      </g>
      <rect className="rb-cursor" x="78" y="77" width="2" height="11" rx="1" fill="var(--accent)" />

      {/* the core */}
      <circle cx="60" cy="60" r="14" fill="none" stroke="var(--rb-line)" strokeWidth="1" />
      <circle className="rb-core" cx="60" cy="60" r="9.5" fill="var(--rb-core)" />
      <circle cx="60" cy="60" r="3.2" fill="var(--hi)" opacity={state === "sleeping" || state === "offline" ? 0 : 1} />

      {/* offline: one flat line, nothing moves */}
      <line
        className="rb-flat"
        x1="40"
        y1="60"
        x2="80"
        y2="60"
        stroke="var(--muted)"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
    </svg>
  );
}
