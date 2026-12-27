import type { MetadataRoute } from "next";
import { SITE_URL } from "@/components/landing/content";

/**
 * Public Clipdesk URLs. `/` is the signed-out landing page and the product
 * URL published on www.bpulse.dev. `/landing` stays reachable and canonicalises
 * to `/`, so it is not listed here.
 */
const PUBLIC: { path: string; priority: number; changeFrequency: "weekly" | "monthly" }[] = [
  { path: "/", priority: 1, changeFrequency: "weekly" },
  { path: "/landing/film", priority: 0.7, changeFrequency: "monthly" },
  { path: "/pricing", priority: 0.8, changeFrequency: "monthly" },
  { path: "/privacy", priority: 0.3, changeFrequency: "monthly" },
  { path: "/terms", priority: 0.3, changeFrequency: "monthly" },
];

export default function sitemap(): MetadataRoute.Sitemap {
  return PUBLIC.map((p) => ({
    url: p.path === "/" ? SITE_URL : `${SITE_URL}${p.path}`,
    lastModified: "2026-12-28",
    changeFrequency: p.changeFrequency,
    priority: p.priority,
  }));
}
