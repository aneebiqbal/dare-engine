"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { Icon } from "@/components/icons";
import { Logo } from "@/components/landing/primitives";
import { ThemeToggle } from "@/components/theme";
import { dashboardApi, type DashboardChannel } from "@/lib/dashboard-api";
import { useChromeStats } from "./state";
import { isActive, navFor, workspaceFor, type NavRow } from "./nav-model";

/**
 * The desk's left rail.
 *
 * Two desks share it (see nav-model): the creator's workflow, in the order
 * they actually work, and the platform command center for admins. Rows carry
 * live state; what is running lives in the Activity panel, not here.
 */

type Row = NavRow & {
  /** Live badge: a count, or "live" for a pulsing dot. */
  live?: number | "live";
};

/**
 * The selected channel, always visible and one tap away (skill v5 §U). Uses
 * the live dashboard snapshot, so a channel with running work carries a live
 * dot. Collapsed mode keeps the rail to icons and drops this block.
 */
function ChannelSection({
  channels,
  collapsed,
  pathname,
}: {
  channels: DashboardChannel[] | null;
  collapsed: boolean;
  pathname: string;
}) {
  if (collapsed) return null;
  const loading = channels === null;
  const list = channels ?? [];
  return (
    <div className="flex flex-col gap-0.5">
      <p className="px-3 pb-1 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">Channel</p>
      {/* The slot keeps the height of the four rows the rail can show, so the
          nav below never moves when the channel list arrives (CLS). */}
      <div className="flex min-h-[11.5rem] flex-col gap-0.5">
        {loading
          ? [0, 1, 2, 3].map((i) => (
              <div
                key={i}
                aria-hidden
                className="flex min-h-[2.75rem] animate-pulse items-center gap-2.5 rounded-full px-3 py-2.5"
              >
                <span className="h-6 w-6 shrink-0 rounded-full bg-surface-2" />
                <span className="flex min-w-0 flex-1 flex-col gap-1.5">
                  <span className="h-2.5 w-24 rounded-full bg-surface-2" />
                  <span className="h-2 w-16 rounded-full bg-surface-2" />
                </span>
              </div>
            ))
          : list.length === 0
            ? (
              <Link
                href="/channels/new"
                className="flex min-h-[2.75rem] items-center gap-2.5 rounded-full px-3 py-2.5 text-sm text-muted transition duration-1 ease-out hover:bg-surface-2 hover:text-text"
              >
                <span className="w-5 shrink-0 text-center text-accent" aria-hidden>
                  <Icon name="plus" size={15} />
                </span>
                <span className="min-w-0 flex-1 truncate">Add a channel</span>
              </Link>
            )
            : list.slice(0, 4).map((c) => {
                const href = `/channels/${c.id}`;
                const active = pathname === href || pathname.startsWith(`${href}/`);
                return (
                  <Link
                    key={c.id}
                    href={href}
                    aria-current={active ? "page" : undefined}
                    className={`group flex min-h-[2.75rem] items-center gap-2.5 rounded-full px-3 py-2.5 text-sm transition duration-1 ease-out ${
                      active ? "bg-surface-2 text-text" : "text-muted hover:bg-surface-2 hover:text-text"
                    }`}
                  >
                    <span
                      aria-hidden
                      className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[10px] font-semibold"
                      style={{
                        background: c.avatar_color ?? "var(--surface-3)",
                        color: "var(--text)",
                      }}
                    >
                      {(c.name || "?").slice(0, 1).toUpperCase()}
                    </span>
                    <span className="flex min-w-0 flex-1 flex-col">
                      <span className="truncate">{c.name}</span>
                      {c.handle ? <span className="truncate text-[11px] text-muted">{c.handle}</span> : null}
                    </span>
                    {c.active_runs > 0 ? (
                      <span aria-hidden className="h-1.5 w-1.5 shrink-0 rounded-full bg-hi ring-1 ring-text animate-live" />
                    ) : null}
                  </Link>
                );
              })}
        {!loading && list.length > 6 ? (
          <Link
            href="/channels"
            className="flex min-h-[2.75rem] items-center px-3 text-xs text-muted hover:text-text"
          >
            All {list.length} channels
          </Link>
        ) : null}
      </div>
    </div>
  );
}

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
      className={`group flex min-h-[2.75rem] items-center gap-2.5 rounded-full px-3 py-2.5 text-sm transition duration-1 ease-out ${
        active ? "bg-surface-2 text-text" : "text-muted hover:bg-surface-2 hover:text-text"
      } ${collapsed ? "justify-center" : ""}`}
    >
      <span className={`w-5 shrink-0 text-center ${active ? "text-text" : "text-muted"}`}>
        <Icon name={row.icon} size={16} />
      </span>
      {!collapsed && <span className="min-w-0 flex-1 truncate">{row.label}</span>}
      {!collapsed && row.live === "live" ? (
        <span aria-hidden className="h-1.5 w-1.5 shrink-0 rounded-full bg-hi ring-1 ring-text animate-live" />
      ) : null}
      {!collapsed && typeof row.live === "number" && row.live > 0 ? <CountBadge n={row.live} /> : null}
      {collapsed && typeof row.live === "number" && row.live > 0 ? (
        <span className="sr-only">({row.live})</span>
      ) : null}
    </Link>
  );
}

