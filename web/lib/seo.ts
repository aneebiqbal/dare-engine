import type { Metadata } from "next";
import { LINKS, SITE_URL } from "@/components/landing/content";

/** Studio identity. Verified on www.bpulse.dev; nothing here is invented. */
export const STUDIO_URL = "https://www.bpulse.dev";
export const STUDIO_NAME = "Breakthrough Pulse";
export const STUDIO_ORG_ID = `${STUDIO_URL}/#organization`;
export const STUDIO_SAME_AS = ["https://www.linkedin.com/company/breakthroughpulse/"] as const;

export const LANDING_TITLE = "Clipdesk — your creative brain, on autopilot";
export const LANDING_DESCRIPTION =
  "Clipdesk is an open-source, local-first creative intelligence and video production platform. It researches what your audience wants, ranks private premises into one selected video, writes a complete script and prepares it for production — with the AI on your own Mac.";

/**
 * The SERP description, not the OG one: Google shows roughly 155 characters
 * and cuts mid-sentence, so this is written to end at a full stop.
 */
export const LANDING_META_DESCRIPTION =
  "Clipdesk researches what your audience wants, picks one original video idea and writes the full script — on your own Mac. Open source.";

/** Public marketing and legal routes. Everything else stays out of the index. */
export const PUBLIC_PATHS = ["/", "/landing", "/landing/film", "/pricing", "/privacy", "/terms"] as const;

/**
 * Private application, auth and admin prefixes. `/` is the signed-out landing
 * page, so it is not listed here. A crawler that is not signed in still sees
 * the launch page at `/`.
 */
export const DISALLOWED_PATHS = [
  "/admin",
  "/api",
  "/analytics",
  "/brain",
  "/channels",
  "/clips",
  "/create",
  "/creators",
  "/desktop",
  "/director",
  "/discover",
  "/export",
  "/forgot",
  "/help",
  "/history",
  "/ideas",
  "/lab",
  "/leaderboard",
  "/library",
  "/live",
  "/m",
  "/missions",
  "/production",
  "/record",
  "/remote",
  "/research",
  "/reset",
  "/results",
  "/scripts",
  "/settings",
  "/signin",
  "/signup",
  "/studio",
  "/styleguide",
  "/today",
  "/verify",
] as const;

export const noIndex = { index: false, follow: false } as const;
export const indexable = { index: true, follow: true } as const;

export function landingMetadata(canonicalPath: "/" | "/landing" = "/"): Metadata {
  return {
    metadataBase: new URL(SITE_URL),
    title: LANDING_TITLE,
    description: LANDING_META_DESCRIPTION,
    applicationName: "Clipdesk",
    alternates: { canonical: canonicalPath },
    keywords: [
      "video ideas",
      "YouTube research",
      "creator tools",
      "script generator",
      "local AI",
      "open source",
      "Shorts",
    ],
    openGraph: {
      type: "website",
      url: canonicalPath,
      siteName: "Clipdesk",
      title: LANDING_TITLE,
      description: LANDING_DESCRIPTION,
      images: [
        {
          url: "/landing/og/og-default.png",
          width: 1200,
          height: 630,
          alt: "Clipdesk — never run out of great video ideas.",
        },
      ],
    },
    twitter: {
      card: "summary_large_image",
      title: LANDING_TITLE,
      description: LANDING_DESCRIPTION,
      images: ["/landing/og/og-default.png"],
    },
    // Icons come from the app/favicon.ico, app/apple-icon.png and
    // app/manifest.ts file conventions, not from a metadata string.
    robots: indexable,
  };
}

export function publicPageMetadata(title: string, description: string, path: string): Metadata {
  return {
    metadataBase: new URL(SITE_URL),
    title,
    description,
    applicationName: "Clipdesk",
    alternates: { canonical: path },
    openGraph: {
      type: "website",
      url: path,
      siteName: "Clipdesk",
      title,
      description,
      images: [
        {
          url: "/landing/og/og-default.png",
          width: 1200,
          height: 630,
          alt: "Clipdesk — never run out of great video ideas.",
        },
      ],
    },
    twitter: {
      card: "summary_large_image",
      title,
      description,
      images: ["/landing/og/og-default.png"],
    },
    robots: indexable,
  };
}

export const LANDING_JSON_LD = {
  "@context": "https://schema.org",
  "@graph": [
    {
      "@type": "SoftwareApplication",
      name: "Clipdesk",
      applicationCategory: "MultimediaApplication",
      operatingSystem: "macOS 13+ (Apple Silicon for local models); self-hosted web app",
      description: LANDING_DESCRIPTION,
      url: SITE_URL,
      license: "https://opensource.org/license/mit",
      isAccessibleForFree: true,
      offers: { "@type": "Offer", price: "0", priceCurrency: "USD" },
      codeRepository: LINKS.repo,
      author: { "@id": STUDIO_ORG_ID },
      publisher: {
        "@type": "Organization",
        "@id": STUDIO_ORG_ID,
        name: STUDIO_NAME,
        url: STUDIO_URL,
      },
    },
    {
      "@type": "Organization",
      "@id": STUDIO_ORG_ID,
      name: STUDIO_NAME,
      url: STUDIO_URL,
      sameAs: [...STUDIO_SAME_AS, LINKS.repo],
    },
  ],
};
