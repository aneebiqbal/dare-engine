"use client";

import { useEffect, useRef } from "react";

/**
 * Measures where each title word sits in the document and where the same word
 * sits in the large "ghost" sentence, and stores the difference as CSS
 * variables. script.css interpolates between the two with scroll progress, so
 * the concept visibly becomes the script's title. Also measures how far the
 * page must slide for its last block to come into view.
 */
export function ScriptFlip() {
  const ref = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    const frame = ref.current?.parentElement;
    if (!frame) return;
    const stage = frame.closest<HTMLElement>(".cd-scr-stage");
    const page = frame.querySelector<HTMLElement>(".cd-scr-page");
    const wrap = frame.querySelector<HTMLElement>(".cd-scr-pagewrap");
    if (!stage || !page || !wrap) return;

    let raf = 0;
    const measure = () => {
      raf = 0;
      stage.classList.add("is-measuring");
      const words = frame.querySelectorAll<HTMLElement>(".cd-scr-w");
      const ghosts = frame.querySelectorAll<HTMLElement>(".cd-scr-g");
      const out: [HTMLElement, number, number, number][] = [];
      words.forEach((w, i) => {
        const g = ghosts[i];
        if (!g) return;
        const a = w.getBoundingClientRect();
        const b = g.getBoundingClientRect();
        out.push([w, b.left - a.left, b.top - a.top, b.height / Math.max(1, a.height)]);
      });
      const over = Math.max(0, page.offsetHeight - wrap.clientHeight);
      stage.classList.remove("is-measuring");
      for (const [w, dx, dy, s] of out) {
        w.style.setProperty("--dx", `${dx.toFixed(1)}px`);
        w.style.setProperty("--dy", `${dy.toFixed(1)}px`);
        w.style.setProperty("--s", s.toFixed(3));
      }
      page.style.setProperty("--over", `${over}px`);
      stage.classList.add("is-ready");
    };
    const schedule = () => {
      if (!raf) raf = requestAnimationFrame(measure);
    };
    const ro = new ResizeObserver(schedule);
    ro.observe(stage);
    ro.observe(page);
    document.fonts?.ready.then(schedule).catch(() => {});
    schedule();
    return () => {
      ro.disconnect();
      if (raf) cancelAnimationFrame(raf);
    };
  }, []);

  return <span ref={ref} hidden />;
}
