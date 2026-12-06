import type { CSSProperties } from "react";
import { Kinetic, Status } from "../primitives";
import "./research.css";

/**
 * 04 — Autonomous research.
 * A pinned "research desk" on wide screens: scroll progress evolves the
 * question, brings in video references, links related channels, sorts
 * audience observations and opens a gap. On small screens the same story is a
 * plain vertical sequence with reveals. Everything on the desk is example data.
 */

const QUESTIONS = ["video editing", "why do editing tutorials lose beginners?", "what would a beginner actually finish?"];

const STEPS = ["Question", "Video references", "Related channels", "Audience patterns", "Opportunity"];

/* Original, abstract thumbnails. Titles name the kind of video, not a real one. */
type Ref = { title: string; ch: string; fmt: "Long" | "Short"; dur: string; v: number; x: number; y: number; r: number; t: number };
const REFS: Ref[] = [
  { title: "Challenge format", ch: "Channel A", fmt: "Long", dur: "14:02", v: 0, x: 0, y: 4, r: -3, t: 0.2 },
  { title: "Side-by-side test", ch: "Channel B", fmt: "Long", dur: "9:47", v: 1, x: 24, y: 38, r: 2, t: 0.25 },
  { title: "Quick tip", ch: "Channel C", fmt: "Short", dur: "0:41", v: 2, x: 50, y: 0, r: 4, t: 0.3 },
  { title: "Beginner mistakes", ch: "Channel A", fmt: "Long", dur: "11:20", v: 3, x: 62, y: 44, r: -2, t: 0.34 },
  { title: "Myth check", ch: "Channel D", fmt: "Short", dur: "0:58", v: 4, x: 89.5, y: 22, r: -5, t: 0.38 },
];

type Obs = { text: string; c: 0 | 1; dx: number; dy: number; r: number };
const OBS: Obs[] = [
  { text: "“I gave up at the timeline”", c: 0, dx: 22, dy: -3.5, r: 5 },
  { text: "“Which software, honestly?”", c: 1, dx: -30, dy: 1.5, r: -4 },
  { text: "“Every tutorial skips step one”", c: 0, dx: 34, dy: 3, r: -6 },
  { text: "“Show me a real project”", c: 1, dx: -18, dy: -4.5, r: 6 },
  { text: "“Too many buttons”", c: 0, dx: 12, dy: 4.5, r: 3 },
  { text: "“Does the free one work?”", c: 1, dx: -40, dy: 5, r: -3 },
];

const FACTS = [
  {
    title: "Video discovery",
    body: "Clipdesk searches YouTube through the official Data API with several query families — challenges, comparisons, frustrations, experiments. You bring your own free API key. Metadata only: nothing is downloaded.",
  },
  {
    title: "Sources that need no keys",
    body: "StackExchange, GitHub, GDELT, RSS feeds and a self-hosted SearXNG gateway answer with zero keys, so a run never depends on a paid search subscription.",
  },
  {
    title: "Extensible tools",
    body: "Every research tool is a registered skill with a real code target. Add a source and the Brain can plan with it.",
  },
  {
    title: "Local intelligence",
    body: "Ranking, clustering, audience patterns and the writing itself run on the model on your own computer.",
  },
];

function Thumb({ v }: { v: number }) {
  const common = { viewBox: "0 0 160 90", preserveAspectRatio: "xMidYMid slice" as const, "aria-hidden": true };
  switch (v) {
    case 0:
      return (
        <svg {...common}>
          <rect width="160" height="90" fill="#151515" />
          <circle cx="48" cy="48" r="30" fill="#D4FF45" />
          <rect x="92" y="22" width="52" height="9" rx="2" fill="#F5F2EA" />
          <rect x="92" y="38" width="38" height="9" rx="2" fill="#F5F2EA" />
          <rect x="92" y="58" width="28" height="12" rx="6" fill="#FF725E" />
        </svg>
      );
    case 1:
      return (
        <svg {...common}>
          <rect width="80" height="90" fill="#B9A7FF" />
          <rect x="80" width="80" height="90" fill="#FF725E" />
          <path d="M80 0v90" stroke="#151515" strokeWidth="3" />
          <rect x="20" y="30" width="40" height="30" rx="3" fill="#151515" />
          <circle cx="120" cy="45" r="17" fill="#151515" />
          <circle cx="80" cy="45" r="13" fill="#F5F2EA" stroke="#151515" strokeWidth="3" />
        </svg>
      );
    case 2:
      return (
        <svg viewBox="0 0 90 160" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
          <rect width="90" height="160" fill="#D4FF45" />
          <path d="M20 118 45 40l25 78z" fill="#151515" />
          <rect x="18" y="130" width="54" height="8" rx="2" fill="#151515" />
        </svg>
      );
    case 3:
      return (
        <svg {...common}>
          <rect width="160" height="90" fill="#EBE6DA" />
          <path d="M18 70 52 34l22 20 26-32 42 48z" fill="#151515" />
          <circle cx="126" cy="24" r="10" fill="#FF725E" />
          <path d="m24 22 16 16m0-16L24 38" stroke="#151515" strokeWidth="4" strokeLinecap="round" />
        </svg>
      );
    default:
      return (
        <svg viewBox="0 0 90 160" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
          <rect width="90" height="160" fill="#151515" />
          <circle cx="45" cy="62" r="24" fill="none" stroke="#B9A7FF" strokeWidth="6" />
          <path d="M45 98v10" stroke="#B9A7FF" strokeWidth="6" strokeLinecap="round" />
          <rect x="20" y="128" width="50" height="8" rx="2" fill="#F5F2EA" />
        </svg>
      );
  }
}

