"use client";

import { Fragment, useCallback, useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { createBrain, type Brain } from "../brain-engine";
import { LINKS } from "../content";
import { GitHubMark, Logo } from "../primitives";
import "./film.css";

/**
 * The Clipdesk launch film: 43 seconds, code-driven, silent.
 *
 * Every animated element is a paused CSS animation whose delay is derived from
 * one clock variable (`--t`, seconds). Playing advances the clock; scrubbing
 * or frame capture just sets it. That makes the film seekable, pausable and
 * renderable frame by frame (scripts/landing/render_film.py) with no video
 * dependency on the page.
 */
export const FILM_SECONDS = 43;

/* start, end (the outgoing scene stays 0.9 s under the incoming wipe) */
const SCENES = [
  { id: "frustration", from: 0, to: 5 },
  { id: "brain", from: 5, to: 18 },
  { id: "invent", from: 18, to: 25 },
  { id: "script", from: 25, to: 32 },
  { id: "shorts", from: 32, to: 38 },
  { id: "open", from: 38, to: FILM_SECONDS + 1 },
] as const;

const CHAPTERS = [
  { t: 0, label: "The blank page" },
  { t: 5, label: "Meet the Brain" },
  { t: 10, label: "Video research" },
  { t: 18, label: "Original ideas" },
  { t: 25, label: "Script" },
  { t: 32, label: "Video and Shorts" },
  { t: 38, label: "Open source" },
];

type AProps = {
  s: number;
  d?: number;
  k?: "up" | "pop" | "wipe" | "draw" | "fade" | "down" | "left" | "right" | "drop" | "gone";
  className?: string;
  style?: CSSProperties;
  children?: ReactNode;
  as?: "div" | "span" | "p" | "i" | "b";
};

/** One timed element: starts at `s` seconds, runs for `d`. */
function A({ s, d = 0.8, k = "up", className = "", style, children, as: Tag = "div" }: AProps) {
  return (
    <Tag className={`f-a f-${k} ${className}`} style={{ "--s": s, "--d": d, ...style } as CSSProperties}>
      {children}
    </Tag>
  );
}

/** Kinetic line: words rise one after another from `s`. */
function Words({ s, text, gap = 0.09, className = "" }: { s: number; text: string; gap?: number; className?: string }) {
  return (
    <span className={`f-words ${className}`}>
      {text.split(" ").map((w, i) => (
        <Fragment key={i}>
          <span className="f-word">
            <A as="span" s={s + i * gap} d={0.7} k="up">
              {w}
            </A>
          </span>{" "}
        </Fragment>
      ))}
    </span>
  );
}

const ease = (x: number) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);
const seg = (t: number, a: number, b: number) => Math.min(1, Math.max(0, (t - a) / (b - a)));

