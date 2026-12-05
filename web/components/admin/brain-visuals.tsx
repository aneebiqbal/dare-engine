"use client";

import type { CSSProperties, ReactNode } from "react";

/**
 * Original SVG artwork and data-drawings for the Brain control room.
 * Everything is inline SVG or CSS, 1.5–1.6px strokes, round caps, and the
 * clipdesk-ui palette. No icon font, no image request, no dependency.
 */

const INK = "var(--text)";
const HI = "var(--hi)";
const CORAL = "var(--coral)";
const LAV = "var(--lavender)";
const MUTED = "var(--muted)";
const BORDER = "var(--border)";
const SURFACE3 = "var(--surface-3)";
const SUCCESS = "var(--success)";

/* ------------------------------------------------------------------ glyph */

const PATHS: Record<string, ReactNode> = {
  search: (
    <>
      <circle cx="11" cy="11" r="6.5" />
      <path d="m16 16 4.5 4.5" />
    </>
  ),
  layers: (
    <>
      <path d="m12 3 9 5-9 5-9-5 9-5Z" />
      <path d="m3 13 9 5 9-5" />
    </>
  ),
  spark: <path d="M12 2.5 14 10l7.5 2-7.5 2-2 7.5-2-7.5L2.5 12 10 10l2-7.5Z" />,
  target: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <circle cx="12" cy="12" r="4.5" />
      <circle cx="12" cy="12" r="0.5" />
    </>
  ),
  check: <path d="m5 12.5 4.5 4.5L19 7" />,
  shield: (
    <>
      <path d="M12 3 19 6v5.5c0 4.4-3 7.6-7 9.5-4-1.9-7-5.1-7-9.5V6l7-3Z" />
      <path d="m9 12 2.2 2.2L15.5 10" />
    </>
  ),
  scroll: (
    <>
      <rect x="5" y="3.5" width="14" height="17" rx="2.5" />
      <path d="M8.5 8.5h7M8.5 12h7M8.5 15.5h4" />
    </>
  ),
  film: (
    <>
      <rect x="3" y="4.5" width="18" height="15" rx="2.5" />
      <path d="M7.5 4.5v15M16.5 4.5v15M3 9h4.5M3 15h4.5M16.5 9H21M16.5 15H21" />
    </>
  ),
  dial: (
    <>
      <path d="M4 18a8 8 0 0 1 16 0" />
      <path d="M12 18 15.5 9" />
      <circle cx="12" cy="18" r="1.4" />
    </>
  ),
  queue: <path d="M5 7h14M5 12h14M5 17h9" />,
  clock: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5V12l3 2" />
    </>
  ),
  radio: (
    <>
      <circle cx="12" cy="12" r="2" />
      <path d="M8.5 8.5a5 5 0 0 0 0 7M15.5 8.5a5 5 0 0 1 0 7" />
      <path d="M5.8 5.8a9 9 0 0 0 0 12.4M18.2 5.8a9 9 0 0 1 0 12.4" />
    </>
  ),
  chip: (
    <>
      <rect x="7" y="7" width="10" height="10" rx="2" />
      <path d="M10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4" />
    </>
  ),
  arrow: <path d="M4 12h14M13 6.5 18.5 12 13 17.5" />,
  plus: <path d="M12 5v14M5 12h14" />,
  pause: <path d="M9 5.5v13M15 5.5v13" />,
  play: <path d="M8 5.5v13l9-6.5-9-6.5Z" />,
  refresh: <path d="M19 12a7 7 0 1 1-2.1-5M17 3.5V8h-4.5" />,
  brain: (
    <>
      <path d="M12 5.5c-1.2-2-4-2.3-5.4-.3-1.2 1.7-.4 3.9 1 4.7-1.9.4-3 2-3 3.8 0 1.6 1 3 2.4 3.5-.2 1.9 1.3 3.6 3.2 3.6 1 0 1.8-.4 2.3-1V5.9c.5.6.5 1.4 0 2" />
      <path d="M12 5.5c1.2-2 4-2.3 5.4-.3 1.2 1.7.4 3.9-1 4.7 1.9.4 3 2 3 3.8 0 1.6-1 3-2.4 3.5.2 1.9-1.3 3.6-3.2 3.6-1 0-1.8-.4-2.3-1" />
    </>
  ),
  memory: (
    <>
      <path d="M5 4.5h11a2 2 0 0 1 2 2v13H7a2 2 0 0 1-2-2v-13Z" />
      <path d="M5 16.5h13M9 8.5h6" />
    </>
  ),
  idea: (
    <>
      <path d="M9 16h6M10 19h4" />
      <path d="M12 3a6 6 0 0 0-3.5 10.8c.7.6 1 1.4 1 2.2h5c0-.8.3-1.6 1-2.2A6 6 0 0 0 12 3Z" />
    </>
  ),
  claim: <path d="M8 7.5h8M8 11h8M8 14.5h5" />,
  warn: <path d="M12 4 2.5 20h19L12 4ZM12 10v4.5M12 17.5v.01" />,
  bolt: <path d="M13 2.5 4 14h6l-1 7.5L18 10h-6l1-7.5Z" />,
  eye: (
    <>
      <path d="M2.5 12S6 6 12 6s9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6Z" />
      <circle cx="12" cy="12" r="2.8" />
    </>
  ),
};

