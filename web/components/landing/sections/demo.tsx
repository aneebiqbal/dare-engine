import type { CSSProperties } from "react";
import { SectionHead } from "../primitives";
import { DemoApp } from "./demo-client";
import "./demo.css";

/**
 * 07 — Interactive product demonstration.
 * A working walkthrough on predefined content: pick a creator and a topic,
 * run the five steps, then read the idea, the reasoning, the references, the
 * full script and the production plan. No model and no network are involved.
 */
export function Demo() {
  return (
    <section id="demo" className="cd-section cd-demo" data-tone="dark" data-shot="07-demo">
      <div className="cd-wrap">
        <div className="cd-demo-top">
          <SectionHead index="07" label="Try it" lines={[["See an idea", { text: "come to life.", mark: true }]]} />
          <p className="cd-lede" data-reveal style={{ "--i": 2 } as CSSProperties}>
            Choose who you are and what you want to talk about. Then follow one idea from research to a script you
            could film.
          </p>
        </div>
        <div data-reveal="scale">
          <DemoApp />
        </div>
      </div>
    </section>
  );
}
