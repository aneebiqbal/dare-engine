import type { ReactNode } from "react";
import Link from "next/link";
import { Logo } from "@/components/landing/primitives";
import { MotionRoot } from "@/components/landing/motion";
import { Card } from "@/components/ui";
import { AuthHeadline, AuthStatus, Reveal, Thought } from "./animated";

/**
 * Shared shell for the four auth screens.
 *
 * A graphite brand panel beside the form, in the launch identity (SKILL §2–§6):
 * Bricolage display type, one Instrument Serif word, a single lime highlighter,
 * a mono index label, an original drifting fragment motif and a travelling
 * "thought" — all moving on the launch page's reveal, kinetic-headline and
 * live-region runtime. The runtime is mounted against `.auth-scope`, so the
 * auth screens share it without taking the launch page's light-only palette.
 *
 * Exactly one `h1` per screen: the screen title at the top of the form column.
 */

function Fragments({ className = "" }: { className?: string }) {
  // Original line illustration: fragments gathering toward the centre. Thin
  // ink strokes, one lime detail, decorative only.
  return (
    <svg
      className={`auth-fragments ${className}`}
      viewBox="0 0 480 480"
      fill="none"
      aria-hidden="true"
      preserveAspectRatio="xMidYMid slice"
    >
      <g stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
        <path d="M60 96h96" opacity="0.35" />
        <path d="M72 128h64" opacity="0.25" />
        <path d="M330 72h90" opacity="0.35" />
        <path d="M352 104h52" opacity="0.25" />
        <path d="M96 330h84" opacity="0.3" />
        <path d="M118 362h48" opacity="0.2" />
        <path d="M340 356h88" opacity="0.3" />
        <path d="M60 214h54" opacity="0.22" />
        <path d="M372 214h54" opacity="0.22" />
      </g>
      <g stroke="currentColor" strokeWidth="1.5" opacity="0.5">
        <rect x="150" y="186" width="26" height="26" rx="5" />
        <rect x="316" y="262" width="26" height="26" rx="5" />
        <rect x="296" y="150" width="18" height="18" rx="4" />
      </g>
      <rect x="176" y="288" width="22" height="22" rx="5" fill="currentColor" opacity="0.35" stroke="none" />
      <circle cx="240" cy="240" r="5" fill="currentColor" opacity="0.35" stroke="none" />
    </svg>
  );
}

export function AuthLayout({
  index,
  lede,
  title,
  children,
}: {
  index: string;
  lede: string;
  title: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="auth-scope">
      <MotionRoot selector=".auth-scope" />
      <main className="grid min-h-[100dvh] lg:grid-cols-[1.04fr_1fr]">
        {/* Brand panel (desktop) */}
        <section
          aria-label="About Clipdesk"
          data-live
          className="auth-panel relative hidden overflow-hidden bg-[#151515] text-[#F5F2EA] lg:flex lg:flex-col"
        >
          <Fragments className="pointer-events-none absolute inset-0 h-full w-full text-[#F5F2EA] opacity-60" />
          <div className="relative flex items-center justify-between gap-3 px-10 pt-10">
            <div className="flex items-center gap-2.5">
              <Logo size={22} />
              <span className="font-display text-lg font-bold tracking-tight">clipdesk</span>
            </div>
            <Thought className="relative block h-2 w-2" />
          </div>
          <div className="relative flex flex-1 flex-col justify-center gap-7 px-10 pb-16">
            <Reveal i={0} as="p" className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-[#A9A49B]">
              <span className="mr-3 inline-block h-2 w-2 rounded-full bg-hi align-middle ring-1 ring-[#F5F2EA]" />
              {index}
            </Reveal>
            <AuthHeadline
              className="app-h1 text-[clamp(2.3rem,3.4vw,3.5rem)] leading-[0.98]"
              lines={[["Never run out of ", { text: "great", serif: true }, " video ", { text: "ideas.", mark: true }]]}
            />
            <Reveal i={2} as="p" className="max-w-md text-[0.9375rem] leading-relaxed text-[#A9A49B]">
              {lede}
            </Reveal>
            <Reveal i={3}>
              <AuthStatus
                items={[
                  { kind: "live", label: "Available today" },
                  { kind: "preview", label: "Local models" },
                ]}
              />
            </Reveal>
          </div>
          <p className="relative px-10 pb-10 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-[#A9A49B]">
            Open source · MIT
          </p>
        </section>

        {/* Form */}
        <section className="flex flex-col bg-bg px-5 py-8 sm:px-10 lg:justify-center lg:border-l lg:border-border lg:bg-surface">
          <div className="flex w-full max-w-md items-center gap-2.5 lg:hidden">
            <Link href="/" className="flex items-center gap-2.5" aria-label="Clipdesk home">
              <span className="flex h-10 w-10 items-center justify-center rounded-full bg-text text-bg">
                <Logo size={18} />
              </span>
              <span className="font-display text-lg font-bold tracking-tight text-text">clipdesk</span>
            </Link>
          </div>

          <div className="w-full max-w-md flex-1 py-10 lg:py-0">
            <Reveal i={0} as="h1" className="app-h1 mb-3">
              {title}
            </Reveal>
            <Reveal i={1} as="p" className="mb-7 text-[0.9375rem] leading-relaxed text-muted">
              {lede}
            </Reveal>
            <Reveal i={2}>{children}</Reveal>
          </div>

          <Reveal i={3} as="p" className="w-full max-w-md text-xs leading-relaxed text-muted">
            <Link href="/" className="text-text underline decoration-border underline-offset-4 hover:text-accent">
              Back to home
            </Link>
            {" · "}
            <Link href="/privacy" className="text-text underline decoration-border underline-offset-4 hover:text-accent">
              Privacy
            </Link>
            {" · "}
            <Link href="/terms" className="text-text underline decoration-border underline-offset-4 hover:text-accent">
              Terms
            </Link>
          </Reveal>
        </section>
      </main>
    </div>
  );
}

/** The form card every auth screen renders into. */
export function AuthCard({ children }: { children: ReactNode }) {
  return <Card className="p-6 sm:p-7">{children}</Card>;
}
