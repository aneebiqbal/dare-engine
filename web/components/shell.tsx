"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { api, type Me } from "@/lib/api";
import { Tour } from "./tour";
import { ThemeToggle } from "./theme";
import { Icon } from "./icons";
import { Badge, Button, Eyebrow } from "./ui";
import { Logo } from "./landing/primitives";
import { ActivityProvider, useActivityFeed } from "./activity-provider";
import { effectiveStatus } from "@/lib/dashboard-api";
import { LiveDot } from "./work";
import { AgentDots } from "./agent-dots";
import { ActivityButton, ContextRail } from "./context-rail";
import { AssistantDock } from "./assistant-dock";
import { RailContextProvider } from "./right-rail";

type NavItem = { href: string; label: string; icon: string };

// One navigation for every role. Admin tools live under Settings → Advanced;
// retired gaming-first pages are redirected in next.config.mjs.
const NAV: NavItem[] = [
  { href: "/", label: "Today", icon: "grid" },
  { href: "/channels", label: "Channels", icon: "layers" },
  { href: "/discover", label: "Discover", icon: "target" },
  { href: "/research", label: "Research", icon: "search" },
  { href: "/lab", label: "Creative Lab", icon: "spark" },
  { href: "/production", label: "Production", icon: "film" },
  { href: "/clips", label: "Library", icon: "film" },
  { href: "/settings", label: "Settings", icon: "gear" },
];

// Admins also get the operations dashboard at `/admin` and `/admin/overview`.
const ADMIN_NAV: NavItem = { href: "/admin/overview", label: "Operations", icon: "chart" };
// Admin pages the operations dashboard links into light it up; every other
// admin tool lives under Settings.
const OPERATIONS_PAGES = ["/admin", "/admin/overview", "/admin/jobs", "/admin/local-workers"];

// Deep pages that have no nav entry of their own light up their new home.
const HOME_OF: [string, string][] = [
  ["/export", "/production"],
  ["/creators", "/channels"],
];

const under = (pathname: string, prefix: string) => pathname === prefix || pathname.startsWith(`${prefix}/`);

// The header's section index: a lime dot with an ink ring before a mono label,
// matching the launch page's section markers.
const SECTION: [string, string][] = [
  ["/channels", "Channels"],
  ["/research", "Research"],
  ["/lab", "Creative Lab"],
  ["/production", "Production"],
  ["/clips", "Library"],
  ["/settings", "Settings"],
  ["/admin", "Operations"],
];

function sectionLabel(pathname: string): string {
  if (pathname === "/") return "Today";
  const hit = SECTION.find(([prefix]) => under(pathname, prefix));
  return hit ? hit[1] : "Today";
}

/** Live "what is happening right now", shared by the topbar and the sidebar. */
function useWorking() {
  const feed = useActivityFeed();
  return (feed?.snap?.active ?? []).some((a) => effectiveStatus(a) === "running");
}
function NowStat({ compact = false }: { compact?: boolean }) {
  const feed = useActivityFeed();
  const snap = feed?.snap ?? null;
  const active = snap?.active ?? [];
  const running = active.filter((a) => effectiveStatus(a) === "running").length;
  const queued = active.length - running;
  if (active.length === 0) {
    return compact ? (
      <p className="px-2 text-[11px] text-muted">Idle — nothing running.</p>
    ) : null;
  }
  const label = `${running ? `${running} running` : ""}${running && queued ? " · " : ""}${
    queued ? `${queued} queued` : ""
  }`;
  return (
    <span
      className={
        compact
          ? "flex items-center gap-2 rounded-full bg-surface px-2.5 py-1 text-[11px] ring-surface"
          : "flex items-center gap-2 rounded-full bg-surface px-3 py-1.5 text-xs ring-surface"
      }
    >
      <LiveDot tone={running ? "accent" : "muted"} label={running ? "Running" : "Queued"} />
      <span className="text-muted">{label}</span>
    </span>
  );
}

function isActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  if (href === ADMIN_NAV.href) return OPERATIONS_PAGES.some((p) => under(pathname, p));
  if (under(pathname, href)) return true;
  if (OPERATIONS_PAGES.some((p) => under(pathname, p))) return false;
  return HOME_OF.some(([prefix, home]) => home === href && under(pathname, prefix));
}

