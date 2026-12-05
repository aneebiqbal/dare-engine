"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { Icon } from "@/components/icons";
import { Logo } from "@/components/landing/primitives";
import { AgentDots } from "@/components/agent-dots";
import { ThemeToggle } from "@/components/theme";
import { LiveDot } from "@/components/work";
import { useChromeStats } from "./state";

/**
 * The desk's left rail.
 *
 * Not a feature list: the creator's workflow, in the order they actually work,
 * with live state on every row. Research carries the run indicator, Ideas and
 * Production carry their counts, and the bottom of the rail is the always-on
 * "what is happening" card rather than a pile of buttons.
 */

type Row = {
  href: string;
  label: string;
  icon: string;
  /** Live badge: a count, or true for a pulsing dot. */
  badge?: number | "live";
};

const GROUPS: { label: string; rows: Row[] }[] = [
  {
    label: "Decide",
    rows: [
      { href: "/", label: "Today", icon: "grid" },
      { href: "/research", label: "Ideas", icon: "spark" },
      { href: "/research", label: "Research", icon: "search" },
    ],
  },
  {
    label: "Make",
    rows: [
      { href: "/lab", label: "Creative Lab", icon: "wand" },
      { href: "/production", label: "Production", icon: "film" },
      { href: "/clips", label: "Library", icon: "clips" },
    ],
  },
  {
    label: "Set up",
    rows: [
      { href: "/channels", label: "Channels", icon: "layers" },
      { href: "/settings", label: "Settings", icon: "gear" },
    ],
  },
];

const ADMIN_ROW: Row = { href: "/admin/overview", label: "Operations", icon: "chart" };

function CountBadge({ n }: { n: number }) {
  return (
    <span className="ml-auto rounded-full bg-surface-2 px-2 py-0.5 font-mono text-[10px] leading-none text-muted">
      {n}
    </span>
  );
}

function RowLink({ row, active, collapsed }: { row: Row; active: boolean; collapsed: boolean }) {
  return (
    <Link
      href={row.href}
      aria-current={active ? "page" : undefined}
      aria-label={collapsed ? row.label : undefined}
      title={collapsed ? row.label : undefined}
      className={`group flex items-center gap-2.5 rounded-full px-3 py-2.5 text-sm transition duration-1 ease-out ${
        active ? "bg-surface-2 text-text" : "text-muted hover:bg-surface-2 hover:text-text"
      } ${collapsed ? "justify-center" : ""}`}
    >
      <span className={`w-5 shrink-0 text-center ${active ? "text-text" : "text-muted"}`}>
        <Icon name={row.icon} size={16} />
      </span>
      {!collapsed && <span className="min-w-0 flex-1 truncate">{row.label}</span>}
      {!collapsed && row.badge === "live" ? (
        <span aria-hidden className="h-1.5 w-1.5 shrink-0 rounded-full bg-hi ring-1 ring-text animate-live" />
      ) : null}
      {!collapsed && typeof row.badge === "number" && row.badge > 0 ? <CountBadge n={row.badge} /> : null}
      {collapsed && typeof row.badge === "number" && row.badge > 0 ? (
        <span className="sr-only">({row.badge})</span>
      ) : null}
    </Link>
  );
}

