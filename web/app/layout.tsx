import type { Metadata } from "next";
import localFont from "next/font/local";
import { GeistMono } from "geist/font/mono";
import { GeistSans } from "geist/font/sans";
import { AppChrome } from "@/components/app-chrome";
import { ToastProvider } from "@/components/ui";
import { ThemeScript } from "@/components/theme-script";
import { ErrorReporter } from "@/components/error-reporter";
import { SITE_URL } from "@/components/landing/content";
import { getMe } from "@/lib/server";
import "./globals.css";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: "Clipdesk — creative intelligence for your channel",
  description:
    "Research what your audience wants, rank private premises into one selected video, and write a complete script — with the AI on your own Mac.",
  applicationName: "Clipdesk",
  icons: { icon: "/landing/brand/clipdesk-mark.svg" },
  openGraph: {
    type: "website",
    siteName: "Clipdesk",
    title: "Clipdesk — creative intelligence for your channel",
    description:
      "Research what your audience wants, rank private premises into one selected video, and write a complete script — with the AI on your own Mac.",
    images: [{ url: "/landing/og/og-default.png", width: 1200, height: 630, alt: "Clipdesk" }],
  },
  twitter: {
    card: "summary_large_image",
    title: "Clipdesk — creative intelligence for your channel",
    description:
      "Research what your audience wants, rank private premises into one selected video, and write a complete script — with the AI on your own Mac.",
    images: ["/landing/og/og-default.png"],
  },
  robots: { index: false, follow: false },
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
