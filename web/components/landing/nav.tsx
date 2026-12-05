"use client";

import { useEffect, useRef, useState } from "react";
import { LINKS, NAV } from "./content";
import { Arrow, GitHubMark, Logo } from "./primitives";

/** Floating pill navigation. Recolours over dark sections (see MotionRoot). */
export function Nav({ repoMeta }: { repoMeta: string }) {
  const [open, setOpen] = useState(false);
  const burger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const main = document.getElementById("cd-main");
    const foot = document.getElementById("cd-footer");
    if (open) {
      document.body.style.overflow = "hidden";
      main?.setAttribute("inert", "");
      foot?.setAttribute("inert", "");
      menu.current?.querySelector<HTMLAnchorElement>("a")?.focus();
    } else {
      document.body.style.overflow = "";
      main?.removeAttribute("inert");
      foot?.removeAttribute("inert");
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && open) {
        setOpen(false);
        burger.current?.focus();
      }
    };
    const onResize = () => {
      if (window.innerWidth > 1060) setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", onResize);
      document.body.style.overflow = "";
    };
  }, [open]);

  return (
    <>
      <nav className="cd-nav" aria-label="Primary" data-menu-open={open} suppressHydrationWarning>
        <a className="cd-nav__logo" href="#top" aria-label="Clipdesk, back to top" onClick={() => setOpen(false)}>
          <Logo />
          clipdesk
        </a>
        <ul className="cd-nav__links">
          {NAV.map((n) => (
            <li key={n.href}>
              <a href={n.href}>{n.label}</a>
            </li>
          ))}
        </ul>
        <div className="cd-nav__actions">
          <a className="cd-nav__gh" href={LINKS.repo} target="_blank" rel="noopener" data-track="nav_github">
            <GitHubMark size={16} />
            <span>GitHub</span>
            <span className="cd-muted" style={{ color: "inherit", opacity: 0.6 }}>
              {repoMeta}
            </span>
          </a>
          <a className="cd-nav__gh" href={LINKS.app} data-track="nav_use">
            Use now
          </a>
          <a className="cd-nav__cta" href="#get" data-track="nav_get" onClick={() => setOpen(false)}>
            Get Clipdesk
          </a>
          <button
            ref={burger}
            type="button"
            className="cd-nav__burger"
            aria-expanded={open}
            aria-controls="cd-menu"
            aria-label={open ? "Close menu" : "Open menu"}
            onClick={() => setOpen((v) => !v)}
          >
            <span />
            <span />
          </button>
        </div>
      </nav>

      <div ref={menu} id="cd-menu" className="cd-menu" data-open={open} aria-hidden={!open}>
        <ol>
          {NAV.map((n, i) => (
            <li key={n.href} style={{ "--i": i } as React.CSSProperties}>
              <a href={n.href} tabIndex={open ? 0 : -1} onClick={() => setOpen(false)}>
                {n.label}
              </a>
            </li>
          ))}
        </ol>
        <div className="cd-menu__foot">
          <a className="cd-btn cd-btn--lime" href="#get" tabIndex={open ? 0 : -1} onClick={() => setOpen(false)} data-track="menu_get">
            Get Clipdesk <Arrow />
          </a>
          <a className="cd-btn cd-btn--ghost" href={LINKS.app} tabIndex={open ? 0 : -1} data-track="menu_use">
            Use now
          </a>
          <a className="cd-btn cd-btn--ghost" href={LINKS.repo} target="_blank" rel="noopener" tabIndex={open ? 0 : -1} data-track="menu_github">
            <GitHubMark /> Explore on GitHub
          </a>
        </div>
      </div>
    </>
  );
}
