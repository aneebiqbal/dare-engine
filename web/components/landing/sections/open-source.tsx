import { COMMUNITY, LINKS } from "../content";
import { Arrow, GitHubMark, Kinetic } from "../primitives";
import type { RepoFacts } from "../release";
import { Ribbon } from "./open-source-client";
import "./open-source.css";

/* 12 — Open-source movement. A closed box unfolds into branching commit lines. */

const VERBS = ["fork", "remix", "star", "patch", "translate", "ship", "question", "document", "review", "self-host"];

export function OpenSource({ repo }: { repo: RepoFacts }) {
  // A number is shown only when it is real and meaningful.
  const stars = typeof repo.stars === "number" && repo.stars >= 25 ? repo.stars.toLocaleString("en-US") : null;

  const actions = [
    { n: "01", label: "Explore the repository", note: LINKS.repoLabel, href: LINKS.repo, track: "oss_repo" },
    { n: "02", label: "Star on GitHub", note: stars ? `${stars} stars so far` : "Bookmark it for launch", href: LINKS.star, track: "oss_star" },
    { n: "03", label: "Contribute", note: "Pull requests are open", href: LINKS.contribute, track: "oss_contribute" },
    { n: "04", label: "Report an issue", note: "Bugs, gaps, rough edges", href: LINKS.newIssue, track: "oss_issue" },
    { n: "05", label: "Read documentation", note: "Architecture and decisions", href: LINKS.docs, track: "oss_docs" },
    { n: "06", label: COMMUNITY.kind === "space" ? "Join the community" : "Join the community on GitHub", note: "Ask, argue, share builds", href: COMMUNITY.href, track: "oss_community" },
  ];

  return (
    <section id="open-source" className="cd-section cd-oss" data-tone="dark" data-shot="12-open-source">
      <div className="cd-wrap cd-oss__top" data-scene="enter">
        <div className="cd-oss__head">
          <p className="cd-index" data-reveal="fade">
            <span>12</span>
            <span>Open source</span>
          </p>
          <Kinetic
            lines={[["The future of creativity"], ["shouldn't belong to a ", { text: "closed box.", mark: true }]]}
            className="cd-h2 cd-oss__title"
          />
        </div>

        {/* The closed box opens; what was inside becomes a branching history. */}
        <div className="cd-oss__art" aria-hidden="true">
          <svg viewBox="0 0 520 440" fill="none">
            <g className="cd-oss__branches" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <path pathLength="1" d="M260 300V40" />
              <path pathLength="1" d="M260 250c0-46-110-30-110-96V70" />
              <path pathLength="1" d="M260 220c0-40 120-28 120-92V96" />
              <path pathLength="1" d="M150 150c0-30-70-24-70-62" />
              <path pathLength="1" d="M380 150c0-26 66-22 66-58" />
            </g>
            <g className="cd-oss__nodes">
              <circle cx="260" cy="40" r="11" fill="#D4FF45" />
              <circle cx="150" cy="70" r="9" fill="#FF725E" />
              <circle cx="380" cy="96" r="9" fill="#B9A7FF" />
              <circle cx="80" cy="88" r="7" fill="#F5F2EA" />
              <circle cx="446" cy="92" r="7" fill="#F5F2EA" />
              <circle cx="260" cy="170" r="6" fill="#F5F2EA" />
              <circle cx="150" cy="150" r="6" fill="#F5F2EA" />
              <circle cx="380" cy="150" r="6" fill="#F5F2EA" />
            </g>
            <g stroke="currentColor" strokeWidth="2.5" strokeLinejoin="round">
              <path d="M150 300h220v110H150z" fill="#151515" />
              <path className="cd-oss__flap cd-oss__flap--l" d="M150 300h110l-22-34H128z" fill="#1F1F1D" />
              <path className="cd-oss__flap cd-oss__flap--r" d="M370 300H260l22-34h110z" fill="#1F1F1D" />
              <path d="M236 340h48" strokeLinecap="round" />
            </g>
          </svg>
          <span className="cd-oss__stamp cd-oss__stamp--a">MIT</span>
          <span className="cd-oss__stamp cd-oss__stamp--b">read the source</span>
          <span className="cd-oss__stamp cd-oss__stamp--c">no lock-in</span>
        </div>
      </div>

      <Ribbon verbs={VERBS} />

      <div className="cd-wrap cd-oss__body">
        <div className="cd-oss__copy">
          <p className="cd-lede" data-reveal>
            We want Clipdesk to become the open-source home of creator intelligence. That is an ambition, and today
            it is an early engineering beta you can read, run and change.
          </p>
          <div className="cd-oss__licence" data-reveal>
            <p className="cd-label">The licence, plainly</p>
            <p>
              Clipdesk is released under the <a href={LINKS.license}>MIT licence</a>, © 2026{" "}
              <a href={LINKS.studio}>Breakthrough Pulse</a>. Use
              it, modify it and host it yourself, freely. Bundled desktop components keep{" "}
              <a href={LINKS.licences}>their own licences</a>. The optional voice-over add-on is GPL and is off by
              default.
            </p>
          </div>
        </div>

        <ul className="cd-oss__actions">
          {actions.map((a, i) => (
            <li key={a.n} data-reveal style={{ "--i": i } as React.CSSProperties}>
              <a href={a.href} target="_blank" rel="noopener" data-track={a.track}>
                <span className="cd-oss__n">{a.n}</span>
                <span className="cd-oss__label">
                  {i < 2 && <GitHubMark size={20} />}
                  {a.label}
                </span>
                <span className="cd-oss__note">{a.note}</span>
                <Arrow dir="up-right" />
              </a>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
