import type { CSSProperties } from "react";
import { SectionHead, Status, type StatusKind } from "../primitives";
import "./shorts.css";

/**
 * 09 — One video. More possibilities.
 * A pinned scene: an illustrated 16:9 video is transcribed, its strongest
 * moments are marked on the timeline, and three of them lift out and open up
 * into 9:16 Shorts. Everything on the board is drawn; no footage is used.
 */

const TRANSCRIPT =
  "so I gave myself one rule — no software newer than two thousand five — and honestly? it kind of worked".split(" ");

const RAIL: [string, number][] = [
  ["Transcribe", 0.06],
  ["Detect moments", 0.3],
  ["Select scenes", 0.39],
  ["Reframe 9:16", 0.5],
  ["Caption", 0.74],
  ["Export", 0.9],
];

const MOMENTS = [
  { tone: "lime", x: 12, w: 12, label: "The rule", at: "0:12" },
  { tone: "coral", x: 46, w: 11, label: "The fail", at: "2:41" },
  { tone: "lav", x: 76, w: 14, label: "The reveal", at: "7:05" },
] as const;

const SHORTS = [
  { tone: "lime", tag: "01 · 0:24", cap: ["one", "rule."], hi: 1 },
  { tone: "coral", tag: "02 · 0:31", cap: ["it", "crashed.", "twice."], hi: 1 },
  { tone: "lav", tag: "03 · 0:19", cap: ["it", "kind of", "worked"], hi: 2 },
] as const;

const CAPS: { name: string; note: string; kind: StatusKind }[] = [
  { name: "Local transcription", note: "MLX Whisper, on Apple Silicon", kind: "preview" },
  { name: "Interesting-moment detection", note: "transcript first, scored", kind: "preview" },
  { name: "Scene selection", note: "self-contained cuts with a hook and a payoff", kind: "preview" },
  { name: "Word-by-word captions", note: "editable text and timing", kind: "preview" },
  { name: "Vertical reframing", note: "where supported", kind: "experimental" },
  { name: "Highlight extraction and 9:16 export", note: "rendered on your machine", kind: "preview" },
];

const v = (o: Record<string, string | number>) => o as CSSProperties;

/** The abstract presenter: a head, shoulders and a screen. Drawn, not filmed. */
function Presenter({ close = false }: { close?: boolean }) {
  return (
    <svg className="cd-sho-art" viewBox={close ? "30 8 54 96" : "0 0 160 90"} preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <rect x="0" y="0" width="160" height="110" fill="var(--sho-bg)" />
      <rect x="92" y="14" width="54" height="36" rx="3" fill="none" stroke="var(--sho-line)" strokeWidth="1.2" />
      <rect x="98" y="21" width="24" height="3" rx="1.5" fill="var(--sho-accent)" />
      <rect x="98" y="28" width="38" height="3" rx="1.5" fill="var(--sho-line)" opacity="0.5" />
      <rect x="98" y="35" width="30" height="3" rx="1.5" fill="var(--sho-line)" opacity="0.5" />
      <rect x="98" y="42" width="16" height="3" rx="1.5" fill="var(--sho-line)" opacity="0.5" />
      <path d="M22 114c0-28 14-47 35-47s35 19 35 47" fill="var(--sho-body)" stroke="var(--sho-line)" strokeWidth="1.2" />
      <circle cx="57" cy="46" r="17" fill="var(--sho-body)" stroke="var(--sho-line)" strokeWidth="1.2" />
      <path d="M50 51c4 4 10 4 14 0" fill="none" stroke="var(--sho-line)" strokeWidth="1.2" strokeLinecap="round" />
      <circle cx="51" cy="43" r="1.4" fill="var(--sho-line)" />
      <circle cx="63" cy="43" r="1.4" fill="var(--sho-line)" />
    </svg>
  );
}