export function Sidebar({
  user,
  collapsed,
  onToggle,
}: {
  user: { display_name?: string | null; email?: string | null; role?: string };
  collapsed: boolean;
  onToggle: () => void;
  /** Kept for callers; the tour now opens from the account menu (Help and tours). */
  onReplayTour?: () => void;
}) {
  const pathname = usePathname();
  const stats = useChromeStats();
  const [channels, setChannels] = useState<DashboardChannel[] | null>(null);

  useEffect(() => {
    dashboardApi
      .dashboard()
      .then((d) => setChannels(d.channels))
      .catch(() => setChannels([]));
  }, []);

  const workspace = workspaceFor(pathname);
  const isAdmin = user.role === "admin";

  // The badges are live, so the rows are rebuilt from state rather than constants.
  const badge = (r: NavRow): Row["live"] => {
    if (r.badge === "readyIdeas") return stats.readyIdeas;
    if (r.badge === "readyScripts") return stats.readyScripts;
    if (r.badge === "needsYou") return stats.needsYou;
    if (r.badge === "researchLive") return stats.researchLive ? "live" : undefined;
    if (r.badge === "productionLive") return stats.productionLive ? "live" : undefined;
    return undefined;
  };
  const groups = navFor(user.role, pathname).map((g) => ({
    ...g,
    rows: g.rows.map((r): Row => ({ ...r, live: badge(r) })),
  }));

  return (
    <div className="sticky top-0 flex h-[100dvh] flex-col gap-5 p-4">
      <div className="flex items-center justify-between gap-3 px-1">
        <Link href="/" className="flex min-h-[2.75rem] min-w-0 flex-1 items-center gap-2.5">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-hi text-hi-ink ring-1.5 ring-text">
            <Logo size={18} />
          </span>
          {!collapsed && (
            <span className="flex min-w-0 flex-col leading-none">
              <span className="whitespace-nowrap font-display text-base font-bold tracking-tight">clipdesk</span>
              <span className="mt-1.5 whitespace-nowrap font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                {workspace === "admin" ? "Command" : "Creator OS"}
              </span>
            </span>
          )}
        </Link>
        <button
          type="button"
          onClick={onToggle}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className="hidden shrink-0 rounded-full border border-border p-2 text-muted transition duration-1 ease-out hover:bg-surface-2 hover:text-text md:block min-h-[2.75rem] min-w-[2.75rem]"
        >
          {collapsed ? "»" : "«"}
        </button>
      </div>

      {/* Admins hold two desks. Creators never see this switch. */}
      {isAdmin && !collapsed ? (
        <div role="group" aria-label="Workspace" className="flex gap-1 rounded-full bg-surface-2 p-1 ring-1 ring-border">
          {(
            [
              ["creator", "/", "My desk"],
              ["admin", "/admin/overview", "Command"],
            ] as const
          ).map(([id, href, label]) => (
            <Link
              key={id}
              href={href}
              aria-current={workspace === id ? "true" : undefined}
              className={`flex min-h-[2.75rem] flex-1 items-center justify-center rounded-full px-3 text-sm transition-colors duration-1 ease-out ${
                workspace === id ? "bg-text font-medium text-bg" : "text-muted hover:text-text"
              }`}
            >
              {label}
            </Link>
          ))}
        </div>
      ) : null}

      <nav className="-mr-2 flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto pr-2" aria-label="Primary">
        {workspace === "creator" ? (
          <ChannelSection channels={channels} collapsed={collapsed} pathname={pathname} />
        ) : null}
        {groups.filter((g) => !g.secondary).map((g) => (
          <div key={g.label} className="flex flex-col gap-0.5">
            {!collapsed && (
              <p className="px-3 pb-1 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                {g.label}
              </p>
            )}
            {g.rows.map((r) => (
              <RowLink key={r.href} row={r} active={isActive(r, pathname)} collapsed={collapsed} />
            ))}
          </div>
        ))}
        {groups.some((g) => g.secondary) ? (
          <details className="group flex flex-col gap-0.5">
            <summary className="flex min-h-[2.75rem] cursor-pointer list-none items-center rounded-full px-3 py-2.5 text-sm text-muted transition duration-1 ease-out hover:bg-surface-2 hover:text-text">
              <span className={`w-5 shrink-0 text-center ${collapsed ? "" : ""}`}>
                <Icon name="dots" size={16} />
              </span>
              {!collapsed && <span className="min-w-0 flex-1">More</span>}
              {!collapsed && (
                <Icon name="arrow" size={12} className="transition-transform duration-2 ease-out group-open:-rotate-90" />
              )}
            </summary>
            {!collapsed &&
              groups
                .filter((g) => g.secondary)
                .flatMap((g) => g.rows)
                .map((r) => (
                  <RowLink key={r.href} row={r} active={isActive(r, pathname)} collapsed={false} />
                ))}
            {collapsed &&
              groups
                .filter((g) => g.secondary)
                .flatMap((g) => g.rows)
                .map((r) => (
                  <RowLink key={r.href} row={r} active={isActive(r, pathname)} collapsed />
                ))}
          </details>
        ) : null}
        {isAdmin && collapsed ? (
          <RowLink
            row={
              workspace === "admin"
                ? { href: "/", label: "My desk", icon: "grid" }
                : { href: "/admin/overview", label: "Command center", icon: "chart" }
            }
            active={false}
            collapsed
          />
        ) : null}
      </nav>

      <div className="flex flex-col gap-3">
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
