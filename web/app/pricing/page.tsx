import type { Metadata } from "next";
import Link from "next/link";
import { Badge, Card, Eyebrow } from "@/components/ui";
import { SITE_URL } from "@/components/landing/content";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Pricing | Clipdesk",
  description:
    "Clipdesk is free for local-first creation on your own Mac. Optional cloud plans add managed research, sync and team production.",
  alternates: { canonical: `${SITE_URL}/pricing` },
  openGraph: {
    title: "Pricing | Clipdesk",
    description: "Free local-first creation, optional cloud plans.",
    url: `${SITE_URL}/pricing`,
  },
  twitter: { card: "summary_large_image", title: "Pricing | Clipdesk" },
  robots: { index: true, follow: true },
};

const FREE = [
  "Local media import (SSD/folder)",
  "Local transcription",
  "Local clip extraction and review",
  "Local video export (Shorts/Reels/TikTok)",
  "Creator profiles and multiple channels",
  "Local AI generation with your own installed models",
  "Independent research connectors",
  "Bring-your-own authorized API credentials",
  "Local project storage",
];

const CLOUD = [
  "Managed public trend collection",
  "Scheduled cloud research while your machine is off",
  "Cross-device preference/project sync",
  "Optional managed inference",
];

const STUDIO = [
  "Multiple creator workspaces",
  "Shared production queues and editorial approvals",
  "Team permissions and audit history",
  "Shared approved research infrastructure",
];

function Section({ title, tone, items, note }: {
  title: string; tone: "success" | "accent" | "muted";
  items: string[]; note?: string;
}) {
  return (
    <Card className="flex flex-col gap-4">
      <div className="flex items-center justify-between gap-3">
        <h2 className="app-h2">{title}</h2>
        <Badge tone={tone}>{tone === "success" ? "available free" : "optional"}</Badge>
      </div>
      <ul className="grid gap-2 text-sm text-muted sm:grid-cols-2">
        {items.map((item) => (
          <li key={item} className="flex items-start gap-2">
            <span aria-hidden className="mt-1 text-accent">·</span>
            {item}
          </li>
        ))}
      </ul>
      {note ? <p className="text-xs text-muted">{note}</p> : null}
    </Card>
  );
}

export default function PricingPage() {
  return (
    <main className="relative flex min-h-[100dvh] flex-col gap-16 px-6 py-12 sm:px-10">
      <div aria-hidden className="pointer-events-none absolute inset-x-0 top-0 h-px bg-accent" />
      <header className="flex flex-wrap items-center justify-between gap-3">
        <Link href="/" className="text-sm font-medium tracking-tight text-text">
          clipdesk
        </Link>
        <Link
          href="/signin"
          className="rounded-md px-4 py-2 text-sm text-text ring-surface transition hover:bg-surface-2"
        >
          Open the app
        </Link>
      </header>

      <section className="flex max-w-3xl flex-col gap-4 pt-8">
        <Eyebrow>Pricing</Eyebrow>
        <h1 className="app-h1">
          Your footage stays yours. Your compute stays yours.
        </h1>
        <p className="max-w-2xl text-pretty text-lg leading-relaxed text-muted">
          Everything that runs on your computer is free and works without a
          Clipdesk account. Optional hosted convenience is clearly separated and
          not yet generally available.
        </p>
      </section>

      <section className="grid gap-6 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <Section title="Community" tone="success" items={FREE}
          note="Open-source core. No per-minute local processing fees." />
        <div className="flex flex-col gap-6">
          <Section title="Creator Cloud" tone="accent" items={CLOUD}
            note="Provisional. Not yet available; no checkout is offered." />
          <Section title="Studio" tone="muted" items={STUDIO}
            note="Provisional team workflows for content directors." />
        </div>
      </section>

      <section className="flex max-w-3xl flex-col gap-3 pb-16 text-sm text-muted">
        <h2 className="app-h2">Honest status</h2>
        <p>
          Research connectors may require the provider&apos;s own quotas or your
          authorized credentials. Cloud services are disabled until the owner
          enables them; local features never call home to unlock functionality.
          External APIs (YouTube, Reddit, RSS, GDELT) remain subject to their own
          terms. No managed YouTube analytics is promised.
        </p>
        <p>
          See{" "}
          <Link href="/" className="text-text underline decoration-border underline-offset-4 hover:text-accent">
            the product page
          </Link>{" "}
          and the repository documentation for supported platforms and hardware requirements.
        </p>
      </section>
    </main>
  );
}
