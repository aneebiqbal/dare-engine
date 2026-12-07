"use client";

import { useCallback, useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode } from "react";
import { BrainCanvas } from "../brain-canvas";
import { HUBS } from "../brain-engine";
import { Kinetic, Status, type StatusKind } from "../primitives";
import "./brain.css";

/**
 * 03 — Meet your creative brain.
 * Desktop: the living network with seven selectable capabilities (tabs) and a
 * detail panel. Small screens: the same seven as sequential, fully readable
 * scenes under a shorter Brain; nothing depends on hover or on interaction.
 */

type Cap = {
  key: (typeof HUBS)[number]["key"];
  verb: string;
  line: string;
  note?: string;
  status: { kind: StatusKind; text?: string }[];
};

const CAPS: Cap[] = [
  {
    key: "research",
    verb: "Research",
    line: "Sweeps public sources for what people in your niche are asking, watching and arguing about.",
    status: [{ kind: "live" }],
  },
  {
    key: "discover",
    verb: "Discover",
    line: "Finds real videos around a topic — challenges, comparisons, experiments — and keeps them as references.",
    note: "Uses your own free YouTube Data API key. Metadata only; nothing is downloaded.",
    status: [{ kind: "live" }],
  },
  {
    key: "understand",
    verb: "Understand",
    line: "Sorts audience questions and frustrations into patterns, and learns your channel from a few simple answers.",
    status: [{ kind: "live" }],
  },
  {
    key: "invent",
    verb: "Invent",
    line: "Collides evidence with your personality to rank eight to ten private premises and select one winner worth filming.",
    status: [{ kind: "live" }],
  },
  {
    key: "write",
    verb: "Write",
    line: "Turns the concept you pick into a complete scene-by-scene script: what to say, what to show, what to do.",
    status: [{ kind: "live" }],
  },
  {
    key: "produce",
    verb: "Produce",
    line: "Builds the production plan, a teleprompter and a PDF production book for recording day.",
    note: "Cutting Shorts from your finished video is in preview.",
    status: [{ kind: "live" }, { kind: "preview", text: "Shorts: preview" }],
  },
  {
    key: "learn",
    verb: "Learn",
    line: "Remembers what you approve, what you reject and why, then steers the next round of ideas.",
    note: "It learns from your feedback, not from private analytics.",
    status: [{ kind: "live" }],
  },
];

/* ------------------------------------------------------------ mini scenes */
/* Small looping illustrations of each behaviour. Decorative: the sentence
   beside them says the same thing in words. */

const d = (n: number) => ({ "--d": `${n}s` }) as CSSProperties;

