import { COMMUNITY, CONTACT, LINKS } from "../content";
import { Arrow, GitHubMark, Kinetic, Logo, Status } from "../primitives";
import { formatSize, type Release } from "../release";
import { Commands, ShareRow } from "./launch-client";
import { LaunchForm } from "./launch-form";
import "./launch.css";

/* 15 — Launch and community. Honest install paths, a real signup, real sharing. */

const REPO_DIR = LINKS.repo.split("/").pop() || "clipdesk";

export function Launch({ release }: { release: Release }) {
  const commands = [
    `git clone ${LINKS.repo}.git`,
    `cd ${REPO_DIR}`,
    "cp .env.example .env",
    "make up",
    "make create-admin",
  ];

  return (
    <section id="get" className="cd-section cd-ln" data-tone="dark" data-shot="15-launch">
      <div className="cd-wrap">
        <header className="cd-ln__head">
          <p className="cd-index" data-reveal="fade">
            <span>15</span>
            <span>Launch and community</span>
          </p>
          <Kinetic lines={[["The next great video"], ["could be ", { text: "yours.", serif: true }]]} />
        </header>

        {/* ------------------------------------------------ (a) get clipdesk */}
        <div className="cd-ln__get">
          <div className="cd-ln__gethead" data-reveal>
            <h3 className="cd-h3">Get Clipdesk</h3>
            <p className="cd-body">
              Four honest ways in. Pick the one that matches your machine; nothing here is hidden behind a form.
            </p>
          </div>

          <article className="cd-ln__path cd-ln__path--source" data-reveal>
            <div className="cd-ln__pathhead">
              <span className="cd-ln__num">1</span>
              <h4>Run from source</h4>
              <Status kind="live" />
            </div>
            <Commands lines={commands} />
            <p className="cd-ln__note">
              Then open <code>http://localhost:3100</code> and sign in. Needs Docker. For local AI you also need{" "}
              Ollama with one model pulled, on an Apple Silicon Mac.
            </p>
            <a className="cd-link" href={LINKS.quickstart} target="_blank" rel="noopener" data-track="get_quickstart">
              Read the quick start <Arrow dir="up-right" />
            </a>
          </article>

          <article className="cd-ln__path cd-ln__path--mac" data-reveal style={{ "--i": 1 } as React.CSSProperties}>
            <div className="cd-ln__pathhead">
              <span className="cd-ln__num">2</span>
              <h4>macOS app{release.version ? ` ${release.version}` : ""}</h4>
              <Status kind="preview" />
            </div>
            {release.downloads.length > 0 ? (
              <ul className="cd-ln__dl">
                {release.downloads.map((d) => (
                  <li key={d.id}>
                    <div>
                      <strong>{d.title}</strong>
                      <span>{d.requirements}</span>
                      {d.sha256 && (
                        <span className="cd-ln__sha" title={`sha256 ${d.sha256}`}>
                          sha256 {d.sha256.slice(0, 12)}…{d.sha256.slice(-6)}
                        </span>
                      )}
                    </div>
                    {d.href ? (
                      <a className="cd-btn cd-btn--ghost cd-btn--sm" href={d.href} download data-track={`get_download_${d.id}`}>
                        Download{formatSize(d.size) ? ` · ${formatSize(d.size)}` : ""}
                      </a>
                    ) : (
                      <span className="cd-status" data-kind="planned">
                        Not published yet
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="cd-ln__note">No installer is published yet.</p>
            )}
            <p className="cd-ln__note">
              This build is unsigned and not notarized, so macOS asks you to confirm the first time you open it.
            </p>
          </article>

          <article className="cd-ln__path cd-ln__path--win" data-reveal style={{ "--i": 2 } as React.CSSProperties}>
            <div className="cd-ln__pathhead">
              <span className="cd-ln__num">3</span>
              <h4>Windows</h4>
              <Status kind="planned" />
            </div>
            <p className="cd-ln__note">Not built yet. The launch list below is how you hear about it.</p>
          </article>

          <article className="cd-ln__path cd-ln__path--hosted" data-reveal style={{ "--i": 3 } as React.CSSProperties}>
            <div className="cd-ln__pathhead">
              <span className="cd-ln__num">4</span>
              <h4>Hosted beta</h4>
              <Status kind="preview">Invite only</Status>
            </div>
            <p className="cd-ln__note">A small hosted workspace for invited testers. Models still run on your own paired Mac.</p>
            <a className="cd-link" href={LINKS.app} data-track="get_signin">
              Sign in (invite only) <Arrow />
            </a>
          </article>
        </div>

        {/* ------------------------------------------------ (b) launch list */}
        <div className="cd-ln__ticket" data-reveal="scale">
          <div className="cd-ln__stub" aria-hidden="true">
            <Logo size={34} />
            <span className="cd-label">Admit one creator</span>
            <span className="cd-ln__barcode" />
          </div>
          <div className="cd-ln__ticketbody">
            <p className="cd-label">Join the launch list</p>
            <h3 className="cd-ln__tickettitle">
              Be there when it&rsquo;s <span className="cd-serif">ready for everyone.</span>
            </h3>
            <p className="cd-ln__ticketcopy">
              Signed installers and a Windows build are still ahead. Leave an address and we will write once, when
              they land.
            </p>
            <LaunchForm />
          </div>
        </div>

        {/* ------------------------------------- (c) share and community */}
        <div className="cd-ln__community" id="community">
          <div data-reveal>
            <h3 className="cd-h3">Pass it on</h3>
            <p className="cd-body">An open project grows by word of mouth. Share it where creators you know hang out.</p>
            <ShareRow />
          </div>
          <ul className="cd-ln__links" data-reveal style={{ "--i": 1 } as React.CSSProperties}>
            <li>
              <a href={LINKS.repo} target="_blank" rel="noopener" data-track="launch_github">
                <GitHubMark /> Explore GitHub <Arrow dir="up-right" />
              </a>
            </li>
            <li>
              <a href={COMMUNITY.href} target="_blank" rel="noopener" data-track="launch_community">
                {COMMUNITY.label} <Arrow dir="up-right" />
              </a>
            </li>
            <li>
              <a href={CONTACT.href} data-track="launch_contact" {...(CONTACT.kind === "github" ? { target: "_blank", rel: "noopener" } : {})}>
                {CONTACT.kind === "github" ? "Contact the team on GitHub" : `Contact the team · ${CONTACT.label}`} <Arrow dir="up-right" />
              </a>
            </li>
            <li>
              <a href={LINKS.film} data-track="launch_film">
                Watch the launch film <Arrow />
              </a>
            </li>
            <li>
              <a href={LINKS.brand} download data-track="launch_brand">
                Download brand assets <Arrow dir="down" />
              </a>
            </li>
          </ul>
        </div>
      </div>
    </section>
  );
}
