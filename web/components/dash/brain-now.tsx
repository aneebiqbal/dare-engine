"use client";

import { useEffect, useState, type ReactNode } from "react";
import { BrainCanvas } from "@/components/landing/brain-canvas";
import { LiveOutput } from "@/components/live-output";
import { Status, type StatusKind } from "@/components/ui";

/**
 * The top of both dashboards: one sentence that says the state, and the live
 * work underneath it in words. Built to answer "is it working, on what, and
 * what do I do" without reading a single number.
 */

/** The inverted state panel. Graphite in both themes, like the launch page's dark scenes. */
export function StatePanel({
  eyebrow,
  sentence,
  sub,
  working,
  action,
  facts,
}: {
  eyebrow: string;
  sentence: ReactNode;
  sub?: ReactNode;
  working: boolean;
  action?: ReactNode;
  facts?: { label: string; tone?: "ok" | "bad" | "live" | "off" }[];
}) {
  return (
    <section
      aria-label="Current state"
      className="relative overflow-hidden rounded-[28px] border-[1.5px] border-[#151515] bg-[#151515] text-[#F5F2EA] dark:border-[#3a3935] animate-entry"
    >
      {working ? (
        <BrainCanvas
          variant="network"
          tone="dark"
          className="pointer-events-none absolute right-0 top-0 hidden h-[72%] w-[42%] opacity-60 md:block"
          scale={0.62}
          scaleSmall={0.6}
        />
      ) : null}
      <div className="relative flex flex-col gap-6 p-[clamp(1.5rem,4vw,3rem)]">
        <p className="flex items-center gap-3 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-[#A9A49B]">
          <span
            aria-hidden
            className={`h-2 w-2 rounded-full ${working ? "bg-[#D4FF45] animate-live" : "border border-dashed border-[#A9A49B]"}`}
          />
          {eyebrow}
        </p>
        <h1 className="app-h1 max-w-[18ch] break-words" style={{ fontSize: "clamp(2.25rem, 4.6vw, 4rem)" }}>
          {sentence}
        </h1>
        {sub ? <p className="max-w-[56ch] text-[0.9375rem] leading-[1.55] text-[#A9A49B]">{sub}</p> : null}
        {action ? <div className="flex flex-wrap items-center gap-3">{action}</div> : null}
        {facts?.length ? (
          <ul className="flex flex-wrap gap-x-6 gap-y-2 border-t border-[#3a3935] pt-5 text-[0.8125rem]">
            {facts.map((f) => (
              <li key={f.label} className="flex items-center gap-2">
                <span
                  aria-hidden
                  className={`h-2 w-2 rounded-full ${
                    f.tone === "bad"
                      ? "bg-[#FF725E]"
                      : f.tone === "live"
                        ? "bg-[#D4FF45]"
                        : f.tone === "off"
                          ? "border border-dashed border-[#A9A49B]"
                          : "bg-[#7fd197]"
                  }`}
                />
                {f.label}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </section>
  );
}

/** The highlighted word. Lime is a fill behind ink on paper (never lime text on
 *  porcelain — it fails contrast); the same mark carries the word on graphite. */
export function Lit({ children }: { children: ReactNode }) {
  return <span className="cd-mark">{children}</span>;
}

/**
 * The light header action (skill v6 §AH): one primary action on porcelain.
 * Lime fill, ink border, hard offset shadow — the launch-page button.
 */
export const actionButton =
  "inline-flex min-h-[3.5rem] items-center justify-center gap-2.5 rounded-full border-[1.5px] border-text bg-hi px-6 text-base font-[560] leading-none tracking-[-0.01em] text-hi-ink transition-[transform,box-shadow] duration-1 ease-out hover:shadow-[4px_4px_0_0_var(--text)] active:scale-[0.97] disabled:opacity-50";

/** A pill button for the dark panel: lime primary or porcelain outline. */
export const panelButton = (primary: boolean) =>
  `inline-flex min-h-[3.5rem] items-center justify-center gap-2.5 rounded-full border-[1.5px] px-6 text-base font-[560] leading-none tracking-[-0.01em] transition-[transform,box-shadow,background-color,color] duration-1 ease-out active:scale-[0.97] disabled:opacity-50 ${
    primary
      ? "border-[#D4FF45] bg-[#D4FF45] text-[#151515] hover:shadow-[4px_4px_0_0_#F5F2EA]"
      : "border-[#F5F2EA] bg-transparent text-[#F5F2EA] hover:bg-[#F5F2EA] hover:text-[#151515]"
  }`;

/* ---------------------------------------------------------------- live work */

export type WorkRow = {
  id: string;
  /** What it is working on, in the creator's words. */
  title: string;
  /** Channel, owner or device: where the work belongs. */
  where?: string | null;
  status: "running" | "queued" | "paused" | "waiting" | string;
  /** What it is doing right now, as a phrase. */
  doing: string;
  progress?: { done: number; total: number } | null;
  startedAt?: string | null;
  model?: string | null;
  /** The inference job whose words can be watched; only the caller's own. */
  jobId?: string | null;
  /** Why it is not moving, when it is not. */
  reason?: string | null;
  actions?: ReactNode;
};

const KIND: Record<string, StatusKind> = { running: "running", queued: "queued", paused: "paused", waiting: "queued" };

function useElapsed(iso: string | null | undefined, live: boolean): string | null {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    setNow(Date.now());
    if (!live) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [live]);
  if (!iso || now === null) return null;
  const s = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (!Number.isFinite(s)) return null;
  const m = Math.floor(s / 60);
  return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : m > 0 ? `${m} min ${String(s % 60).padStart(2, "0")} s` : `${s} s`;
}

function Row({ row, openFirst }: { row: WorkRow; openFirst: boolean }) {
  const running = row.status === "running";
  const elapsed = useElapsed(row.startedAt, running);
  const [open, setOpen] = useState(openFirst && running && Boolean(row.jobId));
  const p = row.progress && row.progress.total > 0 ? row.progress : null;
  return (
    <li className="flex flex-col gap-4 py-6 animate-pop">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <Status kind={KIND[row.status] ?? "queued"}>{row.status === "waiting" ? "Waiting" : undefined}</Status>
            {row.where ? (
              <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">{row.where}</span>
            ) : null}
          </div>
          <h3 className="app-h3 break-words">{row.title}</h3>
          <p className="text-[0.9375rem] leading-[1.55] text-text">
            {row.doing}
            {elapsed ? <span className="text-muted"> · {elapsed}</span> : null}
            {row.model ? <span className="text-muted"> · {row.model}</span> : null}
          </p>
          {row.reason ? <p className="text-[0.8125rem] leading-[1.5] text-needs">{row.reason}</p> : null}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {row.jobId ? (
            <button
              type="button"
              aria-expanded={open}
              onClick={() => setOpen((v) => !v)}
              className="inline-flex min-h-[2.75rem] items-center rounded-full border-[1.5px] border-text bg-text px-3.5 text-[0.8125rem] font-[560] text-bg transition-shadow duration-1 ease-out hover:shadow-[0_0_0_4px_var(--hi)]"
            >
              {open ? "Hide its words" : "Watch it think"}
            </button>
          ) : null}
          {row.actions}
        </div>
      </div>
      {p ? (
        <div
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={p.total}
          aria-valuenow={p.done}
          aria-label={`Step ${Math.min(p.done + 1, p.total)} of ${p.total}`}
          className="flex gap-1"
        >
          {Array.from({ length: p.total }, (_, i) => (
            <span
              key={i}
              className={`h-1.5 flex-1 rounded-full ${
                i < p.done ? "bg-text" : i === p.done && running ? "bg-hi ring-1 ring-text" : "bg-surface-3"
              }`}
            />
          ))}
        </div>
      ) : null}
      {open && row.jobId ? <LiveOutput jobId={row.jobId} /> : null}
    </li>
  );
}

/** Everything in flight, most active first. The first running job opens its live words. */
export function LiveWork({ rows, empty }: { rows: WorkRow[]; empty: ReactNode }) {
  if (rows.length === 0) return <>{empty}</>;
  const order = (r: WorkRow) => (r.status === "running" ? 0 : r.status === "paused" ? 2 : 1);
  const sorted = [...rows].sort((a, b) => order(a) - order(b));
  const firstRunning = sorted.find((r) => r.status === "running" && r.jobId)?.id;
  return (
    <ul className="flex flex-col divide-y divide-border border-y border-border">
      {sorted.map((r) => (
        <Row key={r.id} row={r} openFirst={r.id === firstRunning} />
      ))}
    </ul>
  );
}