export function Glyph({ name, size = 20, className = "", strokeWidth = 1.6 }: { name: keyof typeof PATHS | string; size?: number; className?: string; strokeWidth?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      {PATHS[name] ?? PATHS.target}
    </svg>
  );
}

/* ----------------------------------------------------------- progress ring */

export function Ring({
  value,
  size = 76,
  stroke = 6,
  tone = HI,
  label,
  sub,
}: {
  value: number;
  size?: number;
  stroke?: number;
  tone?: string;
  label?: ReactNode;
  sub?: ReactNode;
}) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const v = Math.max(0, Math.min(1, value));
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} stroke={SURFACE3} strokeWidth={stroke} fill="none" />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          stroke={tone}
          strokeWidth={stroke}
          fill="none"
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - v)}
          style={{ transition: "stroke-dashoffset var(--dur-3) var(--ease-out)" }}
        />
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center">
        <div>
          <div className="font-display text-lg font-semibold leading-none tracking-tight">{label}</div>
          {sub ? <div className="mt-1 font-mono text-[0.66rem] uppercase tracking-[0.14em] text-muted">{sub}</div> : null}
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ gauge */

export function Gauge({ value, size = 132, label, display }: { value: number; size?: number; label: string; display: ReactNode }) {
  const v = Math.max(0, Math.min(1, value));
  const r = size / 2 - 10;
  const cx = size / 2;
  const cy = size / 2;
  const arc = (t: number) => {
    const a = Math.PI * (1 - t);
    return [cx + r * Math.cos(a), cy - r * Math.sin(a)];
  };
  const [x0, y0] = arc(0);
  const [x1, y1] = arc(1);
  const [xt, yt] = arc(v);
  return (
    <div className="flex flex-col items-center gap-1">
      <svg width={size} height={size * 0.62} viewBox={`0 0 ${size} ${size * 0.62}`}>
        <path d={`M ${x0} ${y0} A ${r} ${r} 0 0 1 ${x1} ${y1}`} fill="none" stroke={SURFACE3} strokeWidth="7" strokeLinecap="round" />
        <path
          d={`M ${x0} ${y0} A ${r} ${r} 0 0 1 ${x1} ${y1}`}
          fill="none"
          stroke={v > 0.85 ? CORAL : HI}
          strokeWidth="7"
          strokeLinecap="round"
          strokeDasharray={`${Math.PI * r}`}
          strokeDashoffset={`${Math.PI * r * (1 - v)}`}
          style={{ transition: "stroke-dashoffset var(--dur-3) var(--ease-out)" }}
        />
        <circle cx={xt} cy={yt} r="4" fill={INK} />
      </svg>
      <div className="-mt-3 text-center">
        <div className="font-display text-xl font-semibold leading-none tracking-tight">{display}</div>
        <div className="mt-1 font-mono text-[0.66rem] uppercase tracking-[0.14em] text-muted">{label}</div>
      </div>
    </div>
  );
}

/* --------------------------------------------------------- editorial thumb */

const THUMB_BG = ["#151515", "#F5F2EA", "#D4FF45", "#B9A7FF", "#FF725E", "#EBE6DA"];

