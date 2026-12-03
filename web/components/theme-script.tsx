"use client";

import { useEffect } from "react";

/** Applies the stored theme choice; a URL param forces it: ?theme=light|dark. */
export function ThemeScript() {
  useEffect(() => {
    let want = new URLSearchParams(window.location.search).get("theme");
    if (!want) {
      try {
        want = localStorage.getItem("clipdesk.theme");
      } catch {
        want = null;
      }
    }
    if (want === "light") document.documentElement.classList.remove("dark");
    if (want === "dark") document.documentElement.classList.add("dark");
  }, []);
  return null;
}
