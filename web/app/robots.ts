import type { MetadataRoute } from "next";
import { SITE_URL } from "@/components/landing/content";

/**
 * Crawl budget goes to the marketing and legal surface. The signed-in desk,
 * the admin command center and the public share pages are all disallowed.
 */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      {
        userAgent: "*",
        allow: ["/", "/landing", "/landing/film", "/pricing", "/privacy", "/terms"],
        disallow: [
          "/admin",
          "/api",
          "/settings",
          "/research",
          "/production",
          "/channels",
          "/clips",
          "/signin",
          "/signup",
          "/forgot",
          "/reset",
          "/verify",
          "/help",
          "/styleguide",
          "/today",
          "/brain",
          "/create",
          "/discover",
          "/ideas",
          "/library",
          "/lab",
          "/results",
          "/scripts",
          "/studio",
          "/director",
          "/record",
          "/export",
          "/missions",
          "/m",
          "/creators",
        ],
      },
    ],
    sitemap: `${SITE_URL}/sitemap.xml`,
    host: SITE_URL,
  };
}
