import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import { GeistMono } from "geist/font/mono";
import { GeistSans } from "geist/font/sans";
import { AppChrome } from "@/components/app-chrome";
import { ToastProvider } from "@/components/ui";
import { ThemeScript } from "@/components/theme-script";
import { ErrorReporter } from "@/components/error-reporter";
import { getMe } from "@/lib/server";
import { SITE_URL } from "@/components/landing/content";
import { noIndex } from "@/lib/seo";
import "./globals.css";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: "Clipdesk — creative intelligence for your channel",
  description:
    "Research what your audience wants, rank private premises into one selected video, and write a complete script — with the AI on your own Mac.",
  applicationName: "Clipdesk",
  // The workspace is a dark shell in both themes; the launch page exports its
  // own porcelain viewport. Installing it from the app keeps the dark chrome.
  appleWebApp: { capable: true, title: "Clipdesk", statusBarStyle: "black-translucent" },
  // Next 15 emits only `mobile-web-app-capable`; Safari still reads the
  // Apple-prefixed name to open an installed app without the browser chrome.
  other: { "apple-mobile-web-app-capable": "yes" },
  // Public marketing pages opt back into indexing. Auth and the signed-in
  // workspace inherit this and stay out of search results.
  robots: noIndex,
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#151515",
};

/* Both typefaces are SIL OFL 1.1 and self-hosted (licences sit beside the files).
   Loaded once here so the app and the launch page share the same variables. */
const bricolage = localFont({
  src: "./landing/fonts/bricolage-grotesque-latin-standard.woff2",
  variable: "--font-bricolage",
  weight: "200 800",
  display: "swap",
  declarations: [{ prop: "font-stretch", value: "75% 100%" }],
  adjustFontFallback: "Arial",
});
const instrument = localFont({
  src: "./landing/fonts/instrument-serif-latin-italic.woff2",
  variable: "--font-instrument",
  weight: "400",
  style: "italic",
  display: "swap",
  preload: false,
  adjustFontFallback: "Times New Roman",
});

export default async function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const user = await getMe();
  return (
    <html lang="en" className={`dark ${bricolage.variable} ${instrument.variable}`}>
      <body className={`${GeistSans.className} ${GeistMono.variable} bg-bg text-text antialiased`}>
        <ThemeScript />
        <ErrorReporter />
        <ToastProvider>
          <AppChrome user={user}>{children}</AppChrome>
        </ToastProvider>
      </body>
    </html>
  );
}
