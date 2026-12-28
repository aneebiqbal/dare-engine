import type { MetadataRoute } from "next";

/**
 * Installable-app metadata. The tile is the same artwork as the favicon
 * (web/public/icons, rebuilt by scripts/build_favicon.py), full-bleed so
 * Android's mask crops the lime tile instead of a white box.
 */
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: "Clipdesk — your creative brain, on autopilot",
    short_name: "Clipdesk",
    description:
      "Research what your audience wants, rank private premises into one selected video, and write a complete script — with the AI on your own Mac.",
    start_url: "/",
    scope: "/",
    display: "standalone",
    background_color: "#F5F2EA",
    theme_color: "#151515",
    categories: ["productivity", "photo", "video"],
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      // The tile is full-bleed and the mark clears the 80% safe circle, so the
      // same file is a valid maskable icon without a second drawing.
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
