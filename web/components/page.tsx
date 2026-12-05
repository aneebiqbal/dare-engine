import type { ReactNode } from "react";
import Link from "next/link";
import { Nav } from "./nav";
import { Eyebrow } from "./ui";
import { Logo } from "./landing/primitives";

export function Page({
  eyebrow,
  title,
  children,
  action,
}: {
  eyebrow: string;
  title: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <main className="mx-auto flex min-h-[100dvh] w-full max-w-[96rem] flex-col gap-12 px-[clamp(1.25rem,4vw,3rem)] pb-24 pt-8">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <Link
          href="/"
          className="flex items-center gap-2 font-display text-base font-bold tracking-tight"
        >
          <Logo size={20} />
          <span>clipdesk</span>
        </Link>
        <Nav />
      </header>
      <section className="flex flex-col gap-4">
        <Eyebrow>{eyebrow}</Eyebrow>
        <h1 className="app-h1">{title}</h1>
        {action}
      </section>
      {children}
    </main>
  );
}
