import type { CSSProperties, ReactNode } from "react";
import { Kinetic } from "../primitives";
import "./problem.css";

/**
 * 02 — The creator problem.
 * One pinned stage. Scroll progress (`--p`) files ten loose fragments into a
 * tidy board and swaps a slumped creator for an upright one; a single
 * direction card lands at the end. Reduced motion shows the resolved state.
 */

type Frag = {
  kind: "doc" | "note" | "tabs" | "video" | "scroll" | "clip";
  label: string;
  /** chaos offset from the filed position: x in stage-width units, y in stage-height units */
  dx: number;
  dy: number;
  r: number;
  /** when (0..1) this fragment starts travelling */
  d: number;
  tint?: "lime" | "coral" | "lav";
  hideSmall?: boolean;
  art: ReactNode;
};

const Lines = ({ n = 3 }: { n?: number }) => (
  <span className="cd-prob-lines">
    {Array.from({ length: n }, (_, i) => (
      <i key={i} />
    ))}
  </span>
);

const FRAGS: Frag[] = [
  { kind: "doc", label: "Untitled 14", dx: -55, dy: -11, r: -9, d: 0.02, art: <span className="cd-prob-caret" /> },
  {
    kind: "note",
    label: "idea: something about… editing??",
    dx: -40,
    dy: -12,
    r: 7,
    d: 0.1,
    tint: "lime",
    art: null,
  },
  {
    kind: "tabs",
    label: "47 tabs",
    dx: -26,
    dy: 10,
    r: -5,
    d: 0.06,
    art: (
      <span className="cd-prob-tabs">
        <i />
        <i />
        <i />
        <i />
        <i />
        <i />
      </span>
    ),
  },
  {
    kind: "video",
    label: "everyone else's video",
    dx: -50,
    dy: 14,
    r: 6,
    d: 0.16,
    tint: "coral",
    hideSmall: true,
    art: <span className="cd-prob-play" />,
  },
  { kind: "doc", label: "Untitled 15", dx: -8, dy: -8, r: 11, d: 0.0, hideSmall: true, art: <span className="cd-prob-caret" /> },
  { kind: "scroll", label: "still researching…", dx: -30, dy: 14, r: -3, d: 0.2, art: <Lines n={5} /> },
  {
    kind: "clip",
    label: "B-roll_final_FINAL.mov",
    dx: -22,
    dy: -18,
    r: -12,
    d: 0.12,
    tint: "lav",
    art: (
      <span className="cd-prob-film">
        <i />
        <i />
        <i />
        <i />
      </span>
    ),
  },
  { kind: "note", label: "what if I— no.", dx: -72, dy: -24, r: -6, d: 0.24, hideSmall: true, art: null },
  {
    kind: "video",
    label: "the video that did it first",
    dx: -46,
    dy: -36,
    r: 9,
    d: 0.08,
    hideSmall: true,
    art: <span className="cd-prob-play" />,
  },
  {
    kind: "clip",
    label: "A-cam_0412.mov · unused",
    dx: -60,
    dy: -38,
    r: 4,
    d: 0.18,
    art: (
      <span className="cd-prob-film">
        <i />
        <i />
        <i />
        <i />
      </span>
    ),
  },
];

function Creator() {
  return (
    <svg className="cd-prob-creator" viewBox="0 0 320 300" fill="none" aria-hidden="true">
      {/* desk + laptop stay put */}
      <path d="M8 262h304" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
      <path d="M176 262l14-78h92l-10 78" stroke="currentColor" strokeWidth="3" strokeLinejoin="round" />
      <path className="cd-prob-screen" d="M196 192h78l-8 62h-80z" />
      <path d="M150 262h140" stroke="currentColor" strokeWidth="7" strokeLinecap="round" />

      {/* slumped */}
      <g className="cd-prob-pose cd-prob-pose--a" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round">
        <path d="M38 262c-4-58 14-98 58-104" />
        <circle cx="122" cy="176" r="30" fill="var(--bg)" />
        <path d="M108 184c6 5 14 5 20-1" transform="rotate(180 118 185)" />
        <path d="M108 170h7M127 172h7" />
        <path d="M70 196c24 30 40 54 72 62l8-58" />
        {/* the tangle overhead */}
        <path
          strokeWidth="2"
          d="M96 92c-22-14-8-44 16-36 20 6 12 34-8 28-18-6-4-36 22-30 28 6 18 46-10 40-14-3-12-20 2-22 22-3 40 22 20 36"
        />
        <path strokeWidth="2" d="M118 122l-4 14M132 118l2 10" />
      </g>

      {/* upright */}
      <g className="cd-prob-pose cd-prob-pose--b" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round">
        <path d="M40 262c-2-64 10-108 44-124" />
        <circle cx="104" cy="104" r="30" fill="var(--bg)" />
        <path d="M94 112c7 7 17 7 24-1" />
        <path d="M94 97h7M113 97h7" />
        <path d="M66 166c26 22 50 56 100 60" />
        <path d="M96 150c20 30 44 58 82 64" />
        {/* spark */}
        <path strokeWidth="2.5" d="M150 58l8-18M170 70l18-10M132 54l-2-20" />
      </g>
    </svg>
  );
}

export function Problem() {
  return (
    <section id="problem" className="cd-prob" data-tone="light" data-shot="02-problem" data-scene="pin" aria-labelledby="problem-h">
      <div className="cd-prob-stage" data-live>
        <div className="cd-wrap cd-prob-inner">
          <header className="cd-prob-head">
            <p className="cd-index" data-reveal="fade">
              <span>02</span>
              <span>The creator problem</span>
            </p>
            <Kinetic
              id="problem-h"
              lines={[["The hardest part of creating"], ["is", { text: "knowing", serif: true }, "what to create."]]}
            />
          </header>

          <div className="cd-prob-copy" aria-hidden="true">
            <p className="cd-lede cd-prob-copy__a">Forty tabs. Three half-ideas. Zero scripts.</p>
            <p className="cd-lede cd-prob-copy__b">One direction you actually want to film.</p>
          </div>
          <p className="cd-sr">
            Forty tabs, three half-ideas and zero scripts become one direction you actually want to film. Illustration:
            empty documents, unfinished notes, browser tabs, other people&apos;s videos, endless research and unused
            footage drift around a slumped creator, then file themselves into a tidy board as a single creative
            direction appears and the creator sits up.
          </p>

          <div className="cd-prob-scene" aria-hidden="true">
            <Creator />

            <div className="cd-prob-card">
              <span className="cd-label">Direction</span>
              <h3 className="cd-h3">
                This week: <span className="cd-prob-hi">film this.</span>
              </h3>
              <ul>
                <li>
                  <b>The idea</b> one sentence, not forty tabs
                </li>
                <li>
                  <b>Why now</b> what your audience keeps asking
                </li>
                <li>
                  <b>How</b> with the gear you already own
                </li>
              </ul>
            </div>

            <div className="cd-prob-board">
              <span className="cd-label cd-prob-board__label">Filed away</span>
              <ul className="cd-prob-filed">
                {FRAGS.map((f, i) => (
                  <li
                    key={i}
                    className={f.hideSmall ? "is-wide-only" : undefined}
                    style={{ "--dx": f.dx, "--dy": f.dy, "--r": `${f.r}deg`, "--d": f.d, "--n": i } as CSSProperties}
                  >
                    <div className="cd-prob-frag" data-kind={f.kind} data-tint={f.tint}>
                      <div className="cd-prob-frag__in">
                        <span className="cd-prob-frag__art">{f.art}</span>
                        <span className="cd-prob-frag__label">{f.label}</span>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
