import { BrainCanvas } from "../brain-canvas";
import { LINKS } from "../content";
import { Arrow, GitHubMark } from "../primitives";
import "./finale.css";

/* 17 — Final call to action. The Brain becomes the thing it was for: a finished video. */

export function Finale() {
  return (
    <section id="finale" className="cd-fin" data-tone="dark" data-shot="17-finale" data-scene="pin" aria-labelledby="cd-fin-title">
      <div className="cd-fin__stage" data-brain-stage>
        <BrainCanvas variant="finale" tone="dark" className="cd-fin__canvas" scale={0.36} scaleSmall={0.44} center={[0.5, 0.46]} centerSmall={[0.5, 0.45]} />

        {/* Frame furniture that fades in once the video frame has formed. */}
        <div className="cd-fin__chrome" aria-hidden="true">
          <span className="cd-label">Rec · your next video</span>
          <span className="cd-label">00:00 / ∞</span>
        </div>

        <p className="cd-fin__pre cd-label" aria-hidden="true">
          One thought, all the way through
        </p>

        <div className="cd-fin__copy">
          <h2 id="cd-fin-title" className="cd-display cd-fin__title">
            <span className="cd-fin__l1">Go make something</span>{" "}
            <span className="cd-fin__l2 cd-serif">worth watching.</span>
          </h2>
          <p className="cd-fin__sub">Your creativity. Your rules. Your next great video.</p>
          <div className="cd-fin__actions">
            <a className="cd-btn cd-btn--lime" href="#get" data-magnetic data-track="finale_get">
              Get Clipdesk <Arrow />
            </a>
            <a className="cd-btn cd-btn--ghost" href={LINKS.star} target="_blank" rel="noopener" data-magnetic data-track="finale_star">
              <GitHubMark /> Star on GitHub
            </a>
          </div>
        </div>
      </div>
    </section>
  );
}