function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Abstract 16:10 artwork for a deliverable. Deterministic from `seed`. */
export function Thumb({ kind, seed = 1, className = "" }: { kind: string; seed?: number; className?: string }) {
  const r = rng(seed * 97 + 13);
  const bg = THUMB_BG[Math.floor(r() * THUMB_BG.length)];
  const accent = [HI, CORAL, LAV][Math.floor(r() * 3)];
  const ink = bg === "#151515" || bg === "#B9A7FF" || bg === "#FF725E" ? "#F5F2EA" : "#151515";
  const shapes: ReactNode[] = [];
  const n = 3 + Math.floor(r() * 3);
  for (let i = 0; i < n; i++) {
    const kindShape = r();
    const x = 8 + r() * 72;
    const y = 8 + r() * 60;
    const s = 8 + r() * 26;
    const rot = Math.round(r() * 40 - 20);
    if (kindShape < 0.34) {
      shapes.push(<rect key={i} x={x} y={y} width={s * 1.6} height={s} rx="2" fill={i === 0 ? accent : ink} opacity={i === 0 ? 1 : 0.85} transform={`rotate(${rot} ${x} ${y})`} />);
    } else if (kindShape < 0.67) {
      shapes.push(<circle key={i} cx={x} cy={y} r={s * 0.7} fill={i === 0 ? accent : ink} opacity={i === 0 ? 1 : 0.85} />);
    } else {
      shapes.push(<path key={i} d={`M${x} ${y} ${x + s} ${y + s * 0.4} ${x + s * 0.4} ${y + s}`} stroke={i === 0 ? accent : ink} strokeWidth="3" fill="none" strokeLinecap="round" strokeLinejoin="round" />);
    }
  }
  return (
    <svg viewBox="0 0 160 100" preserveAspectRatio="xMidYMid slice" className={className} aria-hidden="true">
      <rect width="160" height="100" fill={bg} />
      {shapes}
      <rect x="10" y="10" width="140" height="80" fill="none" stroke={ink} strokeWidth="1.5" opacity="0.35" />
    </svg>
  );
}

/* ------------------------------------------------------------- agent map */

export type AgentNode = {
  id: string;
  name: string;
  status: string;
  owner: string | null;
  memory: { used_gb: number; total_gb: number } | null;
  models: string[];
  loaded: string[];
  job: { kind: string | null; model: string | null } | null;
  x: number;
  y: number;
};

/** Devices arranged around the Brain, linked like a nervous system. */
export function AgentMap({ nodes, selected, onSelect }: { nodes: AgentNode[]; selected: string | null; onSelect: (id: string | null) => void }) {
  const size = 420;
  const cx = size / 2;
  const cy = size / 2;
  return (
    <svg viewBox={`0 0 ${size} ${size}`} className="w-full max-w-[26rem]" role="img" aria-label="Agent network diagram">
      <circle cx={cx} cy={cy} r="118" fill="none" stroke={BORDER} strokeWidth="1" strokeDasharray="2 5" />
      <circle cx={cx} cy={cy} r="78" fill="none" stroke={BORDER} strokeWidth="1" strokeDasharray="2 5" />
      {nodes.map((n) => (
        <line key={`l${n.id}`} x1={cx} y1={cy} x2={n.x} y2={n.y} stroke={n.status === "online" ? HI : BORDER} strokeWidth={n.status === "online" ? 1.6 : 1} strokeDasharray={n.status === "online" ? "none" : "3 4"} />
      ))}
      <g transform={`translate(${cx - 26}, ${cy - 26})`}>
        <rect width="52" height="52" rx="14" fill="#151515" />
        <g transform="translate(9,12) scale(1.5)" color="#D4FF45">
          <Glyph name="brain" size={24} strokeWidth={1.4} />
        </g>
      </g>
      <text x={cx} y={cy + 44} textAnchor="middle" fill={MUTED} fontSize="9" fontFamily="var(--font-geist-mono), monospace" letterSpacing="1.5">
        BRAIN
      </text>
      {nodes.map((n) => {
        const active = selected === n.id;
        const online = n.status === "online";
        const memPct = n.memory && n.memory.total_gb > 0 ? n.memory.used_gb / n.memory.total_gb : null;
        return (
          <g key={n.id} transform={`translate(${n.x}, ${n.y})`} style={{ cursor: "pointer" }} onClick={() => onSelect(active ? null : n.id)}>
            <circle r="26" fill="var(--surface)" stroke={active ? HI : online ? INK : BORDER} strokeWidth={active ? 2.5 : 1.5} />
            {memPct != null ? (
              <circle
                r="26"
                fill="none"
                stroke={memPct > 0.85 ? CORAL : HI}
                strokeWidth="2.5"
                strokeDasharray={`${2 * Math.PI * 26}`}
                strokeDashoffset={`${2 * Math.PI * 26 * (1 - memPct)}`}
                transform="rotate(-90)"
                opacity="0.9"
              />
            ) : null}
            <g transform="translate(-11,-11)" color={online ? INK : MUTED}>
              <Glyph name="chip" size={22} />
            </g>
            <text y="42" textAnchor="middle" fill={active ? INK : MUTED} fontSize="9.5" fontFamily="var(--font-geist-mono), monospace" letterSpacing="0.5">
              {n.name.slice(0, 12)}
            </text>
            {n.job ? (
              <g transform="translate(16,-30)">
                <circle r="8" fill={HI} stroke={INK} strokeWidth="1.2" />
                <g transform="translate(-6,-6)" color="#151515">
                  <Glyph name="bolt" size={12} strokeWidth={2} />
                </g>
              </g>
            ) : null}
          </g>
        );
      })}
    </svg>
  );
}

