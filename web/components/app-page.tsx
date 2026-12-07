import type { ReactNode } from "react";
import { ShellHeader } from "./shell";
import { FirstVisitHint } from "./first-visit-hint";
import type { Me } from "@/lib/types";

/**
 * Page frame inside the persistent `AppShell` (mounted once by `AppChrome`).
 * Do not wrap another shell here — that remounted Activity and the chrome on
 * every navigation and was the primary source of app-wide flicker.
 */
export function AppPage({
  user: _user,
  eyebrow,
  title,
  action,
  header = true,
  children,
}: {
  user: Me;
  eyebrow: string;
  title: string;
  action?: ReactNode;
  /** Rebuilt pages render their own `WorkHeader` (with live status) instead. */
  header?: boolean;
  children: ReactNode;
}) {
  return (
    <div className="mx-auto flex w-full max-w-[96rem] flex-col gap-12">
      {header ? <ShellHeader eyebrow={eyebrow} title={title} action={action} /> : null}
      <FirstVisitHint />
      {children}
    </div>
  );
}
