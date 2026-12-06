import type { CSSProperties, ReactNode } from "react";
import { Kinetic, Status } from "../primitives";
import { GalleryControls } from "./creators-client";
import "./creators.css";

/* 13 — For every kind of creator. Seven tiles, seven compositions. */

const INK = "#151515";
const S = { stroke: INK, strokeWidth: 2.5, strokeLinejoin: "round", strokeLinecap: "round" } as const;

type Tile = {
  key: string;
  who: string;
  dream: string;
  use: ReactNode;
  art: ReactNode;
};

const TILES: Tile[] = [
  {
    key: "youtubers",
    who: "YouTubers",
    dream: "A week that never starts from zero.",
    use: "Clipdesk reads your channel's public uploads, researches around your pillars and hands you a short list of original concepts with the videos that inspired each one.",
    art: (
      <svg viewBox="0 0 320 220" fill="none">
        <rect x="36" y="58" width="190" height="118" rx="12" fill="#FBF9F4" {...S} transform="rotate(-7 131 117)" />
        <rect x="70" y="42" width="190" height="118" rx="12" fill="#B9A7FF" {...S} transform="rotate(4 165 101)" />
        <rect x="92" y="64" width="196" height="122" rx="12" fill={INK} {...S} />
        <path d="M172 104v42l36-21-36-21Z" fill="#D4FF45" />
        <rect x="106" y="168" width="96" height="6" rx="3" fill="#F5F2EA" />
        <rect x="106" y="168" width="38" height="6" rx="3" fill="#FF725E" />
        <circle cx="52" cy="34" r="13" fill="#FF725E" {...S} />
      </svg>
    ),
  },
  {
    key: "gamers",
    who: "Gamers",
    dream: "Turn four hours of play into the ten seconds people replay.",
    use: (
      <>
        Plan a challenge worth recording, then let the Shorts engine transcribe the session, find the moments and cut
        captioned vertical clips on your machine. <Status kind="preview" />
      </>
    ),
    art: (
      <svg viewBox="0 0 320 200" fill="none">
        <path d="M84 60h152c40 0 62 34 66 78 3 30-28 42-48 20l-22-24H88l-22 24c-20 22-51 10-48-20 4-44 26-78 66-78Z" fill="#D4FF45" {...S} stroke="#F5F2EA" />
        <path d="M94 88v34M77 105h34" stroke={INK} strokeWidth="9" strokeLinecap="round" />
        <circle cx="216" cy="92" r="10" fill="#FF725E" stroke={INK} strokeWidth="2.5" />
        <circle cx="244" cy="114" r="10" fill="#B9A7FF" stroke={INK} strokeWidth="2.5" />
        <path d="M150 104h22" stroke={INK} strokeWidth="5" strokeLinecap="round" />
        <path d="M40 30l10 10M280 26l-12 12M160 14v16" stroke="#F5F2EA" strokeWidth="2.5" strokeLinecap="round" />
      </svg>
    ),
  },
  {
    key: "filmmakers",
    who: "Filmmakers",
    dream: "A story with a shape before the camera rolls.",
    use: "Each idea arrives as scenes: what to say, what to show, what to do, where the twist lands and how it should be cut. Take the production book to set as a PDF.",
    art: (
      <svg viewBox="0 0 220 280" fill="none">
        <rect x="30" y="112" width="160" height="124" rx="10" fill="#FBF9F4" {...S} />
        <path d="M30 112 186 70l6 24L36 136l-6-24Z" fill={INK} {...S} />
        <path d="m62 104 12-22M100 94l12-22M138 84l12-22" stroke="#FBF9F4" strokeWidth="9" />
        <path d="M52 158h116M52 182h78M52 206h98" {...S} />
        <rect x="150" y="20" width="44" height="34" rx="4" fill="#D4FF45" {...S} transform="rotate(10 172 37)" />
      </svg>
    ),
  },
  {
    key: "educators",
    who: "Educators",
    dream: "Make the hard idea the one they remember.",
    use: "Turn a syllabus topic into a hook, a demonstration and a recap. Clipdesk checks every factual sentence in the script against the evidence it gathered and flags what is unsupported.",
    art: (
      <svg viewBox="0 0 320 210" fill="none">
        <rect x="28" y="24" width="264" height="148" rx="10" fill={INK} {...S} />
        <path d="M60 138c26-70 52-70 78 0s52 70 78 0" stroke="#D4FF45" strokeWidth="3" strokeLinecap="round" />
        <path d="M60 138h196" stroke="#F5F2EA" strokeWidth="2" strokeDasharray="4 7" strokeLinecap="round" />
        <circle cx="138" cy="138" r="7" fill="#FF725E" stroke="#F5F2EA" strokeWidth="2" />
        <path d="M232 52h34M232 68h22" stroke="#F5F2EA" strokeWidth="3" strokeLinecap="round" />
        <path d="M120 172v22M200 172v22M96 194h128" {...S} />
      </svg>
    ),
  },
  {
    key: "technology",
    who: "Technology creators",
    dream: "An experiment, not another spec sheet.",
    use: "Start from a tool, a gadget or a release and get a testable premise: a comparison, a constraint or a real-world workday challenge, built on what audiences are already asking.",
    art: (
      <svg viewBox="0 0 320 210" fill="none">
        <rect x="104" y="50" width="112" height="112" rx="14" fill="#FBF9F4" {...S} />
        <rect x="132" y="78" width="56" height="56" rx="8" fill="#D4FF45" {...S} />
        <path d="M128 50V26M160 50V18M192 50V26M128 162v24M160 162v32M192 162v24M104 78H78M104 106H62M104 134H78M216 78h26M216 106h42M216 134h26" {...S} />
        <circle cx="160" cy="18" r="7" fill="#FF725E" {...S} />
        <circle cx="62" cy="106" r="7" fill={INK} />
        <circle cx="258" cy="106" r="7" fill={INK} />
      </svg>
    ),
  },
  {
    key: "independent",
    who: "Independent creators",
    dream: "A whole studio's thinking, with nobody on payroll.",
    use: "Research, ideas, scripts and a recording plan from one free, open-source tool that runs on the computer you already own. No subscription to keep the lights on.",
    art: (
      <svg viewBox="0 0 220 240" fill="none">
        <rect x="80" y="26" width="60" height="104" rx="30" fill="#FF725E" {...S} />
        <path d="M94 62h32M94 82h32" {...S} />
        <path d="M56 104c0 38 24 60 54 60s54-22 54-60M110 164v40M74 206h72" {...S} />
        <path d="M30 60c-10 16-10 36 0 52M190 60c10 16 10 36 0 52" {...S} strokeDasharray="2 9" />
      </svg>
    ),
  },
  {
    key: "teams",
    who: "Creative teams",
    dream: "Three channels, three voices, one shared brain.",
    use: (
      <>
        Give every channel its own persona, strategy and research topics inside one workspace.{" "}
        <Status kind="live">Personas + multi-channel</Status> <Status kind="planned">Shared approvals</Status>
      </>
    ),
    art: (
      <svg viewBox="0 0 420 180" fill="none">
        <path d="M24 46h372M24 92h372M24 138h372" stroke="#F5F2EA" strokeOpacity=".3" strokeWidth="2" strokeDasharray="3 8" />
        <rect x="70" y="30" width="120" height="32" rx="16" fill="#D4FF45" stroke="#F5F2EA" strokeWidth="2.5" />
        <rect x="170" y="76" width="160" height="32" rx="16" fill="#FF725E" stroke="#F5F2EA" strokeWidth="2.5" />
        <rect x="110" y="122" width="96" height="32" rx="16" fill="#B9A7FF" stroke="#F5F2EA" strokeWidth="2.5" />
        <circle cx="46" cy="46" r="17" fill={INK} stroke="#D4FF45" strokeWidth="3" />
        <circle cx="46" cy="92" r="17" fill={INK} stroke="#FF725E" strokeWidth="3" />
        <circle cx="46" cy="138" r="17" fill={INK} stroke="#B9A7FF" strokeWidth="3" />
        <path d="M250 62v14M158 108v14" stroke="#F5F2EA" strokeWidth="2.5" strokeLinecap="round" />
      </svg>
    ),
  },
];

