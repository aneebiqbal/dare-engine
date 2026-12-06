"use client";

import { useCallback, useEffect, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";
import { Arrow, Status } from "../primitives";
import { PROFILES, STAGES, VIEWS, findScenario, type Scenario, type ViewId } from "./demo-data";

type Phase = "idle" | "running" | "done";

const STAGE_MS = 720;
const HASH = /^#demo=([a-z-]+)\.([a-z-]+)$/;

/** Arrow-key handling shared by the radio groups and the tab list. */
function rove(e: KeyboardEvent, index: number, count: number, go: (i: number) => void) {
  let next = -1;
  if (e.key === "ArrowRight" || e.key === "ArrowDown") next = (index + 1) % count;
  else if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = (index - 1 + count) % count;
  else if (e.key === "Home") next = 0;
  else if (e.key === "End") next = count - 1;
  if (next >= 0) {
    e.preventDefault();
    go(next);
  }
}

function stageSnippets(s: Scenario): string[][] {
  return [
    s.research.map((r) => r.split(". ")[0].replace(/\.$/, "") + "."),
    s.references.map((r) => `${r.format} · ${r.length} · ${r.pattern}`),
    [s.idea.title],
    [s.packaging.titles[0], "Thumbnail concept written"],
    [`${s.script.length} scenes, from the hook to the final reveal`],
  ];
}

export function DemoApp() {
  const [pi, setPi] = useState(0);
  const [si, setSi] = useState(0);
  const [phase, setPhase] = useState<Phase>("idle");
  const [stage, setStage] = useState(0);
  const [view, setView] = useState<ViewId>("idea");
  const [copied, setCopied] = useState<"" | "ok" | "fail">("");
  const timer = useRef(0);
  const root = useRef<HTMLDivElement>(null);
  const profileRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const topicRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const wantFocus = useRef(false);

  const profile = PROFILES[pi];
  const scenario = profile.scenarios[si];
  const snippets = stageSnippets(scenario);

  const writeHash = useCallback((p: number, s: number) => {
    try {
      const h = `#demo=${PROFILES[p].id}.${PROFILES[p].scenarios[s].id}`;
      window.history.replaceState(null, "", h);
    } catch {
      /* a sandboxed frame may refuse; the demo still works */
    }
  }, []);

  // Restore a shared scenario from the address bar.
  useEffect(() => {
    const apply = (scroll: boolean) => {
      const m = window.location.hash.match(HASH);
      if (!m) return;
      const found = findScenario(m[1], m[2]);
      if (!found) return;
      const p = PROFILES.indexOf(found.profile);
      setPi(p);
      setSi(found.profile.scenarios.indexOf(found.scenario));
      setPhase("done");
      setStage(STAGES.length);
      setView("idea");
      if (scroll) root.current?.closest("section")?.scrollIntoView({ block: "start", behavior: "instant" as ScrollBehavior });
    };
    apply(true);
    const onHash = () => apply(false);
    window.addEventListener("hashchange", onHash);
    return () => {
      window.removeEventListener("hashchange", onHash);
      window.clearTimeout(timer.current);
    };
  }, []);

  const finish = useCallback(() => {
    window.clearTimeout(timer.current);
    setStage(STAGES.length);
    setPhase("done");
    setView("idea");
  }, []);

  const run = () => {
    window.clearTimeout(timer.current);
    writeHash(pi, si);
    wantFocus.current = true;
    // On a phone the workspace sits below the choices: bring it into view.
    const main = root.current?.querySelector(".cd-demo-main");
    if (main && main.getBoundingClientRect().top > window.innerHeight * 0.55) {
      const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      main.scrollIntoView({ block: "start", behavior: reduce ? "auto" : "smooth" });
    }
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      finish();
      return;
    }
    setPhase("running");
    setStage(0);
    const step = (n: number) => {
      timer.current = window.setTimeout(() => {
        if (n + 1 >= STAGES.length) finish();
        else {
          setStage(n + 1);
          step(n + 1);
        }
      }, STAGE_MS);
    };
    step(0);
  };

  // After a run, keyboard focus lands on the result tabs.
  useEffect(() => {
    if (phase === "done" && wantFocus.current) {
      wantFocus.current = false;
      tabRefs.current[0]?.focus({ preventScroll: true });
    }
  }, [phase]);

  const pick = (p: number, s: number) => {
    window.clearTimeout(timer.current);
    setPi(p);
    setSi(s);
    setPhase("idle");
    setStage(0);
    setCopied("");
    writeHash(p, s);
  };

  const copy = async () => {
    writeHash(pi, si);
    try {
      await navigator.clipboard.writeText(window.location.href);
      setCopied("ok");
    } catch {
      setCopied("fail");
    }
  };

  const viewIndex = VIEWS.findIndex((v) => v.id === view);

  return (
    <div ref={root} className="cd-demo-device" data-phase={phase}>
      <div className="cd-demo-bar">
        <span className="cd-demo-dots" aria-hidden="true">
          <i />
          <i />
          <i />
        </span>
        <Status kind="demo">Demo content — written in advance, not generated live</Status>
      </div>

      <div className="cd-demo-body">
        {/* ------------------------------------------------------ choices */}
        <div className="cd-demo-rail">
          <div className="cd-demo-field">
            <p className="cd-label" id="cd-demo-l1">
              <b>1</b> Pick a creator
            </p>
            <div role="radiogroup" aria-labelledby="cd-demo-l1" className="cd-demo-choices">
              {PROFILES.map((p, i) => (
                <button
                  key={p.id}
                  ref={(el) => {
                    profileRefs.current[i] = el;
                  }}
                  type="button"
                  role="radio"
                  aria-checked={i === pi}
                  tabIndex={i === pi ? 0 : -1}
                  className="cd-demo-choice"
                  onClick={() => pick(i, 0)}
                  onKeyDown={(e) =>
                    rove(e, i, PROFILES.length, (n) => {
                      pick(n, 0);
                      profileRefs.current[n]?.focus();
                    })
                  }
                >
                  <strong>{p.label}</strong>
                  <span>{p.blurb}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="cd-demo-field">
            <p className="cd-label" id="cd-demo-l2">
              <b>2</b> Pick a topic
            </p>
            <div role="radiogroup" aria-labelledby="cd-demo-l2" className="cd-demo-choices cd-demo-choices--topics">
              {profile.scenarios.map((s, i) => (
                <button
                  key={s.id}
                  ref={(el) => {
                    topicRefs.current[i] = el;
                  }}
                  type="button"
                  role="radio"
                  aria-checked={i === si}
                  tabIndex={i === si ? 0 : -1}
                  className="cd-demo-choice cd-demo-choice--topic"
                  onClick={() => pick(pi, i)}
                  onKeyDown={(e) =>
                    rove(e, i, profile.scenarios.length, (n) => {
                      pick(pi, n);
                      topicRefs.current[n]?.focus();
                    })
                  }
                >
                  <strong>{s.topic}</strong>
                </button>
              ))}
            </div>
          </div>

          <div className="cd-demo-go">
            {phase === "running" ? (
              <button type="button" className="cd-btn cd-btn--ghost" onClick={finish}>
                Skip to the result
              </button>
            ) : (
              <button type="button" className="cd-btn cd-btn--lime" onClick={run} data-track="demo_run">
                <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
                  <path d="M3 1.5v11l9-5.5-9-5.5Z" fill="currentColor" />
                </svg>
                {phase === "done" ? "Run it again" : "Run the demo"}
              </button>
            )}
          </div>
        </div>

        {/* ---------------------------------------------------- workspace */}
        <div className="cd-demo-main">
          <ol className="cd-demo-steps" aria-label="Workflow">
            {STAGES.map((name, i) => {
              const state = phase === "idle" ? "todo" : i < stage || phase === "done" ? "done" : i === stage ? "active" : "todo";
              return (
                <li key={name} data-state={state} aria-current={state === "active" ? "step" : undefined}>
                  <span className="cd-demo-steps__n" aria-hidden="true">
                    {state === "done" ? (
                      <svg width="12" height="12" viewBox="0 0 12 12">
                        <path d="M2 6.4 4.8 9 10 3.2" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                      </svg>
                    ) : (
                      i + 1
                    )}
                  </span>
                  <span>{name}</span>
                  <span className="cd-sr">{state === "done" ? " (done)" : state === "active" ? " (in progress)" : ""}</span>
                </li>
              );
            })}
          </ol>

          <p className="cd-sr" aria-live="polite">
            {phase === "running" ? `Working on: ${STAGES[stage]}` : phase === "done" ? `Demo finished for ${scenario.topic}. Result views are available.` : ""}
          </p>

          {phase === "idle" && (
            <div className="cd-demo-idle" key={`${pi}-${si}`}>
              <p className="cd-demo-idle__k cd-label">Ready</p>
              <p className="cd-demo-idle__t">
                {profile.label} <span>×</span> {scenario.topic}
              </p>
              <p className="cd-demo-idle__b">
                Press <strong>Run the demo</strong> to watch the five steps, then explore the idea, the reasoning, the
                references, the full script and the production plan.
              </p>
              <ul className="cd-demo-idle__views" aria-label="What you will be able to open">
                {VIEWS.map((v) => (
                  <li key={v.id}>{v.label}</li>
                ))}
              </ul>
            </div>
          )}

          {phase === "running" && (
            <ol className="cd-demo-log" aria-hidden="true">
              {STAGES.map((name, i) =>
                i <= stage ? (
                  <li key={name} data-active={i === stage}>
                    <span className="cd-label">{name}</span>
                    <ul>
                      {snippets[i].map((line, k) => (
                        <li key={k} style={{ "--n": k } as CSSProperties}>
                          {line}
                        </li>
                      ))}
                    </ul>
                  </li>
                ) : null,
              )}
            </ol>
          )}

          {phase === "done" && (
            <div className="cd-demo-result">
              <div className="cd-demo-tabs" role="tablist" aria-label="Result views">
                {VIEWS.map((v, i) => (
                  <button
                    key={v.id}
                    ref={(el) => {
                      tabRefs.current[i] = el;
                    }}
                    type="button"
                    role="tab"
                    id={`cd-demo-tab-${v.id}`}
                    aria-selected={v.id === view}
                    aria-controls="cd-demo-panel"
                    tabIndex={v.id === view ? 0 : -1}
                    className="cd-demo-tab"
                    onClick={() => setView(v.id)}
                    onKeyDown={(e) =>
                      rove(e, viewIndex, VIEWS.length, (n) => {
                        setView(VIEWS[n].id);
                        tabRefs.current[n]?.focus();
                        tabRefs.current[n]?.scrollIntoView({ block: "nearest", inline: "nearest" });
                      })
                    }
                    data-track={`demo_view_${v.id}`}
                  >
                    {v.label}
                  </button>
                ))}
              </div>

              <div className="cd-demo-doc" role="tabpanel" id="cd-demo-panel" aria-labelledby={`cd-demo-tab-${view}`} tabIndex={0} key={`${scenario.id}-${view}`}>
                {view === "idea" && <IdeaView s={scenario} />}
                {view === "why" && <WhyView s={scenario} />}
                {view === "refs" && <RefsView s={scenario} />}
                {view === "script" && <ScriptView s={scenario} />}
                {view === "plan" && <PlanView s={scenario} />}
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="cd-demo-foot">
        <p>
          In the real product these steps run on your own computer and take minutes, not seconds: measured at about
          3.4 minutes to a first idea and 8.5 minutes to a full script on a 27B local model on an M3 Max.
        </p>
        <div className="cd-demo-actions">
          <a className="cd-btn cd-btn--lime" href="#get" data-magnetic data-track="demo_get">
            Get Clipdesk <Arrow />
          </a>
          <button type="button" className="cd-btn cd-btn--ghost" onClick={copy} data-track="demo_copy">
            <svg width="15" height="15" viewBox="0 0 16 16" fill="none" aria-hidden="true">
              <path d="M6.7 9.3a3 3 0 0 0 4.2 0l2.4-2.4a3 3 0 0 0-4.2-4.2l-.8.8M9.3 6.7a3 3 0 0 0-4.2 0L2.7 9.1a3 3 0 0 0 4.2 4.2l.8-.8" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
            </svg>
            Copy link to this demo
          </button>
          <span className="cd-demo-copied" role="status">
            {copied === "ok" ? "Link copied." : copied === "fail" ? "Could not copy. The link is in your address bar." : ""}
          </span>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ views */

function IdeaView({ s }: { s: Scenario }) {
  return (
    <div className="cd-demo-idea">
      <p className="cd-label">Original idea</p>
      <h3 className="cd-demo-title">{s.idea.title}</h3>
      <blockquote className="cd-demo-hook">
        <span className="cd-label">Opening hook</span>
        <p>{s.idea.hook}</p>
      </blockquote>
      <div className="cd-demo-pack">
        <div>
          <p className="cd-label">Three title directions</p>
          <ol>
            {s.packaging.titles.map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ol>
        </div>
        <div>
          <p className="cd-label">Thumbnail concept</p>
          <p>{s.packaging.thumbnail}</p>
        </div>
      </div>
    </div>
  );
}

function WhyView({ s }: { s: Scenario }) {
  return (
    <div className="cd-demo-why">
      <p className="cd-label">Why this idea?</p>
      <ul className="cd-demo-reasons">
        {s.idea.why.map((w) => (
          <li key={w.basis}>
            <span className="cd-demo-basis" data-basis={w.basis.toLowerCase()}>
              {w.basis}
            </span>
            <p>{w.text}</p>
          </li>
        ))}
      </ul>
      <p className="cd-label">What the research found</p>
      <ol className="cd-demo-obs">
        {s.research.map((r) => (
          <li key={r}>{r}</li>
        ))}
      </ol>
    </div>
  );
}

function RefsView({ s }: { s: Scenario }) {
  return (
    <div className="cd-demo-refs">
      <p className="cd-label">Video references</p>
      <ol>
        {s.references.map((r, i) => (
          <li key={i}>
            <span className="cd-demo-ref__thumb" data-format={r.format} aria-hidden="true">
              <i />
            </span>
            <div>
              <p className="cd-demo-ref__meta">
                Reference {i + 1} · {r.format} · {r.length}
              </p>
              <p className="cd-demo-ref__pattern">{r.pattern}</p>
              <p className="cd-demo-ref__take">{r.takeaway}</p>
            </div>
          </li>
        ))}
      </ol>
      <p className="cd-demo-fine">
        These are abstract descriptions of formats. In the product, references are real videos found through the
        YouTube Data API with their public metadata (a free API key is required), never downloads.
      </p>
    </div>
  );
}

function ScriptView({ s }: { s: Scenario }) {
  return (
    <div className="cd-demo-script">
      <p className="cd-label">Complete script · {s.script.length} scenes</p>
      <ol>
        {s.script.map((sc, i) => (
          <li key={i}>
            <h4>
              <span>{String(i + 1).padStart(2, "0")}</span>
              {sc.beat}
            </h4>
            <dl>
              <div className="is-say">
                <dt>What to say</dt>
                <dd>{sc.say}</dd>
              </div>
              <div>
                <dt>What to show</dt>
                <dd>{sc.show}</dd>
              </div>
              <div>
                <dt>What to do</dt>
                <dd>{sc.do}</dd>
              </div>
            </dl>
          </li>
        ))}
      </ol>
    </div>
  );
}

function PlanView({ s }: { s: Scenario }) {
  const blocks: [string, string[]][] = [
    ["Gear", s.plan.gear],
    ["Locations", s.plan.locations],
    ["Shot list", s.plan.shots],
  ];
  return (
    <div className="cd-demo-plan">
      <p className="cd-label">Production plan</p>
      <p className="cd-demo-time">
        <span className="cd-label">Estimated shoot time</span>
        {s.plan.time}
      </p>
      <div className="cd-demo-plan__grid">
        {blocks.map(([name, items]) => (
          <div key={name}>
            <h4>{name}</h4>
            <ul>
              {items.map((it) => (
                <li key={it}>
                  <i aria-hidden="true" />
                  {it}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </div>
  );
}
