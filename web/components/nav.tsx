import Link from "next/link";
import { ThemeToggle } from "./theme";

// The current product's pages only; every retired page (Director, Create,
// Remote, Go Live, Results, Topics) redirects elsewhere and is not linked.
const LINKS: [string, string][] = [
  ["/welcome", "Home"],
  ["/landing", "Download"],
  ["/", "Dashboard"],
  ["/channels", "Channels"],
  ["/research", "Research"],
  ["/production", "Production"],
  ["/clips", "Clips"],
  ["/settings", "Settings"],
  ["/admin", "Admin"],
  ["/admin/platform-rules", "Platforms"],
];

export function Nav() {
  return (
    <nav className="flex flex-wrap items-center gap-1 rounded-md bg-surface p-1 ring-surface">
      {LINKS.map(([href, label]) => (
        <Link
          key={href}
          href={href}
          className="rounded-md px-3 py-1.5 text-xs text-muted transition duration-300 ease-out hover:bg-surface-2 hover:text-text"
        >
          {label}
        </Link>
      ))}
      <ThemeToggle />
    </nav>
  );
}