export function Sidebar({
  user,
  collapsed,
  onToggle,
  onReplayTour,
}: {
  user: { display_name?: string | null; email?: string | null; role?: string };
  collapsed: boolean;
  onToggle: () => void;
  onReplayTour: () => void;
}) {
  const pathname = usePathname();
  const stats = useChromeStats();

  // The badges are live, so the rows are rebuilt from state rather than constants.
  const groups = GROUPS.map((g) => ({
    ...g,
    rows: g.rows.map((r) => {
      if (r.label === "Ideas") return { ...r, badge: stats.readyIdeas };
      if (r.label === "Research") return { ...r, badge: stats.researchLive ? ("live" as const) : undefined };
      if (r.label === "Production") return { ...r, badge: stats.productionLive ? ("live" as const) : undefined };
      return r;
    }),
  }));

  const is = (href: string) =>
    href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);

  const now = stats.working
    ? `${stats.running} running${stats.queued ? ` · ${stats.queued} queued` : ""}`
    : stats.needsYou
      ? `${stats.needsYou} needs you`
      : "Idle";

  return (
    <div className="flex h-full flex-col gap-5 p-4">
      <div className="flex items-center justify-between gap-3 px-1">
        <Link href="/" className="flex min-w-0 items-center gap-2.5" aria-label="Clipdesk home">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-hi text-hi-ink ring-1.5 ring-text">
            <Logo size={18} />
          </span>
          {!collapsed && (
            <span className="flex min-w-0 flex-col leading-none">
              <span className="font-display text-base font-bold tracking-tight">clipdesk</span>
              <span className="mt-1.5 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                Creator OS
              </span>
            </span>
          )}
        </Link>
        {!collapsed && <AgentDots working={stats.working} label="Agent status" />}
        <button
          type="button"
          onClick={onToggle}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className="hidden shrink-0 rounded-full border border-border p-2 text-muted transition duration-1 ease-out hover:bg-surface-2 hover:text-text md:block"
        >
          {collapsed ? "»" : "«"}
        </button>
      </div>

      <nav className="flex flex-col gap-4" aria-label="Primary">
        {groups.map((g) => (
          <div key={g.label} className="flex flex-col gap-1">
            {!collapsed && (
              <p className="px-3 pb-1 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                {g.label}
              </p>
            )}
            {g.rows.map((r) => (
              <RowLink key={r.label} row={r} active={is(r.href)} collapsed={collapsed} />
            ))}
            {g.label === "Set up" && user.role === "admin" ? (
              <RowLink row={ADMIN_ROW} active={is(ADMIN_ROW.href)} collapsed={collapsed} />
            ) : null}
          </div>
        ))}
      </nav>

      <div className="mt-auto flex flex-col gap-3">
        {/* The always-on now card: what is happening, in one glance. */}
        <div className="flex flex-col gap-2 rounded-md border border-border bg-surface p-3">
          <div className="flex items-center gap-2">
            <LiveDot tone={stats.working ? "accent" : "muted"} label={stats.working ? "Working" : "Idle"} />
            {!collapsed && (
              <span className="min-w-0 flex-1 truncate text-xs font-medium text-text">{now}</span>
            )}
          </div>
          {!collapsed && (
            <div className="flex flex-wrap gap-1.5">
              {stats.readyIdeas > 0 ? (
                <span className="rounded-full bg-hi px-2 py-0.5 font-mono text-[10px] leading-none text-hi-ink">
                  {stats.readyIdeas} ideas ready
                </span>
              ) : null}
              {stats.needsYou > 0 ? (
                <span className="rounded-full bg-danger-soft px-2 py-0.5 font-mono text-[10px] leading-none text-danger">
                  {stats.needsYou} to handle
                </span>
              ) : null}
              {stats.activeTotal === 0 && stats.needsYou === 0 ? (
                <span className="text-[11px] text-muted">Nothing waiting on you.</span>
              ) : null}
            </div>
          )}
        </div>

        <button
          type="button"
          onClick={onReplayTour}
          className={`flex items-center gap-2.5 rounded-full border-[1.5px] border-text px-3 py-2 text-xs font-medium text-text transition duration-1 ease-out hover:bg-text hover:text-bg ${
            collapsed ? "justify-center" : ""
          }`}
        >
          {collapsed ? "?" : "How it works"}
        </button>

        <div className="flex items-center justify-between px-2">
          <ThemeToggle />
          {!collapsed && (
            <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
              {user.role ?? "creator"}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

export function SidebarNode({ children }: { children: ReactNode }) {
  return <>{children}</>;
}
