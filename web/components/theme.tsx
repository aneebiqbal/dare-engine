"use client";

import { useEffect, useState } from "react";

const KEY = "clipdesk.theme";

function apply(dark: boolean) {
  document.documentElement.classList.toggle("dark", dark);
  document.documentElement.style.colorScheme = dark ? "dark" : "light";
}

/** Light / dark switch. The choice is kept in this browser; ?theme=light|dark overrides it. */
export function ThemeToggle() {
  const [dark, setDark] = useState(true);

  useEffect(() => {
    const want = new URLSearchParams(window.location.search).get("theme");
    let stored: string | null = null;
    try {
      stored = localStorage.getItem(KEY);
    } catch {
      /* storage unavailable */
    }
    const choice = want ?? stored;
    const initial =
      choice === "light" ? false : choice === "dark" ? true : document.documentElement.classList.contains("dark");
    setDark(initial);
    apply(initial);
  }, []);

  function toggle() {
    const next = !dark;
    setDark(next);
    apply(next);
    try {
      localStorage.setItem(KEY, next ? "dark" : "light");
    } catch {
      /* the choice lasts for this page only */
    }
  }

  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
      aria-pressed={!dark}
      className="inline-flex h-9 w-9 items-center justify-center rounded-md bg-surface-2 text-sm text-muted ring-surface transition duration-200 ease-out hover:text-text active:scale-[0.98]"
    >
      <span aria-hidden>{dark ? "☀" : "☾"}</span>
    </button>
  );
}
