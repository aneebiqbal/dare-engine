"use client";

import { useState } from "react";
import { BrainCanvas } from "../brain-canvas";
import { LINKS } from "../content";
import { Arrow, GitHubMark } from "../primitives";
import "./hero.css";

export type HeroDownload = { url: string; label: string } | null;

/**
 * 01 — Cinematic hero.
 * The headline and actions are plain HTML and paint immediately; the Brain
 * stage is decoration layered beside them and can be paused.
 */
export function Hero({ download }: { download?: HeroDownload }) {
  const [paused, setPaused] = useState(false);

  return (
    <section id="top" className="cd-hero" data-tone="light" data-shot="01-hero">
      <div className="cd-wrap cd-hero__inner">
        <p className="cd-hero__eyebrow cd-label">
          <span className="cd-hero__dot" aria-hidden="true" />
          Open-source creator intelligence · runs on your machine
        </p>

        <h1 className="cd-display cd-hero__title" aria-label="Never run out of great video ideas.">
          <span className="cd-hero__line" aria-hidden="true">
            <span style={{ "--w": 0 } as React.CSSProperties}>Never</span>{" "}
            <span style={{ "--w": 1 } as React.CSSProperties}>run</span>{" "}
            <span style={{ "--w": 2 } as React.CSSProperties}>out</span>{" "}
            <span style={{ "--w": 3 } as React.CSSProperties}>of</span>
          </span>
          <span className="cd-hero__line" aria-hidden="true">
            <span style={{ "--w": 4 } as React.CSSProperties} className="cd-serif">
              great
            </span>{" "}
            <span style={{ "--w": 5 } as React.CSSProperties}>video</span>{" "}
            <span style={{ "--w": 6 } as React.CSSProperties} className="cd-hero__ideas">
              ideas.
            </span>
          </span>
        </h1>

        <div className="cd-hero__copy">
          <p className="cd-lede">
            Meet Clipdesk. Your creative intelligence that researches what your audience wants, ranks private
            premises into one selected video, writes the script and prepares it for production.
          </p>
          <div className="cd-hero__actions">
            {download ? (
              <a
                className="cd-btn cd-btn--lime"
                href={download.url}
                download
                data-magnetic
                data-track="hero_download"
              >
                {download.label} <Arrow />
              </a>
            ) : (
              <a className="cd-btn cd-btn--lime" href="#get" data-magnetic data-track="hero_get">
                Get Clipdesk <Arrow />
              </a>
            )}
            <a className="cd-btn cd-btn--ghost" href={LINKS.film} data-magnetic data-track="hero_watch">
              <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
                <path d="M3 1.5v11l9-5.5-9-5.5Z" fill="currentColor" />
              </svg>
              Watch how it works
            </a>
          </div>
          <a className="cd-link cd-hero__gh" href={LINKS.repo} target="_blank" rel="noopener" data-track="hero_github">
            <GitHubMark size={16} /> Explore on GitHub
          </a>
        </div>

        <div className="cd-hero__stage" data-brain-stage data-phase="0" data-paused={paused}>
          <BrainCanvas
            variant="loop"
            paused={paused}
            className="cd-hero__canvas"
            center={[0.36, 0.5]}
            centerSmall={[0.5, 0.33]}
            scale={0.4}
            scaleSmall={0.36}
          />

          {/* Outputs that unfold from the Brain. Decorative; described below for assistive tech. */}
          <div className="cd-ho" aria-hidden="true">
            <div className="cd-ho__card">
              <span className="cd-label">Original concept</span>
              <strong>I edited a whole video with software from 2005</strong>
              <span className="cd-ho__meta">
                <i /> 6 video references <i /> filmable this week
              </span>
            </div>
            <div className="cd-ho__script">
              <span className="cd-label">Script</span>
              <b style={{ "--l": "92%" } as React.CSSProperties} />
              <b style={{ "--l": "74%" } as React.CSSProperties} />
              <b className="is-hi" style={{ "--l": "58%" } as React.CSSProperties} />
              <b style={{ "--l": "86%" } as React.CSSProperties} />
              <b style={{ "--l": "44%" } as React.CSSProperties} />
            </div>
            <div className="cd-ho__timeline">
              <span className="cd-label">Timeline</span>
              <div className="cd-ho__track">
                <i style={{ "--x": "0%", "--wd": "22%" } as React.CSSProperties} />
                <i className="is-lime" style={{ "--x": "24%", "--wd": "14%" } as React.CSSProperties} />
                <i style={{ "--x": "40%", "--wd": "20%" } as React.CSSProperties} />
                <i className="is-coral" style={{ "--x": "62%", "--wd": "11%" } as React.CSSProperties} />
                <i className="is-lav" style={{ "--x": "75%", "--wd": "13%" } as React.CSSProperties} />
                <i style={{ "--x": "90%", "--wd": "10%" } as React.CSSProperties} />
              </div>
            </div>
            <div className="cd-ho__shorts">
              <span className="is-lime" />
              <span className="is-coral" />
              <span className="is-lav" />
            </div>
          </div>

          <p className="cd-sr">
            Animation: scattered video frames, notes and questions gather into the Clipdesk Brain. The Brain produces
            an original video concept, which unfolds into a script, an editing timeline and three Shorts. The
            content shown is an illustrative example.
          </p>

          <div className="cd-hero__stagebar">
            <span className="cd-label cd-muted">Illustration · example content</span>
            <button type="button" className="cd-pause" aria-pressed={paused} onClick={() => setPaused((p) => !p)}>
              <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
                {paused ? <path d="M2 1v8l7-4-7-4Z" fill="currentColor" /> : <path d="M2 1h2v8H2zM6 1h2v8H6z" fill="currentColor" />}
              </svg>
              {paused ? "Play" : "Pause"}
              <span className="cd-sr"> hero animation</span>
            </button>
          </div>
        </div>
      </div>

      {/* The short version, and the way in, before any scrolling story. */}
      <div className="cd-wrap cd-strip">
        <ul className="cd-strip__facts">
          <li>
            <span className="cd-label cd-muted">Licence</span>
            Open source, MIT
          </li>
          <li>
            <span className="cd-label cd-muted">Where it runs</span>
            Your own Mac, local models
          </li>
          <li>
            <span className="cd-label cd-muted">What it makes</span>
            Ideas, scripts, production plans
          </li>
          <li>
            <span className="cd-label cd-muted">Status</span>
            Early beta, honestly labelled
          </li>
        </ul>
        <a className="cd-strip__run" href="#get" data-track="strip_get">
          <span className="cd-label">Run it from source today</span>
          <code>git clone {LINKS.repo.replace(/^https?:\/\//, "")} &amp;&amp; make up</code>
          <Arrow dir="down" />
        </a>
      </div>
    </section>
  );
}
