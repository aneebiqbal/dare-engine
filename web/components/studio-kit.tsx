"use client";

/**
 * Studio kit: the shared primitives of the round-4 creator experience
 * ("Editorial Graphite and Burnt Coral"). Pages compose these instead of
 * styling their own: a view intro with one clear action, a disclosure for
 * research and technical detail, the journey bar with the next step, a mount
 * point for components other workstreams deliver, and a bulk-selection bar.
 */

import Link from "next/link";
import { useId, useState, type ReactNode } from "react";
import type { Journey } from "@/lib/workspace-api";
import { Button } from "./ui";

/* ------------------------------------------------------------ view intro */

/** The top of every channel view: what this is, and the one next action. */
export function ViewIntro({
  eyebrow,
  title,
  lede,
  action,
  id,
}: {
  eyebrow?: string;
  title: string;
  lede?: ReactNode;
  action?: ReactNode;
  id?: string;
}) {
  return (
    <header className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div className="flex min-w-0 flex-col gap-1.5">
        {eyebrow ? <span className="folio">{eyebrow}</span> : null}
        <h2 id={id} className="title-page">
          {title}
        </h2>
        {lede ? <p className="lede">{lede}</p> : null}
      </div>
      {action ? <div className="flex shrink-0 flex-wrap items-center gap-2">{action}</div> : null}
    </header>
  );
}

/* ------------------------------------------------------------ disclosure */

/**
 * Research and technical detail live behind this: a titled row the creator
 * opens when they want it. Closed by default, so a view never reads as a
 * huge page.
 */
