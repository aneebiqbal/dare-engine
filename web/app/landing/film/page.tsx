import type { Metadata } from "next";
import { Film } from "@/components/landing/film/film";

export const metadata: Metadata = {
  title: "Clipdesk — the launch film",
  description: "Forty-three seconds on what Clipdesk does: research, original ideas, scripts and Shorts, on your own machine.",
  alternates: { canonical: "/landing/film" },
  robots: { index: true, follow: true },
  openGraph: {
    title: "Clipdesk — the launch film",
    description: "Your creative brain, on autopilot. A 43-second look.",
    url: "/landing/film",
    images: [{ url: "/landing/og/og-film.png", width: 1200, height: 630, alt: "Clipdesk launch film poster" }],
  },
  twitter: {
    card: "summary_large_image",
    title: "Clipdesk — the launch film",
    description: "Your creative brain, on autopilot. A 43-second look.",
    images: ["/landing/og/og-film.png"],
  },
};

/**
 * `?record=1` renders the bare stage for frame capture (see
 * scripts/landing/render_film.py); `?format=v` forces the vertical cut.
 */
export default async function FilmPage({ searchParams }: { searchParams: Promise<{ record?: string; format?: string }> }) {
  const sp = await searchParams;
  const format = sp.format === "v" ? "v" : sp.format === "h" ? "h" : undefined;
  return (
    <main>
      <h1 className="cd-sr">Clipdesk launch film</h1>
      <Film record={sp.record === "1"} format={format} />
    </main>
  );
}
