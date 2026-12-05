"use client";

import { useEffect, useState } from "react";

/**
 * The landing page's whole motion runtime, mounted once.
 *
 * Sections stay server-rendered and declare motion with data attributes:
 *
 *   data-reveal[="fade|scale|left|right"]  one-shot entrance (adds `.is-in`)
 *   data-scene="through|enter|pin"         scroll progress written to `--p` (0..1)
 *       through  0 when the top edge meets the viewport bottom, 1 when the
 *                bottom edge leaves the top. Use for parallax.
 *       enter    0 → 1 while the element rises into the upper viewport.
 *       pin      for a tall wrapper around a `position: sticky` child: 0 when
 *                it sticks, 1 when it releases. Native scrolling, no hijack.
 *   data-steps="n"                         also writes data-step="0..n-1"
 *   data-live                              `.is-live` while on screen; CSS
 *                                          animations inside pause otherwise
 *   data-tone="light|dark|lime|sand"       the nav recolours over it
 *   data-magnetic                          pointer-follow nudge (fine pointers)
 *   data-cursor                            writes --mx / --my in -1..1
 *   data-track="event_name"                anonymous aggregate click counter
 *
 * With reduced motion every scene is parked at its resolved state.
 *
 * `selector` defaults to the launch page's `.cd` wrapper. The auth screens pass
 * their own `.auth-scope` so they share this runtime without inheriting the
 * launch page's light-only palette.
 */
