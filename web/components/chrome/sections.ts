/** Where the creator is, in the workflow's own words. */

const SECTION: [string, string][] = [
  ["/channels", "Channels"],
  ["/research", "Research"],
  ["/lab", "Creative Lab"],
  ["/production", "Production"],
  ["/clips", "Library"],
  ["/settings", "Settings"],
  ["/admin", "Operations"],
];

const under = (pathname: string, prefix: string) => pathname === prefix || pathname.startsWith(`${prefix}/`);

export function sectionLabel(pathname: string): string {
  if (pathname === "/") return "Today";
  const hit = SECTION.find(([prefix]) => under(pathname, prefix));
  return hit ? hit[1] : "Today";
}