export function Film({ record = false, format }: { record?: boolean; format?: "h" | "v" }) {
  const root = useRef<HTMLDivElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const brain = useRef<Brain | null>(null);
  const clock = useRef(0);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const [fmt, setFmt] = useState<"h" | "v">(format ?? "h");
  const [started, setStarted] = useState(false);
  const fmtRef = useRef(fmt);
  fmtRef.current = fmt;

  /* Paint one frame of the whole film for clock time t. */
  const paint = useCallback((t: number) => {
    const el = stage.current;
    if (!el) return;
    clock.current = t;
    el.style.setProperty("--t", t.toFixed(3));
    for (const sc of SCENES) {
      const node = el.querySelector<HTMLElement>(`[data-film-scene="${sc.id}"]`);
      if (node) node.dataset.on = String(t >= sc.from && t < sc.to + 0.9);
    }
    const b = brain.current;
    if (b && t >= 4.6 && t < 19) {
      const v = fmtRef.current === "v";
      const s = b.state;
      s.from = "scatter";
      s.to = "brain";
      s.mix = seg(t, 5.3, 8.3);
      s.energy = t > 7.5 ? 1 : s.mix * 0.6;
      s.hub = t > 8.3 && t < 10 ? Math.floor(((t - 8.3) / 1.7) * 7) % 7 : t >= 10 && t < 13 ? 1 : t >= 13 ? 3 : -1;
      const m = ease(seg(t, 10, 11.3));
      b.setCenter(v ? [0.5, 0.4 - m * 0.18] : [0.5 - m * 0.255, 0.4 + m * 0.1]);
      b.setScale(v ? 0.44 - m * 0.12 : 0.34 - m * 0.06);
      b.renderAt(t);
    }
  }, []);

  /* Fit the fixed design canvas into the window. */
  useEffect(() => {
    const fit = () => {
      const el = root.current;
      const st = stage.current;
      if (!el || !st) return;
      const auto: "h" | "v" = format ?? (window.innerHeight > window.innerWidth * 1.15 ? "v" : "h");
      if (auto !== fmtRef.current) setFmt(auto);
      const [w, h] = auto === "v" ? [1080, 1920] : [1920, 1080];
      const r = el.getBoundingClientRect();
      const k = record ? 1 : Math.min(r.width / w, r.height / h);
      st.style.transform = `scale(${k})`;
    };
    fit();
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, [format, record]);

  useEffect(() => {
    if (!canvas.current) return;
    const b = createBrain(canvas.current, {
      count: 170,
      colors: { ink: "#F5F2EA", lime: "#D4FF45", coral: "#FF725E", lavender: "#B9A7FF", bg: "#1F1F1D" },
      seed: 11,
    });
    brain.current = b;
    paint(clock.current);
    return () => {
      b.destroy();
      brain.current = null;
    };
  }, [paint, fmt]);

  /* Frame-capture hook for the renderer. */
  useEffect(() => {
    (window as unknown as { __film?: unknown }).__film = {
      duration: FILM_SECONDS,
      seek: (t: number) => {
        paint(t);
        setTime(t);
      },
    };
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (record) paint(0);
    else if (reduce) {
      // No autoplay: park on the closing frame, which is readable on its own.
      paint(FILM_SECONDS - 0.2);
      setTime(FILM_SECONDS - 0.2);
    } else {
      setPlaying(true);
      setStarted(true);
    }
  }, [paint, record]);

  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    let prev = performance.now();
    let lastUi = 0;
    const tick = (now: number) => {
      const t = Math.min(FILM_SECONDS, clock.current + Math.min(0.1, (now - prev) / 1000));
      prev = now;
      paint(t);
      if (now - lastUi > 200) {
        lastUi = now;
        setTime(t);
      }
      if (t >= FILM_SECONDS) {
        setPlaying(false);
        setTime(t);
        return;
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    const vis = () => {
      if (document.hidden) setPlaying(false);
    };
    document.addEventListener("visibilitychange", vis);
    return () => {
      cancelAnimationFrame(raf);
      document.removeEventListener("visibilitychange", vis);
    };
  }, [playing, paint]);

  const toggle = () => {
    if (!playing && clock.current >= FILM_SECONDS - 0.05) paint(0);
    setStarted(true);
    setPlaying((p) => !p);
  };
  const seekTo = (t: number) => {
    paint(t);
    setTime(t);
    setStarted(true);
  };
  const chapter = [...CHAPTERS].reverse().find((c) => time >= c.t)?.label ?? CHAPTERS[0].label;
  const ended = time >= FILM_SECONDS - 0.05;

  return (
    <div
      ref={root}
      className="film"
      data-format={fmt}
      data-record={record}
      onKeyDown={(e) => {
        if (e.target instanceof HTMLInputElement || e.target instanceof HTMLAnchorElement) return;
        if (e.key === " " || e.key === "k") {
          e.preventDefault();
          toggle();
        }
      }}
    >
      <div ref={stage} className="film__stage" aria-hidden="true" onClick={record ? undefined : toggle}>
        {/* ------------------------------------------------ 0–5 the blank page */}
        <section className="f-scene f-s1" data-film-scene="frustration">
          <A s={0.2} d={0.6} k="fade" className="f-s1__doc">
            <span className="f-mono">Untitled video idea (14)</span>
            <i className="f-cursor" />
          </A>
          <div className="f-s1__cal">
            {["Mon", "Tue", "Wed", "Thu", "Fri"].map((d, i) => (
              <A key={d} s={0.5 + i * 0.12} d={0.5} k="pop" className="f-s1__day">
                <span className="f-mono">{d}</span>
                <b>?</b>
              </A>
            ))}
          </div>
          <p className="f-big f-s1__line">
            <Words s={1.3} text="Monday again." />
            <br />
            <Words s={2.1} text="No idea what to film." className="f-serif" />
          </p>
          {[
            ["12 tabs open", 2.7, -9, "8%", "16%"],
            ["trending??", 3.0, 7, "74%", "12%"],
            ["B-roll_FINAL_v3.mov", 3.3, -4, "68%", "74%"],
            ["what are they posting", 3.6, 5, "9%", "78%"],
          ].map(([txt, s, r, l, tp]) => (
            <A key={String(txt)} s={Number(s)} d={0.5} k="drop" className="f-s1__chip" style={{ left: String(l), top: String(tp), rotate: `${r}deg` }}>
              {txt}
            </A>
          ))}
        </section>

        {/* ------------------------------------- 5–18 the Brain and its research */}
        <section className="f-scene f-s2" data-film-scene="brain">
          <A s={5} d={0.9} k="wipe" className="f-fill f-fill--graphite" />
          <canvas ref={canvas} className="f-s2__canvas" />
          <A s={9.7} d={0.5} k="gone" className="f-s2__title">
            <A s={6.6} d={0.6} k="fade" className="f-mono f-lime">
              Meet Clipdesk
            </A>
            <p className="f-big">
              <Words s={7.2} text="Your creative brain." />
              <br />
              <Words s={8.0} text="On autopilot." className="f-serif f-lime" />
            </p>
          </A>
          <div className="f-s2__research">
            <A s={10.6} d={0.6} k="fade" className="f-mono f-lime">
              While you create, it researches videos
            </A>
            <A s={11.0} d={0.7} k="up" className="f-s2__q">
              <span className="f-mono">Research question</span>
              What do editors still get wrong about pacing?
            </A>
            <div className="f-s2__refs">
              {[0, 1, 2, 3, 4, 5].map((i) => (
                <A key={i} s={11.9 + i * 0.28} d={0.6} k="pop" className={`f-ref f-ref--${i % 3}`}>
                  <i />
                  <span className="f-mono">{i % 2 ? "Short" : "Long"} · ref {i + 1}</span>
                </A>
              ))}
            </div>
            <div className="f-s2__clusters">
              {["Pacing confusion", "Tool fatigue", "Wants proof"].map((c, i) => (
                <A key={c} s={14.2 + i * 0.35} d={0.6} k="left" className="f-cluster">
                  <b />
                  {c}
                </A>
              ))}
            </div>
            <A s={15.6} d={0.7} k="pop" className="f-s2__opp">
              <span className="f-mono">Opportunity</span>
              Nobody has tested it side by side.
            </A>
            <A s={11.4} d={0.5} k="fade" className="f-note f-mono">
              Illustration · example data
            </A>
          </div>
        </section>

        {/* ------------------------------------------------- 18–25 invention */}
        <section className="f-scene f-s3" data-film-scene="invent">
          <A s={18} d={0.9} k="wipe" className="f-fill f-fill--lime" />
          <A s={18.7} d={0.5} k="fade" className="f-mono f-s3__kicker">
            Then it invents something worth filming
          </A>
          <div className="f-s3__collide">
            <A s={19.0} d={0.9} k="right" className="f-s3__chip">
              Video editing
            </A>
            <A s={19.9} d={0.5} k="pop" className="f-s3__plus">
              ×
            </A>
            <A s={19.2} d={0.9} k="left" className="f-s3__chip f-s3__chip--b">
              Old software
            </A>
          </div>
          <A s={20.6} d={0.9} k="pop" className="f-s3__card">
            <span className="f-mono f-lime">Original concept</span>
            <strong>
              <Words s={21.0} gap={0.07} text="I edited a whole video with software from 2005" />
            </strong>
            <div className="f-s3__why">
              {["Audience curiosity", "Your style", "Evidence", "Filmable"].map((w, i) => (
                <A key={w} as="span" s={22.3 + i * 0.22} d={0.5} k="pop">
                  {w}
                </A>
              ))}
            </div>
          </A>
          <A s={23.4} d={0.6} k="up" className="f-s3__no">
            Not a list of trends. <span className="f-serif">An idea.</span>
          </A>
        </section>

        {/* ---------------------------------------------------- 25–32 script */}
        <section className="f-scene f-s4" data-film-scene="script">
          <A s={25} d={0.9} k="wipe" className="f-fill f-fill--porcelain" />
          <div className="f-s4__left">
            <A s={25.8} d={0.5} k="fade" className="f-mono">
              Then it writes the whole script
            </A>
            <p className="f-big">
              <Words s={26.2} text="Scene by scene." />
              <br />
              <Words s={27.0} text="Ready to record." className="f-serif" />
            </p>
          </div>
          <A s={26.0} d={0.9} k="up" className="f-s4__page">
            <A s={26.7} d={0.5} k="fade" className="f-mono f-s4__h">
              01 · Opening hook
            </A>
            <A s={27.0} d={0.7} k="draw" className="f-s4__hi" />
            <A s={27.1} d={0.5} k="fade" className="f-s4__hook">
              This video was cut on a twenty-year-old program.
            </A>
            <div className="f-s4__cols">
              {[
                ["Say", [88, 70, 94, 52]],
                ["Show", [76, 92, 58]],
                ["Do", [84, 62, 72]],
              ].map(([h, ls], c) => (
                <div key={String(h)}>
                  <A s={27.9 + c * 0.3} d={0.4} k="fade" className="f-mono">
                    What to {String(h).toLowerCase()}
                  </A>
                  {(ls as number[]).map((l, i) => (
                    <A key={i} s={28.2 + c * 0.3 + i * 0.16} d={0.5} k="draw" className="f-s4__ln" style={{ width: `${l}%` }} />
                  ))}
                </div>
              ))}
            </div>
            <div className="f-s4__tags">
              {["B-roll", "Humor or twist", "Final reveal"].map((tg, i) => (
                <A key={tg} as="span" s={29.9 + i * 0.25} d={0.5} k="pop">
                  {tg}
                </A>
              ))}
            </div>
          </A>
        </section>

        {/* ---------------------------------------------------- 32–38 Shorts */}
        <section className="f-scene f-s5" data-film-scene="shorts">
          <A s={32} d={0.9} k="wipe" className="f-fill f-fill--graphite" />
          <A s={32.8} d={0.5} k="fade" className="f-mono f-lime f-s5__kicker">
            One video becomes many <em>· preview</em>
          </A>
          <div className="f-s5__row">
            <A s={32.9} d={0.8} k="pop" className="f-s5__wide">
              <i className="f-play" />
              <A s={33.6} d={1.6} k="draw" className="f-s5__bar" />
            </A>
            {[0, 1, 2].map((i) => (
              <A key={i} s={34.6 + i * 0.3} d={0.9} k="drop" className={`f-s5__short f-s5__short--${i}`}>
                <A as="span" s={35.6 + i * 0.3} d={0.4} k="pop" className="f-s5__cap">
                  {["wait for it", "twenty years old", "it still works"][i]}
                </A>
              </A>
            ))}
          </div>
          <p className="f-big f-s5__line">
            <Words s={35.9} text="Make one video." /> <Words s={36.5} text="Get a universe." className="f-serif f-lime" />
          </p>
        </section>

        {/* ----------------------------------------------- 38–43 open source */}
        <section className="f-scene f-s6" data-film-scene="open">
          <A s={38} d={0.9} k="wipe" className="f-fill f-fill--porcelain" />
          <A s={38.8} d={0.5} k="fade" className="f-mono">
            Open source · MIT · runs on your machine
          </A>
          <p className="f-huge">
            <Words s={39.1} text="Never run out of" />
            <br />
            <Words s={39.7} text="great" className="f-serif" /> <Words s={39.85} text="video" />{" "}
            <span className="f-markwrap">
              {/* span, not div: this highlight sits inside a <p>, and a block
                  element there is invalid HTML (hydration error). */}
              <A as="span" s={40.4} d={0.6} k="draw" className="f-markbg" />
              <Words s={40.0} text="ideas." />
            </span>
          </p>
          <A s={41.0} d={0.7} k="up" className="f-s6__brand">
            <Logo size={64} />
            clipdesk
          </A>
          <A s={41.5} d={0.6} k="fade" className="f-mono f-s6__url">
            {LINKS.repo.replace(/^https?:\/\//, "")}
          </A>
        </section>
      </div>

      {!record && (
        <>
          <p className="cd-sr">
            Clipdesk launch film, 43 seconds, silent. A creator faces a blank page on Monday with no idea what to film.
            Scattered fragments gather into the Clipdesk Brain: your creative brain, on autopilot. It researches
            videos, groups what audiences say and finds an opportunity. It invents an original concept, writes a
            scene-by-scene script with what to say, show and do, and turns one video into several Shorts, a preview
            feature. Clipdesk is open source under the MIT licence and runs on your machine.
          </p>
          {!started && (
            <button type="button" className="film__start" onClick={toggle}>
              <svg width="20" height="20" viewBox="0 0 14 14" aria-hidden="true">
                <path d="M3 1.5v11l9-5.5-9-5.5Z" fill="currentColor" />
              </svg>
              Play the film
            </button>
          )}
          <div className="film__bar">
            <a className="film__back" href="/landing">
              <Logo size={20} /> <span>clipdesk</span>
            </a>
            <button type="button" className="film__btn" onClick={toggle} aria-label={playing ? "Pause film" : ended ? "Replay film" : "Play film"}>
              <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
                {playing ? <path d="M3 1.5h3v11H3zM8 1.5h3v11H8z" fill="currentColor" /> : <path d="M3 1.5v11l9-5.5-9-5.5Z" fill="currentColor" />}
              </svg>
            </button>
            <label className="film__scrub">
              <span className="cd-sr">Position in film</span>
              <input
                type="range"
                min={0}
                max={FILM_SECONDS}
                step={0.1}
                value={time}
                aria-valuetext={`${Math.round(time)} of ${FILM_SECONDS} seconds, ${chapter}`}
                onChange={(e) => {
                  setPlaying(false);
                  seekTo(Number(e.target.value));
                }}
              />
            </label>
            <span className="film__time" aria-hidden="true">
              {chapter} · {String(Math.floor(time)).padStart(2, "0")}s
            </span>
            <a className="film__cta" href="/landing#get">
              Get Clipdesk
            </a>
            <a className="film__gh" href={LINKS.repo} target="_blank" rel="noopener" aria-label="Clipdesk on GitHub">
              <GitHubMark size={18} />
            </a>
          </div>
        </>
      )}
    </div>
  );
}