export function AppShell({ user, children }: { user: Me; children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);

  useEffect(() => {
    const open = () => setTourOpen(true);
    window.addEventListener("clipdesk:tour", open);
    return () => window.removeEventListener("clipdesk:tour", open);
  }, []);

  // First sign-in: open the tour on the dashboard unless it was finished or
  // skipped. It does not follow the user to every page.
  useEffect(() => {
    if (pathname !== "/") return;
    const tourId = user.role === "admin" ? "admin" : "creator";
    api
      .tours()
      .then((list) => {
        const progress = list.find((t) => t.tour_id === tourId);
        if (!progress || (!progress.completed && !progress.skipped)) setTourOpen(true);
      })
      .catch(() => {});
  }, [user.role, pathname]);

  useEffect(() => {
    setMobileOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!mobileOpen && !accountOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMobileOpen(false);
        setAccountOpen(false);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [mobileOpen, accountOpen]);

  useEffect(() => {
    if (!accountOpen) return;
    const onDown = (e: MouseEvent) => {
      const target = e.target;
      if (!(target instanceof HTMLElement && target.closest("[data-account-menu]"))) {
        setAccountOpen(false);
      }
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [accountOpen]);

  const signOut = async () => {
    try {
      await api.signOut();
    } finally {
      router.push("/signin");
    }
  };

  const sidebar = (
    <div className="flex h-full flex-col gap-5 p-4">
      <div className="flex items-center justify-between gap-3 px-1">
        <Link href="/" className="flex items-center gap-2.5" aria-label="Clipdesk home">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-hi text-hi-ink ring-1.5 ring-text">
            <Logo size={18} />
          </span>
          <span className="flex min-w-0 flex-col leading-none">
            <span className="font-display text-base font-bold tracking-tight">clipdesk</span>
            <span className="folio mt-1.5">Creator OS</span>
          </span>
          <AgentDots working={useWorking()} label="Agent status" />
        </Link>
        <button
          type="button"
          onClick={() => setCollapsed((v) => !v)}
          aria-label={collapsed ? "» Expand sidebar" : "« Collapse sidebar"}
          className="hidden rounded-full border border-border p-2 text-muted transition duration-1 ease-out hover:bg-surface-2 hover:text-text md:block"
        >
          {collapsed ? "»" : "«"}
        </button>
      </div>

      <div className="flex flex-col gap-1">
        <p className="folio px-3 pb-1">Workspace</p>
        <nav className="flex flex-col gap-1" aria-label="Primary">
          {(user.role === "admin" ? [...NAV.slice(0, -1), ADMIN_NAV, NAV[NAV.length - 1]] : NAV).map((item) => {
            const active = isActive(pathname, item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                data-tour={`nav-${item.label.toLowerCase()}`}
                aria-current={active ? "page" : undefined}
                aria-label={collapsed ? item.label : undefined}
                className={`flex items-center gap-2.5 rounded-full px-3 py-2.5 text-sm transition duration-1 ease-out ${
                  active
                    ? "bg-surface-2 text-text"
                    : "text-muted hover:bg-surface-2 hover:text-text"
                } ${collapsed ? "justify-center" : ""}`}
              >
                <span className={`w-5 text-center ${active ? "text-text" : "text-muted"}`}>
                  <Icon name={item.icon} size={16} />
                </span>
                {active && !collapsed ? (
                  <span aria-hidden className="h-1.5 w-1.5 shrink-0 rounded-full bg-hi ring-1 ring-text" />
                ) : null}
                {!collapsed && <span>{item.label}</span>}
              </Link>
            );
          })}
        </nav>
      </div>

      <div className="mt-auto flex flex-col gap-1">
        <p className="folio px-3 pb-1">Now</p>
        <div className="px-1 pb-1">
          <NowStat compact />
        </div>
        <p className="folio px-3 pb-1 pt-2">Account</p>
        <Button
          variant="outline"
          size="sm"
          data-tour="help-button"
          onClick={() => setTourOpen(true)}
          className={collapsed ? "justify-center" : ""}
        >
          {collapsed ? "?" : "Replay tour"}
        </Button>
        <div className="flex items-center justify-between px-2 pt-1">
          <ThemeToggle />
          <span className="folio">
            {collapsed ? "" : user.role}
          </span>
        </div>
      </div>
    </div>
  );

  return (
    <ActivityProvider>
      <RailContextProvider>
      <div className="flex min-h-[100dvh]">
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-sm focus:border focus:border-border focus:bg-hi focus:px-4 focus:py-2 focus:text-sm focus:text-hi-ink"
        >
          Skip to content
        </a>
        {/* Desktop sidebar */}
        <aside
          aria-label="Sidebar"
          className={`hidden shrink-0 border-r border-border bg-surface md:block ${
            collapsed ? "w-16" : "w-64"
          }`}
        >
          {sidebar}
        </aside>

        {/* Mobile sidebar */}
        {mobileOpen && (
          <div
            className="fixed inset-0 z-40 md:hidden"
            role="dialog"
            aria-modal="true"
            aria-label="Menu"
          >
            <div className="absolute inset-0 bg-black/50" onClick={() => setMobileOpen(false)} />
            <aside aria-label="Sidebar menu" className="absolute left-0 top-0 h-full w-64 border-r border-border bg-surface">
              {sidebar}
            </aside>
          </div>
        )}

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-30 flex items-center gap-3 border-b border-border bg-bg px-[clamp(1.25rem,4vw,3rem)] py-3">
            <button
              type="button"
              className="flex h-11 w-11 items-center justify-center rounded-full border border-border bg-surface text-muted transition hover:text-text md:hidden"
              aria-label="Open menu"
              onClick={() => setMobileOpen(true)}
            >
              <Icon name="menu" size={18} />
            </button>
            <p className="cd-index hidden sm:inline-flex" aria-hidden="true">
              {sectionLabel(pathname)}
            </p>
            <NowStat />
            <AgentDots working={useWorking()} className="hidden sm:inline-flex" />
            <div className="ml-auto">
              <ActivityButton />
            </div>
            <div className="relative" data-account-menu>
              <button
                type="button"
                data-tour="account-menu"
                onClick={() => setAccountOpen((v) => !v)}
                aria-haspopup="menu"
                aria-expanded={accountOpen}
                className="flex items-center gap-2 rounded-full border border-border bg-surface px-3 py-1.5 text-sm transition hover:bg-surface-2"
              >
                <span
                  aria-hidden="true"
                  className="flex h-6 w-6 items-center justify-center rounded-full bg-accent-soft text-[10px] font-semibold text-accent"
                >
                  {(user.display_name || user.email || "?").slice(0, 1).toUpperCase()}
                </span>
                <span className="truncate">{user.display_name || user.email}</span>
              </button>
              {accountOpen && (
                <div
                  role="menu"
                  className="absolute right-0 top-full mt-2 w-56 rounded-lg border border-border bg-surface p-1.5 shadow-float"
                >
                  <Link
                    href="/settings"
                    role="menuitem"
                    className="block rounded-md px-4 py-2.5 text-sm text-muted hover:bg-surface-2 hover:text-text"
                  >
                    Account settings
                  </Link>
                  <Link
                    href="/help"
                    role="menuitem"
                    className="block rounded-md px-4 py-2.5 text-sm text-muted hover:bg-surface-2 hover:text-text"
                  >
                    Help and tours
                  </Link>
                  <button
                    role="menuitem"
                    onClick={() => void api.signOutAll().then(() => router.push("/signin"))}
                    className="block w-full rounded-md px-4 py-2.5 text-left text-sm text-muted hover:bg-surface-2 hover:text-text"
                  >
                    Sign out everywhere
                  </button>
                  <button
                    role="menuitem"
                    onClick={signOut}
                    className="block w-full rounded-md px-4 py-2.5 text-left text-sm text-danger hover:bg-surface-2"
                  >
                    Sign out
                  </button>
                </div>
              )}
            </div>
          </header>

          <main
            id="main-content"
            className="min-w-0 flex-1 animate-entry px-[clamp(1.25rem,4vw,3rem)] py-8 pb-20"
          >
            {children}
          </main>
        </div>

        {/* Live visibility and control of what the AI is doing, on every page. */}
        <ContextRail />

        {/* Chat with the assistant from anywhere: suggest topics, steer a run. */}
        <AssistantDock />

        {tourOpen && <Tour tourId={user.role === "admin" ? "admin" : "creator"} onClose={() => setTourOpen(false)} />}
      </div>
      </RailContextProvider>
    </ActivityProvider>
  );
}

export function ShellHeader({
  eyebrow,
  title,
  action,
}: {
  eyebrow: string;
  title: ReactNode;
  action?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div className="flex min-w-0 flex-col gap-3">
        <Eyebrow>{eyebrow}</Eyebrow>
        <h1 className="app-h1 break-words">{title}</h1>
      </div>
      {action}
    </header>
  );
}

export function RoleBadge({ role }: { role: string }) {
  return <Badge tone={role === "admin" ? "accent" : "muted"}>{role}</Badge>;
}
