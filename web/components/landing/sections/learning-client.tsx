"use client";

import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Status } from "../primitives";

/* ------------------------------------------------------------------- loop */

const STATIONS = ["Idea", "Script", "Video", "Feedback", "Learning", "Better recommendations"];

const MEMORY: { text: string; kind: "pref" | "yes" | "no" }[] = [
  { text: "Prefers experiments over listicles", kind: "pref" },
  { text: "Accepted: 3 comparison ideas", kind: "yes" },
  { text: "Rejected: reaction formats", kind: "no" },
  { text: "Tone: dry humor, no shouting", kind: "pref" },
  { text: "Accepted: one-desk, one-camera shoots", kind: "yes" },
];

export function LearningLoop() {
  const [lap, setLap] = useState(0);
  const [paused, setPaused] = useState(false);
  const [still, setStill] = useState(false);

  useEffect(() => {
    // Without motion there are no laps: show everything that would be remembered.
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setStill(true);
      setLap(MEMORY.length - 1);
    }
  }, []);

  const shown = (lap % MEMORY.length) + 1;

  return (
    <div className="cd-lrn-loop" data-live data-paused={paused}>
      <div className="cd-lrn-dial">
      <svg className="cd-lrn-ring" viewBox="0 0 600 600" aria-hidden="true">
        <ellipse cx="300" cy="300" rx="232" ry="229" transform="rotate(-9 300 300)" />
        <ellipse className="is-2" cx="300" cy="300" rx="228" ry="234" transform="rotate(17 300 300)" />
        {[0, 1, 2, 3, 4, 5].map((i) => (
          <path key={i} className="is-arrow" d="M-7 -6 0 0 -7 6" transform={`rotate(${i * 60 - 60} 300 300) translate(531 300) rotate(90)`} />
        ))}
      </svg>

      <ol className="cd-lrn-stations" aria-label="The learning loop">
        {STATIONS.map((s, i) => {
          const a = ((i * 60 - 90) * Math.PI) / 180;
          return (
            <li
              key={s}
              style={{ "--x": Math.cos(a).toFixed(4), "--y": Math.sin(a).toFixed(4), "--i": i } as CSSProperties}
            >
              <span>
                <b>{i + 1}</b>
                {s}
              </span>
            </li>
          );
        })}
      </ol>

      <div className="cd-lrn-orbit" aria-hidden="true" onAnimationIteration={() => setLap((l) => l + 1)}>
        <i />
      </div>
      </div>

      <div className="cd-lrn-memory" aria-hidden="true">
        <span className="cd-label">Memory · lap {shown}</span>
        <ul>
          {MEMORY.map((m, i) => (
            <li key={m.text} data-kind={m.kind} data-on={i < shown}>
              <i />
              <span>{m.text}</span>
            </li>
          ))}
        </ul>
      </div>
      <p className="cd-sr">
        Illustration of the loop: an idea becomes a script, then a video. Your feedback becomes learning, and the
        next recommendations are better. Each lap, Clipdesk remembers one more preference, accepted idea or
        rejected format.
      </p>

      <div className="cd-lrn-loopbar">
        <Status kind="demo">Illustration</Status>
        {!still && (
          <button type="button" className="cd-pause" aria-pressed={paused} onClick={() => setPaused((p) => !p)}>
            <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
              {paused ? <path d="M2 1v8l7-4-7-4Z" fill="currentColor" /> : <path d="M2 1h2v8H2zM6 1h2v8H6z" fill="currentColor" />}
            </svg>
            {paused ? "Play" : "Pause"}
            <span className="cd-sr"> learning loop animation</span>
          </button>
        )}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------ preferences */

type Pref = { id: string; label: string; on: boolean };
type Version = { n: number; note: string; prefs: Pref[] };

const A: Pref = { id: "exp", label: "More experiments, fewer listicles", on: true };
const B: Pref = { id: "react", label: "Avoid reaction formats", on: true };
const C: Pref = { id: "tone", label: "Dry humor, no shouting", on: true };
const D: Pref = { id: "kit", label: "One camera, one desk", on: true };

const INITIAL: Version[] = [
  { n: 1, note: "From your first answers", prefs: [A, B] },
  { n: 2, note: "After 4 approved ideas", prefs: [A, B, C] },
  { n: 3, note: "After your last feedback", prefs: [A, B, C, D] },
];

/**
 * Interactive illustration: every edit saves a new persona version, and any
 * earlier version can be restored. State lives in this component only.
 */
export function PersonaPrefs() {
  const [versions, setVersions] = useState<Version[]>(INITIAL);
  const [idx, setIdx] = useState(INITIAL.length - 1);
  const [said, setSaid] = useState("");
  const edited = useRef(false);

  const current = versions[idx];
  const active = current.prefs.filter((p) => p.on).length;

  const commit = (prefs: Pref[], note: string) => {
    const next = versions.slice(0, idx + 1);
    const n = next[next.length - 1].n + 1;
    next.push({ n, note, prefs });
    setVersions(next);
    setIdx(next.length - 1);
    edited.current = true;
    setSaid(`Saved as persona version ${n}. ${prefs.filter((p) => p.on).length} preferences active.`);
  };
  const go = (to: number) => {
    if (to < 0 || to >= versions.length) return;
    setIdx(to);
    setSaid(`Now using persona version ${versions[to].n}.`);
  };
  const reset = () => {
    setVersions(INITIAL);
    setIdx(INITIAL.length - 1);
    edited.current = false;
    setSaid("Demo reset to persona version 3.");
  };

  return (
    <div className="cd-lrn-panel" role="group" aria-labelledby="cd-lrn-panel-title">
      <header className="cd-lrn-panel__head">
        <h3 id="cd-lrn-panel-title" className="cd-lrn-panel__title">
          What Clipdesk remembers
        </h3>
        <Status kind="demo">Try it · demo</Status>
      </header>

      <div className="cd-lrn-ver">
        <button type="button" className="cd-lrn-step" onClick={() => go(idx - 1)} disabled={idx === 0} aria-label="Roll back to the previous persona version">
          <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true">
            <path d="M14 8H3M7.5 3.5 3 8l4.5 4.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
        <div className="cd-lrn-ver__now">
          <strong>Persona v{current.n}</strong>
          <span>{current.note}</span>
        </div>
        <button
          type="button"
          className="cd-lrn-step"
          onClick={() => go(idx + 1)}
          disabled={idx === versions.length - 1}
          aria-label="Go forward to the next persona version"
        >
          <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true">
            <path d="M2 8h11M8.5 3.5 13 8l-4.5 4.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </div>
      <div className="cd-lrn-dots" aria-hidden="true">
        {versions.map((v, i) => (
          <i key={v.n} data-on={i === idx} data-past={i < idx} />
        ))}
      </div>

      <ul className="cd-lrn-prefs">
        {current.prefs.length === 0 && <li className="cd-lrn-empty">Nothing remembered. Clipdesk starts neutral.</li>}
        {current.prefs.map((p) => (
          <li key={p.id} data-on={p.on}>
            <span className="cd-lrn-prefs__label">{p.label}</span>
            <button
              type="button"
              role="switch"
              aria-checked={p.on}
              aria-label={p.label}
              className="cd-lrn-switch"
              onClick={() =>
                commit(
                  current.prefs.map((q) => (q.id === p.id ? { ...q, on: !q.on } : q)),
                  p.on ? "You switched one off" : "You switched one on",
                )
              }
            >
              <i />
            </button>
            <button
              type="button"
              className="cd-lrn-remove"
              aria-label={`Remove: ${p.label}`}
              onClick={() => commit(current.prefs.filter((q) => q.id !== p.id), "You removed one")}
            >
              <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
                <path d="M2 2l8 8M10 2l-8 8" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
              </svg>
            </button>
          </li>
        ))}
      </ul>

      <footer className="cd-lrn-panel__foot">
        <span className="cd-lrn-count">
          {active} active · {versions.length} versions kept
        </span>
        <span className="cd-lrn-actions">
          <button type="button" className="cd-btn cd-btn--ghost cd-btn--sm" onClick={() => go(idx - 1)} disabled={idx === 0}>
            Undo
          </button>
          <button type="button" className="cd-btn cd-btn--ghost cd-btn--sm" onClick={reset} disabled={!edited.current && idx === INITIAL.length - 1}>
            Reset
          </button>
        </span>
      </footer>
      <p className="cd-sr" role="status" aria-live="polite">
        {said}
      </p>
    </div>
  );
}
