import type { CSSProperties, ReactNode } from "react";
import { SectionHead, Status } from "../primitives";
import "./ideas.css";

/**
 * 05 — Original ideas. The invention laboratory.
 * Three ordinary subjects collide into a premise worth filming. Every row is a
 * scroll scene: its own `--p` strikes the usual take, fuses two shapes and
 * develops the thumbnail and title. All titles and thumbnails are original
 * illustrations written for this page.
 */

type Row = {
  subject: string;
  usual: string;
  kind: string;
  title: string;
  thumb: ReactNode;
  thumbAlt: string;
};

/* ------------------------------------------------------- thumbnail artwork */

const ThumbScreenOff = (
  <svg viewBox="0 0 320 180" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
    <rect width="320" height="180" fill="#151515" />
    <circle cx="262" cy="34" r="84" fill="#B9A7FF" />
    {/* a monitor that is switched off */}
    <rect x="150" y="38" width="138" height="88" rx="8" fill="#151515" stroke="#F5F2EA" strokeWidth="3" />
    <path d="M206 126v18M184 146h70" stroke="#F5F2EA" strokeWidth="3" strokeLinecap="round" />
    <path d="M178 62l82 40M260 62l-82 40" stroke="#FF725E" strokeWidth="7" strokeLinecap="round" />
    {/* what is left: the sound */}
    <g stroke="#D4FF45" strokeWidth="5" strokeLinecap="round">
      <path d="M22 150v-12M34 150v-30M46 150v-18M58 150v-44M70 150v-24M82 150v-36M94 150v-14M106 150v-28M118 150v-10" />
    </g>
    <text x="20" y="62" fill="#F5F2EA" fontSize="38" fontWeight="800" letterSpacing="-1.5">
      SCREEN
    </text>
    <text x="20" y="98" fill="#D4FF45" fontSize="38" fontWeight="800" letterSpacing="-1.5">
      OFF.
    </text>
  </svg>
);

const ThumbThreeWays = (
  <svg viewBox="0 0 320 180" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
    <rect width="320" height="180" fill="#F5F2EA" />
    <rect x="0" y="0" width="107" height="180" fill="#F5F2EA" />
    <rect x="107" y="0" width="106" height="180" fill="#B9A7FF" />
    <rect x="213" y="0" width="107" height="180" fill="#FF725E" />
    <path d="M107 0v180M213 0v180" stroke="#151515" strokeWidth="3" />
    {/* one prompt · a chain of steps · a person with a checklist */}
    <rect x="24" y="96" width="60" height="40" rx="8" fill="#151515" />
    <path d="M36 110h36M36 122h22" stroke="#F5F2EA" strokeWidth="4" strokeLinecap="round" />
    <g fill="#151515">
      <circle cx="136" cy="100" r="9" />
      <circle cx="160" cy="118" r="9" />
      <circle cx="184" cy="136" r="9" />
    </g>
    <path d="M136 100l24 18 24 18" stroke="#151515" strokeWidth="3" />
    <circle cx="266" cy="98" r="13" fill="#151515" />
    <path d="M244 150c0-16 10-26 22-26s22 10 22 26" fill="#151515" />
    <text x="14" y="52" fill="#151515" fontSize="46" fontWeight="800" letterSpacing="-2">
      1
    </text>
    <text x="120" y="52" fill="#151515" fontSize="46" fontWeight="800" letterSpacing="-2">
      2
    </text>
    <text x="226" y="52" fill="#151515" fontSize="46" fontWeight="800" letterSpacing="-2">
      3
    </text>
    <rect x="0" y="152" width="320" height="28" fill="#151515" />
    <text x="14" y="172" fill="#D4FF45" fontSize="17" fontWeight="800" letterSpacing="0.5">
      SAME BRIEF. THREE WAYS.
    </text>
  </svg>
);

const ThumbOldLaptop = (
  <svg viewBox="0 0 320 180" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
    <rect width="320" height="180" fill="#FF725E" />
    <path d="M0 132h320v48H0z" fill="#151515" />
    {/* a thick 2009 laptop */}
    <rect x="150" y="34" width="142" height="92" rx="6" fill="#F5F2EA" stroke="#151515" strokeWidth="4" />
    <rect x="162" y="46" width="118" height="68" fill="#151515" />
    <path d="M134 126h174l10 22H124z" fill="#F5F2EA" stroke="#151515" strokeWidth="4" strokeLinejoin="round" />
    {/* a loading spinner that never ends */}
    <circle cx="221" cy="80" r="16" fill="none" stroke="#F5F2EA" strokeOpacity="0.25" strokeWidth="5" />
    <path d="M221 64a16 16 0 0 1 16 16" fill="none" stroke="#D4FF45" strokeWidth="5" strokeLinecap="round" />
    <text x="16" y="62" fill="#151515" fontSize="50" fontWeight="800" letterSpacing="-2.5">
      2009
    </text>
    <text x="16" y="98" fill="#F5F2EA" fontSize="27" fontWeight="800" letterSpacing="-1">
      9 TO 5
    </text>
    <text x="16" y="166" fill="#D4FF45" fontSize="15" fontWeight="800" letterSpacing="0.6">
      WHAT BREAKS FIRST?
    </text>
  </svg>
);