export function Research() {
  return (
    <section id="features" className="cd-section cd-res" data-tone="light" data-shot="04-research" aria-labelledby="features-h">
      <div className="cd-wrap">
        <header className="cd-res-head">
          <p className="cd-index" data-reveal="fade">
            <span>04</span>
            <span>Autonomous research</span>
          </p>
          <Kinetic
            id="features-h"
            lines={[["While you're creating,"], ["Clipdesk is", { text: "discovering", serif: true }, "what comes next."]]}
          />
          <p className="cd-lede" data-reveal="">
            It starts with videos, not articles: what already exists, who made it, and what the audience still wants.
          </p>
        </header>
      </div>

      <div className="cd-res-pin" data-scene="pin" data-steps="5" data-step="0">
        <div className="cd-res-stage">
          <div className="cd-wrap cd-res-desk">
            {/* left rail: the evolving question and where we are */}
            <div className="cd-res-rail">
              <div className="cd-res-q">
                <span className="cd-label">Research question</span>
                <ol>
                  {QUESTIONS.map((q, i) => (
                    <li key={q} data-v={i}>
                      {q}
                    </li>
                  ))}
                </ol>
                <span className="cd-res-q__meta cd-label" aria-hidden="true">
                  it rewrites itself as evidence arrives
                </span>
              </div>
              <ol className="cd-res-steps" aria-hidden="true">
                {STEPS.map((s, i) => (
                  <li key={s} data-n={i}>
                    <i />
                    {s}
                  </li>
                ))}
              </ol>
              <p className="cd-res-flag">
                <Status kind="demo">Illustration — example data</Status>
              </p>
            </div>

            {/* the board */}
            <div className="cd-res-board">
              <h3 className="cd-label cd-res-zone">Video references</h3>
              <div className="cd-res-refs" data-reveal="fade">
                <svg className="cd-res-links" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
                  <path d="M11 16 C 26 86, 56 90, 73 56" />
                  <path d="M35 50 C 46 78, 62 76, 73 56" />
                  <path d="M55 16 C 66 -4, 86 2, 94.5 36" />
                </svg>
                {REFS.map((r) => (
                  <figure
                    key={r.title}
                    className="cd-res-ref"
                    data-fmt={r.fmt}
                    style={{ "--x": `${r.x}%`, "--y": `${r.y}%`, "--r": `${r.r}deg`, "--t": r.t } as CSSProperties}
                  >
                    <div className="cd-res-ref__img">
                      <Thumb v={r.v} />
                      <span className="cd-res-ref__fmt">{r.fmt}</span>
                      <span className="cd-res-ref__dur">{r.dur}</span>
                    </div>
                    <figcaption>
                      <b>{r.title}</b>
                      <span>{r.ch}</span>
                    </figcaption>
                  </figure>
                ))}
                <span className="cd-res-linknote cd-label" aria-hidden="true">
                  same channel · same format
                </span>
              </div>

              <h3 className="cd-label cd-res-zone cd-res-zone--aud">What the audience keeps saying</h3>
              <div className="cd-res-aud" data-reveal="fade">
                <div className="cd-res-cluster" data-c="0">
                  <span className="cd-label">Gets lost early</span>
                  {OBS.filter((o) => o.c === 0).map((o, i) => (
                    <p key={o.text} style={{ "--dx": o.dx, "--dy": o.dy, "--r": `${o.r}deg`, "--n": i } as CSSProperties}>
                      {o.text}
                    </p>
                  ))}
                </div>

                <div className="cd-res-gap">
                  <span className="cd-label">The gap</span>
                  <strong>Nobody finishes one small edit on camera, start to end.</strong>
                  <span className="cd-res-gap__cta">An idea worth developing</span>
                </div>

                <div className="cd-res-cluster" data-c="1">
                  <span className="cd-label">Wants proof</span>
                  {OBS.filter((o) => o.c === 1).map((o, i) => (
                    <p key={o.text} style={{ "--dx": o.dx, "--dy": o.dy, "--r": `${o.r}deg`, "--n": i } as CSSProperties}>
                      {o.text}
                    </p>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="cd-wrap">
        <div className="cd-res-real">
          <p className="cd-label cd-res-real__label" data-reveal="fade">
            What is real today
          </p>
          <ol className="cd-res-facts">
            {FACTS.map((f, i) => (
              <li key={f.title} data-reveal="" style={{ "--i": i } as CSSProperties}>
                <span className="cd-res-facts__n" aria-hidden="true">
                  0{i + 1}
                </span>
                <div>
                  <h3 className="cd-h3">{f.title}</h3>
                  <p className="cd-body">{f.body}</p>
                </div>
                <Status kind="live" />
              </li>
            ))}
          </ol>
        </div>
      </div>
    </section>
  );
}
