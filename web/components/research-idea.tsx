"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, type VideoIdea } from "@/lib/api";
import { channelApi, errorText, rememberBatch, type Interest } from "@/lib/channel-api";
import {
  RESEARCH_FEEDBACK,
  errorMessage,
  researchApi,
  studioApi,
  type ResearchFeedback,
} from "@/lib/research-api";
import {
  Decision,
  JourneyRail,
  PublishStep,
  RecordStep,
  ScriptEditor,
  journey,
  nextStep,
  type StepId,
} from "./creator/idea-journey";
import { ClaimReview } from "./claim-review";
import { ScriptStudio } from "./script-studio";
import { Button, Card, Notice, Skeleton, Status, useToast, type StatusKind } from "./ui";
import { Block, Go, Split, Unavailable } from "./dash/kit";
import { ScriptSession, type ScriptSessionStatus } from "./script-session";
import { AgentDots } from "./agent-dots";
import { InventionPanel } from "./creator/invention-panel";
import { CreativeWorkshop } from "./creator/creative-workshop";

/**
 * The idea's main actions, at the top of the page: "Complete script" (no
 * script yet) or "Rebuild idea" (a new version from the stored evidence) —
 * both the regenerate route, written in the background with live output in
 * Script Studio below — and "Research this topic again" (a new batch pass for
 * the channel topic this idea came from).
 */
