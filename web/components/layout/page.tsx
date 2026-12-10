import type { ReactNode } from "react";

/**
 * Shared layout primitives (skill v6 Part 7).
 *
 * One page declares a layout *mode*; the mode decides how much of the available
 * workspace it may use. A page never hardcodes a narrow wrapper on a wide
 * screen, and the shell never double-counts the inspector's width.
 */

export type LayoutMode =
  | "dashboard"
  | "workspace"
  | "reading"
  | "production"
  | "operational"
  | "focus";

/**
 * The widest a mode may stretch. `null` means "use the whole workspace" —
 * dashboards, production surfaces and operational tables should fill it.
 * Only a reading surface takes a controlled measure.
 */
const MODE_MAX: Record<LayoutMode, string | null> = {
  dashboard: null,
  workspace: null,
  reading: "76rem",
  production: null,
  operational: null,
  focus: null,
};

/**
 * The page container: the shell's gutter plus the mode's ceiling and the
 * vertical rhythm (48px between sections, per the space scale).
 */
export function Workbench({
  mode,
  children,
  className = "",
  rhythm = true,
}: {
  mode: LayoutMode;
  children: ReactNode;
  className?: string;
  rhythm?: boolean;
}) {
  const max = MODE_MAX[mode];
  return (
    <div
      className={`flex w-full min-w-0 flex-col ${rhythm ? "gap-12" : ""} ${className}`}
      style={max ? { maxWidth: max } : undefined}
    >
      {children}
    </div>
  );
}

/**
 * A wide column and a narrow instrument column. Stacks below `lg`, so a phone
 * never gets a squeezed side panel.
 */
export function Columns({
  ratio = "3/2",
  children,
  className = "",
}: {
  /** `wide/narrow`, e.g. `3/2` or `2/1`. */
  ratio?: "3/2" | "2/1" | "1/1";
  children: ReactNode;
  className?: string;
}) {
  const cols =
    ratio === "2/1"
      ? "lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]"
      : ratio === "1/1"
        ? "lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]"
        : "lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]";
  return <div className={`grid items-start gap-12 ${cols} ${className}`}>{children}</div>;
}

/** The narrow instrument column. */
export function Rail({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`flex min-w-0 flex-col gap-8 ${className}`}>{children}</div>;
}

/** A reading measure: comfortable narration inside a composed workspace. */
export function Measure({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`max-w-[70ch] ${className}`}>{children}</div>;
}
