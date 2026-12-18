"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type HTMLAttributes,
  type InputHTMLAttributes,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";
import { forwardRef } from "react";

/* ------------------------------------------------------------------ button */
/* SKILL §5: pill, min-height 44px (56px for a page's main action), weight 560,
   1.5px ink border. Primary is the highlighter fill; secondary is ink. */

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "outline" | "ghost" | "danger";
  size?: "sm" | "md" | "lg";
};

export function Button({
  variant = "primary",
  size = "md",
  className = "",
  ...props
}: ButtonProps) {
  const sizes = {
    sm: "min-h-[2.75rem] px-3.5 text-[0.8125rem]",
    md: "min-h-[2.75rem] px-[1.4rem] text-[0.9375rem]",
    lg: "min-h-[3.5rem] px-6 text-base",
  }[size];
  const variants = {
    primary:
      "bg-hi text-hi-ink border-[1.5px] border-text hover:shadow-[4px_4px_0_0_var(--text)]",
    secondary:
      "bg-text text-bg border-[1.5px] border-text hover:shadow-[0_0_0_4px_var(--hi)]",
    outline:
      "bg-surface text-text border-[1.5px] border-text hover:bg-text hover:text-bg",
    ghost:
      "bg-transparent text-text border-[1.5px] border-text hover:bg-text hover:text-bg",
    danger:
      "bg-transparent text-danger border-[1.5px] border-danger hover:bg-danger-soft",
  }[variant];
  return (
    <button
      className={`inline-flex items-center justify-center gap-2.5 rounded-full font-[560] leading-none tracking-[-0.01em] transition-[transform,box-shadow,background-color,color] duration-1 ease-out active:scale-[0.97] disabled:opacity-50 disabled:pointer-events-none ${sizes} ${variants} ${className}`}
      {...props}
    />
  );
}

/* ------------------------------------------------------------------- input */
/* SKILL §5: surface-2 fill, 1px line, 10px radius, 44px minimum. The focus
   ring comes from the global :focus-visible rule in globals.css. */

const inputClass =
  "w-full min-h-[2.75rem] rounded-[10px] border border-border bg-surface-2 px-4 text-base text-text transition-colors duration-1 ease-out placeholder:text-muted";

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
  function Input({ className = "", ...props }, ref) {
    return <input ref={ref} className={`${inputClass} ${className}`} {...props} />;
  },
);

export function Textarea({ className = "", ...props }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={`${inputClass} ${className}`} {...props} />;
}

export function Field({
  label,
  hint,
  error,
  children,
}: {
  label: string;
  hint?: string;
  error?: string;
  children: ReactNode;
}) {
  return (
    <label className="flex flex-col gap-2">
      <span className="folio">{label}</span>
      {children}
      {error ? (
        <span className="text-sm text-danger" role="alert">
          {error}
        </span>
      ) : hint ? (
        <span className="text-sm text-muted">{hint}</span>
      ) : null}
    </label>
  );
}

/* -------------------------------------------------------------------- card */

export function Card({
  children,
  className = "",
  as: Tag = "div",
}: {
  children: ReactNode;
  className?: string;
  as?: "div" | "article" | "section" | "li";
}) {
  return (
    <div className={`rounded-md border border-border bg-surface p-6 ${className}`}>
      <Tag className="h-full">{children}</Tag>
    </div>
  );
}

/* ------------------------------------------------------------------ badge */

export function Badge({
  children,
  tone = "muted",
  className = "",
  ...props
}: {
  children: ReactNode;
  tone?: "muted" | "accent" | "success" | "danger" | "needs";
  className?: string;
} & HTMLAttributes<HTMLSpanElement>) {
  const tones = {
    muted: "bg-surface-2 text-muted border-border",
    accent: "bg-hi text-hi-ink border-text",
    needs: "bg-needs-soft text-needs border-border",
    success: "bg-surface text-success border-success/40",
    danger: "bg-surface text-danger border-danger/40",
  }[tone];
  return (
    <span
      className={`inline-flex items-center gap-2 self-start rounded-full border px-2.5 py-1 font-mono text-[0.66rem] font-medium uppercase tracking-[0.1em] ${tones} ${className}`}
      {...props}
    >
      {children}
    </span>
  );
}

/* ------------------------------------------------------- status (dotted) */

export type StatusKind =
  | "running"
  | "queued"
  | "done"
  | "failed"
  | "paused"
  | "live"
  | "preview"
  | "accent"
  | "success"
  | "experimental"
  | "planned"
  | "muted";

const STATUS_TEXT: Record<StatusKind, string> = {
  running: "Running",
  queued: "Queued",
  done: "Done",
  failed: "Failed",
  paused: "Paused",
  live: "Live",
  preview: "Preview",
  accent: "In progress",
  success: "Complete",
  experimental: "Experimental",
  planned: "Planned",
  muted: "Exploratory",
};

