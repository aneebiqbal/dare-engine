import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import { LINKS, SITE_URL } from "@/components/landing/content";
import "./landing.css";

/* The typefaces are loaded once in the root layout (web/app/layout.tsx). */

const TITLE = "Clipdesk — your creative brain, on autopilot";
const DESCRIPTION =
  "Clipdesk is an open-source, local-first creative intelligence and video production platform. It researches what your audience wants, ranks private premises into one selected video, writes a complete script and prepares it for production — with the AI on your own Mac.";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: TITLE,
  description: DESCRIPTION,
  applicationName: "Clipdesk",
  alternates: { canonical: "/landing" },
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
    url: "/landing",
    siteName: "Clipdesk",
    title: TITLE,
    description: DESCRIPTION,
    images: [{ url: "/landing/og/og-default.png", width: 1200, height: 630, alt: "Clipdesk — never run out of great video ideas." }],
  },
  twitter: {
    card: "summary_large_image",
    title: TITLE,
    description: DESCRIPTION,
    images: ["/landing/og/og-default.png"],
  },
  icons: { icon: "/landing/brand/clipdesk-mark.svg" },
  robots: { index: true, follow: true },
};

export const viewport: Viewport = {
  themeColor: "#F5F2EA",
  width: "device-width",
  initialScale: 1,
};

const JSON_LD = {
  "@context": "https://schema.org",
  "@graph": [
    {
      "@type": "SoftwareApplication",
      name: "Clipdesk",
      applicationCategory: "MultimediaApplication",
      operatingSystem: "macOS 13+ (Apple Silicon for local models); self-hosted web app",
      description: DESCRIPTION,
      url: `${SITE_URL}/landing`,
      license: "https://opensource.org/license/mit",
      isAccessibleForFree: true,
      offers: { "@type": "Offer", price: "0", priceCurrency: "USD" },
      codeRepository: LINKS.repo,
      author: { "@type": "Organization", name: "Breakthrough Pulse" },
    },
    {
      "@type": "Organization",
      name: "Breakthrough Pulse",
      url: SITE_URL,
      sameAs: [LINKS.repo],
    },
  ],
};

export default function LandingLayout({ children }: { children: ReactNode }) {
  return (
    <div className="cd">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(JSON_LD) }} />
      {children}
    </div>
  );
}
