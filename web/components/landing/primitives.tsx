import type { CSSProperties, ReactNode } from "react";

/* Shared, server-rendered building blocks for the launch page. */

export type StatusKind = "live" | "preview" | "experimental" | "planned" | "demo";

const STATUS_TEXT: Record<StatusKind, string> = {
  live: "Available today",
  preview: "Preview",
  experimental: "Experimental",
  planned: "Planned",
  demo: "Demo content",
};

/** An honest capability label. Every claim on the page that is not simply "it works" carries one. */
export function Status({ kind, children }: { kind: StatusKind; children?: ReactNode }) {
  return (
    <span className="cd-status" data-kind={kind}>
      {children ?? STATUS_TEXT[kind]}
    </span>
  );
}

type Segment = string | { text: string; serif?: boolean; mark?: boolean };

/**
 * Kinetic headline. Each line is an array of segments; every word rises out of
 * its own mask when the heading scrolls in. Assistive tech reads the plain
 * sentence from `aria-label`; the animated spans are hidden from it.
 */
export function Kinetic({
  as: Tag = "h2",
  lines,
  className = "cd-h2",
  id,
  reveal = true,
}: {
  as?: "h1" | "h2" | "h3" | "p";
  lines: Segment[][];
  className?: string;
  id?: string;
  reveal?: boolean;
}) {
  const plain = lines.map((l) => l.map((s) => (typeof s === "string" ? s : s.text)).join(" ")).join(" ");
  let w = 0;
  return (
    <Tag id={id} className={`${className} cd-kin`} aria-label={Tag === "p" ? undefined : plain} {...(reveal ? { "data-reveal": "" } : {})}>
      {lines.map((line, li) => (
        <span key={li} className="cd-kin__line" aria-hidden="true">
          {line.map((seg, si) => {
            const s = typeof seg === "string" ? { text: seg } : seg;
            const words = s.text.split(" ").filter(Boolean);
            const cls = [s.serif ? "cd-serif" : "", s.mark ? "cd-mark" : ""].filter(Boolean).join(" ");
            return words.map((word, wi) => (
              <span key={`${si}-${wi}`}>
                <span className="cd-kin__w">
                  <span style={{ "--w": w++ } as CSSProperties} className={cls || undefined}>
                    {word}
                  </span>
                </span>{" "}
              </span>
            ));
          })}
        </span>
      ))}
    </Tag>
  );
}

export function Arrow({ dir = "right" }: { dir?: "right" | "down" | "up-right" }) {
  const d =
    dir === "down" ? "M8 2v11M3.5 8.5 8 13l4.5-4.5" : dir === "up-right" ? "M4 12 12 4M5.5 4H12v6.5" : "M2 8h11M8.5 3.5 13 8l-4.5 4.5";
  return (
    <svg className="cd-arrow" width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path d={d} stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function GitHubMark({ size = 18 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <path d="M8 .2a8 8 0 0 0-2.53 15.59c.4.07.55-.17.55-.38v-1.34c-2.23.48-2.7-1.07-2.7-1.07-.36-.93-.89-1.17-.89-1.17-.73-.5.05-.49.05-.49.8.06 1.23.83 1.23.83.72 1.22 1.88.87 2.33.66.07-.52.28-.87.5-1.07-1.77-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.22 2.2.82a7.6 7.6 0 0 1 4 0c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.28.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48v2.19c0 .21.15.46.55.38A8 8 0 0 0 8 .2Z" />
    </svg>
  );
}

/** The Clipdesk mark: two hemispheres and the thought between them. */
export function Logo({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M10.2 3.2C6 3.2 2.6 7 2.6 12s3.4 8.8 7.6 8.8V3.2Z" fill="currentColor" />
      <path d="M13.8 3.2c4.2 0 7.6 3.8 7.6 8.8s-3.4 8.8-7.6 8.8V3.2Z" stroke="currentColor" strokeWidth="1.7" />
      <circle cx="12" cy="12" r="2.3" fill="#D4FF45" stroke="currentColor" strokeWidth="1.2" />
    </svg>
  );
}

/** Standard section header: index label, kinetic headline, optional lede. */
export function SectionHead({
  index,
  label,
  lines,
  children,
  id,
}: {
  index: string;
  label: string;
  lines: Segment[][];
  children?: ReactNode;
  id?: string;
}) {
  return (
    <header className="cd-head">
      <p className="cd-index" data-reveal="fade">
        <span>{index}</span>
        <span>{label}</span>
      </p>
      <Kinetic lines={lines} id={id} />
      {children}
    </header>
  );
}
