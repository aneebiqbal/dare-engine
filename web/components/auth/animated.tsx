import type { CSSProperties, ReactNode } from "react";
import Link from "next/link";
import {
  Arrow,
  Kinetic,
  Status,
  type StatusKind,
} from "@/components/landing/primitives";

/** A headline fragment: plain text, an Instrument Serif word, or a highlighter. */
type Segment = string | { text: string; serif?: boolean; mark?: boolean };

/**
 * The launch page's motion vocabulary, as small components the auth screens
 * actually use. The runtime itself is `MotionRoot` mounted against
 * `.auth-scope`; these are the declarative pieces.
 */

/** Staggered entrance. `i` is the step; the runtime staggers by `--stagger`. */
export function Reveal({
  i = 0,
  children,
  className = "",
  as: Tag = "div",
}: {
  i?: number;
  children: ReactNode;
  className?: string;
  as?: "div" | "p" | "h1" | "h2" | "h3" | "section" | "li" | "span";
}) {
  return (
    <Tag className={className} data-reveal="fade" style={{ "--i": i } as CSSProperties}>
      {children}
    </Tag>
  );
}

/** The brand line every auth screen shares: one kinetic headline. */
export function AuthHeadline({
  lines,
  className = "",
}: {
  lines: Segment[][];
  className?: string;
}) {
  return <Kinetic as="p" className={className} lines={lines} />;
}

/** A row of honest status pills, revealed as one block. */
export function AuthStatus({ items }: { items: { kind: StatusKind; label: string }[] }) {
  return (
    <div className="flex flex-wrap gap-2.5">
      {items.map((it) => (
        <Status key={it.kind} kind={it.kind}>
          {it.label}
        </Status>
      ))}
    </div>
  );
}

/** A text link with the launch page's arrow, which nudges on hover. */
export function ArrowLink({
  href,
  children,
  onClick,
  className = "",
}: {
  href: string;
  children: ReactNode;
  onClick?: () => void;
  className?: string;
}) {
  return (
    <Link
      href={href}
      onClick={onClick}
      className={`group inline-flex items-center gap-2 text-text underline decoration-border underline-offset-4 transition-colors duration-200 ease-out hover:text-accent ${className}`}
    >
      {children}
      <span className="transition-transform duration-200 ease-out group-hover:translate-x-1">
        <Arrow />
      </span>
    </Link>
  );
}

/**
 * The travelling "thought" — a lime dot on a slow orbit, the Brain reduced to
 * one idea. Decorative; pauses while its panel is off screen.
 */
export function Thought({ className = "" }: { className?: string }) {
  return (
    <span aria-hidden="true" className={`auth-thought ${className}`}>
      <span />
    </span>
  );
}
