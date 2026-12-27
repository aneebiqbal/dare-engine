import type { MetadataRoute } from "next";
import { SITE_URL } from "@/components/landing/content";
import { DISALLOWED_PATHS, PUBLIC_PATHS } from "@/lib/seo";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      {
        userAgent: "*",
        // Signed-out `/` is the public landing page. App, auth and admin
        // routes stay blocked so the workspace never enters the index.
        allow: [...PUBLIC_PATHS],
        disallow: [...DISALLOWED_PATHS],
      },
    ],
    sitemap: `${SITE_URL}/sitemap.xml`,
    host: SITE_URL,
  };
}
