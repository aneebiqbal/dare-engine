"use client";

/**
 * Styleguide: the Editorial Graphite and Burnt Coral token contract, shown
 * live. Colours and contrast ratios are read from the CSS variables in the
 * current theme (switch the theme to check the other), so this page can never
 * drift from globals.css.
 */

import { useEffect, useState } from "react";
import type { Journey } from "@/lib/workspace-api";
import { Badge, Button } from "./ui";
import { Disclosure, JourneyBar, SelectionBar, StudioEmpty, ViewIntro } from "./studio-kit";

const COLORS = [
  "bg", "surface", "surface-2", "surface-3", "border", "border-strong", "text", "muted",
  "accent", "accent-strong", "accent-ink", "accent-soft", "focus",
  "needs", "needs-soft", "success", "success-soft", "danger", "danger-soft",
];

/** [foreground, background, minimum] — text pairs need 4.5:1, UI edges and focus 3:1. */
const PAIRS: [string, string, number][] = [
  ["text", "bg", 4.5], ["text", "surface-2", 4.5], ["muted", "bg", 4.5], ["muted", "surface", 4.5],
  ["muted", "surface-2", 4.5], ["muted", "surface-3", 4.5], ["accent", "bg", 4.5], ["accent", "surface", 4.5],
  ["accent", "surface-2", 4.5], ["accent", "accent-soft", 4.5], ["accent-ink", "accent", 4.5],
  ["needs", "needs-soft", 4.5], ["success", "success-soft", 4.5], ["danger", "danger-soft", 4.5],
  ["focus", "bg", 3], ["focus", "surface-2", 3], ["border-strong", "surface", 3], ["border-strong", "bg", 3],
];

