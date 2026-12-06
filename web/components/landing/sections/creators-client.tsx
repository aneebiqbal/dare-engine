"use client";

import { useEffect, useState } from "react";
import { Arrow } from "../primitives";

/** Previous / next for the mobile snap-scroller. Hidden on the desktop grid. */
export function GalleryControls({ listId }: { listId: string }) {
  const [pos, setPos] = useState(0);
  const [count, setCount] = useState(7);

  useEffect(() => {
    const list = document.getElementById(listId);
    if (!list) return;
    setCount(list.children.length);
    let raf = 0;
    const onScroll = () => {
      if (raf) return;
      raf = requestAnimationFrame(() => {
        raf = 0;
        const first = list.children[0] as HTMLElement | undefined;
        if (!first) return;
        const step = first.offsetWidth + parseFloat(getComputedStyle(list).columnGap || "0");
        setPos(Math.round(list.scrollLeft / Math.max(1, step)));
      });
    };
    list.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      list.removeEventListener("scroll", onScroll);
      if (raf) cancelAnimationFrame(raf);
    };
  }, [listId]);

  const go = (dir: number) => {
    const list = document.getElementById(listId);
    const target = list?.children[Math.min(count - 1, Math.max(0, pos + dir))] as HTMLElement | undefined;
    if (!list || !target) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    list.scrollTo({ left: target.offsetLeft - list.offsetLeft - parseFloat(getComputedStyle(list).paddingLeft || "0"), behavior: reduce ? "auto" : "smooth" });
  };

  return (
    <div className="cd-wrap cd-cr__controls">
      <span className="cd-label" aria-live="polite">
        {String(pos + 1).padStart(2, "0")} / {String(count).padStart(2, "0")} · swipe
      </span>
      <div>
        <button type="button" className="cd-cr__btn" onClick={() => go(-1)} disabled={pos <= 0} aria-label="Previous creator">
          <span style={{ display: "inline-flex", transform: "scaleX(-1)" }}>
            <Arrow />
          </span>
        </button>
        <button type="button" className="cd-cr__btn" onClick={() => go(1)} disabled={pos >= count - 1} aria-label="Next creator">
          <Arrow />
        </button>
      </div>
    </div>
  );
}
