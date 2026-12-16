"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { api, type Me } from "@/lib/api";
import { Tour } from "./tour";
import { ActivityProvider } from "./activity-provider";
import { ActivityButton } from "./chrome/activity";
import { AssistantDock } from "./assistant-dock";
import { FeedbackButton } from "./feedback-button";
import { RailContextProvider } from "./right-rail";
import { Sidebar } from "./chrome/sidebar";
import { Topbar } from "./chrome/topbar";
import { sectionLabel } from "./chrome/sections";

/** Entry animation only for the page body, keyed by route — never the chrome. */

export function AppShell({ user, children }: { user: Me; children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  // Dedicated creative focus mode: the editor owns the viewport, so the global
  // sidebar, activity rail and assistant dock step aside (skill Part 10 C).
  const focusEditor = /^\/studio\/[^/]+\/edit\/?$/.test(pathname ?? "");
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);

  // The sidebar is hidden below `md`, so the collapsed flag only has a visual
  // effect on a wide viewport. Reading matchMedia during the initial state
  // would make the server (expanded) and the phone client (collapsed) disagree
  // and throw a hydration error, so it is applied after mount instead.
  useEffect(() => {
    const mq = window.matchMedia("(max-width: 1023px)");
    setCollapsed(mq.matches);
    const onChange = (e: MediaQueryListEvent) => setCollapsed(e.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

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
    <Sidebar
      user={user}
      collapsed={collapsed}
      onToggle={() => setCollapsed((v) => !v)}
      onReplayTour={() => setTourOpen(true)}
    />
  );

  const account = (
    <div className="relative" data-account-menu>
      <button
        type="button"
        data-tour="account-menu"
        onClick={() => setAccountOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={accountOpen}
        className="flex min-h-[2.75rem] items-center gap-2 rounded-full border border-border bg-surface px-3 py-1.5 text-sm transition hover:bg-surface-2"
      >
        <span
          aria-hidden="true"
          className="flex h-6 w-6 items-center justify-center rounded-full bg-hi text-[10px] font-semibold text-hi-ink"
        >
          {(user.display_name || user.email || "?").slice(0, 1).toUpperCase()}
        </span>
        <span className="sr-only sm:not-sr-only truncate">{user.display_name || user.email}</span>
      </button>
      {accountOpen && (
        <div
          role="menu"
          className="absolute right-0 top-full mt-2 w-60 rounded-md border border-border bg-surface p-1.5 shadow-float"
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
        {!focusEditor ? (
        <aside
          aria-label="Sidebar"
          className={`hidden shrink-0 border-r border-border bg-surface md:block ${
            collapsed ? "w-[5.5rem]" : "w-64"
          }`}
        >
          {sidebar}
        </aside>
        ) : null}

        {/* Mobile sidebar */}
        {!focusEditor && mobileOpen && (
          <div className="fixed inset-0 z-40 md:hidden" role="dialog" aria-modal="true" aria-label="Menu">
            <div className="absolute inset-0 bg-black/50" onClick={() => setMobileOpen(false)} />
            <aside aria-label="Sidebar menu" className="absolute left-0 top-0 h-full w-64 border-r border-border bg-surface">
              {sidebar}
            </aside>
          </div>
        )}

        <div className="flex min-w-0 flex-1 flex-col">
          {!focusEditor ? (
            <Topbar section={sectionLabel(pathname)} onOpenMenu={() => setMobileOpen(true)}>
              <span className="lg:hidden">
                <ActivityButton />
              </span>
              {account}
            </Topbar>
          ) : null}

          {/* The inspector is a sibling flex item and already takes its own
              width, so the page must not reserve it again: doing so squeezed
              the content to ~430px whenever the inspector was open. */}
          <main
            id="main-content"
            className={
              focusEditor
                ? "min-w-0 flex-1 overflow-hidden"
                : "min-w-0 flex-1 px-[clamp(1.25rem,4vw,3rem)] py-8 pb-20 md:pb-8"
            }
          >
            <div key={pathname} className="animate-entry">
              {children}
            </div>
          </main>
        </div>

        {/* Mission 027: the permanent right rail is gone. Activity is a
            temporary panel from the top bar; the assistant is a floating dock.
            The creative canvas owns the width. */}
        {!focusEditor ? <AssistantDock /> : null}

        {tourOpen && <Tour tourId={user.role === "admin" ? "admin" : "creator"} onClose={() => setTourOpen(false)} />}

        {/* Mission 024: report a problem from anywhere, tied to this page and build. */}
        {!focusEditor ? <FeedbackButton /> : null}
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
        <span className="folio">{eyebrow}</span>
        <h1 className="app-h1 break-words">{title}</h1>
      </div>
      {action}
    </header>
  );
}

export function RoleBadge({ role }: { role: string }) {
  return <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">{role}</span>;
}