function IdeaActions({ idea, onScript }: { idea: VideoIdea; onScript: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState<"script" | "again" | null>(null);
  const [interest, setInterest] = useState<Interest | null | undefined>(undefined);
  const hasScript = (idea.script?.narrative?.length ?? 0) > 0;
  const closed = idea.status === "rejected" || idea.status === "archived";

  useEffect(() => {
    if (!idea.channel_id || !idea.topic_id) {
      setInterest(null);
      return;
    }
    let live = true;
    channelApi
      .interests(idea.channel_id)
      .then((r) => live && setInterest((r.items || []).find((i) => i.topic_id === idea.topic_id) ?? null))
      .catch(() => live && setInterest(null));
    return () => {
      live = false;
    };
  }, [idea.channel_id, idea.topic_id]);

  async function script() {
    if (hasScript && !window.confirm("Rebuild this idea? A new script version is written from the stored evidence; your title and hook edits are kept.")) return;
    setBusy("script");
    try {
      await studioApi.completeScript(idea.id);
      toast(hasScript ? "Rebuilding on your computer — follow it in Script Studio below" : "Writing the complete script — follow it in Script Studio below", "success");
      onScript();
    } catch (e) {
      toast(errorMessage(e, hasScript ? "Could not rebuild the idea" : "Could not write the script"), "danger");
    } finally {
      setBusy(null);
    }
  }

  async function again() {
    if (!idea.channel_id || !interest) return;
    setBusy("again");
    try {
      const res = await channelApi.researchBatch(idea.channel_id, { interest_ids: [interest.id], again: true });
      rememberBatch({ channel_id: idea.channel_id, channel_name: null, again: true, scope: "selected", runs: res.runs });
      const r = res.runs[0];
      toast(
        r?.run_id && !r.duplicate
          ? `Researching “${interest.label}” again — follow it in Activity`
          : r?.reason || "Nothing new was started",
        r?.run_id && !r.duplicate ? "success" : undefined,
      );
    } catch (e) {
      toast(errorText(e, "Could not research again"), "danger");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-3">
      <Button size="sm" disabled={closed || busy !== null} onClick={() => void script()} title={closed ? "Rejected or archived ideas are not rewritten" : undefined}>
        {busy === "script" ? "Starting…" : hasScript ? "Rebuild idea" : "Complete script"}
      </Button>
      {idea.channel_id ? (
        interest ? (
          <Button size="sm" variant="outline" disabled={busy !== null} onClick={() => void again()}>
            {busy === "again" ? "Starting…" : `Research “${interest.label}” again`}
          </Button>
        ) : interest === null ? (
          <Link href={`/channels/${idea.channel_id}#topics`} className="text-xs text-muted hover:text-text">
            Research again from the channel&apos;s topics
          </Link>
        ) : null
      ) : null}
      {idea.channel_id ? (
        <Link href={`/channels/${idea.channel_id}#research`} className="ml-auto text-xs text-accent hover:underline">
          Channel research
        </Link>
      ) : null}
    </div>
  );
}

/** "Research more": starts a NEW run for the idea's channel. Feedback chips are
 * optional; zero chips is a valid request. */
function ResearchMore({ channelId }: { channelId: string | null }) {
  const [picked, setPicked] = useState<ResearchFeedback[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<{ waiting: boolean } | null>(null);

  function toggle(id: ResearchFeedback) {
    setPicked((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  async function submit() {
    if (!channelId) return;
    setBusy(true);
    setError(null);
    try {
      const r = await researchApi.startResearch(channelId, {
        more: true,
        ...(picked.length ? { feedback: picked } : {}),
      });
      setDone({ waiting: Boolean(r.waiting_for_worker) });
    } catch (e) {
      setError(errorMessage(e, "Could not start more research"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h2 className="app-h3">Not the right idea?</h2>
        <p className="text-xs text-muted">
          Start a new research run for this channel. Telling us why is optional.
        </p>
      </div>
      {!channelId ? (
        <p className="text-xs text-muted">
          This idea is not linked to a channel, so more research cannot be started from here.
        </p>
      ) : done ? (
        <Notice>
          {done.waiting
            ? "Research queued. It starts when your local worker is online."
            : "Research started."}{" "}
          <Link href="/" className="underline">
            Follow it on the dashboard
          </Link>
        </Notice>
      ) : (
        <>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Optional feedback">
            {RESEARCH_FEEDBACK.map((f) => {
              const on = picked.includes(f.id);
              return (
                <button
                  key={f.id}
                  type="button"
                  aria-pressed={on}
                  onClick={() => toggle(f.id)}
                  className={`min-h-[2.75rem] rounded-sm px-3 py-1.5 text-xs transition ${
                    on
                      ? "bg-accent-soft text-accent ring-1 ring-accent/30"
                      : "bg-surface-2 text-muted ring-surface hover:text-text"
                  }`}
                >
                  {f.label}
                </button>
              );
            })}
          </div>
          {error ? <Notice tone="warn">{error}</Notice> : null}
          <div>
            <Button size="sm" disabled={busy} onClick={submit}>
              {busy ? "Starting…" : "Research more"}
            </Button>
          </div>
        </>
      )}
    </Card>
  );
}

/* ------------------------------------------------------------ workspace */

type TabId = StepId;
/** Old deep links (`?tab=brief`, `?tab=produce`) land on the matching step. */
const TAB_ALIAS: Record<string, TabId> = { brief: "idea", produce: "record" };

const words = (s: string | null | undefined) => (s ?? "").replace(/_/g, " ").trim();
const minutes = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.round(seconds % 60)).padStart(2, "0")}`;

/** One labelled fact of the brief. Renders nothing when the field is empty. */
function Fact({ label, children }: { label: string; children: string | null | undefined }) {
  const text = (children ?? "").trim();
  if (!text) return null;
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <dt className="folio">{label}</dt>
      <dd className="text-[0.9375rem] leading-[1.55] text-text">{text}</dd>
    </div>
  );
}

/** What the recommendation still needs, as the server reported it. */
function Completeness({ idea, onGo }: { idea: VideoIdea; onGo: (tab: TabId) => void }) {
  const rec = idea.recommendation;
  if (!rec) return null;
  const checks = Object.entries(rec.checks ?? {});
  const reason = new Map(rec.missing.map((m) => [m.item, m.reason]));
  const done = checks.filter(([, ok]) => ok).length;
  return (
    <Block
      index="What is in place"
      title={`${done} of ${checks.length} parts`}
    >
      {checks.length === 0 ? (
        <p className="text-[0.8125rem] text-muted">
          {rec.state === "complete" ? "Every part is in place." : rec.missing.map((m) => words(m.item)).join(", ")}
        </p>
      ) : (
        <ul className="flex flex-col divide-y divide-border border-y border-border">
          {checks.map(([item, ok]) => (
            <li key={item} className="flex items-start gap-3 py-2.5">
              <span
                aria-hidden
                className={`mt-[0.4rem] h-2 w-2 shrink-0 rounded-full ${
                  ok ? "bg-success" : "border border-dashed border-muted"
                }`}
              />
              <span className="flex min-w-0 flex-col">
                <span className={`text-[0.8125rem] capitalize ${ok ? "text-text" : "text-muted"}`}>
                  {words(item)}
                  <span className="sr-only">{ok ? " — in place" : " — missing"}</span>
                </span>
                {!ok && reason.get(item) ? (
                  <span className="text-[0.8125rem] leading-[1.5] text-muted">{reason.get(item)}</span>
                ) : null}
              </span>
            </li>
          ))}
        </ul>
      )}
      {rec.state !== "complete" ? (
        <div>
          <Button size="sm" variant="ghost" onClick={() => onGo("script")}>
            Finish it in Script
          </Button>
        </div>
      ) : null}
    </Block>
  );
}

/** Narration, packaging and recordability arrive one at a time. A saved script
 *  must never look finished while its thumbnail and titles are still filling. */
function Delivery({ idea }: { idea: VideoIdea }) {
  const d = idea.delivery;
  if (!d) return null;
  const rows = [
    { label: "Narration", value: d.narration === "ready" ? "Ready" : d.narration === "generating" ? "Writing" : "None", done: d.narration === "ready" },
    {
      label: "Package",
      value: d.package === "complete" ? "Complete" : d.package === "pending" ? `Filling ${d.pending_fields.length || 1}` : "None",
      done: d.package === "complete",
    },
    {
      label: "Script",
      value: d.recordable ? "Complete" : "Not yet",
      done: d.recordable,
    },
    {
      label: "Claims",
      value: (idea.blocking_claims?.length ?? 0) > 0 ? `${idea.blocking_claims?.length} to fix` : "Clear",
      done: (idea.blocking_claims?.length ?? 0) === 0,
    },
  ];
  return (
    <Block index="Delivery" title="Where it stands">
      <ul className="flex flex-col divide-y divide-border border-y border-border">
        {rows.map((r) => (
          <li key={r.label} className="flex items-center gap-3 py-2.5">
            <span
              aria-hidden
              className={`h-2 w-2 shrink-0 rounded-full ${r.done ? "bg-success" : "border border-dashed border-muted"}`}
            />
            <span className="text-[0.8125rem] text-muted">{r.label}</span>
            <span className="ml-auto text-[0.8125rem] font-medium text-text">{r.value}</span>
          </li>
        ))}
      </ul>
    </Block>
  );
}

function Brief({ idea, onGo }: { idea: VideoIdea; onGo: (tab: TabId) => void }) {
  const sources = (idea.sources ?? []).filter(Boolean);
  const alt = (idea.alternative_titles ?? []).filter(Boolean);
  return (
    <Split
      main={
        <>
          {idea.hook?.trim() ? (
            <figure className="flex flex-col gap-3">
              <figcaption className="folio">The hook</figcaption>
              <blockquote className="app-h2 max-w-[26ch] text-balance">“{idea.hook.trim()}”</blockquote>
            </figure>
          ) : null}
          <dl className="grid gap-x-10 gap-y-8 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <Fact label="Why it matters now">{idea.why_now}</Fact>
            </div>
            <div className="sm:col-span-2">
              <Fact label="Your angle">{idea.angle}</Fact>
            </div>
            <Fact label="Who it is for">{idea.audience}</Fact>
            <Fact label="Viewer payoff">{idea.promise}</Fact>
            <Fact label="Thumbnail direction">{idea.thumbnail_concept}</Fact>
            <Fact label="Production effort">{idea.production_effort ? `${words(idea.production_effort)} effort` : null}</Fact>
          </dl>
          {alt.length > 0 ? (
            <Block index="Packaging" title="Other titles to test">
              <ul className="flex flex-col divide-y divide-border border-y border-border">
                {alt.map((t) => (
                  <li key={t} className="py-3 text-[0.9375rem] leading-snug">
                    {t}
                  </li>
                ))}
              </ul>
            </Block>
          ) : null}
          <InventionPanel ideaId={idea.id} />
          <CreativeWorkshop ideaId={idea.id} title={idea.title} />
        </>
      }
      side={
        <>
          <Delivery idea={idea} />
          <Completeness idea={idea} onGo={onGo} />
          <Block index="Evidence" title={sources.length ? `${sources.length} stored source${sources.length === 1 ? "" : "s"}` : "No stored evidence"}>
            {sources.length ? (
              <ul className="flex flex-col divide-y divide-border border-y border-border">
                {sources.slice(0, 8).map((src) => (
                  <li key={src} className="py-2.5 text-[0.8125rem] leading-[1.5]">
                    {/^https?:\/\//.test(src) ? (
                      <a href={src} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-[2.75rem] items-center break-all underline underline-offset-4">
                        {src.replace(/^https?:\/\/(www\.)?/, "").slice(0, 80)}
                      </a>
                    ) : (
                      <span className="break-words text-muted">{src}</span>
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <Unavailable>
                Nothing backs this idea yet, so treat it as a lead. Research it further from the Script tab before you
                film.
              </Unavailable>
            )}
          </Block>
        </>
      }
    />
  );
}

/** The per-scene filming fields worth showing, in reading order. */
function directionFields(b: Record<string, unknown>): [string, string][] {
  const fields: [string, string][] = [];
  const add = (label: string, value: unknown) => {
    const text = typeof value === "string" ? value.trim() : "";
    if (text) fields.push([label, text]);
  };
  add("Camera", b.camera);
  add("On screen", b.on_screen);
  add("B-roll", b.broll);
  add("Editing", b.editing);
  add("Sound", b.sound);
  add("Transition", b.transition);
  return fields;
}

/** The current script as a reading workspace: narration first, direction on demand. */
function ScriptReading({ idea, onEdit }: { idea: VideoIdea; onEdit: () => void }) {
  const beats = idea.script?.narrative ?? [];
  if (beats.length === 0) return null;
  const total = beats.reduce((n, b) => n + (b.duration_seconds || 0), 0);
  return (
    <Block
      index={`Version ${idea.current_version}`}
      title="The script"
      aside={
        <>
          {total > 0 ? (
            <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em]">{minutes(total)} total</span>
          ) : null}
          <Button size="sm" variant="ghost" onClick={onEdit}>
            Edit by hand
          </Button>
          <Go href={`/production/teleprompter/${idea.id}`} variant="secondary">
            Open teleprompter
          </Go>
        </>
      }
    >
      <nav className="flex flex-wrap gap-1.5" aria-label="Scenes">
        {beats.map((b, i) => (
          <a
            key={`nav:${i}`}
            href={`#scene-${i + 1}`}
            className="inline-flex min-h-[2.25rem] items-center rounded-full border border-border px-3 font-mono text-[0.72rem] text-muted transition-colors hover:border-text hover:text-text"
          >
            {String(i + 1).padStart(2, "0")}
          </a>
        ))}
      </nav>
      <ol className="flex flex-col gap-4">
        {beats.map((b, i) => {
          const details = directionFields(b);
          return (
            <li
              key={`${i}:${b.beat}`}
              id={`scene-${i + 1}`}
              className="flex flex-col gap-3 rounded-[1.25rem] border border-border bg-surface p-5 sm:p-6"
            >
              <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
                <span className="font-display text-[1.35rem] font-semibold leading-none tracking-[-0.02em] text-muted">
                  {String(i + 1).padStart(2, "0")}
                </span>
                <h3 className="app-h3">{b.beat}</h3>
                {b.duration_seconds ? (
                  <span className="ml-auto font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                    {minutes(b.duration_seconds)}
                  </span>
                ) : null}
              </div>
              <p className="max-w-[62ch] text-[1.125rem] leading-[1.5]">{b.narration}</p>
              {b.visual?.trim() ? (
                <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
                  <span className="folio mr-2">Audience sees</span>
                  {b.visual}
                </p>
              ) : null}
              {details.length ? (
                <details className="group mt-1 border-t border-border pt-3">
                  <summary className="flex cursor-pointer list-none items-center gap-2 text-xs font-medium text-muted transition-colors hover:text-text">
                    <span aria-hidden className="inline-block transition-transform duration-2 group-open:rotate-90">▸</span>
                    Shooting details · {details.length}
                  </summary>
                  <dl className="mt-3 grid gap-x-8 gap-y-1.5 sm:grid-cols-2">
                    {details.map(([label, value]) => (
                      <div key={label} className="flex gap-2 text-[0.8125rem] leading-[1.5]">
                        <dt className="folio shrink-0">{label}</dt>
                        <dd className="min-w-0 text-muted">{value}</dd>
                      </div>
                    ))}
                  </dl>
                </details>
              ) : null}
            </li>
          );
        })}
      </ol>
    </Block>
  );
}

/**
 * The strip that appears while the model is writing this idea's script: what
 * it is doing, and the words as they arrive. It is the only thing on the page
 * that moves, and only while a job is really running.
 */
function WritingNow({ status, onFinished }: { status: ScriptSessionStatus; onFinished: () => void }) {
  return (
    <section
      aria-label="The Brain is writing"
      className="flex flex-col gap-4 rounded-[20px] border-[1.5px] border-text bg-surface p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <AgentDots working label="Writing" />
          <h2 className="app-h3">The Brain is writing this script</h2>
        </div>
        <Status kind="running">On your computer</Status>
      </div>
      <p className="max-w-[62ch] text-[0.8125rem] leading-[1.5] text-muted">
        The hook, scenes and spoken lines appear as the model writes them, and a finished section stays on screen while
        the next one is generated. You can leave this page; the script is saved as a new version when it finishes.
        Pause or stop it from Activity.
      </p>
      <ScriptSession status={status} onFinished={onFinished} />
    </section>
  );
}

const STATE_KIND: Record<string, StatusKind> = {
  approved: "done",
  candidate: "queued",
  rejected: "failed",
  archived: "paused",
};

// The honest tier label: a VIABLE candidate below 70 is never called qualified.
const TIER_KIND: Record<string, StatusKind> = {
  qualified_recommendation: "success",
  viable_recommendation: "preview",
  evidence_supported_opportunity: "experimental",
  creator_approved_concept: "accent",
  fact_verified_script: "success",
  ready_to_record_package: "accent",
};

export function ResearchIdea({ id }: { id: string }) {
  const [studioKey, setStudioKey] = useState(0);
  const [idea, setIdea] = useState<VideoIdea | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<TabId>("idea");
  const [session, setSession] = useState<ScriptSessionStatus | null>(null);
  const [editing, setEditing] = useState(false);

  const load = useCallback(async () => {
    try {
      setIdea(await api.idea(id));
      setError(null);
    } catch (e) {
      setError(errorMessage(e, "Could not load this idea"));
    }
  }, [id]);

  // Is the model writing this idea right now? One cheap read; polled only
  // while a script job exists. The terminal state is kept for one frame, so
  // the session can announce a completion that happened while the page was
  // open. A finished idea reopened (or a finish the poll effect re-reads after
  // the studio remounts) must not set the session again: that restarted the
  // poll and refreshed the page forever.
  const checkWriting = useCallback(async () => {
    try {
      const st = await studioApi.status(id);
      setSession((prev) =>
        st.script_state === "generating" || prev?.script_state === "generating" ? st : prev,
      );
      return st.script_state === "generating";
    } catch {
      return false;
    }
  }, [id]);

  useEffect(() => {
    const raw = new URLSearchParams(window.location.search).get("tab") ?? "";
    const want = TAB_ALIAS[raw] ?? raw;
    if (["idea", "script", "facts", "record", "publish"].includes(want)) setTab(want as TabId);
    void load();
    // Opening the idea marks it read. A failure here never blocks the page.
    researchApi.markSeen(id).catch(() => {});
  }, [id, load]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | null = null;
    let live = true;
    const tick = async () => {
      const busy = await checkWriting();
      if (live && busy) timer = setTimeout(() => void tick(), 4000);
    };
    void tick();
    return () => {
      live = false;
      if (timer) clearTimeout(timer);
    };
  }, [checkWriting, studioKey]);

  const go = useCallback((next: string) => {
    setTab(next as TabId);
    setEditing(false);
    const url = new URL(window.location.href);
    url.searchParams.set("tab", next);
    window.history.replaceState(null, "", url);
  }, []);

  // A save returns the updated idea; show it at once, then re-read for the
  // server-computed parts (readiness, recommendation).
  const saved = useCallback(
    (next: VideoIdea) => {
      setIdea((prev) => ({ ...(prev ?? next), ...next }));
      void load();
    },
    [load],
  );

  const hasScript = (idea?.script?.narrative?.length ?? 0) > 0;
  const next = idea ? nextStep(idea, Boolean(session)) : null;

  return (
    <div className="flex w-full flex-col gap-10">
      <nav className="flex flex-wrap items-center gap-x-4 gap-y-2 font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted" aria-label="Breadcrumb">
        <Link href="/ideas" className="inline-flex min-h-[2.75rem] items-center hover:text-text">
          ← Ideas
        </Link>
        {idea ? (
          <Link
            href={`/director/${idea.id}`}
            className="ml-auto inline-flex min-h-[2.75rem] items-center hover:text-text"
          >
            Open Director
          </Link>
        ) : null}
        {idea?.channel_id ? (
          <Link href={`/channels/${idea.channel_id}`} className="inline-flex min-h-[2.75rem] items-center hover:text-text">
            Open channel
          </Link>
        ) : null}
      </nav>

      {error ? (
        <Notice tone="warn">
          {error}{" "}
          <button type="button" className="underline" onClick={() => void load()}>
            Retry
          </button>
        </Notice>
      ) : !idea || !next ? (
        <div className="flex flex-col gap-3" role="status" aria-busy="true" aria-label="Loading idea">
          <Skeleton className="h-10" />
          <Skeleton className="h-64" />
        </div>
      ) : (
        <>
          <header className="flex flex-col gap-6 animate-entry">
            <div className="flex flex-wrap items-center gap-2">
              <Status kind={STATE_KIND[idea.status] ?? "queued"}>{words(idea.status)}</Status>
              {idea.tier_label ? (
                <Status kind={TIER_KIND[idea.tier ?? ""] ?? "preview"}>{idea.tier_label}</Status>
              ) : null}
              {session ? <Status kind="running">Writing script</Status> : null}
              <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                Version {idea.current_version}
              </span>
            </div>
            <div className="flex flex-wrap items-end justify-between gap-x-10 gap-y-6">
              <h1 className="app-h1 max-w-[20ch] break-words">{idea.title}</h1>
              <div className="flex max-w-[18rem] flex-col items-start gap-2">
                <span className="folio">Next</span>
                <Button size="lg" onClick={() => go(next.step)}>
                  {next.label}
                </Button>
                <span className="text-[0.8125rem] leading-[1.5] text-muted">{next.hint}</span>
              </div>
            </div>
          </header>

          <JourneyRail steps={journey(idea)} active={tab} onGo={go} />

          {session ? (
            <WritingNow
              status={session}
              onFinished={() => {
                // Clear the live banner without remounting ScriptStudio. A studio
                // key bump restarted the status poll and re-animated the page.
                setSession(null);
                void load();
              }}
            />
          ) : null}

          {tab === "idea" ? (
            <div className="flex flex-col gap-12">
              <Brief idea={idea} onGo={go} />
              <Decision idea={idea} onSaved={saved} />
              <ResearchMore channelId={idea.channel_id ?? null} />
            </div>
          ) : null}

          {tab === "script" ? (
            <div className="flex flex-col gap-12">
              {editing && hasScript ? (
                <ScriptEditor idea={idea} onSaved={saved} onCancel={() => setEditing(false)} />
              ) : hasScript ? (
                <ScriptReading idea={idea} onEdit={() => setEditing(true)} />
              ) : session ? null : (
                <Unavailable>
                  There is no script yet. “Complete script” below writes the outline, the spoken narration and the
                  production package on your computer, and you can watch it arrive here.
                </Unavailable>
              )}
              <Block index="With the Brain" title={hasScript ? "Improve it" : "Write it"}>
                <IdeaActions idea={idea} onScript={() => setStudioKey((k) => k + 1)} />
                {/* Stable key: a new version reloads the script above, not the
                    studio's last result. */}
                <ScriptStudio key={`studio:${idea.id}:${studioKey}`} ideaId={idea.id} onChanged={() => void load()} />
              </Block>
            </div>
          ) : null}

          {tab === "facts" ? (
            /* Claim-level fact check of the current version; a correction
               stores a new version, so the script reloads. */
            <ClaimReview
              key={`claims:${idea.id}:${idea.current_version}`}
              ideaId={idea.id}
              onChanged={() => void load()}
            />
          ) : null}

          {tab === "record" ? <RecordStep key={`rec:${idea.id}:${idea.production_status}`} idea={idea} onSaved={saved} /> : null}
          {tab === "publish" ? <PublishStep key={`pub:${idea.id}`} idea={idea} onSaved={saved} /> : null}
        </>
      )}
    </div>
  );
}
