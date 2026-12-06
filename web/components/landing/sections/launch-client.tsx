"use client";

import { useEffect, useRef, useState } from "react";
import { SITE_URL } from "../content";
import { track } from "../motion";

async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Clipboard API unavailable (insecure origin, old browser): fall back to a selection copy.
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      ta.remove();
      return ok;
    } catch {
      return false;
    }
  }
}

function useFlash(): [string, (s: string) => void] {
  const [msg, setMsg] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => void (timer.current && clearTimeout(timer.current)), []);
  return [
    msg,
    (s: string) => {
      setMsg(s);
      if (timer.current) clearTimeout(timer.current);
      timer.current = setTimeout(() => setMsg(""), 2600);
    },
  ];
}

/** A terminal block with a real copy button. */
export function Commands({ lines }: { lines: string[] }) {
  const [msg, flash] = useFlash();
  return (
    <div className="cd-ln__term">
      <div className="cd-ln__termbar">
        <span className="cd-label">Terminal</span>
        <button
          type="button"
          className="cd-ln__copy"
          onClick={async () => {
            const ok = await copyText(lines.join("\n"));
            flash(ok ? "Copied" : "Copy failed — select the text instead");
            if (ok) track("get_copy_commands");
          }}
        >
          {msg || "Copy"}
        </button>
        <span className="cd-sr" aria-live="polite">
          {msg}
        </span>
      </div>
      <pre tabIndex={0} aria-label="Install commands">
        <code>
          {lines.map((l) => (
            <span key={l} className="cd-ln__cmd">
              {l}
              {"\n"}
            </span>
          ))}
        </code>
      </pre>
    </div>
  );
}

const SHARE_URL = `${SITE_URL}/landing`;
const SHARE_TEXT = "Clipdesk: an open-source creative brain for your channel. It researches, invents ideas and writes scripts on your own machine.";
const SHARE_TITLE = "Clipdesk – open-source, local-first creator intelligence";
const enc = encodeURIComponent;

const INTENTS = [
  { key: "x", label: "X", href: `https://twitter.com/intent/tweet?text=${enc(SHARE_TEXT)}&url=${enc(SHARE_URL)}` },
  { key: "reddit", label: "Reddit", href: `https://www.reddit.com/submit?url=${enc(SHARE_URL)}&title=${enc(SHARE_TITLE)}` },
  { key: "linkedin", label: "LinkedIn", href: `https://www.linkedin.com/sharing/share-offsite/?url=${enc(SHARE_URL)}` },
  { key: "hn", label: "Hacker News", href: `https://news.ycombinator.com/submitlink?u=${enc(SHARE_URL)}&t=${enc(SHARE_TITLE)}` },
];

export function ShareRow() {
  const [msg, flash] = useFlash();
  const [native, setNative] = useState(false);
  useEffect(() => setNative(typeof navigator !== "undefined" && typeof navigator.share === "function"), []);

  return (
    <div className="cd-ln__share">
      <ul>
        {INTENTS.map((s) => (
          <li key={s.key}>
            <a href={s.href} target="_blank" rel="noopener noreferrer" data-track={`share_${s.key}`}>
              <span className="cd-sr">Share on </span>
              {s.label}
            </a>
          </li>
        ))}
        <li>
          <button
            type="button"
            onClick={async () => {
              const ok = await copyText(SHARE_URL);
              flash(ok ? "Link copied" : "Copy failed");
              if (ok) track("share_copy");
            }}
          >
            {msg || "Copy link"}
          </button>
        </li>
        {native && (
          <li>
            <button
              type="button"
              onClick={() => {
                navigator.share({ title: SHARE_TITLE, text: SHARE_TEXT, url: SHARE_URL }).then(
                  () => track("share_native"),
                  () => undefined,
                );
              }}
            >
              More…
            </button>
          </li>
        )}
      </ul>
      <span className="cd-sr" aria-live="polite">
        {msg}
      </span>
    </div>
  );
}