function Mini({ k }: { k: Cap["key"] }) {
  let body: ReactNode;
  switch (k) {
    case "research":
      body = (
        <ul className="cd-mb-rows">
          {["video search", "forum questions", "news + feeds"].map((t, i) => (
            <li key={t} className="cd-mb-pop" style={d(i * 0.5)}>
              <span>{t}</span>
              <i />
            </li>
          ))}
        </ul>
      );
      break;
    case "discover":
      body = (
        <div className="cd-mb-tiles">
          {[0, 1, 2, 3].map((i) => (
            <span key={i} className="cd-mb-pop" data-v={i} style={d(i * 0.35)}>
              <i />
            </span>
          ))}
        </div>
      );
      break;
    case "understand":
      body = (
        <div className="cd-mb-chips">
          {[
            ["how do I…", -34, 18],
            ["is it worth…", 26, -14],
            ["why does…", -18, -20],
            ["which one…", 40, 16],
          ].map(([t, x, y], i) => (
            <span key={t as string} className="cd-mb-gather" data-c={i % 2} style={{ "--sx": `${x}px`, "--sy": `${y}px`, ...d(i * 0.12) } as CSSProperties}>
              {t}
            </span>
          ))}
        </div>
      );
      break;
    case "invent":
      body = (
        <div className="cd-mb-collide">
          <span className="cd-mb-collide__a">old tech</span>
          <span className="cd-mb-collide__b">a real workday</span>
          <strong className="cd-mb-collide__r">A 2005 laptop, one modern workday</strong>
        </div>
      );
      break;
    case "write":
      body = (
        <div className="cd-mb-script">
          {[
            ["SAY", 88],
            ["SHOW", 64],
            ["DO", 76],
            ["SAY", 52],
          ].map(([t, w], i) => (
            <p key={i}>
              <span>{t}</span>
              <b className="cd-mb-type" style={{ width: `${w}%`, ...d(i * 0.4) }} />
            </p>
          ))}
        </div>
      );
      break;
    case "produce":
      body = (
        <div className="cd-mb-prod">
          <ul>
            {["shot list", "teleprompter", "PDF book"].map((t, i) => (
              <li key={t} className="cd-mb-pop" style={d(i * 0.45)}>
                <i />
                {t}
              </li>
            ))}
          </ul>
          <div className="cd-mb-prod__track">
            {[30, 18, 26, 14].map((w, i) => (
              <b key={i} className="cd-mb-type" data-c={i} style={{ width: `${w}%`, ...d(1.2 + i * 0.2) }} />
            ))}
          </div>
        </div>
      );
      break;
    default:
      body = (
        <div className="cd-mb-learn">
          <span className="cd-mb-learn__yes cd-mb-pop" style={d(0.2)}>
            ✓ more like this
          </span>
          <span className="cd-mb-learn__no cd-mb-pop" style={d(0.9)}>
            ✕ too generic
          </span>
          <svg viewBox="0 0 80 46" className="cd-mb-learn__dial">
            <path d="M6 42a34 34 0 0 1 68 0" fill="none" stroke="currentColor" strokeWidth="1.5" strokeDasharray="2 4" />
            <g className="cd-mb-learn__needle">
              <path d="M40 42V14" stroke="#D4FF45" strokeWidth="3" strokeLinecap="round" />
            </g>
            <circle cx="40" cy="42" r="3.5" fill="currentColor" />
          </svg>
        </div>
      );
  }
  return (
    <div className="cd-mb-mini" data-k={k} aria-hidden="true">
      {body}
    </div>
  );
}

/* ---------------------------------------------------------------- section */

