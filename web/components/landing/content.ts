/**
 * Facts and destinations for the launch page. Nothing here is invented:
 * the repository, licence and release were verified on 2026-12-05 (see
 * docs/landing/EXECUTION_LEDGER.md). Anything optional stays empty until the
 * owner configures it, and the page hides the corresponding action.
 */

const REPO = (process.env.NEXT_PUBLIC_REPO_URL || "https://github.com/aneebiqbal/dare-engine").replace(/\/$/, "");

export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL || "https://clipdesk.bpulse.dev").replace(/\/$/, "");

export const STUDIO_URL = "https://www.bpulse.dev";

export const LINKS = {
  studio: STUDIO_URL,
  repo: REPO,
  repoLabel: REPO.replace(/^https?:\/\/(www\.)?github\.com\//, ""),
  star: REPO,
  issues: `${REPO}/issues`,
  newIssue: `${REPO}/issues/new`,
  contribute: `${REPO}/pulls`,
  docs: `${REPO}/tree/main/docs`,
  readme: `${REPO}#readme`,
  quickstart: `${REPO}#quick-start`,
  license: `${REPO}/blob/main/LICENSE`,
  buildLog: `${REPO}/blob/main/BUILD_STATE.md`,
  licences: `${REPO}/blob/main/docs/licences.md`,
  /** Optional: a community space (Discord, forum). Empty means "GitHub issues is the community". */
  community: process.env.NEXT_PUBLIC_COMMUNITY_URL || "",
  /** Optional: a public contact address. Never hard-coded. */
  contactEmail: process.env.NEXT_PUBLIC_CONTACT_EMAIL || "",
  app: "/signin",
  privacy: "/privacy",
  terms: "/terms",
  film: "/landing/film",
  brand: "/landing/brand/clipdesk-brand-kit.zip",
} as const;

/** Where a visitor can talk to the team today. */
export const CONTACT = LINKS.contactEmail
  ? { href: `mailto:${LINKS.contactEmail}`, label: LINKS.contactEmail, kind: "email" as const }
  : { href: LINKS.newIssue, label: "Open an issue on GitHub", kind: "github" as const };

export const COMMUNITY = LINKS.community
  ? { href: LINKS.community, label: "Join the community", kind: "space" as const }
  : { href: LINKS.issues, label: "Join the conversation on GitHub", kind: "github" as const };

export const NAV = [
  { href: "#how", label: "How it works" },
  { href: "#ideas", label: "Ideas" },
  { href: "#demo", label: "Demo" },
  { href: "#open-source", label: "Open source" },
  { href: "#faq", label: "FAQ" },
  { href: "/signin", label: "Log in" },
] as const;

export const LICENSE_NAME = "MIT";
export const MAKER = "Breakthrough Pulse";
