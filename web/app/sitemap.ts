import type { MetadataRoute } from "next";
import { SITE_URL } from "@/components/landing/content";

/* The public, indexable surface. Everything else is the signed-in application. */
const PUBLIC: { path: string; priority: number; changeFrequency: "weekly" | "monthly" }[] = [
  { path: "/landing", priority: 1, changeFrequency: "weekly" },
  { path: "/landing/film", priority: 0.7, changeFrequency: "monthly" },
  { path: "/welcome", priority: 0.5, changeFrequency: "monthly" },
  { path: "/privacy", priority: 0.3, changeFrequency: "monthly" },
  { path: "/terms", priority: 0.3, changeFrequency: "monthly" },
];

export default function sitemap(): MetadataRoute.Sitemap {
  const lastModified = new Date();
  return PUBLIC.map((p) => ({ url: `${SITE_URL}${p.path}`, lastModified, changeFrequency: p.changeFrequency, priority: p.priority }));
}