function rgb(value: string): [number, number, number] | null {
  const v = value.trim();
  if (/^#[0-9a-f]{6}$/i.test(v)) return [1, 3, 5].map((i) => parseInt(v.slice(i, i + 2), 16)) as [number, number, number];
  return null;
}

function luminance(c: [number, number, number]): number {
  const [r, g, b] = c.map((x) => {
    const s = x / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number | null {
  const x = rgb(a);
  const y = rgb(b);
  if (!x || !y) return null;
  const [hi, lo] = [luminance(x), luminance(y)].sort((p, q) => q - p);
  return (hi + 0.05) / (lo + 0.05);
}

function useTokens(): Record<string, string> {
  const [tokens, setTokens] = useState<Record<string, string>>({});
  useEffect(() => {
    const read = () => {
      const css = getComputedStyle(document.documentElement);
      setTokens(Object.fromEntries(COLORS.map((c) => [c, css.getPropertyValue(`--${c}`).trim()])));
    };
    read();
    const obs = new MutationObserver(read);
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => obs.disconnect();
  }, []);
  return tokens;
}

export function TokenSections() {
  const t = useTokens();
  const [sel, setSel] = useState(2);
  const example: Journey = {
    steps: [
      ["topic", "Topic chosen"], ["ideas", "Ideas ready"], ["favorite", "Favorite selected"], ["script", "Script ready"],
      ["recording", "Recording"], ["footage", "Footage in"], ["edit", "Edited"], ["published", "Published"],
    ].map(([id, label], n) => ({ id: id as Journey["stage"], label, done: n < 3, current: n === 3 })),
    reached: 3,
    stage: "script",
    complete: false,
    focus: { id: "example", title: "Example idea", favorite: true },
    next: { title: "Get the script ready", detail: "“Example idea” needs its script.", href: null, view: "script" },
  };
  return (
    <>
      <section className="flex flex-col gap-4" aria-labelledby="sg-colour">
        <h2 id="sg-colour" className="folio">
          Colour — graphite neutrals, burnt coral accent
        </h2>
        <ul className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {COLORS.map((c) => (
            <li key={c} className="card flex items-center gap-3 p-2.5">
              <span aria-hidden className="h-8 w-8 shrink-0 rounded-md ring-1 ring-border" style={{ background: `var(--${c})` }} />
              <span className="flex min-w-0 flex-col">
                <code className="truncate font-mono text-xs">--{c}</code>
                <span className="font-mono text-[11px] text-muted">{t[c] || "…"}</span>
              </span>
            </li>
          ))}
        </ul>
      </section>

      <section className="flex flex-col gap-4" aria-labelledby="sg-contrast">
        <h2 id="sg-contrast" className="folio">
          Contrast in this theme (WCAG AA)
        </h2>
        <div className="card overflow-hidden">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Contrast ratio of each token pair in the current theme</caption>
            <thead>
              <tr className="border-b border-border">
                <th scope="col" className="folio px-3 py-2">Pair</th>
                <th scope="col" className="folio px-3 py-2">Ratio</th>
                <th scope="col" className="folio px-3 py-2">Needs</th>
              </tr>
            </thead>
            <tbody>
              {PAIRS.map(([f, b, min]) => {
                const r = t[f] && t[b] ? contrast(t[f], t[b]) : null;
                const ok = r != null && r >= min;
                return (
                  <tr key={`${f}/${b}`} className="border-b border-border last:border-0">
                    <td className="px-3 py-2">
                      {min < 4.5 ? (
                        // A non-text pair (edge, focus ring): shown as an edge, read in --text.
                        <span
                          className="rounded px-1.5 py-0.5"
                          style={{ background: `var(--${b})`, boxShadow: `inset 0 0 0 2px var(--${f})` }}
                        >
                          {f} edge on {b}
                        </span>
                      ) : (
                        <span className="rounded px-1.5 py-0.5" style={{ color: `var(--${f})`, background: `var(--${b})` }}>
                          {f} on {b}
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 font-mono tabular-nums">{r ? `${r.toFixed(2)}:1` : "…"}</td>
                    <td className="px-3 py-2">
                      <Badge tone={ok ? "success" : "danger"}>
                        {min}:1 {ok ? "pass" : "fail"}
                      </Badge>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="flex flex-col gap-4" aria-labelledby="sg-type">
        <h2 id="sg-type" className="folio">
          Editorial type scale
        </h2>
        <div className="card flex flex-col gap-4 p-5">
          <p className="display">Display — the page&apos;s one idea</p>
          <p className="title-page">Page title — serif, tight</p>
          <p className="title-section">Section title — Geist semibold</p>
          <p className="title-card">Card title — Geist semibold</p>
          <p className="text-body">Body — 15 px, 1.6 leading, measured to 68 characters for reading comfort.</p>
          <p className="lede">Lede — muted body for the line under a title.</p>
          <p className="text-small text-muted">Small — metadata and hints.</p>
          <span className="folio">Folio — tracked mono label</span>
        </div>
      </section>

      <section className="flex flex-col gap-4" aria-labelledby="sg-shape">
        <h2 id="sg-shape" className="folio">
          Radii, elevation, focus
        </h2>
        <div className="grid gap-3 sm:grid-cols-3">
          {(
            [
              ["rounded-sm", "4 px · chips, focus"],
              ["rounded", "6 px · inputs"],
              ["rounded-md", "8 px · buttons"],
              ["rounded-lg", "12 px · cards"],
              ["rounded-sheet", "16 px · sheets"],
            ] as const
          ).map(([cls, note]) => (
            <div key={cls} className={`flex h-16 flex-col items-center justify-center bg-surface-2 text-xs text-muted ring-1 ring-border ${cls}`}>
              <code className="font-mono">{cls}</code>
              <span>{note}</span>
            </div>
          ))}
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="card p-4 text-sm">elev-1 · resting card</div>
          <div className="card p-4 text-sm shadow-elev-2">elev-2 · hover / selected</div>
          <div className="card card-selected p-4 text-sm">selected (accent ring)</div>
        </div>
        <p className="text-small text-muted">
          Focus: every control shows a 2 px <code className="font-mono">--focus</code> outline offset by 2 px (Tab through this page).
        </p>
        <div className="flex flex-wrap gap-2">
          <Button>Primary</Button>
          <Button variant="outline">Outline</Button>
          <a href="#sg-shape" className="text-sm text-accent underline-offset-2 hover:underline">
            A link
          </a>
        </div>
      </section>

      <section className="flex flex-col gap-4" aria-labelledby="sg-studio">
        <h2 id="sg-studio" className="folio">
          Studio kit (example content)
        </h2>
        <ViewIntro eyebrow="Create" title="Pick your next video" lede="Every view opens with what it is for and one clear action." action={<Button size="sm">One action</Button>} />
        <JourneyBar journey={example} onView={() => undefined} />
        <Disclosure title="Research and technical detail" summary="Closed by default; the creator opens it when they want it">
          <p className="text-sm text-muted">Sources, evidence, run logs and diagnostics live behind a disclosure like this one.</p>
        </Disclosure>
        <StudioEmpty
          title="A designed empty state"
          body="Says what will appear here, how to get it, and offers the action that gets there."
          steps={["Pick a topic", "Research it", "Come back and pick your favorite"]}
          action={<Button size="sm">Choose a topic</Button>}
        />
        <div className="flex flex-col gap-2">
          <Button size="sm" variant="outline" className="self-start" onClick={() => setSel((n) => (n ? 0 : 2))}>
            Toggle example selection
          </Button>
          <SelectionBar count={sel} noun="idea" onClear={() => setSel(0)}>
            <Button size="sm" variant="outline">
              Archive selected
            </Button>
          </SelectionBar>
        </div>
      </section>
    </>
  );
}
