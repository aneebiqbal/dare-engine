import type { MetadataRoute } from "next";
import { SITE_URL } from "@/components/landing/content";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      {
        userAgent: "*",
        // The marketing surface is indexable; the signed-in workspace is not.
        // `/` is the Discover feed for a signed-in creator and the launch page
        // for a visitor, so `/landing` owns the canonical marketing URL.
        allow: ["/landing", "/landing/film", "/pricing", "/privacy", "/terms"],
        disallow: [
          "/",
          "/create",
          "/library",
          "/settings",
          "/studio",
          "/record",
          "/ideas",
          "/research",
          "/production",
          "/channels",
          "/clips",
          "/admin",
          "/api",
          "/signin",
          "/signup",
          "/reset",
          "/verify",
          "/help",
          "/styleguide",
        ],
      },
    ],
    sitemap: `${SITE_URL}/sitemap.xml`,
    host: SITE_URL,
  };
}
