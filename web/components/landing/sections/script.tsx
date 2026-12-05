import type { CSSProperties } from "react";
import { SectionHead, Status } from "../primitives";
import { ScriptFlip } from "./script-client";
import "./script.css";

/**
 * 08 — From idea to script.
 * A pinned scene: one concept sentence is set large, its words travel into the
 * title of a shooting document, and the document assembles block by block as
 * the visitor scrolls. Below it, real screens from the product.
 */

const CONCEPT = "I edited a whole video with software from 2005".split(" ");

const RAIL = [
  "Opening hook",
  "Scene progression",
  "Spoken narration",
  "Camera instructions",
  "Demonstrations",
  "B-roll",
  "Humor or twist",
  "Final reveal",
];

const d = (n: number) => ({ "--d": n } as CSSProperties);

export function Script() {
  return (
    <section id="script" className="cd-section cd-scr" data-tone="light" data-shot="08-script">
      <div className="cd-wrap cd-scr-top">
        <SectionHead
          index="08"
          label="From idea to script"
          lines={[["You've got the idea."], ["Now make it", { text: "unforgettable.", serif: true, mark: true }]]}
        >
          <p className="cd-lede" data-reveal>
            Clipdesk turns a concept into a document you can record from. Short lines, what to say next to what
            to show, and a reason for every scene.
          </p>
        </SectionHead>
      </div>

      <div className="cd-scr-pin" data-scene="pin">
        <div className="cd-scr-stage">
          <div className="cd-wrap cd-scr-frame">
            <ScriptFlip />

            {/* Layout ghost: where the concept sentence sits before it becomes the title. */}
            <p className="cd-scr-ghost" aria-hidden="true">
              {CONCEPT.map((w, i) => (
                <span key={i} className="cd-scr-g">
                  {w}{" "}
                </span>
              ))}
            </p>

            <aside className="cd-scr-rail" aria-hidden="true">
              <span className="cd-label cd-scr-rail__cap">The concept becomes</span>
              <ol>
                {RAIL.map((r, i) => (
                  <li key={r} style={d(0.2 + i * 0.08)}>
                    <i />
                    {r}
                  </li>
                ))}
              </ol>
              <span className="cd-scr-bar">
                <i />
              </span>
            </aside>

            <div className="cd-scr-pagewrap">
              <article className="cd-scr-page" aria-label="Example production script">
                <div className="cd-scr-paper" aria-hidden="true" />

                <header className="cd-scr-dochead cd-scr-b" style={d(0.1)}>
                  <span className="cd-label">Production script · v1</span>
                  <span className="cd-label">≈ 8 min · 4 scenes</span>
                  <Status kind="demo">Illustration</Status>
                </header>

                <h3 className="cd-scr-title" aria-label={CONCEPT.join(" ")}>
                  {CONCEPT.map((w, i) => (
                    <span key={i} className="cd-scr-w" style={{ "--i": i } as CSSProperties} aria-hidden="true">
                      {w}
                    </span>
                  ))}
                </h3>

                <section className="cd-scr-b cd-scr-row" style={d(0.2)}>
                  <span className="cd-scr-tick">0:00</span>
                  <div>
                    <h4 className="cd-label">Opening hook</h4>
                    <p className="cd-scr-hook">
                      <span>Every editing app I pay for is twenty years newer than this one.</span>
                    </p>
                  </div>
                  <span className="cd-scr-note cd-scr-note--a">
                    cold open, no intro
                    <svg viewBox="0 0 60 30" aria-hidden="true">
                      <path d="M56 6C40 2 18 6 6 22M6 22l1-9M6 22l9-2" />
                    </svg>
                  </span>
                </section>

                <section className="cd-scr-b cd-scr-row" style={d(0.28)}>
                  <span className="cd-scr-tick">0:20</span>
                  <div>
                    <h4 className="cd-label">Scene progression</h4>
                    <ol className="cd-scr-beats">
                      <li>
                        <b>1</b> The bet
                      </li>
                      <li>
                        <b>2</b> Install day
                      </li>
                      <li>
                        <b>3</b> The edit
                      </li>
                      <li>
                        <b>4</b> The verdict
                      </li>
                    </ol>
                  </div>
                </section>

                <div className="cd-scr-row cd-scr-row--split">
                  <span className="cd-scr-tick cd-scr-b" style={d(0.36)}>
                    1:10
                  </span>
                  <div className="cd-scr-cols">
                    <section className="cd-scr-b" style={d(0.36)}>
                      <h4 className="cd-label">
                        Spoken narration <em>What to say</em>
                      </h4>
                      <p>“It took forty minutes to install. That is already longer than my last edit.”</p>
                    </section>
                    <section className="cd-scr-b" style={d(0.44)}>
                      <h4 className="cd-label">
                        Camera <em>What to show</em>
                      </h4>
                      <p>Locked-off desk shot. Cut to screen capture of the installer bar crawling.</p>
                    </section>
                  </div>
                </div>

                <section className="cd-scr-b cd-scr-row" style={d(0.52)}>
                  <span className="cd-scr-tick">2:45</span>
                  <div>
                    <h4 className="cd-label">
                      Demonstration <em>What to do</em>
                    </h4>
                    <p>Cut the same 30-second clip in both editors. Timer on screen the whole time.</p>
                  </div>
                  <span className="cd-scr-note cd-scr-note--b">
                    one take
                    <svg viewBox="0 0 60 30" aria-hidden="true">
                      <path d="M56 6C40 2 18 6 6 22M6 22l1-9M6 22l9-2" />
                    </svg>
                  </span>
                </section>

                <section className="cd-scr-b cd-scr-row" style={d(0.6)}>
                  <span className="cd-scr-tick">4:30</span>
                  <div>
                    <h4 className="cd-label">B-roll</h4>
                    <ul className="cd-scr-broll">
                      <li>CRT glow</li>
                      <li>Progress bar, close</li>
                      <li>Hands on old keyboard</li>
                    </ul>
                  </div>
                </section>

                <section className="cd-scr-b cd-scr-row" style={d(0.68)}>
                  <span className="cd-scr-tick">6:05</span>
                  <div>
                    <h4 className="cd-label">Humor or twist</h4>
                    <p>The old one finishes exporting first.</p>
                  </div>
                </section>

                <section className="cd-scr-b cd-scr-row cd-scr-row--last" style={d(0.76)}>
                  <span className="cd-scr-tick">7:40</span>
                  <div>
                    <h4 className="cd-label">Final reveal</h4>
                    <p>Play both cuts side by side. Ask the viewer which is which.</p>
                  </div>
                </section>
              </article>
            </div>
          </div>
        </div>
      </div>

      <div className="cd-wrap cd-scr-real" data-scene="through">
        <div className="cd-scr-realcopy">
          <p className="cd-index" data-reveal="fade">
            <span>Real screens</span>
          </p>
          <h3 className="cd-h3" data-reveal>
            Practical, not another long AI essay.
          </h3>
          <p className="cd-body" data-reveal>
            Scripts are written scene by scene: what to say, what to show and what to do, with a humor or twist
            beat and editing direction. Factual claims are checked against the research before you approve. Then
            it exports a version-bound production PDF and opens in a teleprompter.
          </p>
          <ul className="cd-scr-facts" data-reveal>
            <li>Scene-based narration</li>
            <li>Say / show / do per scene</li>
            <li>Claim check before approval</li>
            <li>Production PDF</li>
            <li>Teleprompter</li>
          </ul>
          <p data-reveal>
            <Status kind="live" />
          </p>
        </div>

        <div className="cd-scr-shots">
          <figure className="cd-scr-shot cd-scr-shot--a">
            <img
              src="/landing/product/idea-script.webp"
              srcSet="/landing/product/idea-script-800.webp 800w, /landing/product/idea-script.webp 910w"
              sizes="(max-width: 760px) 86vw, 42vw"
              width={910}
              height={844}
              loading="lazy"
              decoding="async"
              alt="Clipdesk idea view: the title One-pan student dinners, its hook, and a narrative split into scenes, each with a line describing the visual."
            />
            <figcaption className="cd-label">Real Clipdesk screen · Idea and script</figcaption>
          </figure>
          <figure className="cd-scr-shot cd-scr-shot--b">
            <img
              src="/landing/product/teleprompter.webp"
              srcSet="/landing/product/teleprompter-800.webp 800w, /landing/product/teleprompter.webp 1440w"
              sizes="(max-width: 760px) 80vw, 38vw"
              width={1440}
              height={900}
              loading="lazy"
              decoding="async"
              alt="Clipdesk teleprompter: the first scene of a script in very large type, with scroll, speed, mirror, notes and full-screen controls."
            />
            <figcaption className="cd-label">Real Clipdesk screen · Teleprompter</figcaption>
          </figure>
          <figure className="cd-scr-shot cd-scr-shot--c">
            <img
              src="/landing/product/script-studio.webp"
              width={820}
              height={658}
              loading="lazy"
              decoding="async"
              alt="Clipdesk Script Studio: the current hook, a control to rewrite a single beat, and a claims check listing unsupported and verified claims."
            />
            <figcaption className="cd-label">Real Clipdesk screen · Script Studio</figcaption>
          </figure>
        </div>
      </div>
    </section>
  );
}