/** The status label from SKILL §5: mono pill, 1px border, a 0.42rem dot. */
export function Status({
  kind,
  children,
  className = "",
}: {
  kind: StatusKind;
  children?: ReactNode;
  className?: string;
}) {
  return (
    <span className={`cd-status ${className}`} data-kind={kind}>
      {children ?? STATUS_TEXT[kind]}
    </span>
  );
}

/* ------------------------------------------------------------------ eyebrow */

/** Section index: mono label preceded by a lime dot with an ink ring. */
export function Eyebrow({ children }: { children: ReactNode }) {
  return <span className="cd-index">{children}</span>;
}

/** The highlighter mark. Use once per page on the single most important word. */
export function Mark({ children }: { children: ReactNode }) {
  return <span className="cd-mark">{children}</span>;
}

/* -------------------------------------------------------------------- tabs */

export function Tabs({
  tabs,
  active,
  onChange,
}: {
  tabs: { id: string; label: string }[];
  active: string;
  onChange: (id: string) => void;
}) {
  // Roving tabindex + arrow/Home/End: one tab in the tab order, and the arrows
  // move both selection and focus, which is the ARIA tabs keyboard contract.
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const onKeyDown = (event: ReactKeyboardEvent) => {
    const i = tabs.findIndex((t) => t.id === active);
    if (i < 0) return;
    let next = -1;
    if (event.key === "ArrowRight") next = (i + 1) % tabs.length;
    else if (event.key === "ArrowLeft") next = (i - 1 + tabs.length) % tabs.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = tabs.length - 1;
    if (next >= 0) {
      event.preventDefault();
      onChange(tabs[next].id);
      refs.current[tabs[next].id]?.focus();
    }
  };
  return (
    <div
      role="tablist"
      aria-orientation="horizontal"
      className="flex flex-wrap gap-1 rounded-[14px] bg-surface-2 p-1 ring-1 ring-border"
    >
      {tabs.map((tab) => (
        <button
          key={tab.id}
          ref={(el) => {
            refs.current[tab.id] = el;
          }}
          role="tab"
          aria-selected={active === tab.id}
          tabIndex={active === tab.id ? 0 : -1}
          onClick={() => onChange(tab.id)}
          onKeyDown={onKeyDown}
          className={`flex min-h-[2.75rem] shrink-0 items-center whitespace-nowrap rounded-full px-4 py-2 text-sm transition-colors duration-1 ease-out ${
            active === tab.id
              ? "bg-surface text-text ring-1 ring-border"
              : "text-muted hover:text-text"
          }`}
        >
          {tab.label}
        </button>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ dialog */

export function Dialog({
  open,
  onClose,
  title,
  children,
  wide = false,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  wide?: boolean;
}) {
  const panelRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const previousFocus = useRef<Element | null>(null);

  useEffect(() => {
    if (!open) return;
    previousFocus.current = document.activeElement;
    const panel = panelRef.current;
    const focusables = panel?.querySelector<HTMLElement>(
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
    );
    (focusables ?? panel)?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
        return;
      }
      if (e.key !== "Tab" || !panel) return;
      const items = Array.from(
        panel.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled])',
        ),
      );
      if (items.length === 0) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      if (previousFocus.current instanceof HTMLElement) previousFocus.current.focus();
    };
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/50 p-4 sm:items-center"
      onClick={onClose}
    >
      <div
        ref={panelRef}
        tabIndex={-1}
        className={`w-full ${wide ? "max-w-3xl" : "max-w-md"} rounded-sheet border border-border bg-surface p-6 shadow-float outline-none`}
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
      >
        <h2 id={titleId} className="app-h3 mb-4">
          {title}
        </h2>
        {children}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------- toast */

type Toast = { id: number; message: string; tone: "info" | "success" | "danger" };
const ToastContext = createContext<(message: string, tone?: Toast["tone"]) => void>(() => {});

export function useToast() {
  return useContext(ToastContext);
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((message: string, tone: Toast["tone"] = "info") => {
    const id = Date.now() + Math.random();
    setToasts((prev) => [...prev, { id, message, tone }]);
    setTimeout(() => setToasts((prev) => prev.filter((t) => t.id !== id)), 3500);
  }, []);
  const value = useMemo(() => push, [push]);
  const tones: Record<Toast["tone"], string> = {
    info: "bg-surface text-text",
    success: "bg-surface text-success",
    danger: "bg-surface text-danger",
  };
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed left-1/2 top-4 z-50 flex w-full max-w-sm -translate-x-1/2 flex-col gap-2 px-4">
        {toasts.map((t) => (
          <div
            key={t.id}
            role="status"
            className={`rounded-lg border border-border px-4 py-3 text-sm shadow-float ${tones[t.tone]}`}
          >
            {t.message}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

/* ------------------------------------------------------------------- table */

export function Table({
  head,
  caption,
  children,
}: {
  head: ReactNode[];
  caption?: string;
  children: ReactNode;
}) {
  return (
    <div className="overflow-x-auto rounded-md border border-border bg-surface" tabIndex={0}>
      <table className="w-full text-left text-sm">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead>
          <tr className="border-b border-border">
            {head.map((h, i) => (
              <th key={i} scope="col" className="folio px-4 py-3 font-normal">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export function Tr({ children }: { children: ReactNode }) {
  return (
    <tr className="border-b border-border transition-colors last:border-0 hover:bg-surface-2">
      {children}
    </tr>
  );
}

export function Td({
  children,
  className = "",
  colSpan,
  title,
}: {
  children: ReactNode;
  className?: string;
  colSpan?: number;
  title?: string;
}) {
  return (
    <td colSpan={colSpan} title={title} className={`px-4 py-3 align-middle ${className}`}>
      {children}
    </td>
  );
}

/* -------------------------------------------------------------- empty/state */

/** A small original line illustration: ink strokes, one lime detail. */
function EmptyArt() {
  return (
    <svg width="80" height="64" viewBox="0 0 80 64" fill="none" aria-hidden="true">
      <rect x="8" y="10" width="64" height="44" rx="2" stroke="currentColor" strokeWidth="1.5" />
      <path d="M16 22h32M16 30h40M16 38h24" stroke="currentColor" strokeWidth="1.5" opacity="0.45" />
      <circle cx="58" cy="40" r="5" fill="var(--hi)" stroke="currentColor" strokeWidth="1.5" />
    </svg>
  );
}

export function EmptyState({
  title,
  body,
  action,
  icon = "◌",
}: {
  title: string;
  body?: string;
  action?: ReactNode;
  icon?: string;
}) {
  return (
    <div className="flex flex-col items-center gap-4 rounded-md border border-border bg-surface px-6 py-16 text-center">
      <span className="text-muted">
        {icon === "◌" ? <EmptyArt /> : <span aria-hidden className="text-2xl">{icon}</span>}
      </span>
      <h2 className="app-h3">{title}</h2>
      {body && <p className="max-w-sm text-sm leading-relaxed text-muted">{body}</p>}
      {action}
    </div>
  );
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`animate-pulse rounded-md bg-surface-2 ${className}`} aria-hidden />;
}

export function Select({
  className = "",
  children,
  ...props
}: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={`${inputClass} appearance-none app-select ${className}`} {...props}>
      {children}
    </select>
  );
}

export function Progress({
  value,
  className = "",
  label = "Progress",
}: {
  value: number;
  className?: string;
  label?: string;
}) {
  return (
    <div
      className={`h-1.5 w-full overflow-hidden rounded-full bg-surface-2 ${className}`}
      role="progressbar"
      aria-label={label}
      aria-valuenow={Math.round(value)}
      aria-valuemin={0}
      aria-valuemax={100}
    >
      <div
        className="h-full origin-left bg-accent transition-transform duration-2 ease-out"
        style={{ transform: `scaleX(${Math.max(0, Math.min(100, value)) / 100})` }}
      />
    </div>
  );
}

export function Notice({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "warn" }) {
  const styles =
    tone === "warn"
      ? "bg-danger-soft text-danger border-danger/40"
      : "bg-surface-2 text-text border-border";
  return (
    <div className={`rounded-[10px] border px-4 py-3 text-sm leading-relaxed ${styles}`} role="status">
      {children}
    </div>
  );
}

export function Stat({
  label,
  value,
  hint,
}: {
  label: string;
  value: ReactNode;
  hint?: string;
}) {
  return (
    <div className="flex flex-col gap-1">
      <span className="folio">{label}</span>
      <span className="font-display text-2xl font-semibold tracking-tight">{value}</span>
      {hint && <span className="text-sm text-muted">{hint}</span>}
    </div>
  );
}

export function PageState({
  loading,
  error,
  empty,
  emptyTitle = "Nothing here yet",
  emptyBody = "This will fill up as you go.",
  emptyAction,
  children,
}: {
  loading?: boolean;
  error?: string | null;
  empty?: boolean;
  emptyTitle?: string;
  emptyBody?: string;
  emptyAction?: ReactNode;
  children?: ReactNode;
}) {
  if (loading) {
    return (
      <div
        className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3"
        aria-busy="true"
        role="status"
        aria-label="Loading"
      >
        {Array.from({ length: 3 }).map((_, i) => (
          <Skeleton key={i} className="h-48" />
        ))}
      </div>
    );
  }
  if (error) {
    return (
      <div role="alert">
        <EmptyState title="Something went wrong" body={error} />
      </div>
    );
  }
  if (empty) {
    return <EmptyState title={emptyTitle} body={emptyBody} action={emptyAction} />;
  }
  return <>{children}</>;
}

export function StatusDot({
  tone = "muted",
  label,
  className = "",
}: {
  tone?: "muted" | "accent" | "success" | "danger";
  label?: string;
  className?: string;
}) {
  const tones = {
    muted: "bg-muted",
    accent: "bg-hi ring-1 ring-text",
    success: "bg-success",
    danger: "bg-coral",
  }[tone];
  return (
    <span
      className={`inline-block h-1.5 w-1.5 rounded-full ${tones} ${className}`}
      role="status"
      aria-label={label ?? tone}
      title={label}
    />
  );
}
