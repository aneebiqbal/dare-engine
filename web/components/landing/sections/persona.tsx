import type { CSSProperties } from "react";
import { SectionHead, Status } from "../primitives";
import { PersonaStage } from "./persona-client";
import "./persona.css";

/**
 * 06 — It understands you.
 * A conversation on one side, a portrait on the other. Choosing a creator type
 * rearranges the same seven facets into a different person and changes the
 * recommendations that follow from it.
 */
export function Persona() {
  return (
    <section id="persona" className="cd-section cd-per" data-tone="light" data-shot="06-persona">
      <div className="cd-wrap">
        <div className="cd-per-top">
          <SectionHead
            index="06"
            label="It understands you"
            lines={[["Your channel is", { text: "different.", serif: true }], ["Your AI should be too."]]}
          />
          <p className="cd-lede" data-reveal style={{ "--i": 2 } as CSSProperties}>
            Answer a few plain questions. Clipdesk turns them into a working picture of you, and every idea after that
            is made for that picture.
          </p>
        </div>

        <PersonaStage />

        <div className="cd-per-foot" data-reveal>
          <Status kind="live" />
          <p className="cd-body">
            The persona and strategy are built from a short questionnaire plus your public channel data. They are
            versioned: you can edit any part, and roll back to an earlier version.
          </p>
          <Status kind="demo">Example personas</Status>
        </div>
      </div>
    </section>
  );
}