export function MeetBrain() {
  const [active, setActive] = useState(0);
  const [paused, setPaused] = useState(false);
  const [pos, setPos] = useState<{ x: number; y: number }[] | null>(null);
  const stage = useRef<HTMLDivElement>(null);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const touched = useRef(false);

  // Hub label positions: the same mapping the engine uses (scale 0.4, centred).
  useEffect(() => {
    const el = stage.current;
    if (!el) return;
    const place = () => {
      const w = el.clientWidth;
      const h = el.clientHeight;
      const unit = Math.min(w * 0.5, h * 0.62) * 0.8;
      setPos(HUBS.map((hb) => ({ x: w / 2 + hb.x * unit, y: h / 2 + hb.y * unit })));
    };
    place();
    const ro = new ResizeObserver(place);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Gentle auto-advance: only on screen, only on the wide layout, and never
  // again once the visitor has chosen something.
  useEffect(() => {
    const el = stage.current;
    if (!el || paused) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const wide = window.matchMedia("(min-width: 901px)");
    let timer = 0;
    let onScreen = false;
    const sync = () => {
      window.clearInterval(timer);
      timer = 0;
      if (onScreen && wide.matches && !touched.current && !document.hidden) {
        timer = window.setInterval(() => {
          if (touched.current) {
            window.clearInterval(timer);
            return;
          }
          setActive((a) => (a + 1) % CAPS.length);
        }, 4500);
      }
    };
    const io = new IntersectionObserver(
      ([e]) => {
        onScreen = e.isIntersecting;
        sync();
      },
      { threshold: 0.35 },
    );
    io.observe(el);
    document.addEventListener("visibilitychange", sync);
    wide.addEventListener("change", sync);
    return () => {
      window.clearInterval(timer);
      io.disconnect();
      document.removeEventListener("visibilitychange", sync);
      wide.removeEventListener("change", sync);
    };
  }, [paused]);

  const choose = useCallback((i: number) => {
    touched.current = true;
    setActive(i);
  }, []);

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    let next = -1;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") next = (active + 1) % CAPS.length;
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = (active + CAPS.length - 1) % CAPS.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = CAPS.length - 1;
    if (next < 0) return;
    e.preventDefault();
    choose(next);
    tabs.current[next]?.focus();
  };

  const cap = CAPS[active];

  return (
    <section id="how" className="cd-section cd-mb" data-tone="dark" data-shot="03-brain" data-live aria-labelledby="how-h">
      <div className="cd-wrap">
        <header className="cd-mb-head">
          <p className="cd-index" data-reveal="fade">
            <span>03</span>
            <span>Meet your creative brain</span>
          </p>
          <Kinetic id="how-h" lines={[["One brain."], ["Everything your", { text: "channel", serif: true }, "needs."]]} />
        </header>

        <div className="cd-mb-body">
          <div ref={stage} className="cd-mb-stage" data-brain-stage>
            <BrainCanvas variant="network" tone="dark" hub={active} paused={paused} className="cd-mb-canvas" />

            <div className="cd-mb-hubs" role="tablist" aria-label="What the Brain does" onKeyDown={onKey} data-ready={pos ? "true" : "false"}>
              {CAPS.map((c, i) => (
                <button
                  key={c.key}
                  ref={(el) => {
                    tabs.current[i] = el;
                  }}
                  type="button"
                  role="tab"
                  id={`mb-tab-${c.key}`}
                  aria-selected={active === i}
                  aria-controls="mb-panel"
                  tabIndex={active === i ? 0 : -1}
                  className="cd-mb-hub"
                  data-side={HUBS[i].x < -0.05 ? "left" : HUBS[i].x > 0.05 ? "right" : "top"}
                  style={pos ? { left: pos[i].x, top: pos[i].y } : undefined}
                  onClick={() => choose(i)}
                >
                  <span className="cd-mb-hub__n">0{i + 1}</span>
                  {c.verb}
                </button>
              ))}
            </div>

            <button type="button" className="cd-pause cd-mb-pause" aria-pressed={paused} onClick={() => setPaused((p) => !p)}>
              <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
                {paused ? <path d="M2 1v8l7-4-7-4Z" fill="currentColor" /> : <path d="M2 1h2v8H2zM6 1h2v8H6z" fill="currentColor" />}
              </svg>
              {paused ? "Play" : "Pause"}
              <span className="cd-sr"> the Brain animation</span>
            </button>
          </div>

          {/* wide layout: one panel that follows the selected capability */}
          <div id="mb-panel" role="tabpanel" aria-labelledby={`mb-tab-${cap.key}`} className="cd-mb-panel" tabIndex={0}>
            <div key={cap.key} className="cd-mb-panel__in">
              <p className="cd-label cd-mb-panel__n">
                0{active + 1} <span>/ 07</span>
              </p>
              <h3 className="cd-mb-verb">{cap.verb}</h3>
              <p className="cd-mb-line">{cap.line}</p>
              <Mini k={cap.key} />
              <p className="cd-mb-status">
                {cap.status.map((s) => (
                  <Status key={s.kind} kind={s.kind}>
                    {s.text}
                  </Status>
                ))}
              </p>
              {cap.note && <p className="cd-mb-note">{cap.note}</p>}
            </div>
            <div className="cd-mb-steps" aria-hidden="true">
              {CAPS.map((c, i) => (
                <i key={c.key} data-on={i === active} />
              ))}
            </div>
          </div>

          {/* small screens: seven sequential scenes, each complete on its own */}
          <ol className="cd-mb-list">
            {CAPS.map((c, i) => (
              <li key={c.key} data-reveal="" style={{ "--i": i % 2 } as CSSProperties}>
                <span className="cd-label cd-mb-list__n">0{i + 1}</span>
                <div className="cd-mb-list__body">
                  <h3 className="cd-mb-verb">{c.verb}</h3>
                  <p className="cd-mb-line">{c.line}</p>
                  <Mini k={c.key} />
                  <p className="cd-mb-status">
                    {c.status.map((s) => (
                      <Status key={s.kind} kind={s.kind}>
                        {s.text}
                      </Status>
                    ))}
                  </p>
                  {c.note && <p className="cd-mb-note">{c.note}</p>}
                </div>
              </li>
            ))}
          </ol>
        </div>
      </div>
    </section>
  );
}
