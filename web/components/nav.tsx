import Link from "next/link";
import { ThemeToggle } from "./theme";

// The public pages (sign-in, sign-up, privacy, terms) carry the launch page's
// navigation: the front door plus the scenes a visitor can read, and a way in.
// Everything else is the signed-in application and uses the sidebar.
const LINKS: [string, string][] = [
  ["/", "Home"],
  ["/#how", "How it works"],
  ["/#ideas", "Ideas"],
  ["/#faq", "FAQ"],
  ["/signin", "Sign in"],
];

export function Nav() {
  return (
    <nav className="flex flex-nowrap items-center gap-1 overflow-x-auto rounded-full border border-border bg-surface p-1">
      {LINKS.map(([href, label]) => (
        <Link
          key={href}
          href={href}
          className={`flex min-h-[2.75rem] items-center whitespace-nowrap rounded-full px-3.5 py-2 text-sm text-muted transition duration-1 ease-out hover:bg-surface-2 hover:text-text ${
            href.startsWith("/#") ? "hidden sm:flex" : ""
          }`}
        >
          {label}
        </Link>
      ))}
      <ThemeToggle />
    </nav>
  );
}