/* -------------------------------------------------------------
   MiniScene: the landing page's per-capability illustrations, reused with
   real numbers. */
export function MiniScene({ k, className = "" }: { k: string; className?: string }) {
  switch (k) {
    case "research":
      return (
        <div className={`br-mini ${className}`}>
          <ul className="br-mini-rows">
            {["video search", "forum questions", "news + feeds"].map((t, i) => (
              <li key={t} style={{ "--d": `${i * 0.5}s` } as CSSProperties}>
                <span>{t}</span>
                <i />
              </li>
            ))}
          </ul>
        </div>
      );
    case "discover":
      return (
        <div className={`br-mini ${className}`}>
          <div className="br-mini-tiles">
            {[0, 1, 2, 3].map((i) => (
              <span key={i} data-v={i} style={{ "--d": `${i * 0.35}s` } as CSSProperties}>
                <i />
              </span>
            ))}
          </div>
        </div>
      );
    case "understand":
      return (
        <div className={`br-mini ${className}`}>
          <div className="br-mini-chips">
            {[
              ["how do I…", -34, 18],
              ["is it worth…", 26, -14],
              ["why does…", -18, -20],
              ["which one…", 40, 16],
            ].map(([t, x, y], i) => (
              <span key={t as string} data-c={i % 2} style={{ "--sx": `${x}px`, "--sy": `${y}px`, "--d": `${i * 0.12}s` } as CSSProperties}>
                {t}
              </span>
            ))}
          </div>
        </div>
      );
    case "invent":
      return (
        <div className={`br-mini ${className}`}>
          <div className="br-mini-collide">
            <span className="br-mini-collide__a">old tech</span>
            <span className="br-mini-collide__b">a real workday</span>
            <strong className="br-mini-collide__r">A 2005 laptop, one modern workday</strong>
          </div>
        </div>
      );
    case "write":
      return (
        <div className={`br-mini ${className}`}>
          <div className="br-mini-script">
            {[
              ["SAY", 88],
              ["SHOW", 64],
              ["DO", 76],
              ["SAY", 52],
            ].map(([t, w], i) => (
              <p key={i}>
                <span>{t}</span>
                <b style={{ width: `${w}%`, "--d": `${i * 0.4}s` } as CSSProperties} />
              </p>
            ))}
          </div>
        </div>
      );
    case "produce":
      return (
        <div className={`br-mini ${className}`}>
          <div className="br-mini-prod">
            <ul>
              {["shot list", "teleprompter", "PDF book"].map((t, i) => (
                <li key={t} style={{ "--d": `${i * 0.45}s` } as CSSProperties}>
                  <i />
                  {t}
                </li>
              ))}
            </ul>
            <div className="br-mini-prod__track">
              {[30, 18, 26, 14].map((w, i) => (
                <b key={i} data-c={i} style={{ width: `${w}%`, "--d": `${1.2 + i * 0.2}s` } as CSSProperties} />
              ))}
            </div>
          </div>
        </div>
      );
    default:
      return (
        <div className={`br-mini ${className}`}>
          <div className="br-mini-learn">
            <span className="br-mini-learn__yes" style={{ "--d": "0.2s" } as CSSProperties}>
              ✓ more like this
            </span>
            <span className="br-mini-learn__no" style={{ "--d": "0.9s" } as CSSProperties}>
              ✕ too generic
            </span>
            <svg viewBox="0 0 80 46" className="br-mini-learn__dial">
              <path d="M6 42a34 34 0 0 1 68 0" fill="none" stroke="currentColor" strokeWidth="1.5" strokeDasharray="2 4" />
              <g className="br-mini-learn__needle">
                <path d="M40 42V14" stroke={HI} strokeWidth="3" strokeLinecap="round" />
              </g>
              <circle cx="40" cy="42" r="3.5" fill="currentColor" />
            </svg>
          </div>
        </div>
      );
  }
}
