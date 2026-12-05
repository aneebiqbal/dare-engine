"use client";

import { useCallback, useEffect, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";

/* Illustrative personas. They show the shape of what Clipdesk builds from a
   short questionnaire and public channel data; none is a real creator. */

const FACETS = ["Interests", "Creative personality", "Audience", "Style", "Equipment", "Goals", "Production constraints"] as const;

const QUESTIONS = [
  "What could you talk about for an hour?",
  "Who is on the other side of the screen?",
  "What does a normal shoot look like?",
  "What would make this year a good one?",
] as const;

type Shape = { x: number; y: number; w: number; h: number; rot: number; round: number; tint: "ink" | "lime" | "coral" | "lav" | "paper" };

type PersonaData = {
  key: string;
  label: string;
  short: string;
  answers: [string, string, string, string];
  facets: [string, string, string, string, string, string, string];
  recs: [string, string][];
  shapes: Shape[];
};

/* Seven shapes per persona on a 100 × 100 stage. The arrangement is the
   portrait: a tidy grid, a diagonal burst, letterbox bars, steps, a soft
   cluster, a winding path. Same seven facets, different person. */
const PERSONAS: PersonaData[] = [
  {
    key: "tech",
    label: "Technology creator",
    short: "Tech",
    answers: [
      "Cheap gadgets that are secretly great. And the ones that are not.",
      "People about to spend their own money who want a straight answer.",
      "Desk, one camera on an arm, a lot of screen recording.",
      "Fewer reviews, more experiments people quote back to me.",
    ],
    facets: [
      "Budget hardware, repair, software that saves time",
      "Dry, sceptical, shows the test instead of the opinion",
      "Buyers comparing two options, mostly on desktop",
      "Side-by-side tests, measured results on screen",
      "One camera, desk arm, screen capture",
      "A repeatable weekly experiment format",
      "Films alone, evenings only, no studio",
    ],
    recs: [
      ["you test instead of telling", "comparison formats with a result on screen"],
      ["you film alone at a desk", "single-location shoots, no second operator"],
      ["your audience is about to buy", "open with the verdict question, answer it by the end"],
    ],
    shapes: [
      { x: 20, y: 22, w: 30, h: 30, rot: 0, round: 10, tint: "ink" },
      { x: 54, y: 22, w: 30, h: 30, rot: 0, round: 10, tint: "lime" },
      { x: 20, y: 56, w: 30, h: 13, rot: 0, round: 10, tint: "lav" },
      { x: 54, y: 56, w: 13, h: 30, rot: 0, round: 10, tint: "paper" },
      { x: 71, y: 56, w: 13, h: 13, rot: 0, round: 10, tint: "coral" },
      { x: 20, y: 73, w: 30, h: 13, rot: 0, round: 10, tint: "paper" },
      { x: 71, y: 73, w: 13, h: 13, rot: 0, round: 50, tint: "ink" },
    ],
  },
  {
    key: "gamer",
    label: "Gamer",
    short: "Gamer",
    answers: [
      "Weird self-imposed rules. Can I finish it without ever jumping?",
      "People who have played it and want to see it broken.",
      "Capture card, headset mic, a face cam I mostly forget about.",
      "A challenge series people wait for, not just uploads.",
    ],
    facets: [
      "Challenge runs, glitches, speed against a rule",
      "Competitive, loud at the right moment, self-mocking",
      "Players who already know the game well",
      "Fast cuts, a counter on screen, one clear rule",
      "Capture card, headset, face cam",
      "A named series with numbered attempts",
      "Long recording sessions, little time to edit",
    ],
    recs: [
      ["your sessions run long", "ideas with a built-in end condition, so the cut finds itself"],
      ["your viewers know the game", "skip the tutorial, start at the rule"],
      ["you have little time to edit", "formats where the counter does the storytelling"],
    ],
    shapes: [
      { x: 12, y: 60, w: 22, h: 22, rot: 45, round: 6, tint: "coral" },
      { x: 30, y: 44, w: 26, h: 12, rot: -32, round: 6, tint: "ink" },
      { x: 46, y: 30, w: 24, h: 24, rot: 45, round: 6, tint: "lime" },
      { x: 62, y: 14, w: 28, h: 10, rot: -32, round: 6, tint: "ink" },
      { x: 60, y: 54, w: 16, h: 16, rot: 20, round: 50, tint: "lav" },
      { x: 36, y: 70, w: 30, h: 9, rot: -32, round: 6, tint: "paper" },
      { x: 76, y: 36, w: 12, h: 12, rot: 45, round: 6, tint: "coral" },
    ],
  },
  {
    key: "film",
    label: "Filmmaker",
    short: "Filmmaker",
    answers: [
      "Why one shot feels expensive and another does not.",
      "People with a camera and no crew, trying to get better.",
      "Out of the house. Natural light, one lens, a lot of waiting.",
      "A short film finished, and the breakdowns that paid for it.",
    ],
    facets: [
      "Light, lenses, blocking, colour",
      "Patient, visual, lets the image make the point",
      "Solo shooters levelling up their craft",
      "Slow reveals, before and after, little talking",
      "Mirrorless body, one prime, a reflector",
      "One finished short film this year",
      "Weather, daylight hours, no crew",
    ],
    recs: [
      ["you depend on daylight", "shoot plans built around one location and one hour"],
      ["your image makes the point", "scripts with fewer lines and more written shots"],
      ["you work without a crew", "set-ups one person can reset alone"],
    ],
    shapes: [
      { x: 8, y: 16, w: 84, h: 9, rot: 0, round: 4, tint: "ink" },
      { x: 8, y: 29, w: 52, h: 26, rot: 0, round: 4, tint: "lav" },
      { x: 64, y: 29, w: 28, h: 26, rot: 0, round: 4, tint: "paper" },
      { x: 20, y: 34, w: 16, h: 16, rot: 0, round: 50, tint: "lime" },
      { x: 8, y: 59, w: 30, h: 12, rot: 0, round: 4, tint: "coral" },
      { x: 42, y: 59, w: 50, h: 12, rot: 0, round: 4, tint: "paper" },
      { x: 8, y: 75, w: 84, h: 9, rot: 0, round: 4, tint: "ink" },
    ],
  },
  {
    key: "edu",
    label: "Educational creator",
    short: "Educator",
    answers: [
      "The one idea in a subject that makes everything else click.",
      "Students the night before, and adults who always wondered.",
      "A whiteboard, a tablet, and props from the kitchen.",
      "A playlist someone could actually learn the topic from.",
    ],
    facets: [
      "Science, numbers, how everyday things work",
      "Warm, precise, builds one step at a time",
      "Students and curious adults, often on a phone",
      "One question per video, a demo you can repeat at home",
      "Tablet, whiteboard, household props",
      "A complete, ordered series on one subject",
      "Every claim has to be checked before it is said",
    ],
    recs: [
      ["every claim must hold up", "scripts where each factual line is checked against its source"],
      ["you teach step by step", "ideas that open with the wrong answer everyone believes"],
      ["your viewers are on phones", "one demo, framed tight, readable without sound"],
    ],
    shapes: [
      { x: 10, y: 70, w: 16, h: 16, rot: 0, round: 8, tint: "ink" },
      { x: 26, y: 56, w: 16, h: 30, rot: 0, round: 8, tint: "lav" },
      { x: 42, y: 42, w: 16, h: 44, rot: 0, round: 8, tint: "paper" },
      { x: 58, y: 28, w: 16, h: 58, rot: 0, round: 8, tint: "lime" },
      { x: 74, y: 14, w: 16, h: 72, rot: 0, round: 8, tint: "ink" },
      { x: 20, y: 22, w: 20, h: 20, rot: 0, round: 50, tint: "coral" },
      { x: 46, y: 16, w: 9, h: 9, rot: 0, round: 50, tint: "paper" },
    ],
  },
  {
    key: "life",
    label: "Lifestyle creator",
    short: "Lifestyle",
    answers: [
      "Small routines that quietly changed my week.",
      "People who feel behind and want something doable.",
      "My flat, a phone on a tripod, whatever light there is.",
      "To post steadily without it eating my actual life.",
    ],
    facets: [
      "Home, habits, food, slow mornings",
      "Honest, gentle, admits what did not work",
      "Viewers looking for something realistic to try",
      "Day-in-the-life with one experiment inside it",
      "Phone, tripod, window light",
      "A steady schedule that stays enjoyable",
      "Films at home, around a full-time job",
    ],
    recs: [
      ["you film around a job", "ideas that fit inside a day you were already living"],
      ["you admit what fails", "seven-day trials with an honest verdict"],
      ["you shoot on a phone", "vertical-friendly moments planned into the long video"],
    ],
    shapes: [
      { x: 30, y: 18, w: 34, h: 34, rot: 0, round: 50, tint: "coral" },
      { x: 14, y: 40, w: 28, h: 28, rot: 0, round: 50, tint: "paper" },
      { x: 50, y: 42, w: 30, h: 30, rot: 0, round: 50, tint: "lav" },
      { x: 34, y: 58, w: 26, h: 26, rot: 0, round: 50, tint: "lime" },
      { x: 68, y: 22, w: 16, h: 16, rot: 0, round: 50, tint: "ink" },
      { x: 12, y: 72, w: 14, h: 14, rot: 0, round: 50, tint: "ink" },
      { x: 66, y: 70, w: 18, h: 18, rot: 0, round: 50, tint: "paper" },
    ],
  },
  {
    key: "story",
    label: "Independent storyteller",
    short: "Storyteller",
    answers: [
      "Forgotten local stories. Somebody always knows somebody.",
      "People who like to be told a story properly, start to end.",
      "Archive photos, a microphone, and a lot of walking.",
      "Three stories told well. I would rather be slow than thin.",
    ],
    facets: [
      "Local history, strange true events, people",
      "Curious, unhurried, saves the turn for late",
      "Listeners who stay for the whole thing",
      "Narration over archive, one reveal held back",
      "Microphone, archive material, a small camera",
      "A few long pieces a year, done properly",
      "Research takes weeks; footage is scarce",
    ],
    recs: [
      ["your footage is scarce", "structures that lean on narration and a few strong images"],
      ["you hold the turn back", "outlines that place the reveal before the script is written"],
      ["your research takes weeks", "evidence kept with the idea, so nothing is looked up twice"],
    ],
    shapes: [
      { x: 10, y: 14, w: 26, h: 12, rot: 8, round: 30, tint: "ink" },
      { x: 36, y: 22, w: 22, h: 22, rot: 18, round: 30, tint: "lav" },
      { x: 60, y: 30, w: 28, h: 12, rot: 34, round: 30, tint: "paper" },
      { x: 56, y: 50, w: 24, h: 24, rot: 60, round: 50, tint: "lime" },
      { x: 30, y: 58, w: 26, h: 12, rot: -14, round: 30, tint: "ink" },
      { x: 12, y: 48, w: 16, h: 16, rot: -30, round: 30, tint: "coral" },
      { x: 18, y: 74, w: 40, h: 10, rot: -6, round: 30, tint: "paper" },
    ],
  },
];

const CYCLE_MS = 5200;

export function PersonaStage() {
  const [idx, setIdx] = useState(0);
  const [auto, setAuto] = useState(true);
  const [facet, setFacet] = useState(-1);
  const root = useRef<HTMLDivElement>(null);
  const radios = useRef<(HTMLButtonElement | null)[]>([]);
  const [touched, setTouched] = useState(false);
  const p = PERSONAS[idx];

  // Auto-cycle only while visible, never with reduced motion, never after the visitor chooses.
  useEffect(() => {
    if (!auto) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setAuto(false);
      return;
    }
    const el = root.current;
    if (!el) return;
    let timer = 0;
    let visible = false;
    const tick = () => {
      window.clearInterval(timer);
      if (visible && !document.hidden) timer = window.setInterval(() => setIdx((i) => (i + 1) % PERSONAS.length), CYCLE_MS);
    };
    const io = new IntersectionObserver(
      ([e]) => {
        visible = e.isIntersecting;
        tick();
      },
      { threshold: 0.35 },
    );
    io.observe(el);
    document.addEventListener("visibilitychange", tick);
    return () => {
      io.disconnect();
      document.removeEventListener("visibilitychange", tick);
      window.clearInterval(timer);
    };
  }, [auto]);

  const choose = useCallback((i: number, focus = false) => {
    setTouched(true);
    setAuto(false);
    setIdx(i);
    if (focus) radios.current[i]?.focus();
  }, []);

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const n = PERSONAS.length;
    let next = -1;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") next = (idx + 1) % n;
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = (idx - 1 + n) % n;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = n - 1;
    if (next >= 0) {
      e.preventDefault();
      choose(next, true);
    }
  };

  return (
    <div ref={root} className="cd-per-stage" data-persona={p.key}>
      <div className="cd-per-pick">
        <div className="cd-per-switch" role="radiogroup" aria-label="Creator type" onKeyDown={onKey}>
          {PERSONAS.map((q, i) => (
            <button
              key={q.key}
              ref={(el) => {
                radios.current[i] = el;
              }}
              type="button"
              role="radio"
              aria-checked={i === idx}
              tabIndex={i === idx ? 0 : -1}
              className="cd-per-type"
              onClick={() => choose(i)}
              data-track={`persona_${q.key}`}
            >
              <span className="cd-per-type__n" aria-hidden="true">
                0{i + 1}
              </span>
              {q.label}
            </button>
          ))}
        </div>
        {!touched && (
          <button type="button" className="cd-pause cd-per-pause" aria-pressed={!auto} onClick={() => setAuto((a) => !a)}>
            <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
              {auto ? <path d="M2 1h2v8H2zM6 1h2v8H6z" fill="currentColor" /> : <path d="M2 1v8l7-4-7-4Z" fill="currentColor" />}
            </svg>
            {auto ? "Pause" : "Play"}
            <span className="cd-sr"> automatic switching between creator types</span>
          </button>
        )}
      </div>

      {/* The conversation: plain questions, answered the way a creator talks. */}
      <div className="cd-per-chat" aria-live="off">
        <p className="cd-label cd-muted">A few simple questions</p>
        <ol key={p.key}>
          {QUESTIONS.map((q, i) => (
            <li key={i} style={{ "--n": i } as CSSProperties}>
              <p className="cd-per-q">{q}</p>
              <p className="cd-per-a">
                <span>{p.answers[i]}</span>
              </p>
            </li>
          ))}
        </ol>
      </div>

      {/* The portrait: seven facets, one arrangement per creator. */}
      <div className="cd-per-portrait">
        <div className="cd-per-emblem" aria-hidden="true">
          <span className="cd-per-ring" />
          {p.shapes.map((s, i) => (
            <span
              key={i}
              className="cd-per-shape"
              data-tint={s.tint}
              data-on={facet === i ? "true" : undefined}
              style={
                {
                  "--tx": `${(((s.x + s.w / 2 - 15) / 30) * 100).toFixed(1)}%`,
                  "--ty": `${(((s.y + s.h / 2 - 15) / 30) * 100).toFixed(1)}%`,
                  "--sx": (s.w / 30).toFixed(3),
                  "--sy": (s.h / 30).toFixed(3),
                  "--rot": `${s.rot}deg`,
                  "--round": `${s.round}%`,
                  "--n": i,
                } as CSSProperties
              }
            />
          ))}
          <span className="cd-per-name" key={p.key}>
            {p.short}
          </span>
        </div>

        <dl className="cd-per-facets" aria-label={`What Clipdesk understands about this ${p.label.toLowerCase()}`}>
          {FACETS.map((f, i) => (
            <div
              key={f}
              data-on={facet === i ? "true" : undefined}
              onPointerEnter={(e) => e.pointerType === "mouse" && setFacet(i)}
              onPointerLeave={() => setFacet(-1)}
            >
              <dt>
                <i data-tint={p.shapes[i].tint} aria-hidden="true" />
                {f}
              </dt>
              <dd key={p.key} style={{ "--n": i } as CSSProperties}>
                {p.facets[i]}
              </dd>
            </div>
          ))}
        </dl>
      </div>

      {/* What changes because of it. */}
      <div className="cd-per-recs" aria-live="polite">
        <p className="cd-label cd-muted">So the recommendations change</p>
        <ul key={p.key}>
          {p.recs.map(([because, then], i) => (
            <li key={i} style={{ "--n": i } as CSSProperties}>
              <span className="cd-per-because">Because {because}</span>
              <svg width="22" height="12" viewBox="0 0 22 12" aria-hidden="true">
                <path d="M1 6h19M15 1.5 20 6l-5 4.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              <span className="cd-per-then">{then}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
