"use client";

import type { ReactNode } from "react";

/** Toggle chip: a real button with aria-pressed, used for every selectable. */
export function Chip({
  selected = false,
  onClick,
  children,
  disabled,
  className = "",
  title,
}: {
  selected?: boolean;
  onClick?: () => void;
  children: ReactNode;
  disabled?: boolean;
  className?: string;
  title?: string;
}) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      disabled={disabled}
      onClick={onClick}
      title={title}
      className={`inline-flex min-h-[2.75rem] items-center gap-2 rounded-full px-3 text-left text-sm transition duration-1 disabled:opacity-45 ${
        selected
          ? "bg-accent-soft text-accent ring-1 ring-accent/50"
          : "bg-surface text-text ring-surface hover:bg-surface-2"
      } ${className}`}
    >
      {selected ? <span aria-hidden>✓</span> : null}
      {children}
    </button>
  );
}

/** Larger selectable card (choice cards, niches, scenarios). */
export function ChoiceCard({
  selected = false,
  onClick,
  children,
  className = "",
}: {
  selected?: boolean;
  onClick?: () => void;
  children: ReactNode;
  className?: string;
}) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={`relative flex min-h-[2.75rem] w-full flex-col gap-1.5 rounded-[14px] border-[1.5px] p-5 text-left transition-[border-color,box-shadow,background-color] duration-1 ease-out ${
        selected
          ? "border-text bg-surface shadow-[4px_4px_0_0_var(--text)]"
          : "border-border bg-surface hover:border-text"
      } ${className}`}
    >
      {children}
    </button>
  );
}

export function Avatar({ url, name, size = 40 }: { url?: string | null; name: string; size?: number }) {
  const style = { width: size, height: size };
  if (url) {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={url}
        alt=""
        referrerPolicy="no-referrer"
        style={style}
        className="shrink-0 rounded-full bg-surface-2 object-cover"
      />
    );
  }
  return (
    <span
      aria-hidden
      style={style}
      className="flex shrink-0 items-center justify-center rounded-full bg-surface-2 font-mono text-xs uppercase text-muted"
    >
      {(name || "?").trim().slice(0, 2)}
    </span>
  );
}
