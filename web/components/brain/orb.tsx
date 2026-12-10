"use client";

/**
 * The signature Brain visualization (skill v6 Part 8 AK).
 *
 * One canonical organism, reused on the Dashboard, Brain and the admin
 * overview. It is bound to the canonical execution projection
 * (`chrome/remote-model.ts`) — never to a capability list — so it is calm when
 * idle and alive only while work truly executes.
 *
 * No labels are drawn on the orb (they would overlap at small sizes); the
 * state is named beside it. Reduced motion gets a static, resolved frame.
 */

export type OrbState =
  | "thinking"
  | "researching"
  | "developing"
  | "writing"
  | "verifying"
  | "preparing"
  | "learning"
  | "waiting"
  | "recovering"
  | "sleeping"
  | "offline"
  | "failed"
  | "completed";

/** The eight capabilities, clockwise from the top. Fixed positions, no drift. */
const NODES = [
  { id: "research", angle: -90 },
  { id: "discovery", angle: -45 },
  { id: "development", angle: 0 },
  { id: "writing", angle: 45 },
  { id: "verification", angle: 90 },
  { id: "production", angle: 135 },
  { id: "memory", angle: 180 },
  { id: "learning", angle: 225 },
] as const;

/** Which nodes light for a state. Waiting/offline light nothing. */
const LIT: Record<OrbState, string[]> = {
  thinking: ["development"],
  researching: ["research", "discovery"],
  developing: ["development", "discovery"],
  writing: ["writing"],
  verifying: ["verification"],
  preparing: ["production"],
  learning: ["learning", "memory"],
  waiting: [],
  recovering: ["research"],
  sleeping: [],
  offline: [],
  failed: [],
  completed: ["production", "writing"],
};

const RING: Record<OrbState, number> = {
  thinking: 26,
  researching: 9,
  developing: 12,
  writing: 6,
  verifying: 10,
  preparing: 12,
  learning: 14,
  waiting: 40,
  recovering: 5,
  sleeping: 60,
  offline: 0,
  failed: 0,
  completed: 20,
};

const CORE: Record<OrbState, "hi" | "muted" | "coral" | "needs" | "lavender"> = {
  thinking: "muted",
  researching: "hi",
  developing: "hi",
  writing: "hi",
  verifying: "hi",
  preparing: "hi",
  learning: "hi",
  waiting: "needs",
  recovering: "needs",
  sleeping: "muted",
  offline: "coral",
  failed: "coral",
  completed: "hi",
};

const POLAR = (angle: number, r: number): [number, number] => {
  const a = (angle * Math.PI) / 180;
  return [100 + r * Math.cos(a), 100 + r * Math.sin(a)];
};

export function BrainOrb({
  state,
  size = "md",
  className = "",
}: {
  state: OrbState;
  size?: "sm" | "md" | "lg";
  className?: string;
}) {
  const lit = new Set(LIT[state]);
  const core = CORE[state];
  const dur = RING[state];
  const active = state !== "sleeping" && state !== "offline" && state !== "waiting" && state !== "failed";
  const px = size === "sm" ? 120 : size === "lg" ? 320 : 200;

  return (
    <svg
      viewBox="0 0 200 200"
      width={px}
      height={px}
      className={`brain-orb brain-orb--${state} ${className}`}
      role="img"
      aria-label={`Brain state: ${state}`}
      data-state={state}
    >
      {/* orbit rings: transform-only rotation, paused while off screen */}
      <g className="brain-orb__ring" style={{ ["--orb-dur" as string]: `${dur}s` }}>
        <circle cx="100" cy="100" r="78" fill="none" stroke="currentColor" strokeOpacity="0.28" strokeWidth="1" strokeDasharray="2 6" />
      </g>
      <g className="brain-orb__ring brain-orb__ring--rev" style={{ ["--orb-dur" as string]: `${dur * 1.6}s` }}>
        <circle cx="100" cy="100" r="62" fill="none" stroke="currentColor" strokeOpacity="0.4" strokeWidth="1" />
      </g>

      {/* capability nodes: lit only for the state that is actually running */}
      {NODES.map((n) => {
        const [x, y] = POLAR(n.angle, 62);
        const on = lit.has(n.id);
        return (
          <g key={n.id} className="brain-orb__node" data-on={on ? "true" : "false"}>
            <circle cx={x} cy={y} r={on ? 5 : 3.2} fill={on ? "var(--hi)" : "currentColor"} fillOpacity={on ? 1 : 0.35} />
            {on ? <circle cx={x} cy={y} r="8.5" fill="none" stroke="var(--hi)" strokeOpacity="0.35" strokeWidth="1" /> : null}
          </g>
        );
      })}

      {/* the travelling thought: only while work executes */}
      {active ? (
        <g className="brain-orb__pulse" style={{ ["--orb-dur" as string]: `${Math.max(4, dur * 0.7)}s` }}>
          <circle cx="100" cy="38" r="3" fill="var(--hi)" />
          <circle cx="100" cy="38" r="6" fill="none" stroke="var(--hi)" strokeOpacity="0.3" strokeWidth="1" />
        </g>
      ) : null}

      {/* the core */}
      <g className="brain-orb__core">
        <circle
          cx="100"
          cy="100"
          r="26"
          fill="none"
          stroke={core === "hi" ? "var(--hi)" : core === "coral" ? "var(--coral)" : core === "needs" ? "var(--needs)" : "currentColor"}
          strokeOpacity={core === "muted" ? 0.5 : 1}
          strokeWidth="1.5"
        />
        <circle
          cx="100"
          cy="100"
          r="13"
          fill={core === "hi" ? "var(--hi)" : core === "coral" ? "var(--coral)" : core === "needs" ? "var(--needs)" : "currentColor"}
          fillOpacity={core === "muted" ? 0.35 : 1}
          color={core === "hi" ? "var(--hi-ink)" : undefined}
        />
        {/* the one thought */}
        <circle cx="100" cy="100" r="4.5" fill={core === "hi" ? "var(--hi-ink)" : "var(--bg)"} />
      </g>

      {/* offline / failed: one flat line, no motion */}
      {state === "offline" || state === "failed" ? (
        <line className="brain-orb__flat" x1="70" y1="100" x2="130" y2="100" stroke="currentColor" strokeOpacity="0.6" strokeWidth="1.5" strokeLinecap="round" />
      ) : null}
    </svg>
  );
}