export function Creators() {
  return (
    <section id="creators" className="cd-section cd-cr" data-tone="light" data-shot="13-creators">
      <div className="cd-wrap">
        <header className="cd-cr__head">
          <p className="cd-index" data-reveal="fade">
            <span>13</span>
            <span>For every kind of creator</span>
          </p>
          <Kinetic lines={[["Different creators."], [{ text: "Different dreams.", serif: true }], ["One creative ", { text: "brain.", mark: true }]]} />
        </header>
      </div>

      <div className="cd-cr__viewport">
        <ul className="cd-cr__grid" id="cd-cr-list" aria-label="Creator types">
          {TILES.map((t, i) => (
            <li key={t.key} className={`cd-cr__tile cd-cr__tile--${t.key}`} data-reveal style={{ "--i": i % 3 } as CSSProperties} tabIndex={0}>
              <div className="cd-cr__art" aria-hidden="true">
                {t.art}
              </div>
              <div className="cd-cr__text">
                <p className="cd-label cd-cr__n">0{i + 1} / 07</p>
                <h3 className="cd-h3">{t.who}</h3>
                <p className="cd-cr__dream">{t.dream}</p>
                <p className="cd-cr__use">{t.use}</p>
              </div>
            </li>
          ))}
        </ul>
      </div>
      <GalleryControls listId="cd-cr-list" />
    </section>
  );
}