export function MotionRoot({ selector = ".cd" }: { selector?: string } = {}) {
  // Re-run the whole runtime if the visitor switches reduced motion on or off.
  const [motionPref, setMotionPref] = useState(0);
  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = () => setMotionPref((n) => n + 1);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    const root = document.querySelector<HTMLElement>(selector);
    if (!root) return;
    const html = document.documentElement;
    html.classList.add("cd-js");
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const fine = window.matchMedia("(hover: hover) and (pointer: fine)").matches;
    const cleanups: (() => void)[] = [];

    /* ---------------------------------------------------------- reveals */
    const revealIO = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          if (e.isIntersecting) {
            e.target.classList.add("is-in");
            revealIO.unobserve(e.target);
          }
        }
      },
      { rootMargin: "0px 0px -10% 0px", threshold: 0.01 },
    );
    root.querySelectorAll("[data-reveal]").forEach((el) => revealIO.observe(el));
    cleanups.push(() => revealIO.disconnect());

    /* ------------------------------------------------------------- live */
    const liveIO = new IntersectionObserver(
      (entries) => {
        for (const e of entries) e.target.classList.toggle("is-live", e.isIntersecting);
      },
      { rootMargin: "10% 0px 10% 0px" },
    );
    root.querySelectorAll("[data-live]").forEach((el) => liveIO.observe(el));
    cleanups.push(() => liveIO.disconnect());

    /* ----------------------------------------------------------- scenes */
    const scenes = Array.from(root.querySelectorAll<HTMLElement>("[data-scene]"));
    const last = new WeakMap<HTMLElement, number>();
    const write = (el: HTMLElement, p: number) => {
      const v = Math.round(Math.min(1, Math.max(0, p)) * 1000) / 1000;
      if (last.get(el) === v) return;
      last.set(el, v);
      el.style.setProperty("--p", String(v));
      const steps = Number(el.dataset.steps || 0);
      if (steps > 0) {
        const s = String(Math.min(steps - 1, Math.floor(v * steps)));
        if (el.dataset.step !== s) el.dataset.step = s;
      }
    };

    if (reduce) {
      for (const el of scenes) write(el, el.dataset.scene === "through" || el.dataset.scene === "" ? 0.5 : 1);
    } else {
      const active = new Set<HTMLElement>();
      let raf = 0;
      const update = () => {
        raf = 0;
        const vh = window.innerHeight;
        active.forEach((el) => {
          const r = el.getBoundingClientRect();
          const mode = el.dataset.scene;
          let p: number;
          if (mode === "pin") p = -r.top / Math.max(1, r.height - vh);
          else if (mode === "enter") p = (vh - r.top) / (vh * 0.85);
          else p = (vh - r.top) / (vh + r.height);
          write(el, p);
        });
      };
      const schedule = () => {
        if (!raf) raf = requestAnimationFrame(update);
      };
      const sceneIO = new IntersectionObserver(
        (entries) => {
          for (const e of entries) {
            const el = e.target as HTMLElement;
            if (e.isIntersecting) active.add(el);
            else {
              // Settle at the nearest end so a fast scroll never strands a scene mid-way.
              active.delete(el);
              const r = el.getBoundingClientRect();
              write(el, r.top > 0 ? 0 : 1);
            }
          }
          schedule();
        },
        { rootMargin: "15% 0px 15% 0px" },
      );
      scenes.forEach((el) => sceneIO.observe(el));
      window.addEventListener("scroll", schedule, { passive: true });
      window.addEventListener("resize", schedule, { passive: true });
      cleanups.push(() => {
        sceneIO.disconnect();
        window.removeEventListener("scroll", schedule);
        window.removeEventListener("resize", schedule);
        if (raf) cancelAnimationFrame(raf);
      });
    }

    /* --------------------------------------------------------- nav tone */
    const nav = root.querySelector<HTMLElement>(".cd-nav");
    if (nav) {
      const toneIO = new IntersectionObserver(
        (entries) => {
          for (const e of entries) {
            if (e.isIntersecting) nav.dataset.navTone = (e.target as HTMLElement).dataset.tone || "light";
          }
        },
        // A thin band just under the top edge: whichever section crosses it owns the nav.
        { rootMargin: "-44px 0px -94% 0px" },
      );
      root.querySelectorAll("[data-tone]").forEach((el) => {
        if (el !== nav) toneIO.observe(el);
      });
      cleanups.push(() => toneIO.disconnect());

      // The current section is reflected in the nav for orientation.
      const links = Array.from(nav.querySelectorAll<HTMLAnchorElement>(".cd-nav__links a[href^='#']"));
      const byId = new Map(links.map((a) => [a.getAttribute("href")!.slice(1), a]));
      const currentIO = new IntersectionObserver(
        (entries) => {
          for (const e of entries) {
            const a = byId.get(e.target.id);
            if (a && e.isIntersecting) {
              links.forEach((l) => l.removeAttribute("aria-current"));
              a.setAttribute("aria-current", "true");
            }
          }
        },
        { rootMargin: "-30% 0px -60% 0px" },
      );
      byId.forEach((_, id) => {
        const t = document.getElementById(id);
        if (t) currentIO.observe(t);
      });
      cleanups.push(() => currentIO.disconnect());
    }

    /* ------------------------------------------------ pointer niceties */
    if (fine && !reduce) {
      const onMove = (ev: PointerEvent) => {
        const t = ev.target as Element | null;
        const mag = t?.closest?.<HTMLElement>("[data-magnetic]");
        if (mag) {
          const r = mag.getBoundingClientRect();
          const dx = (ev.clientX - (r.left + r.width / 2)) / (r.width / 2);
          const dy = (ev.clientY - (r.top + r.height / 2)) / (r.height / 2);
          mag.style.setProperty("--tx", `${(dx * 7).toFixed(1)}px`);
          mag.style.setProperty("--ty", `${(dy * 5).toFixed(1)}px`);
        }
        const cur = t?.closest?.<HTMLElement>("[data-cursor]");
        if (cur) {
          const r = cur.getBoundingClientRect();
          cur.style.setProperty("--mx", (((ev.clientX - r.left) / r.width) * 2 - 1).toFixed(3));
          cur.style.setProperty("--my", (((ev.clientY - r.top) / r.height) * 2 - 1).toFixed(3));
        }
      };
      const onOut = (ev: PointerEvent) => {
        const mag = (ev.target as Element | null)?.closest?.<HTMLElement>("[data-magnetic]");
        if (mag && !mag.contains(ev.relatedTarget as Node | null)) {
          mag.style.setProperty("--tx", "0px");
          mag.style.setProperty("--ty", "0px");
        }
      };
      root.addEventListener("pointermove", onMove, { passive: true });
      root.addEventListener("pointerout", onOut, { passive: true });
      cleanups.push(() => {
        root.removeEventListener("pointermove", onMove);
        root.removeEventListener("pointerout", onOut);
      });
    }

    /* ------------------------------------------- anonymous click counts */
    const onClick = (ev: MouseEvent) => {
      const el = (ev.target as Element | null)?.closest?.<HTMLElement>("[data-track]");
      if (!el?.dataset.track) return;
      track(el.dataset.track);
    };
    root.addEventListener("click", onClick);
    cleanups.push(() => root.removeEventListener("click", onClick));

    return () => cleanups.forEach((fn) => fn());
  }, [motionPref]);

  return null;
}

/**
 * One aggregate counter per event name and day. No cookie, no identifier, no
 * IP stored; honours Do Not Track and Global Privacy Control. Failures are
 * ignored: analytics never affect the page.
 */
export function track(name: string) {
  try {
    const nav = navigator as Navigator & { globalPrivacyControl?: boolean };
    if (nav.doNotTrack === "1" || nav.globalPrivacyControl) return;
    const body = new Blob([JSON.stringify({ name })], { type: "application/json" });
    navigator.sendBeacon?.("/api/launch/events", body);
  } catch {
    /* ignore */
  }
}
