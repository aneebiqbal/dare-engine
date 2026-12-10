"use client";

import Link from "next/link";
import { Icon } from "@/components/icons";
import { AgentDots } from "@/components/agent-dots";
import { LiveDot } from "@/components/work";
import { useChromeStats } from "./state";

// A now-bar pill is narrow on a phone; long labels truncate. Give the common
// actions a short form rather than an ellipsis.
const SHORT_LABEL: Record<string, string> = {
  "Connect your computer": "Connect",
  "Create your first channel": "Create channel",
};

/**
 * The top bar is a now-bar, not a toolbar: where you are, the one thing worth
 * doing next, what is happening, and who you are. No row of buttons.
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
    <header className="sticky top-0 z-30 flex items-center gap-3 overflow-hidden border-b border-border bg-bg px-[clamp(1.25rem,4vw,3rem)] py-3">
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
        <span className="hidden items-center gap-2 rounded-full bg-surface px-3 py-1.5 text-xs ring-surface md:flex">
          <LiveDot tone={stats.working ? "accent" : "muted"} label={stats.working ? "Working" : "Idle"} />
          <span className="text-muted">
            {stats.working
              ? `${stats.running} running${stats.queued ? ` · ${stats.queued} queued` : ""}`
              : stats.needsYou
                ? `${stats.needsYou} needs you`
                : "Idle"}
          </span>
        </span>
        {/* The Activity remote already carries this state; keep it off the
            phone bar so the next action is never truncated. */}
        <span className="hidden sm:block">
          <AgentDots working={stats.working} label="Agent status" />
        </span>
        {children}
      </div>
    </header>
  );
}