export function Disclosure({
  title,
  summary,
  children,
  defaultOpen = false,
  className = "",
}: {
  title: string;
  summary?: ReactNode;
  children: ReactNode;
  defaultOpen?: boolean;
  className?: string;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const region = useId();
  return (
    <section className={`card overflow-hidden ${className}`}>
      <h3>
        <button
          type="button"
          aria-expanded={open}
          aria-controls={region}
          onClick={() => setOpen((v) => !v)}
          className="flex w-full items-center gap-3 px-4 py-3.5 text-left transition hover:bg-surface-2 sm:px-5"
        >
          <span
            aria-hidden
            className={`inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-sm text-muted transition-transform duration-200 ${open ? "rotate-90" : ""}`}
          >
            ›
          </span>
          <span className="min-w-0 flex-1">
            <span className="block text-sm font-semibold">{title}</span>
            {summary ? <span className="block truncate text-small text-muted">{summary}</span> : null}
          </span>
        </button>
      </h3>
      {open ? (
        <div id={region} className="border-t border-border p-4 sm:p-5">
          {children}
        </div>
      ) : null}
    </section>
  );
}

/* -------------------------------------------------------------- journey */

const SHORT: Record<string, string> = {
  topic: "Topic",
  ideas: "Ideas",
  favorite: "Favorite",
  script: "Script",
  recording: "Record",
  footage: "Footage",
  edit: "Edit",
  published: "Publish",
};

/**
 * The guided journey: eight steps from topic to published, the step this
 * channel is on, and its one next action. Every step is read from stored
 * state by the server (`workspace.journey`), never assumed.
 */
export function JourneyBar({
  journey,
  onView,
}: {
  journey: Journey;
  onView: (view: string) => void;
}) {
  const total = journey.steps.length;
  const done = journey.steps.filter((s) => s.done).length;
  const current = journey.steps.find((s) => s.current);
  const next = journey.next;
  const action = next.href ? (
    <Link
      href={next.href}
      className="inline-flex min-h-10 items-center justify-center gap-2 rounded-md bg-accent px-4 text-sm font-medium text-accent-ink shadow-elev-1 transition hover:bg-accent-strong"
    >
      {next.title}
      <span aria-hidden>→</span>
    </Link>
  ) : (
    <Button onClick={() => onView(next.view)}>
      {next.title}
      <span aria-hidden>→</span>
    </Button>
  );
  return (
    <section aria-label="Your progress on this channel" className="card flex flex-col gap-4 p-4 sm:p-5" data-journey={journey.stage}>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className="folio">
            Step {Math.min(done + 1, total)} of {total}
            {current ? ` · ${current.label}` : journey.complete ? " · Published" : ""}
          </span>
          <p className="text-[15px] font-semibold leading-snug">{next.title}</p>
          <p className="text-small text-muted">{next.detail}</p>
        </div>
        <div className="shrink-0">{action}</div>
      </div>
      <ol className="grid grid-cols-8 gap-1" aria-label="Journey">
        {journey.steps.map((s) => (
          <li key={s.id} className="flex min-w-0 flex-col gap-1.5">
            <span
              aria-hidden
              className={`h-1 rounded-full ${s.done ? "bg-accent" : s.current ? "bg-accent/45" : "bg-surface-3"}`}
            />
            <span
              className={`truncate text-[11px] leading-tight ${s.current ? "font-semibold text-text" : s.done ? "text-text" : "text-muted"}`}
              aria-current={s.current ? "step" : undefined}
            >
              {/* Phone: bars only — the folio above names the current step. */}
              <span className="sr-only sm:not-sr-only lg:hidden">{SHORT[s.id] ?? s.label}</span>
              <span className="hidden lg:inline">{s.label}</span>
              <span className="sr-only">{s.done ? " (done)" : s.current ? " (current step)" : " (not yet)"}</span>
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}

/* ----------------------------------------------------------- mount point */

/**
 * Where another workstream's component mounts. `contract` names the file and
 * export the integrator drops in (docs/contracts/round4-H.md). Until then the
 * view renders `children`: real, working content built from the data that
 * already exists — never a "pending" marker or placeholder data.
 */
export function MountPoint({ contract, children }: { contract: string; children: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-4" data-mount={contract}>
      {children}
    </div>
  );
}

/** A quiet, designed state for a view whose data has not arrived yet. */
export function StudioEmpty({
  title,
  body,
  action,
  steps,
}: {
  title: string;
  body: ReactNode;
  action?: ReactNode;
  steps?: string[];
}) {
  return (
    <div className="card flex flex-col gap-4 p-5 sm:p-6">
      <div className="flex flex-col gap-1.5">
        <h3 className="title-card">{title}</h3>
        <p className="max-w-measure text-sm text-muted">{body}</p>
      </div>
      {steps?.length ? (
        <ol className="flex flex-col gap-2">
          {steps.map((s, n) => (
            <li key={s} className="flex items-start gap-3 text-sm">
              <span className="mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-surface-2 font-mono text-[11px] text-muted">
                {n + 1}
              </span>
              <span>{s}</span>
            </li>
          ))}
        </ol>
      ) : null}
      {action ? <div className="flex flex-wrap gap-2">{action}</div> : null}
    </div>
  );
}

/* ------------------------------------------------------- selection bar */

/** Bulk actions over a selection: sticky at the bottom of the viewport. */
export function SelectionBar({
  count,
  noun,
  children,
  onClear,
}: {
  count: number;
  noun: string;
  children: ReactNode;
  onClear: () => void;
}) {
  if (count === 0) return null;
  return (
    <div
      role="region"
      aria-label="Selection"
      className="sticky bottom-3 z-20 mx-auto flex w-full max-w-xl flex-wrap items-center gap-2 rounded-lg bg-surface px-4 py-2.5 shadow-float ring-1 ring-border"
    >
      <span className="text-sm font-medium" role="status">
        {count} {noun}
        {count === 1 ? "" : "s"} selected
      </span>
      <span className="ml-auto flex flex-wrap items-center gap-2">
        {children}
        <Button size="sm" variant="ghost" onClick={onClear}>
          Clear
        </Button>
      </span>
    </div>
  );
}

/** A labelled checkbox sized for touch, for row selection. */
export function SelectBox({
  checked,
  onChange,
  label,
}: {
  checked: boolean;
  onChange: (on: boolean) => void;
  label: string;
}) {
  return (
    <label className="inline-flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded hover:bg-surface-2">
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="h-4 w-4 accent-[var(--accent)]"
      />
      <span className="sr-only">{label}</span>
    </label>
  );
}
