import { SectionHead, Status } from "../primitives";
import { LearningLoop, PersonaPrefs } from "./learning-client";
import "./learning.css";

/**
 * 10 — Continuous learning.
 * A marker travels a six-station loop; every lap the memory in the middle
 * grows. Beside it, a working (local-only) panel shows that what Clipdesk
 * learns stays editable and reversible.
 */
export function Learning() {
  return (
    <section id="learning" className="cd-section cd-lrn" data-tone="light" data-shot="10-learning">
      <div className="cd-wrap">
        <div className="cd-lrn-head">
          <SectionHead
            index="10"
            label="Continuous learning"
            lines={[["It gets better at being"], ["your", { text: "creative partner.", serif: true }]]}
          />
        </div>

        <div className="cd-lrn-body">
          <LearningLoop />

          <div className="cd-lrn-side">
            <p className="cd-lede" data-reveal>
              Clipdesk learns from what you approve, what you reject and what you tell it. The next round of
              ideas starts from there.
            </p>
            <p className="cd-body" data-reveal>
              Personas and strategy are versioned, editable and reversible. It does not read your private
              analytics: YouTube account access is not enabled. And it never invents click-through, retention or
              revenue numbers.
            </p>
            <p data-reveal className="cd-lrn-status">
              <Status kind="live" />
            </p>
            <PersonaPrefs />
          </div>
        </div>
      </div>
    </section>
  );
}