export function Shorts() {
  return (
    <section id="shorts" className="cd-section cd-sho" data-tone="dark" data-shot="09-shorts">
      <div className="cd-wrap cd-sho-top">
        <SectionHead
          index="09"
          label="One video. More possibilities."
          lines={[["Make one video."], ["Create a whole", { text: "universe", serif: true }, "of content."]]}
        >
          <p className="cd-lede" data-reveal>
            Drop in the long video. Clipdesk finds the moments worth sharing and cuts them into Shorts, on your
            own computer.
          </p>
        </SectionHead>
      </div>

      <div className="cd-sho-pin" data-scene="pin">
        <div className="cd-sho-stage" data-live>
          <div className="cd-wrap cd-sho-frame">
            <div className="cd-sho-board" aria-hidden="true">
              <ol className="cd-sho-rail">
                {RAIL.map(([label, at]) => (
                  <li key={label} style={v({ "--d": at })}>
                    <i />
                    {label}
                  </li>
                ))}
              </ol>

              <div className="cd-sho-video">
                <Presenter />
                <span className="cd-sho-rec">
                  <i /> 16:9 · 08:40
                </span>
                <span className="cd-sho-wave">
                  {Array.from({ length: 28 }, (_, i) => (
                    <i key={i} style={v({ "--n": i })} />
                  ))}
                </span>
              </div>

              <p className="cd-sho-transcript">
                <span className="cd-label">Transcript</span>
                {TRANSCRIPT.map((w, i) => (
                  <span key={i} className="cd-sho-tw" style={v({ "--i": i })}>
                    {w}{" "}
                  </span>
                ))}
              </p>

              <div className="cd-sho-timeline">
                <span className="cd-label">Timeline</span>
                <div className="cd-sho-track">
                  {MOMENTS.map((m, i) => (
                    <span key={m.label} className={`cd-sho-moment is-${m.tone}`} style={v({ "--x": `${m.x}%`, "--w": `${m.w}%`, "--i": i })}>
                      <b>
                        {m.label} <em>{m.at}</em>
                      </b>
                      <i />
                    </span>
                  ))}
                  <span className="cd-sho-playhead" />
                </div>
              </div>

              {SHORTS.map((s, i) => (
                <div key={s.tag} className={`cd-sho-short cd-sho-short--${i} is-${s.tone}`} style={v({ "--i": i })}>
                  <div className="cd-sho-short__in">
                    <Presenter close />
                    <span className="cd-sho-short__tag">{s.tag}</span>
                    <span className="cd-sho-short__cap">
                      {s.cap.map((w, j) => (
                        <b key={j} className={j === s.hi ? "is-hi" : undefined} style={v({ "--j": j })}>
                          {w}
                        </b>
                      ))}
                    </span>
                    <span className="cd-sho-short__bar" />
                  </div>
                </div>
              ))}

              <span className="cd-sho-export">
                <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
                  <path d="M2.5 7.5 5.5 10.5 11.5 3.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
                Exported · 3 Shorts · 9:16
              </span>
            </div>

            <p className="cd-sr">
              Illustration: a landscape video is transcribed word by word. Three moments are highlighted on its
              timeline. Each one lifts out of the timeline and opens from a horizontal strip into a vertical Short
              with word-by-word captions. The three Shorts are then exported.
            </p>
            <p className="cd-sho-note cd-label">
              <Status kind="demo">Illustration</Status> Drawn for this page. No real footage is shown.
            </p>
          </div>
        </div>
      </div>

      <div className="cd-wrap cd-sho-after">
        <div className="cd-sho-aftercopy">
          <h3 className="cd-h3" data-reveal>
            What the Shorts engine does
          </h3>
          <p className="cd-body" data-reveal>
            The Shorts engine is built and proven on test recordings, and it is still being tuned beyond gameplay
            footage. That is why everything here is marked as a preview.
          </p>
        </div>
        <ul className="cd-sho-caps">
          {CAPS.map((c, i) => (
            <li key={c.name} data-reveal style={v({ "--i": i })}>
              <span className="cd-sho-caps__n">{String(i + 1).padStart(2, "0")}</span>
              <span className="cd-sho-caps__name">{c.name}</span>
              <span className="cd-sho-caps__note">{c.note}</span>
              <Status kind={c.kind} />
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
