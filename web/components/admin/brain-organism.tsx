"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { BrainCanvas } from "@/components/landing/brain-canvas";
import { HUBS } from "@/components/landing/brain-engine";
import { Status, type StatusKind } from "@/components/ui";
import { Glyph, MiniScene } from "./brain-visuals";

/**
 * The Brain organism, rebuilt as the launch page's living network: a large
 * canvas with seven selectable capabilities, and a panel that explains the one
 * in focus with real numbers. The canvas energy comes from the live queue, so
 * the organism is calm when idle and alive when work is executing.
 */

export type BrainMood =
  | "idle"
  | "researching"
  | "generating"
  | "learning"
  | "waiting"
  | "recovering"
  | "offline";

export const MOOD_HUB: Record<BrainMood, number> = {
  idle: -1,
  researching: 0,
  generating: 3,
  learning: 6,
  waiting: -1,
  recovering: 3,
  offline: -1,
};

export const MOOD_ENERGY: Record<BrainMood, number> = {
  idle: 0.12,
  researching: 0.62,
  generating: 0.95,
  learning: 0.5,
  waiting: 0.16,
  recovering: 0.4,
  offline: 0,
};

export const MOOD_WORD: Record<BrainMood, string> = {
  idle: "resting",
  researching: "researching",
  generating: "generating",
  learning: "learning",
  waiting: "waiting",
  recovering: "recovering",
  offline: "offline",
};

export const MOOD_LEDEx: Record<BrainMood, string> = {
  idle: "Nothing is executing. The queue is clear and every connected computer is available.",
  researching: "Evidence is being gathered and connected. Ideas are still ahead.",
  generating: "A model is writing right now — ideas, angles or script sections are landing.",
  learning: "New preferences and outcomes are being folded into the channel's memory.",
  waiting: "Work is queued or paused, waiting for a computer, a key or a resource.",
  recovering: "A stopped run or a released resource is being put back into working order.",
  offline: "No computer is answering. Work that needs local AI is holding, not lost.",
};

export const MOOD_ORDER: BrainMood[] = [
  "idle",
  "researching",
  "generating",
  "learning",
  "waiting",
  "recovering",
  "offline",
];

export type HeroFact = { label: string; tone: "ok" | "bad" | "live" | "off" };

export type CapView = {
  key: string;
  verb: string;
  line: string;
  note?: string;
  mini: string;
  metrics: { label: string; value: ReactNode }[];
  status: { kind: StatusKind; text?: string }[];
};

function factDot(tone: HeroFact["tone"]) {
  return tone === "bad"
    ? "bg-[#FF725E]"
    : tone === "live"
      ? "bg-[#D4FF45]"
      : tone === "off"
        ? "border border-dashed border-[#A9A49B]"
        : "bg-[#7fd197]";
}

export function MoodLegend({ mood }: { mood: BrainMood }) {
  return (
    <ul aria-label="Brain states" className="flex flex-wrap gap-x-5 gap-y-2">
      {MOOD_ORDER.map((m) => {
        const current = m === mood;
        return (
          <li
            key={m}
            aria-current={current ? "true" : undefined}
            className={`flex items-center gap-2 font-mono text-[0.72rem] uppercase tracking-[0.14em] ${
              current ? "text-[#F5F2EA]" : "text-[#A9A49B]"
            }`}
          >
            <span
              aria-hidden
              className={`h-1.5 w-1.5 rounded-full ${
                m === "offline"
                  ? "border border-dashed border-[#A9A49B]"
                  : m === "idle" || m === "waiting"
                    ? "bg-[#A9A49B]"
                    : "bg-[#D4FF45]"
              } ${current && (m === "researching" || m === "generating") ? "animate-live" : ""}`}
            />
            {MOOD_WORD[m]}
          </li>
        );
      })}
    </ul>
  );
}