const ROWS: Row[] = [
  {
    subject: "Video editing",
    usual: "10 editing tips for beginners",
    kind: "An unexpected editing challenge",
    title: "I edited this whole video with the screen off, by ear alone",
    thumb: ThumbScreenOff,
    thumbAlt: "Illustrated thumbnail: a monitor crossed out beside a sound waveform, with the words Screen off.",
  },
  {
    subject: "AI tools",
    usual: "Top 5 AI tools this month",
    kind: "An experiment comparing approaches",
    title: "One brief, three ways to use AI: which result would you ship?",
    thumb: ThumbThreeWays,
    thumbAlt: "Illustrated thumbnail: three numbered panels showing a single prompt, a chain of steps and a person, captioned Same brief, three ways.",
  },
  {
    subject: "Old technology",
    usual: "Is old tech still good?",
    kind: "A real-world modern workday challenge",
    title: "One workday on a 2009 laptop: what actually breaks first?",
    thumb: ThumbOldLaptop,
    thumbAlt: "Illustrated thumbnail: a thick old laptop stuck on a loading spinner, with the words 2009, 9 to 5, what breaks first?",
  },
];

const INGREDIENTS = [
  { key: "curiosity", name: "Audience curiosity", body: "What people keep asking and nobody has answered well." },
  { key: "personality", name: "Your personality", body: "The angle only you would take, from your persona." },
  { key: "evidence", name: "Evidence", body: "The videos and discussions the concept is built on, cited." },
  { key: "feasibility", name: "Production feasibility", body: "Your gear, your time, your location. Filmable by you." },
];

function Words({ text, from }: { text: string; from: number }) {
  return (
    <>
      {text.split(" ").map((w, i) => (
        <span key={i} className="cd-idea-word" style={{ "--k": from + i } as CSSProperties}>
          {w}{" "}
        </span>
      ))}
    </>
  );
}

export function Ideas() {
  return (
    <section id="ideas" className="cd-section cd-idea" data-tone="lime" data-shot="05-ideas">
      <div className="cd-wrap">
        <div className="cd-idea-top">
          <SectionHead
            index="05"
            label="Original ideas"
            lines={[["Not another list of trends."], ["Ideas", { text: "worth filming.", serif: true }]]}
          />
          <div className="cd-idea-intro" data-reveal style={{ "--i": 2 } as CSSProperties}>
            <p className="cd-lede">
              A trend tells you what everyone is already making. Clipdesk takes an ordinary subject and pushes it until
              there is a premise in it: a challenge, an experiment, a question with a real answer.
            </p>
            <Status kind="live" />
          </div>
        </div>

        <ol className="cd-idea-rows" aria-label="Three subjects turned into premises">
          {ROWS.map((r, i) => (
            <li key={r.subject} className="cd-idea-row" data-scene="enter" data-flip={i % 2 === 1 ? "true" : undefined}>
              <div className="cd-idea-from">
                <span className="cd-label">Subject {String(i + 1).padStart(2, "0")}</span>
                <span className="cd-idea-chip">{r.subject}</span>
                <span className="cd-idea-usual">
                  <span className="cd-sr">The usual take, rejected: </span>
                  <s>{r.usual}</s>
                </span>
              </div>

              {/* Two plain shapes meet and leave a spark: the collision. */}
              <div className="cd-idea-fuse" aria-hidden="true">
                <svg viewBox="0 0 160 120">
                  <path className="cd-idea-fuse__line" d="M4 60h152" />
                  <rect className="cd-idea-fuse__a" x="28" y="42" width="36" height="36" rx="5" />
                  <circle className="cd-idea-fuse__b" cx="114" cy="60" r="19" />
                  <path
                    className="cd-idea-fuse__spark"
                    d="M80 22l8 24 25-7-17 20 17 21-25-8-8 25-8-25-25 8 17-21-17-20 25 7z"
                  />
                </svg>
              </div>

              <div className="cd-idea-to">
                <div className="cd-idea-thumb" role="img" aria-label={r.thumbAlt}>
                  {r.thumb}
                  <span className="cd-idea-thumb__tag">Original illustration</span>
                </div>
                <div className="cd-idea-caption">
                  <span className="cd-label">{r.kind}</span>
                  <h3 className="cd-h3" aria-label={r.title}>
                    <span aria-hidden="true">
                      <Words text={r.title} from={0} />
                    </span>
                  </h3>
                </div>
              </div>
            </li>
          ))}
        </ol>

        <div className="cd-idea-mix" data-scene="enter">
          <div className="cd-idea-venn" aria-hidden="true">
            {["curiosity", "personality", "evidence", "feasibility"].map((k) => (
              <span key={k} className="cd-idea-petal" data-k={k} />
            ))}
            {/* Outlines are drawn again on top so every overlap stays legible. */}
            {["curiosity", "personality", "evidence", "feasibility"].map((k) => (
              <span key={k} className="cd-idea-petal cd-idea-petal--line" data-k={k} />
            ))}
            <span className="cd-idea-core">
              the
              <br />
              idea
            </span>
          </div>
          <div className="cd-idea-mixcopy">
            <h3 className="cd-h3" data-reveal>
              Four things have to overlap before a concept reaches you.
            </h3>
            <dl className="cd-idea-list">
              {INGREDIENTS.map((g, i) => (
                <div key={g.key} data-reveal style={{ "--i": i + 1 } as CSSProperties}>
                  <dt>
                    <i data-k={g.key} aria-hidden="true" />
                    {g.name}
                  </dt>
                  <dd>{g.body}</dd>
                </div>
              ))}
            </dl>
            <p className="cd-idea-note" data-reveal style={{ "--i": 5 } as CSSProperties}>
              Every concept passes a deterministic critic and cites the evidence it came from. Clipdesk develops its
              own premise instead of copying a popular video, and it never predicts views.
            </p>
            <Status kind="demo">Titles and thumbnails here are illustrations</Status>
          </div>
        </div>
      </div>
    </section>
  );
}
