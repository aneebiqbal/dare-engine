"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import type { Me } from "@/lib/types";
import { AppShell } from "./shell";

/**
 * Persistent application chrome.
 *
 * Every authenticated page used to mount its own `AppShell` via `AppPage`, so a
 * soft navigation remounted the Activity provider, sidebar, topbar and remote.
 * That restarted entry animations, dropped focus, and re-subscribed polls.
 *
 * The shell now lives once under the root layout. Public routes and signed-out
 * visitors render children alone; signed-in desk routes keep one shell for the
 * whole session.
 */

const PUBLIC_EXACT = new Set([
  "/signin",
  "/signup",
  "/forgot",
  "/reset",
  "/verify",
  "/landing",
  "/privacy",
  "/terms",
  "/pricing",
  "/styleguide",
  "/leaderboard",
  "/remote",
]);

function isPublicPath(pathname: string | null): boolean {
  if (!pathname) return true;
  if (PUBLIC_EXACT.has(pathname)) return true;
  if (pathname.startsWith("/landing/")) return true;
  if (pathname.startsWith("/m/")) return true;
  if (pathname.startsWith("/creators/")) return true;
  if (pathname.startsWith("/signin")) return true;
  if (pathname.startsWith("/signup")) return true;
  return false;
}

export function AppChrome({ user, children }: { user: Me | null; children: ReactNode }) {
  const pathname = usePathname();
  if (!user || isPublicPath(pathname)) return children;
  return <AppShell user={user}>{children}</AppShell>;
}
