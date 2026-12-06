import type { MetadataRoute } from "next";
import { SITE_URL } from "@/components/landing/content";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      {
        userAgent: "*",
        allow: ["/landing", "/welcome", "/privacy", "/terms"],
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
          "/reset",
          "/verify",
        ],
      },
    ],
    sitemap: `${SITE_URL}/sitemap.xml`,
    host: SITE_URL,
  };
}