export function BrainHero({
  mood,
  caps,
  stage,
  onStage,
  facts,
  updatedAt,
  actions,
}: {
  mood: BrainMood;
  caps: CapView[];
  stage: number;
  onStage: (i: number) => void;
  facts: HeroFact[];
  updatedAt?: string | null;
  actions?: ReactNode;
}) {
  const working = mood === "researching" || mood === "generating" || mood === "learning";
  const stageRef = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<{ x: number; y: number }[] | null>(null);
  const [paused, setPaused] = useState(false);
  const scale = 0.6;

  useEffect(() => {
    const el = stageRef.current;
    if (!el) return;
    const place = () => {
      const w = el.clientWidth;
      const h = el.clientHeight;
      const unit = Math.min(w * 0.5, h * 0.62) * (scale / 0.4) * 0.8;
      setPos(HUBS.map((hb) => ({ x: w / 2 + hb.x * unit, y: h / 2 + hb.y * unit })));
    };
    place();
    const ro = new ResizeObserver(place);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const cap = caps[stage] ?? caps[0];

  return (
    <section
      aria-label="Brain state"
      className="br-hero"
    >
      <div className="br-hero__grid">
        <div ref={stageRef} className="br-hero__stage" data-brain-stage>
          <BrainCanvas
            variant="network"
            tone="dark"
            hub={stage}
            energy={MOOD_ENERGY[mood]}
            paused={mood === "offline" || paused}
            scale={scale}
            className="br-hero__canvas"
          />
          <div className="br-hero__hubs" role="tablist" aria-label="What the Brain does" data-ready={pos ? "true" : "false"}>
            {caps.slice(0, HUBS.length).map((c, i) => (
              <button
                key={c.key}
                type="button"
                role="tab"
                aria-selected={stage === i}
                className="br-hub"
                data-side={HUBS[i].x < -0.05 ? "left" : HUBS[i].x > 0.05 ? "right" : "top"}
                style={pos ? { left: pos[i].x, top: pos[i].y } : undefined}
                onClick={() => onStage(i)}
              >
                <span className="br-hub__n">0{i + 1}</span>
                {c.verb}
              </button>
            ))}
          </div>
          <button
            type="button"
            className="br-pause"
            aria-pressed={paused}
            onClick={() => setPaused((p) => !p)}
          >
            <Glyph name={paused ? "play" : "pause"} size={12} strokeWidth={2} />
            {paused ? "Play" : "Pause"}
            <span className="sr-only"> the Brain animation</span>
          </button>
        </div>

        <div className="br-hero__panel">
          <div className="br-hero__panel-in" key={cap.key}>
            <p className="br-hero__n">
              0{stage + 1} <span>/ 0{HUBS.length}</span>
            </p>
            <h1 className="br-hero__verb">{cap.verb}</h1>
            <p className="br-hero__line">{cap.line}</p>
            <MiniScene k={cap.mini} />
            <dl className="grid w-full grid-cols-2 gap-x-4 gap-y-3">
              {cap.metrics.map((m) => (
                <div key={m.label} className="flex flex-col gap-1">
                  <dt className="font-mono text-[0.66rem] uppercase tracking-[0.14em] text-[#A9A49B]">{m.label}</dt>
                  <dd className="font-display text-xl font-semibold leading-none tracking-tight">{m.value}</dd>
                </div>
              ))}
            </dl>
            <div className="br-hero__status">
              {cap.status.map((s) => (
                <Status key={s.kind} kind={s.kind}>
                  {s.text}
                </Status>
              ))}
            </div>
            {cap.note ? <p className="br-hero__note">{cap.note}</p> : null}
          </div>
          <div className="br-hero__steps" aria-hidden="true">
            {caps.slice(0, HUBS.length).map((c, i) => (
              <i key={c.key} data-on={i === stage} />
            ))}
          </div>
        </div>
      </div>

      <div className="flex flex-col gap-5 border-t border-[#3a3935] px-[clamp(1.5rem,4vw,3rem)] pb-[clamp(1.5rem,4vw,3rem)] pt-5">
        <p className="flex flex-wrap items-center gap-3 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-[#A9A49B]">
          <span
            aria-hidden
            className={`h-2 w-2 rounded-full ${
              working ? "bg-[#D4FF45] animate-live" : mood === "offline" ? "border border-dashed border-[#A9A49B]" : "bg-[#A9A49B]"
            }`}
          />
          The Brain is <span className="text-[#F5F2EA]">{MOOD_WORD[mood]}</span>
          {updatedAt ? <span className="text-[#6f6b63]">· updated {updatedAt}</span> : null}
        </p>
        <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-[#A9A49B]">{MOOD_LEDEx[mood]}</p>
        {actions ? <div className="flex flex-wrap items-center gap-3">{actions}</div> : null}
        {facts.length > 0 ? (
          <ul className="flex flex-wrap gap-x-6 gap-y-2 border-t border-[#3a3935] pt-5 text-[0.8125rem]">
            {facts.map((f) => (
              <li key={f.label} className="flex items-center gap-2">
                <span aria-hidden className={`h-2 w-2 rounded-full ${factDot(f.tone)}`} />
                {f.label}
              </li>
            ))}
          </ul>
        ) : null}
        <div className="border-t border-[#3a3935] pt-5">
          <MoodLegend mood={mood} />
        </div>
      </div>
    </section>
  );
}
