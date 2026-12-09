import Link from "next/link";
import type { ReactNode } from "react";
import { Eyebrow } from "@/components/ui";

/**
 * Shared layout pieces for the two dashboards (admin command center and the
 * creator desk). Editorial, not a card grid: a ruled ledger, one wide column
 * and one narrow one, and large measured figures. Values come from the
 * clipdesk-ui skill; nothing here invents a colour, radius or easing.
 */

/** Page header: index label, one h1, an optional lede and actions. */
export function PageHead({
  index,
  title,
  lede,
  actions,
}: {
  index: string;
  title: ReactNode;
  lede?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="flex flex-col gap-6 animate-entry">
      <div className="flex flex-wrap items-end justify-between gap-x-8 gap-y-4">
        <div className="flex min-w-0 flex-col gap-3">
          <Eyebrow>{index}</Eyebrow>
          <h1 className="app-h1 break-words">{title}</h1>
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
      {lede ? <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">{lede}</p> : null}
    </header>
  );
}

/** One wide column and one narrow one. Stacks below `xl`. */
export function Split({ main, side, reverse = false }: { main: ReactNode; side: ReactNode; reverse?: boolean }) {
  return (
    <div
      className={`grid items-start gap-x-12 gap-y-12 ${
        reverse ? "xl:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]" : "xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]"
      }`}
    >
      <div className="flex min-w-0 flex-col gap-12">{main}</div>
      <div className="flex min-w-0 flex-col gap-12">{side}</div>
    </div>
  );
}

/** A titled block. `rule` draws the 1.5px editorial line above it. */
export function Block({
  index,
  title,
  aside,
  rule = true,
  children,
  id,
}: {
  index?: string;
  title: ReactNode;
  aside?: ReactNode;
  rule?: boolean;
  children: ReactNode;
  id?: string;
}) {
  return (
    <section id={id} className={`flex min-w-0 flex-col gap-5 ${rule ? "border-t-[1.5px] border-text pt-5" : ""}`}>
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
        <div className="flex min-w-0 flex-col gap-2">
          {index ? <span className="folio">{index}</span> : null}
          <h2 className="app-h2">{title}</h2>
        </div>
        {aside ? <div className="flex flex-wrap items-center gap-2 text-sm text-muted">{aside}</div> : null}
      </div>
      {children}
    </section>
  );
}

/**
 * A measured number. `value` is what was counted; pass "—" when nothing was
 * measured. An `href` makes the whole figure the way to act on it.
 */
export function Figure({
  label,
  value,
  hint,
  href,
  tone = "plain",
  size = "md",
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  href?: string;
  tone?: "plain" | "danger" | "needs";
  size?: "md" | "lg";
}) {
  const body = (
    <>
      <span className="folio">{label}</span>
      <span
        className={`font-display font-semibold leading-none tracking-[-0.03em] [font-variation-settings:'wdth'_88,'opsz'_72] ${
          size === "lg" ? "text-[clamp(2.5rem,4.4vw,3.75rem)]" : "text-[2rem]"
        } ${tone === "danger" ? "text-danger" : tone === "needs" ? "text-needs" : "text-text"}`}
      >
        {value}
      </span>
      {hint ? <span className="text-[0.8125rem] leading-[1.5] text-muted">{hint}</span> : null}
    </>
  );
  const cls = "flex min-w-0 flex-col gap-2 py-1";
  return href ? (
    <Link
      href={href}
      className={`${cls} rounded-[10px] underline decoration-transparent decoration-[1.5px] underline-offset-[6px] transition-colors duration-1 ease-out hover:decoration-text`}
    >
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  );
}

/** A row of figures separated by hairlines; wraps to two per row on a phone. */
export function Figures({ children }: { children: ReactNode }) {
  return (
    <div className="grid grid-cols-2 gap-x-8 gap-y-6 sm:grid-cols-[repeat(auto-fit,minmax(9.5rem,1fr))]">{children}</div>
  );
}

/** A ruled list: 1px lines between rows, no boxes. */
export function Ledger({ children, label }: { children: ReactNode; label?: string }) {
  return (
    <ul aria-label={label} className="flex flex-col divide-y divide-border border-y border-border">
      {children}
    </ul>
  );
}

export function LedgerRow({
  lead,
  title,
  detail,
  meta,
  actions,
  href,
}: {
  lead?: ReactNode;
  title: ReactNode;
  detail?: ReactNode;
  meta?: ReactNode;
  actions?: ReactNode;
  href?: string;
}) {
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-3 py-4 animate-pop">
      {lead ? <div className="shrink-0">{lead}</div> : null}
      <div className="flex min-w-[12rem] flex-1 flex-col gap-1">
        {href ? (
          <Link
            href={href}
            // The row is tall, but only the text was clickable: pad the link and
            // cancel the margin so a phone thumb can land it without moving.
            className="-my-3 block px-1 py-3 text-[0.9375rem] font-medium leading-snug text-text underline-offset-4 hover:underline"
          >
            {title}
          </Link>
        ) : (
          <span className="text-[0.9375rem] font-medium leading-snug text-text">{title}</span>
        )}
        {detail ? <span className="text-[0.8125rem] leading-[1.5] text-muted">{detail}</span> : null}
      </div>
      {meta ? <div className="shrink-0 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">{meta}</div> : null}
      {actions ? (
        <div className="flex flex-wrap items-center gap-2 max-sm:w-full max-sm:shrink">{actions}</div>
      ) : null}
    </li>
  );
}

/** An honest gap: the capability or number is not there, and why. */
export function Unavailable({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-[14px] border border-dashed border-border px-5 py-4 text-[0.8125rem] leading-[1.5] text-muted">
      {children}
    </p>
  );
}

/** A pill link styled as the ghost / secondary / primary button. */
export function Go({
  href,
  children,
  variant = "ghost",
  size = "sm",
}: {
  href: string;
  children: ReactNode;
  variant?: "primary" | "secondary" | "ghost";
  size?: "sm" | "lg";
}) {
  const v = {
    primary: "bg-hi text-hi-ink border-text hover:shadow-[4px_4px_0_0_var(--text)]",
    secondary: "bg-text text-bg border-text hover:shadow-[0_0_0_4px_var(--hi)]",
    ghost: "bg-transparent text-text border-text hover:bg-text hover:text-bg",
  }[variant];
  return (
    <Link
      href={href}
      className={`inline-flex items-center justify-center gap-2.5 rounded-full border-[1.5px] font-[560] leading-none tracking-[-0.01em] transition-[transform,box-shadow,background-color,color] duration-1 ease-out active:scale-[0.97] ${
        size === "lg" ? "min-h-[3.5rem] px-6 text-base" : "min-h-[2.75rem] px-3.5 text-[0.8125rem]"
      } ${v}`}
    >
      {children}
    </Link>
  );
}
