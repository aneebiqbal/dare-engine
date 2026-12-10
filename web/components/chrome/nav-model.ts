/**
 * The two desks, as data. One model drives the sidebar, the top-bar section
 * label and the route audit, so navigation cannot drift between them.
 *
 * Creator desk: "what should I create next?" — no infrastructure.
 * Command center (platform admins only): visibility and control.
 */

export type NavBadge = "readyIdeas" | "readyScripts" | "researchLive" | "productionLive" | "needsYou";

export type NavRow = {
  href: string;
  label: string;
  icon: string;
  /** Extra path prefixes that keep this row active (detail pages, old homes). */
  also?: string[];
  /** Path prefixes under `href` that belong to another row. */
  not?: string[];
  badge?: NavBadge;
};

export type NavGroup = { label: string; rows: NavRow[]; secondary?: boolean };
export type Workspace = "creator" | "admin";

/**
 * The creator's order of work (skill v6 §AL). Primary destinations answer
 * "where do I create?"; operational destinations are one disclosure away and
 * never mixed into the creative flow.
 */
export const CREATOR_NAV: NavGroup[] = [
  {
    label: "Create",
    rows: [
      { href: "/", label: "Today", icon: "grid" },
      { href: "/ideas", label: "Ideas", icon: "spark" },
      { href: "/research", label: "Research", icon: "search", not: ["/research/ideas"], badge: "researchLive" },
      { href: "/scripts", label: "Scripts", icon: "scroll", also: ["/studio", "/research/ideas"], badge: "readyScripts" },
      { href: "/director", label: "Director", icon: "film" },
      { href: "/production", label: "Production", icon: "layout", badge: "productionLive" },
    ],
  },
  {
    label: "Studio",
    rows: [
      { href: "/brain", label: "My Brain", icon: "radio" },
      { href: "/channels", label: "Channels", icon: "layers" },
      { href: "/clips", label: "Shorts", icon: "play", also: ["/export"] },
      { href: "/discover", label: "Discover", icon: "target" },
      { href: "/library", label: "Library", icon: "archive" },
    ],
  },
  {
    label: "More",
    secondary: true,
    rows: [
      { href: "/analytics", label: "Analytics", icon: "chart" },
      { href: "/lab", label: "Lab", icon: "spark" },
      { href: "/settings", label: "Settings", icon: "gear", also: ["/help"] },
    ],
  },
];

export const ADMIN_NAV: NavGroup[] = [
  {
    label: "Platform",
    rows: [
      { href: "/admin/overview", label: "Overview", icon: "grid", badge: "needsYou" },
      { href: "/admin/brain", label: "Brain operations", icon: "radio", also: ["/admin/jobs"] },
      { href: "/admin/models", label: "Models & devices", icon: "chip", also: ["/admin/local-workers"] },
      { href: "/admin/tools", label: "Tools & integrations", icon: "layout", also: ["/admin/setup"] },
    ],
  },
  {
    label: "People",
    rows: [
      { href: "/admin/creators", label: "Creators", icon: "users", also: ["/admin/users", "/admin/invites"] },
      { href: "/admin/channels", label: "Channels", icon: "layers" },
    ],
  },
  {
    label: "Work",
    rows: [
      { href: "/admin/research", label: "Research", icon: "search" },
      {
        href: "/admin/content",
        label: "Content & production",
        icon: "film",
        also: ["/admin/projects", "/admin/long-form", "/admin/calendar", "/admin/studio"],
      },
    ],
  },
  {
    label: "Insight",
    rows: [
      { href: "/admin/analytics", label: "Analytics", icon: "chart", also: ["/admin/ai"] },
      {
        href: "/admin/system",
        label: "System settings",
        icon: "gear",
        also: ["/admin/platform-rules", "/admin/templates", "/admin/audit", "/admin/wizard"],
      },
    ],
  },
];

const under = (pathname: string, prefix: string) => pathname === prefix || pathname.startsWith(`${prefix}/`);

/** Which desk a path belongs to. Everything under `/admin` is the command center. */
export function workspaceFor(pathname: string): Workspace {
  return under(pathname, "/admin") ? "admin" : "creator";
}

/** The navigation a user sees. A creator never receives the admin model. */
export function navFor(role: string | undefined, pathname: string): NavGroup[] {
  return role === "admin" && workspaceFor(pathname) === "admin" ? ADMIN_NAV : CREATOR_NAV;
}

export function isActive(row: NavRow, pathname: string): boolean {
  if (row.href === "/") return pathname === "/";
  if ((row.not ?? []).some((p) => under(pathname, p))) return false;
  return under(pathname, row.href) || (row.also ?? []).some((p) => under(pathname, p));
}

/** Where the user is, in the desk's own words (the top-bar label). */
export function sectionLabel(pathname: string): string {
  const groups = workspaceFor(pathname) === "admin" ? ADMIN_NAV : CREATOR_NAV;
  for (const g of groups) for (const r of g.rows) if (isActive(r, pathname)) return r.label;
  return workspaceFor(pathname) === "admin" ? "Command center" : "Today";
}
