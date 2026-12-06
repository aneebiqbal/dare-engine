"use client";

import type { CSSProperties } from "react";
import { Glyph } from "./brain-visuals";

/**
 * BrainCore — the control room's own organism.
 *
 * A core with eight orbital capability nodes. Signal pulses travel out along
 * the filaments while work is executing; the core's spin, glow and colour come
 * from the live queue; a node grows with its live count and lights when active.
 * Offline is a static, muted, disconnected ring. All colours are theme tokens,
 * so it reads on porcelain in light mode and on graphite in dark mode.
 */

export type CoreNodeState = "idle" | "active" | "done" | "needs";

export type CoreNode = {
  key: string;
  label: string;
  count: number;
  state: CoreNodeState;
};

export type CoreMood = "idle" | "researching" | "generating" | "learning" | "waiting" | "recovering" | "offline";

const CORE_COLOR: Record<CoreMood, string> = {
  idle: "var(--muted)",
  researching: "var(--hi)",
  generating: "var(--hi)",
  learning: "var(--lavender)",
  waiting: "var(--needs)",
  recovering: "var(--coral)",
  offline: "var(--muted)",
};

const NODE_COLOR: Record<CoreNodeState, string> = {
  idle: "var(--border)",
  active: "var(--hi)",
  done: "var(--success)",
  needs: "var(--coral)",
};

const SIZE = 560;
const C = SIZE / 2;
const ORBIT = 188;
const LABEL_R = 236;

export function BrainCore({
  mood,
  nodes,
  selected,
  onSelect,
  paused = false,
}: {
  mood: CoreMood;
  nodes: CoreNode[];
  selected: string | null;
  onSelect: (key: string) => void;
  paused?: boolean;
}) {
  const working = mood === "researching" || mood === "generating" || mood === "learning";
  const offline = mood === "offline";
  const core = CORE_COLOR[mood];
  const spin = mood === "generating" ? 7 : mood === "researching" ? 12 : mood === "learning" ? 16 : mood === "recovering" ? 10 : 0;
  const playState: "running" | "paused" = paused || offline ? "paused" : "running";

  return (
    <div className="brc-wrap">
      <svg
        viewBox={`-60 -10 680 580`}
        className="brc"
        role="img"
        aria-label={`Brain organism: ${mood}`}
        style={{ width: "100%", height: "auto" }}
      >
      <circle cx={C} cy={C} r={ORBIT + 26} fill={core} opacity={offline ? 0 : 0.08} />

      {/* measuring ring + tilted orbits: the same family as the Activity Remote */}
      <g opacity={offline ? 0.3 : 0.6}>
        {Array.from({ length: 48 }).map((_, i) => (
          <line
            key={i}
            x1={C}
            y1={C - 112}
            x2={C}
            y2={C - (i % 6 === 0 ? 104 : 108)}
            transform={`rotate(${i * 7.5} ${C} ${C})`}
            stroke="var(--border)"
            strokeWidth={i % 6 === 0 ? 1.4 : 0.8}
          />
        ))}
      </g>
      {[0, 60, 120].map((tilt) => (
        <g key={tilt} transform={`rotate(${tilt} ${C} ${C})`} opacity={offline ? 0.25 : 0.5}>
          <ellipse
            cx={C}
            cy={C}
            rx="150"
            ry="150"
            transform={`translate(${C} ${C}) scale(1 0.32) translate(${-C} ${-C})`}
            fill="none"
            stroke="var(--border)"
            strokeWidth="1"
          />
        </g>
      ))}

      {/* filaments + pulses */}
      {nodes.map((n, i) => {
        const a = ((i * (360 / nodes.length) - 90) * Math.PI) / 180;
        const x = C + ORBIT * Math.cos(a);
        const y = C + ORBIT * Math.sin(a);
        const dx = x - C;
        const dy = y - C;
        const active = n.state === "active" && working;
        return (
          <g key={`f${n.key}`}>
            <line
              x1={C}
              y1={C}
              x2={x}
              y2={y}
              stroke={active ? NODE_COLOR.active : "var(--border)"}
              strokeWidth={active ? 1.6 : 1}
              strokeDasharray={active ? "none" : "2 5"}
              opacity={active ? 0.9 : 0.8}
            />
            {active
              ? [0, 1].map((k) => (
                  <circle
                    key={k}
                    cx={x}
                    cy={y}
                    r={3.4}
                    fill={NODE_COLOR.active}
                    className="brc-pulse-dot"
                    style={
                      {
                        "--dx": `${dx}px`,
                        "--dy": `${dy}px`,
                        animationDelay: `${k * 1.4}s`,
                        animationPlayState: playState,
                      } as CSSProperties
                    }
                  />
                ))
              : null}
          </g>
        );
      })}

      {/* core */}
      <g
        className="brc-spin"
        style={{
          transformOrigin: `${C}px ${C}px`,
          animationDuration: `${spin}s`,
          animationPlayState: playState,
        }}
      >
        <circle cx={C} cy={C} r={86} fill="none" stroke={core} strokeWidth={1.6} strokeDasharray="3 8" opacity={offline ? 0.5 : 0.9} />
        <circle cx={C} cy={C} r={64} fill="none" stroke={core} strokeWidth={1.2} opacity={0.45} />
      </g>
      <circle
        cx={C}
        cy={C}
        r={44}
        fill="var(--surface)"
        stroke={core}
        strokeWidth={2}
        className="brc-core"
        style={{ animationPlayState: playState, transformOrigin: `${C}px ${C}px` }}
      />
      <g transform={`translate(${C - 16}, ${C - 16})`} color={core} opacity={offline ? 0.45 : 1}>
        <Glyph name="brain" size={32} strokeWidth={1.5} />
      </g>
      <text
        x={C}
        y={C + 62}
        textAnchor="middle"
        fill="var(--muted)"
        fontSize="10"
        fontFamily="var(--font-geist-mono), monospace"
        letterSpacing="2"
      >
        {offline ? "DISCONNECTED" : mood.toUpperCase()}
      </text>

      {/* orbital nodes (the labels are HTML buttons, so their accessible name is their visible text) */}
      {nodes.map((n, i) => {
        const a = ((i * (360 / nodes.length) - 90) * Math.PI) / 180;
        const x = C + ORBIT * Math.cos(a);
        const y = C + ORBIT * Math.sin(a);
        const r = 12 + Math.min(16, n.count * 1.6);
        const isSel = selected === n.key;
        return (
          <g key={n.key}>
            <circle
              cx={x}
              cy={y}
              r={r}
              fill="var(--surface)"
              stroke={isSel ? "var(--hi)" : NODE_COLOR[n.state]}
              strokeWidth={isSel ? 3 : 1.6}
            />
            <circle cx={x} cy={y} r={Math.max(3, r * 0.28)} fill={NODE_COLOR[n.state]} />
          </g>
        );
      })}
      </svg>
      {nodes.map((n, i) => {
        const a = ((i * (360 / nodes.length) - 90) * Math.PI) / 180;
        const lx = C + LABEL_R * Math.cos(a);
        const ly = C + LABEL_R * Math.sin(a);
        const isSel = selected === n.key;
        return (
          <button
            key={n.key}
            type="button"
            className="brc-nodebtn"
            aria-pressed={isSel}
            onClick={() => onSelect(isSel ? "" : n.key)}
            style={{ left: `${((lx + 60) / 680) * 100}%`, top: `${((ly + 10) / 580) * 100}%` }}
          >
            <span className="brc-nodebtn__label">{n.label}</span>
            <span className="brc-nodebtn__count">{n.count} live</span>
          </button>
        );
      })}
    </div>
  );
}
