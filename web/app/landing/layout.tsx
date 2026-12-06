import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import type { ReactNode } from "react";
import { LINKS, SITE_URL } from "@/components/landing/content";
import "./landing.css";

/* Both typefaces are SIL OFL 1.1 and self-hosted (licences sit beside the files). */
const bricolage = localFont({
  src: "./fonts/bricolage-grotesque-latin-standard.woff2",
  variable: "--font-bricolage",
  weight: "200 800",
  display: "swap",
  declarations: [{ prop: "font-stretch", value: "75% 100%" }],
  adjustFontFallback: "Arial",
});
const instrument = localFont({
  src: "./fonts/instrument-serif-latin-italic.woff2",
  variable: "--font-instrument",
  weight: "400",
  style: "italic",
  display: "swap",
  preload: false,
  adjustFontFallback: "Times New Roman",
});

const TITLE = "Clipdesk — your creative brain, on autopilot";
const DESCRIPTION =
  "Clipdesk is an open-source, local-first creative brain for your channel. It researches videos, invents original ideas, writes full scripts and helps you turn them into videos and Shorts.";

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
    <div className={`cd ${bricolage.variable} ${instrument.variable}`}>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(JSON_LD) }} />
      {children}
    </div>
  );
}
