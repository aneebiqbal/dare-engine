import { COMMUNITY, CONTACT, LICENSE_NAME, LINKS, MAKER } from "../content";
import { Logo } from "../primitives";
import "./footer.css";

/* Footer. Every destination is one that exists today; there is no status page, so none is linked. */

type Item = { label: string; href: string; ext?: boolean };

const COLUMNS: { title: string; items: Item[] }[] = [
  {
    title: "Product",
    items: [
      { label: "How it works", href: "#how" },
      { label: "Ideas", href: "#ideas" },
      { label: "Scripts", href: "#script" },
      { label: "Demo", href: "#demo" },
      { label: "Launch film", href: LINKS.film },
    ],
  },
  {
    title: "Get it",
    items: [
      { label: "Downloads", href: "#get" },
      { label: "Run from source", href: LINKS.quickstart, ext: true },
      { label: "Sign in", href: LINKS.app },
    ],
  },
  {
    title: "Open source",
    items: [
      { label: "GitHub", href: LINKS.repo, ext: true },
      { label: "Documentation", href: LINKS.docs, ext: true },
      { label: "Roadmap and build log", href: LINKS.buildLog, ext: true },
      { label: "Report an issue", href: LINKS.newIssue, ext: true },
      { label: "Licence", href: LINKS.license, ext: true },
    ],
  },
  {
    title: "Company",
    items: [
      { label: COMMUNITY.kind === "space" ? "Community" : "Community on GitHub", href: COMMUNITY.href, ext: true },
      { label: CONTACT.kind === "email" ? "Contact" : "Contact on GitHub", href: CONTACT.href, ext: CONTACT.kind === "github" },
      { label: "Privacy", href: LINKS.privacy },
      { label: "Terms", href: LINKS.terms },
    ],
  },
];

export function Footer() {
  return (
    <footer id="cd-footer" className="cd-ft" data-tone="dark" data-shot="18-footer">
      <div className="cd-wrap cd-ft__top">
        <div className="cd-ft__brand">
          <a href="#top" className="cd-ft__logo" aria-label="Clipdesk, back to top">
            <Logo size={30} />
          </a>
          <p className="cd-ft__tag">
            Your creative brain. <span className="cd-serif">On autopilot.</span>
          </p>
          <p className="cd-ft__status">
            Early engineering beta. Features marked Preview or Experimental are still being built.
          </p>
        </div>

        <nav className="cd-ft__nav" aria-label="Footer">
          {COLUMNS.map((c) => (
            <div key={c.title}>
              <h2 className="cd-label">{c.title}</h2>
              <ul>
                {c.items.map((it) => (
                  <li key={it.label}>
                    <a href={it.href} {...(it.ext ? { target: "_blank", rel: "noopener" } : {})}>
                      {it.label}
                      {it.ext && (
                        <svg width="10" height="10" viewBox="0 0 10 10" fill="none" aria-hidden="true">
                          <path d="M2 8 8 2M3.5 2H8v4.5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
                        </svg>
                      )}
                      {it.ext && <span className="cd-sr"> (opens in a new tab)</span>}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>
      </div>

      <div className="cd-ft__word" aria-hidden="true" data-scene="enter">
        <span>clipdesk</span>
      </div>

      <div className="cd-wrap cd-ft__base">
        <p>
          Built by <a href={LINKS.studio}>{MAKER}</a> · {LICENSE_NAME} licensed · © 2026
        </p>
        <a href="#top">Back to top ↑</a>
      </div>
    </footer>
  );
}
