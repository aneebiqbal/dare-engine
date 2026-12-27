import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import { LANDING_JSON_LD, landingMetadata } from "@/lib/seo";
import "./landing.css";

/* The typefaces are loaded once in the root layout (web/app/layout.tsx). */

export const metadata: Metadata = landingMetadata("/");

export const viewport: Viewport = {
  themeColor: "#F5F2EA",
  width: "device-width",
  initialScale: 1,
};

export default function LandingLayout({ children }: { children: ReactNode }) {
  return (
    <div className="cd">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(LANDING_JSON_LD) }} />
      {children}
    </div>
  );
}
