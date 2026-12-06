import type { CSSProperties } from "react";
import { CONTACT, LINKS, MAKER } from "../content";
import { Arrow, GitHubMark, Kinetic } from "../primitives";
import "./mission.css";

/* 14 — Founder and mission. An editorial letter; no faces, no invented milestones. */

const QUOTE = "The hardest part was never the editing. It was the blank page on Monday morning.".split(" ");

export function Mission() {
  return (
    <section id="mission" className="cd-section cd-ms" data-tone="sand" data-shot="14-mission">
      <div className="cd-wrap cd-ms__grid">
        <header className="cd-ms__head">
          <p className="cd-index" data-reveal="fade">
            <span>14</span>
            <span>Why we are building this</span>
          </p>
          <Kinetic lines={[["Built for people"], ["who ", { text: "actually", serif: true }, " create."]]} />
        </header>

        <figure className="cd-ms__quote" data-scene="enter">
          <blockquote aria-label={QUOTE.join(" ")}>
            <p aria-hidden="true">
              {QUOTE.map((w, i) => (
                <span key={i} style={{ "--k": i / QUOTE.length } as CSSProperties}>
                  {w}{" "}
                </span>
              ))}
            </p>
          </blockquote>
          <svg className="cd-ms__underline" viewBox="0 0 520 28" fill="none" aria-hidden="true" preserveAspectRatio="none">
            <path pathLength="1" d="M4 18c60-12 118-14 176-8s108 12 168 4 110-10 168-2" stroke="#151515" strokeWidth="3" strokeLinecap="round" />
          </svg>
        </figure>

        <div className="cd-ms__letter">
          <p className="cd-label cd-ms__from" data-reveal="fade">
            A letter from {MAKER}
          </p>
          <div className="cd-ms__cols">
            <p data-reveal>
              We run a channel too. We know the feeling of a calendar with nothing on it, forty tabs open, and a
              growing suspicion that everyone else already made the video. Deciding what to create is the real work,
              and it is the part no one helps with.
            </p>
            <p data-reveal>
              The tools that promise to help are scattered. One for research, one for titles, one for scripts, one
              for clips. Each has its own subscription, and none of them knows your channel. You end up being the
              glue between them.
            </p>
            <p data-reveal>
              We wanted creative intelligence that is independent and belongs to the creator. So Clipdesk runs its
              models on your own computer, shows the evidence behind every idea, and says &ldquo;unavailable&rdquo;
              instead of guessing a number it cannot measure.
            </p>
            <p data-reveal>
              And we wanted it open. Anyone with a capable computer should be able to read it, run it and change it.
              The ambition is simple to say and hard to earn: help creators build channels they can sustain, one
              video worth making at a time.
            </p>
          </div>
          <p className="cd-ms__sign" data-reveal>
            — {MAKER}
          </p>
          <div className="cd-ms__actions" data-reveal>
            <a className="cd-btn" href={CONTACT.href} data-magnetic data-track="mission_contact" {...(CONTACT.kind === "github" ? { target: "_blank", rel: "noopener" } : {})}>
              {CONTACT.kind === "github" ? (
                <>
                  <GitHubMark /> Talk to us on GitHub
                </>
              ) : (
                <>Write to us</>
              )}
              <Arrow dir="up-right" />
            </a>
            <a className="cd-link" href={LINKS.buildLog} target="_blank" rel="noopener">
              Read the build log, unedited
            </a>
          </div>
        </div>

        {/* A desk seen from above: the empty page, the tabs, the one idea. */}
        <div className="cd-ms__desk" aria-hidden="true" data-scene="through">
          <svg viewBox="0 0 360 420" fill="none">
            <rect className="cd-ms__sheet cd-ms__sheet--a" x="40" y="60" width="210" height="270" rx="8" fill="#FBF9F4" stroke="#151515" strokeWidth="2.5" />
            <rect className="cd-ms__sheet cd-ms__sheet--b" x="110" y="110" width="210" height="270" rx="8" fill="#FBF9F4" stroke="#151515" strokeWidth="2.5" />
            <g className="cd-ms__sheet cd-ms__sheet--b">
              <path d="M138 158h120M138 186h154M138 214h96" stroke="#151515" strokeWidth="2.5" strokeLinecap="round" />
              <rect x="134" y="244" width="150" height="26" rx="5" fill="#D4FF45" stroke="#151515" strokeWidth="2" />
              <path d="M138 300h110M138 328h140" stroke="#151515" strokeWidth="2.5" strokeLinecap="round" />
            </g>
            <circle className="cd-ms__cup" cx="78" cy="368" r="34" fill="#FF725E" stroke="#151515" strokeWidth="2.5" />
            <circle className="cd-ms__cup" cx="78" cy="368" r="20" fill="#151515" />
            <path d="M300 40l-18 62" stroke="#151515" strokeWidth="9" strokeLinecap="round" />
            <path d="M282 102l-4 14" stroke="#B9A7FF" strokeWidth="9" strokeLinecap="round" />
          </svg>
        </div>
      </div>
    </section>
  );
}
