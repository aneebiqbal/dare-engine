"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Icon } from "@/components/icons";
import { LiveDot } from "@/components/work";
import { useActivityFeed } from "@/components/activity-provider";
import { useChromeStats } from "./state";

// A now-bar pill is narrow on a phone; long labels truncate. Give the common
// actions a short form rather than an ellipsis.
const SHORT_LABEL: Record<string, string> = {
  "Connect your computer": "Connect",
  "Create your first channel": "Create channel",
};

/** The categories the attention control names, in the creator's order. */
const KIND_LABEL: Record<string, string> = {
  worker_offline: "Device",
  waiting_for_worker: "Device",
  script_failed: "Failed scripts",
  research_failed: "Failed research",
  claims_need_verification: "Claims to check",
  script_awaiting_approval: "Scripts to approve",
  recording_missing: "Recording",
  stopped_runs: "Stopped runs",
};

/**
 * The attention control: a compact count that opens the real categories
 * (skill v6 §AH). It never shows a bare number, and it never repeats the
 * sidebar's navigation.
 */
function AttentionControl() {
  const stats = useChromeStats();
  const feed = useActivityFeed();
  const actions = feed?.snap?.actions ?? [];
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    const onDown = (e: MouseEvent) => {
      if (!(e.target instanceof HTMLElement && ref.current?.contains(e.target))) setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
    };
  }, [open]);

  const groups = actions.filter((a) => a.severity === "blocker" || a.severity === "warning");
  const tone = stats.working ? "accent" : groups.length ? "danger" : "muted";

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`${stats.needsYou} things need you. Open the list.`}
        className="inline-flex min-h-[2.75rem] items-center gap-2 rounded-full border border-border bg-surface px-3 py-1.5 text-xs ring-surface transition hover:bg-surface-2"
      >
        <LiveDot tone={tone} label={stats.working ? "Working" : groups.length ? "Needs you" : "Idle"} />
        <span className="hidden text-muted sm:inline">
          {stats.working
            ? `${stats.running} running${stats.queued ? ` · ${stats.queued} queued` : ""}`
            : groups.length
              ? `${stats.needsYou} needs you`
              : "Idle"}
        </span>
        <Icon name="arrow" size={12} className={`text-muted transition-transform duration-2 ease-out ${open ? "-rotate-90" : "rotate-90"}`} />
      </button>

      {open ? (
        <div
          role="menu"
          aria-label="What needs you"
          className="absolute right-0 top-full z-40 mt-2 w-[22rem] max-w-[calc(100vw-2rem)] overflow-hidden rounded-[14px] border border-border bg-surface shadow-float"
        >
          <p className="border-b border-border px-4 py-3 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
            What needs you
          </p>
          {groups.length === 0 ? (
            <p className="px-4 py-4 text-[0.8125rem] leading-[1.5] text-muted">
              Nothing needs you right now. New work appears here the moment it needs a decision.
            </p>
          ) : (
            <ul className="flex max-h-[60vh] flex-col overflow-y-auto">
              {groups.map((a) => (
                <li key={a.id}>
                  <Link
                    href={a.href ?? "/"}
                    role="menuitem"
                    onClick={() => setOpen(false)}
                    className="flex items-start gap-3 px-4 py-3 transition hover:bg-surface-2"
                  >
                    <span className="min-w-0 flex-1">
                      <span className="block text-[0.8125rem] font-medium leading-snug">
                        {a.title}
                      </span>
                      {a.detail ? (
                        <span className="mt-0.5 block text-[0.8125rem] leading-[1.5] text-muted">{a.detail}</span>
                      ) : null}
                    </span>
                    <span className="shrink-0 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                      {KIND_LABEL[a.kind] ?? "Attention"}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}
    </div>
  );
}

/**
 * The top bar is a now-bar, not a toolbar: where you are, the one thing worth
 * doing next, what needs you, and who you are. No row of buttons.
 */
export function Topbar({
  section,
  onOpenMenu,
  children,
}: {
  section: string;
  onOpenMenu: () => void;
  children?: React.ReactNode;
}) {
  const stats = useChromeStats();
  const next = stats.next;

  return (
    <header className="sticky top-0 z-30 flex items-center gap-3 border-b border-border bg-bg px-[clamp(1.25rem,4vw,3rem)] py-3">
      <button
        type="button"
        className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full border border-border bg-surface text-muted transition hover:text-text md:hidden"
        aria-label="Open menu"
        onClick={onOpenMenu}
      >
        <Icon name="menu" size={18} />
      </button>

      <p className="flex items-center gap-2 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
        <span aria-hidden className="h-2 w-2 shrink-0 rounded-full bg-hi ring-1 ring-text" />
        <span className="hidden sm:inline">{section}</span>
      </p>

      {/* The one next thing worth doing, from live state. */}
      <Link
        href={next.href}
        className={`group ml-1 inline-flex min-h-[2.75rem] w-full max-w-[46vw] flex-1 items-center gap-2.5 rounded-full border-[1.5px] px-3 py-2 text-sm font-medium transition duration-200 ease-out sm:w-auto sm:flex-none sm:max-w-none sm:px-3.5 ${
          next.tone === "needs"
            ? "border-text bg-text text-bg hover:shadow-[3px_3px_0_0_var(--hi)]"
            : "border-text bg-transparent text-text hover:bg-text hover:text-bg"
        }`}
      >
        <span className="truncate">
          <span className="sm:hidden">{SHORT_LABEL[next.label] ?? next.label}</span>
          <span className="hidden sm:inline">{next.label}</span>
        </span>
        <span aria-hidden className="hidden transition-transform duration-200 ease-out group-hover:translate-x-1 sm:inline">
          →
        </span>
      </Link>

      <div className="ml-auto flex items-center gap-2">
        <AttentionControl />
        {/* The assistant lives in the shell, not floating over the content. */}
        <button
          type="button"
          onClick={() => window.dispatchEvent(new CustomEvent("clipdesk:assistant:toggle"))}
          aria-label="Open assistant"
          title="Assistant"
          className="hidden h-11 w-11 items-center justify-center rounded-full border border-border bg-surface text-muted transition hover:text-text sm:flex"
        >
          <Icon name="spark" size={18} />
        </button>
        {children}
      </div>
    </header>
  );
}
