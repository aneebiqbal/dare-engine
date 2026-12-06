"use client";

import type { ReactNode } from "react";
import { Icon } from "@/components/icons";

/**
 * Shared atoms for the Activity remote.
 *
 * The remote is an editorial instrument, not a stack of cards: hairline rules,
 * oversized Bricolage numerals, mono eyebrows and open space. The only framed
 * things are works of art and the device diagram.
 */

export function Eyebrow({ children }: { children: ReactNode }) {
  return (
    <p className="flex items-center gap-2 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
      <span aria-hidden className="h-2 w-2 shrink-0 rounded-full bg-hi ring-1 ring-text" />
      {children}
    </p>
  );
}

export function Rule() {
  return <div aria-hidden className="border-t border-border" />;
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-2 text-xs leading-relaxed text-muted">{children}</p>;
}

/** The remote's numerals: huge, tight, one per figure. */
export function BigNumber({
  value,
  label,
  tone,
}: {
  value: ReactNode;
  label: string;
  tone?: "hi" | "danger" | "default";
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <span
        className={`font-display text-[2.1rem] font-semibold leading-[0.9] tracking-[-0.035em] ${
          tone === "hi" ? "text-accent" : tone === "danger" ? "text-danger" : "text-text"
        }`}
      >
        {value}
      </span>
      <span className="font-mono text-[0.66rem] uppercase tracking-[0.14em] text-muted">{label}</span>
    </div>
  );
}

export function KeyValue({ label, value, tone }: { label: string; value: ReactNode; tone?: "danger" | "needs" | "success" }) {
  const color =
    tone === "danger" ? "text-danger" : tone === "needs" ? "text-needs" : tone === "success" ? "text-success" : "text-text";
  return (
    <div className="flex items-baseline justify-between gap-3">
      <span className="shrink-0 font-mono text-[0.66rem] uppercase tracking-[0.14em] text-muted">{label}</span>
      <span className={`min-w-0 truncate text-right text-sm tabular-nums ${color}`}>{value}</span>
    </div>
  );
}

/** An action as an editorial index row, not a button in a box. */
export function ActionRow({
  label,
  hint,
  href,
  onClick,
  tone = "default",
}: {
  label: string;
  hint?: string;
  href?: string;
  onClick?: () => void;
  tone?: "default" | "primary" | "danger";
  disabled?: boolean;
}) {
  const cls = `group flex w-full items-center justify-between gap-3 border-b border-border py-2.5 text-left transition duration-1 ease-out disabled:opacity-40 ${
    tone === "primary" ? "text-accent" : tone === "danger" ? "text-danger" : "text-text hover:text-accent"
  }`;
  const body = (
    <>
      <span className="min-w-0">
        <span className="block truncate text-sm font-medium">{label}</span>
        {hint ? <span className="block truncate font-mono text-[10px] text-muted">{hint}</span> : null}
      </span>
      <Icon name="arrow" size={13} className="shrink-0 transition-transform duration-1 ease-out group-hover:translate-x-0.5" />
    </>
  );
  if (href) {
    return (
      <a href={href} className={cls}>
        {body}
      </a>
    );
  }
  return (
    <button type="button" onClick={onClick} className={cls}>
      {body}
    </button>
  );
}

/** A compact square icon action: meaning in the tooltip, not a label. */
export function IconButton({
  label,
  onClick,
  disabled,
  danger = false,
  children,
}: {
  label: string;
  onClick: () => void;
  disabled?: boolean;
  danger?: boolean;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      title={label}
      aria-label={label}
      className={`flex h-9 w-9 items-center justify-center rounded-full border transition duration-1 ease-out active:scale-[0.96] disabled:pointer-events-none disabled:opacity-40 ${
        danger ? "border-danger text-danger hover:bg-danger-soft" : "border-border text-muted hover:border-text hover:text-text"
      }`}
    >
      {children}
    </button>
  );
}

/** A tiny status chip: one word, one colour, no noise. */
export function Chip({ tone = "muted", children }: { tone?: "hi" | "muted" | "danger" | "success"; children: ReactNode }) {
  const tones = {
    hi: "border-text bg-hi text-hi-ink",
    muted: "border-border text-muted",
    danger: "border-danger/60 text-danger",
    success: "border-success/50 text-success",
  }[tone];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 font-mono text-[9px] uppercase tracking-[0.1em] ${tones}`}>
      {children}
    </span>
  );
}

/** A circular transport control with its meaning spelled out beneath. */export function TransportButton({
  label,
  title,
  onClick,
  disabled,
  pressed = false,
  tone = "idle",
  children,
}: {
  label: string;
  title: string;
  onClick: () => void;
  disabled?: boolean;
  pressed?: boolean;
  tone?: "idle" | "primary" | "danger";
  children: ReactNode;
}) {
  const tones = {
    idle: "border-border text-text hover:border-text",
    primary: "border-text bg-hi text-hi-ink hover:shadow-[3px_3px_0_0_var(--text)]",
    danger: "border-danger text-danger hover:bg-danger-soft",
  }[tone];
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-pressed={pressed}
      title={title}
      aria-label={title}
      className={`flex min-w-[3.5rem] flex-1 flex-col items-center gap-1 rounded-full border py-2 transition duration-1 ease-out active:scale-[0.97] disabled:pointer-events-none disabled:opacity-40 ${tones}`}
    >
      <span aria-hidden className="leading-none">{children}</span>
      <span className="font-mono text-[0.6rem] uppercase tracking-[0.14em] opacity-80">{label}</span>
    </button>
  );
}
