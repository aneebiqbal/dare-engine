"use client";

import { useState } from "react";

/** A marquee of collaborative verbs. Pure CSS motion; pausable; stops off screen. */
export function Ribbon({ verbs }: { verbs: string[] }) {
  const [paused, setPaused] = useState(false);
  const row = (hidden: boolean) => (
    <ul aria-hidden={hidden || undefined}>
      {verbs.map((v, i) => (
        <li key={v} data-k={i % 3}>
          {v}
        </li>
      ))}
    </ul>
  );
  return (
    <div className="cd-oss__ribbon" data-live data-paused={paused}>
      <div className="cd-oss__track cd-oss__track--a">
        {row(false)}
        {row(true)}
      </div>
      <div className="cd-oss__track cd-oss__track--b" aria-hidden="true">
        {row(true)}
        {row(true)}
      </div>
      <button type="button" className="cd-pause cd-oss__pause" aria-pressed={paused} onClick={() => setPaused((p) => !p)}>
        <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
          {paused ? <path d="M2 1v8l7-4-7-4Z" fill="currentColor" /> : <path d="M2 1h2v8H2zM6 1h2v8H6z" fill="currentColor" />}
        </svg>
        {paused ? "Play" : "Pause"}
        <span className="cd-sr"> ribbon animation</span>
      </button>
    </div>
  );
}
