"use client";

/** Instrument primitives for the remote: radial stage, meters, slot pips. */

export function StageRing({
  done,
  total,
  label,
  live = true,
}: {
  done: number;
  total: number;
  label: string;
  live?: boolean;
}) {
  const r = 24;
  const c = 2 * Math.PI * r;
  const frac = total > 0 ? Math.max(0, Math.min(1, done / total)) : 0;
  return (
    <div className="relative h-14 w-14 shrink-0">
      <svg viewBox="0 0 56 56" className="h-full w-full -rotate-90">
        <circle cx="28" cy="28" r={r} fill="none" stroke="var(--surface-3)" strokeWidth="3.5" />
        <circle
          cx="28"
          cy="28"
          r={r}
          fill="none"
          stroke={live ? "var(--hi)" : "var(--muted)"}
          strokeWidth="3.5"
          strokeLinecap="round"
          strokeDasharray={`${(c * frac).toFixed(1)} ${c.toFixed(1)}`}
          style={{ transition: "stroke-dasharray var(--dur-3) var(--ease-out)" }}
        />
      </svg>
      <span className="absolute inset-0 flex flex-col items-center justify-center font-mono text-[10px] leading-none">
        <span className="text-sm font-semibold tabular-nums">{done + 1}</span>
        <span className="text-muted">/{total}</span>
      </span>
      <span className="sr-only">{label}</span>
    </div>
  );
}

export function MeterBar({
  label,
  frac,
  value,
  tone = "hi",
}: {
  label: string;
  /** 0..1; null means the sensor could not be read. */
  frac: number | null;
  value: string;
  tone?: "hi" | "danger" | "needs";
}) {
  const color = tone === "danger" ? "var(--danger)" : tone === "needs" ? "var(--needs)" : "var(--hi)";
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <span className="flex items-baseline justify-between gap-2 font-mono text-[10px] uppercase tracking-[0.14em] text-muted">
        {label}
        <span className="tabular-nums text-text">{value}</span>
      </span>
      <span className="h-1.5 w-full overflow-hidden rounded-full bg-surface-3">
        <span
          className="block h-full origin-left rounded-full"
          style={{
            transform: `scaleX(${frac == null ? 0 : Math.max(0, Math.min(1, frac)).toFixed(3)})`,
            background: color,
            transition: "transform var(--dur-3) var(--ease-out)",
          }}
        />
      </span>
    </div>
  );
}

/** A column of ticks used as a decorative-but-real activity equaliser. */
export function Equalizer({ active }: { active: boolean }) {
  return (
    <span aria-hidden className="flex h-4 items-end gap-[3px]">
      {[0, 1, 2, 3].map((i) => (
        <span
          key={i}
          className={`w-[2px] rounded-full bg-hi ${active ? "animate-live" : ""}`}
          style={{ height: `${4 + ((i * 7) % 12)}px`, animationDelay: `${i * 160}ms` }}
        />
      ))}
    </span>
  );
}
