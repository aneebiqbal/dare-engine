"use client";

/** Instrument primitives for the remote: stage ticks, meters, equaliser. */

/**
 * The server reports a stage position, never a percentage. Twelve ticks make
 * the position legible at a glance without inventing progress.
 */
export function StageTrack({ done, total, live = true }: { done: number; total: number; live?: boolean }) {
  const clamped = Math.max(0, Math.min(total, done));
  return (
    <div className="flex items-center gap-[3px]" role="img" aria-label={`Stage ${clamped + 1} of ${total}`}>
      {Array.from({ length: total }).map((_, i) => (
        <span
          key={i}
          className={`h-1 flex-1 rounded-full ${
            i < clamped ? "bg-hi" : i === clamped ? `${live ? "animate-live" : ""} bg-text` : "bg-surface-3"
          }`}
        />
      ))}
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
