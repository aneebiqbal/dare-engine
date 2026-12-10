"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { api, type VideoIdea, type VideoScript } from "@/lib/api";
import { Button, Input, Select, Status, Textarea, useToast, type StatusKind } from "@/components/ui";
import { Block, Go, Ledger, LedgerRow, Split, Unavailable } from "@/components/dash/kit";
import { DossierPreview, PRODUCTION_NEXT, REJECTION_REASONS } from "@/components/create";
import { ReactionBar, useIdeaReaction } from "./idea-parts";

/**
 * An idea is a journey, not a form: Idea → Script → Fact check → Record →
 * Publish. These are the pieces of that journey. Every write goes through the
 * routes the old editor used (`PATCH /ideas/{id}` and friends); nothing here
 * invents state.
 */

export type StepId = "idea" | "script" | "facts" | "record" | "publish";
export type Step = { id: StepId; label: string; done: boolean; note: string };

const RECORDED = new Set(["recorded", "editing", "review_required", "changes_requested", "ready_to_publish", "published", "learning"]);
const PUBLISHED = new Set(["published", "learning"]);
const words = (s: string | null | undefined) => (s ?? "").replace(/_/g, " ").trim();

export function journey(idea: VideoIdea): Step[] {
  const beats = idea.script?.narrative?.length ?? 0;
  const blocking = idea.blocking_claims?.length ?? 0;
  const approved = idea.status === "approved";
  const stage = idea.production_status || "idea";
  return [
    { id: "idea", label: "Idea", done: approved || beats > 0, note: words(idea.status) },
    { id: "script", label: "Script", done: beats > 0, note: beats ? `${beats} beats` : "not written" },
    {
      id: "facts",
      label: "Fact check",
      done: beats > 0 && blocking === 0 && (approved || (idea.claims?.length ?? 0) > 0),
      note: blocking ? `${blocking} to fix` : beats ? `${idea.claims?.length ?? 0} claims` : "after the script",
    },
    { id: "record", label: "Record", done: RECORDED.has(stage), note: approved ? words(stage) : "after approval" },
    { id: "publish", label: "Publish", done: PUBLISHED.has(stage), note: PUBLISHED.has(stage) ? "published" : "not yet" },
  ];
}

/** The one thing worth doing next on this idea, from its real state. */
export function nextStep(idea: VideoIdea, writing: boolean): { step: StepId; label: string; hint: string } {
  const beats = idea.script?.narrative?.length ?? 0;
  const blocking = idea.blocking_claims?.length ?? 0;
  const stage = idea.production_status || "idea";
  if (idea.status === "rejected" || idea.status === "archived")
    return { step: "idea", label: "Review the decision", hint: `This idea is ${idea.status}. You can restore it.` };
  if (writing) return { step: "script", label: "Watch it write", hint: "The script is being written on your computer." };
  if (!beats) return { step: "script", label: "Write the script", hint: "There is no script yet." };
  if (blocking) return { step: "facts", label: `Fix ${blocking} claim${blocking === 1 ? "" : "s"}`, hint: "Unsupported claims block approval." };
  if (idea.status !== "approved") return { step: "idea", label: "Decide on this idea", hint: "The script is ready. Approve it or pass." };
  if (PUBLISHED.has(stage)) return { step: "publish", label: "See what was published", hint: "This one is out." };
  if (RECORDED.has(stage)) return { step: "publish", label: "Prepare publishing", hint: "Recorded. Titles and descriptions are next." };
  return { step: "record", label: "Get ready to record", hint: "Approved. Prep, teleprompter and checklist." };
}

/** The journey as navigation: five numbered steps with their real state. */
export function JourneyRail({ steps, active, onGo }: { steps: Step[]; active: StepId; onGo: (id: StepId) => void }) {
  const current = steps.find((s) => !s.done)?.id;
  return (
    <nav aria-label="Idea journey">
      <ol className="grid grid-cols-5 border-y-[1.5px] border-text">
        {steps.map((s, i) => {
          const on = s.id === active;
          return (
            <li key={s.id} className={i > 0 ? "border-l border-border" : ""}>
              <button
                type="button"
                aria-current={on ? "step" : undefined}
                onClick={() => onGo(s.id)}
                className={`flex h-full min-h-[4.5rem] w-full flex-col items-start justify-between gap-2 px-2 py-3 text-left transition-colors duration-1 ease-out sm:px-4 ${
                  on ? "bg-text text-bg" : "text-text hover:bg-surface-2"
                }`}
              >
                <span className="flex w-full items-center justify-between gap-2">
                  <span className={`font-mono text-[0.72rem] tracking-[0.14em] ${on ? "text-bg/70" : "text-muted"}`}>
                    {String(i + 1).padStart(2, "0")}
                  </span>
                  <span
                    aria-hidden
                    className={`h-2 w-2 shrink-0 rounded-full ${
                      s.done
                        ? "bg-success"
                        : s.id === current
                          ? "bg-hi ring-1 ring-text"
                          : `border border-dashed ${on ? "border-bg/60" : "border-muted"}`
                    }`}
                  />
                </span>
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className="truncate text-[0.8125rem] font-medium sm:text-[0.9375rem]">
                    <span className="sm:hidden">{s.label === "Fact check" ? "Facts" : s.label}</span>
                    <span className="hidden sm:inline">{s.label}</span>
                  </span>
                  <span className={`hidden truncate text-[0.72rem] capitalize sm:block ${on ? "text-bg/70" : "text-muted"}`}>
                    {s.note}
                    <span className="sr-only">{s.done ? " — done" : s.id === current ? " — next" : ""}</span>
                  </span>
                </span>
              </button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

type Saver = (fields: Record<string, unknown>, done?: string) => Promise<boolean>;

/** `PATCH /ideas/{id}` with a toast; returns whether it saved. */
export function useIdeaSave(id: string, onSaved: (idea: VideoIdea) => void): { save: Saver; busy: boolean } {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const save: Saver = async (fields, done = "Saved") => {
    setBusy(true);
    try {
      onSaved(await api.updateIdea(id, fields));
      toast(done, "success");
      return true;
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not save", "danger");
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { save, busy };
}

/* ---------------------------------------------------------------- decision */

/** Approve, pass (with the reason the next round learns from) or archive. */
export function Decision({ idea, onSaved }: { idea: VideoIdea; onSaved: (idea: VideoIdea) => void }) {
  const toast = useToast();
  const { save, busy } = useIdeaSave(idea.id, onSaved);
  const { reaction, busy: reactBusy, react: onReact } = useIdeaReaction(idea.id);
  const [reason, setReason] = useState("");
  const [claimFree, setClaimFree] = useState("");
  const [passing, setPassing] = useState(false);
  const blocking = idea.blocking_claims?.length ?? 0;
  const closed = idea.status === "rejected" || idea.status === "archived";

  async function pass() {
    if (!reason) return;
    setPassing(true);
    try {
      onSaved((await api.rejectIdea(idea.id, reason)).idea);
      toast("Noted. The next round learns from this.", "success");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not record that", "danger");
    } finally {
      setPassing(false);
    }
  }

  return (
    <Block
      index="Your call"
      title={idea.status === "approved" ? "Approved for production" : closed ? `This idea is ${idea.status}` : "Is this one worth filming?"}
    >
      {closed ? (
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-[0.9375rem] text-muted">Changed your mind? It goes back to your open ideas.</p>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => void save({ status: "candidate" }, "Restored")}>
            Restore idea
          </Button>
        </div>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-3 border-b border-border pb-5">
            <span className="folio">Your reaction</span>
            <ReactionBar reaction={reaction} busy={reactBusy} onReact={onReact} compact />
            <p className="text-[0.8125rem] text-muted">
              A reaction is an evaluation; it never approves the idea.
            </p>
          </div>
          <div className="grid gap-x-12 gap-y-8 md:grid-cols-2">
          <div className="flex flex-col items-start gap-3">
            <span className="folio">Yes</span>
            {idea.status === "approved" ? (
              <p className="text-[0.9375rem] leading-[1.55] text-muted">
                It is in production. Recording prep is the next step.
              </p>
            ) : (
              <>
                <Button
                  size="lg"
                  disabled={busy || blocking > 0}
                  onClick={() => void save({ status: "approved" }, "Approved for production")}
                >
                  Approve for production
                </Button>
                {blocking > 0 ? (
                  <p className="text-[0.8125rem] leading-[1.5] text-danger">
                    {blocking} claim{blocking === 1 ? "" : "s"} must be fixed in Fact check first.
                  </p>
                ) : null}
                {(idea.claims?.length ?? 0) === 0 ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <Select aria-label="Claim-free format" value={claimFree} onChange={(e) => setClaimFree(e.target.value)}>
                      <option value="">No factual claims? Say why…</option>
                      <option value="personal_story">Personal story</option>
                      <option value="comedy_sketch">Comedy sketch</option>
                      <option value="opinion">Opinion piece</option>
                      <option value="creative_demo">Creative demonstration</option>
                      <option value="other">Other</option>
                    </Select>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={busy || !claimFree}
                      onClick={() => void save({ claim_free_reason: claimFree, status: "approved" }, "Approved as claim-free")}
                    >
                      Approve as claim-free
                    </Button>
                  </div>
                ) : null}
              </>
            )}
          </div>
          <div className="flex flex-col items-start gap-3">
            <span className="folio">No</span>
            <Select aria-label="Why not" value={reason} onChange={(e) => setReason(e.target.value)}>
              <option value="">Why is it not for you?</option>
              {Object.entries(REJECTION_REASONS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="danger" disabled={passing || !reason} onClick={() => void pass()}>
                Not interested
              </Button>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => void save({ status: "archived" }, "Archived")}>
                Archive for later
              </Button>
            </div>
          </div>
          </div>
        </>
      )}
    </Block>
  );
}

/* ------------------------------------------------------------- script edit */

/** Edit the hook and each beat by hand; saving stores a new version. */
export function ScriptEditor({
  idea,
  onSaved,
  onCancel,
}: {
  idea: VideoIdea;
  onSaved: (idea: VideoIdea) => void;
  onCancel: () => void;
}) {
  const [draft, setDraft] = useState<VideoScript | null>(idea.script);
  const { save, busy } = useIdeaSave(idea.id, onSaved);
  if (!draft) return null;
  const setBeat = (i: number, field: "narration" | "visual", value: string) =>
    setDraft({ ...draft, narrative: draft.narrative.map((b, n) => (n === i ? { ...b, [field]: value } : b)) });
  return (
    <Block
      index="Editing by hand"
      title="Your words, your version"
      aside={
        <>
          <Button size="sm" variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
          <Button
            size="sm"
            disabled={busy}
            onClick={() =>
              void save({ script: draft, title: idea.title, hook: draft.hook }, "Saved as a new version").then(
                (ok) => ok && onCancel(),
              )
            }
          >
            Save new version
          </Button>
        </>
      }
    >
      <label className="flex flex-col gap-2">
        <span className="folio">Hook</span>
        <Textarea value={draft.hook ?? ""} onChange={(e) => setDraft({ ...draft, hook: e.target.value })} />
      </label>
      <ol className="flex flex-col divide-y divide-border border-y border-border">
        {draft.narrative.map((b, i) => (
          <li key={i} className="grid gap-x-8 gap-y-3 py-5 sm:grid-cols-[7rem_minmax(0,1fr)]">
            <div className="flex items-baseline gap-3 sm:flex-col sm:gap-1">
              <span className="font-mono text-[0.72rem] tracking-[0.14em] text-muted">{String(i + 1).padStart(2, "0")}</span>
              <span className="text-[0.8125rem] font-medium">{b.beat}</span>
            </div>
            <div className="flex min-w-0 flex-col gap-2">
              <Textarea aria-label={`Narration, ${b.beat}`} value={b.narration} onChange={(e) => setBeat(i, "narration", e.target.value)} />
              <Input aria-label={`What to show, ${b.beat}`} value={b.visual} onChange={(e) => setBeat(i, "visual", e.target.value)} />
            </div>
          </li>
        ))}
      </ol>
    </Block>
  );
}

/* ------------------------------------------------------------------ record */

const STAGES = ["approved", "ready_to_record", "recorded", "editing", "review_required", "ready_to_publish", "published"];

function StageLine({ stage }: { stage: string }) {
  const at = STAGES.indexOf(stage);
  return (
    <ol className="flex flex-wrap gap-x-5 gap-y-2" aria-label="Production stage">
      {STAGES.map((s, i) => (
        <li key={s} className="flex items-center gap-2 text-[0.8125rem]">
          <span
            aria-hidden
            className={`h-2 w-2 rounded-full ${
              at >= 0 && i < at ? "bg-success" : i === at ? "bg-hi ring-1 ring-text" : "border border-dashed border-muted"
            }`}
          />
          <span className={`capitalize ${i === at ? "font-medium text-text" : "text-muted"}`}>
            {words(s)}
            <span className="sr-only">{at >= 0 && i < at ? " — done" : i === at ? " — current" : ""}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}

export function RecordStep({ idea, onSaved }: { idea: VideoIdea; onSaved: (idea: VideoIdea) => void }) {
  const { save, busy } = useIdeaSave(idea.id, onSaved);
  const [notes, setNotes] = useState(idea.production_notes ?? "");
  const [recording, setRecording] = useState(idea.recording_id ?? "");
  const [item, setItem] = useState("");
  const [dossier, setDossier] = useState<Record<string, unknown> | null>(null);
  const [dossierOpen, setDossierOpen] = useState(false);
  const [dossierError, setDossierError] = useState<string | null>(null);
  const stage = idea.production_status || "idea";
  const beats = idea.script?.narrative?.length ?? 0;
  const checklist = Object.entries(idea.checklist || {});
  const moves = (PRODUCTION_NEXT[stage] || []).filter((s) => s !== "archived");

  if (idea.status !== "approved") {
    return (
      <Unavailable>
        Recording starts once the idea is approved. Finish the script, clear the fact check, then approve it in the
        Idea step.
      </Unavailable>
    );
  }

  async function toggleDossier() {
    setDossierOpen((v) => !v);
    if (dossier || dossierOpen) return;
    try {
      setDossier(await api.dossier(idea.id));
    } catch (e) {
      setDossierError(e instanceof Error ? e.message : "Could not load the dossier");
    }
  }

  return (
    <Split
      main={
        <>
          <Block rule={false} index="Where it is" title={<span className="capitalize">{words(stage)}</span>}>
            <StageLine stage={stage} />
            {moves.length ? (
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[0.8125rem] text-muted">Move it to</span>
                {moves.map((next, i) => (
                  <Button
                    key={next}
                    size="sm"
                    variant={i === 0 ? "secondary" : "ghost"}
                    disabled={busy}
                    onClick={() =>
                      void save(
                        // The recording travels with the move, so later steps find it saved.
                        next === "recorded" && recording ? { production_status: next, recording_id: recording } : { production_status: next },
                        `Moved to ${words(next)}`,
                      )
                    }
                  >
                    <span className="capitalize">{words(next)}</span>
                  </Button>
                ))}
              </div>
            ) : null}
            {stage === "ready_to_record" ? (
              <label className="flex max-w-md flex-col gap-2">
                <span className="folio">Recording id</span>
                <Input
                  placeholder="Paste it after you record"
                  value={recording}
                  onChange={(e) => setRecording(e.target.value)}
                  onBlur={() => recording !== (idea.recording_id ?? "") && void save({ recording_id: recording || null })}
                />
              </label>
            ) : null}
          </Block>

          <Block index="On the day" title="Notes and checklist">
            <Textarea
              aria-label="Production notes"
              value={notes}
              placeholder="Shots, guests, locations, deadlines"
              onChange={(e) => setNotes(e.target.value)}
              onBlur={() => notes !== (idea.production_notes ?? "") && void save({ production_notes: notes })}
            />
            {checklist.length ? (
              <ul className="flex flex-col divide-y divide-border border-y border-border">
                {checklist.map(([name, done]) => (
                  <li key={name}>
                    <label className="flex min-h-[2.75rem] cursor-pointer items-center gap-3 py-2 text-[0.9375rem]">
                      <input
                        type="checkbox"
                        className="h-4 w-4 accent-[var(--text)]"
                        checked={Boolean(done)}
                        disabled={busy}
                        onChange={() => void save({ checklist: { ...idea.checklist, [name]: !done } })}
                      />
                      <span className={done ? "text-muted line-through" : ""}>{name}</span>
                    </label>
                  </li>
                ))}
              </ul>
            ) : null}
            <form
              className="flex flex-wrap gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                const name = item.trim();
                if (!name) return;
                void save({ checklist: { ...idea.checklist, [name]: false } }).then((ok) => ok && setItem(""));
              }}
            >
              <Input
                aria-label="New checklist item"
                className="max-w-xs"
                placeholder="Add something to remember"
                value={item}
                onChange={(e) => setItem(e.target.value)}
              />
              <Button size="sm" variant="ghost" type="submit" disabled={busy || !item.trim()}>
                Add
              </Button>
            </form>
          </Block>
        </>
      }
      side={
        <>
          <Block index="Read it to camera" title="Teleprompter">
            {beats ? (
              <>
                <p className="text-[0.8125rem] leading-[1.5] text-muted">
                  {beats} scenes, one at a time, with what to show and do beside each line.
                </p>
                <div>
                  <Go href={`/production/teleprompter/${idea.id}`} variant="primary" size="lg">
                    Open teleprompter
                  </Go>
                </div>
              </>
            ) : (
              <Unavailable>There is no script to read yet.</Unavailable>
            )}
          </Block>
          <Block index="Take it with you" title="Production PDF">
            <p className="text-[0.8125rem] leading-[1.5] text-muted">
              The script, shot list, preparation, packaging and fact-check status for this version. Marked as a draft
              until its claims are resolved.
            </p>
            <div className="flex flex-wrap gap-2">
              <a
                href={api.pdfUrl(idea.id)}
                download
                className="inline-flex min-h-[2.75rem] items-center rounded-full border-[1.5px] border-text bg-text px-3.5 text-[0.8125rem] font-[560] text-bg transition-shadow duration-1 ease-out hover:shadow-[0_0_0_4px_var(--hi)]"
              >
                Download PDF
              </a>
              <Button size="sm" variant="ghost" onClick={() => void toggleDossier()}>
                {dossierOpen ? "Hide preview" : "Preview"}
              </Button>
            </div>
            {dossierError ? <p className="text-[0.8125rem] text-danger">{dossierError}</p> : null}
            {dossierOpen && dossier ? <DossierPreview dossier={dossier} /> : null}
          </Block>
        </>
      }
    />
  );
}

/* ----------------------------------------------------------------- publish */

const PLATFORMS: [string, string][] = [
  ["youtube_long", "YouTube"],
  ["youtube_shorts", "YouTube Shorts"],
  ["tiktok", "TikTok"],
  ["instagram_reels", "Instagram Reels"],
];

/** The six honest states of a short-form cut, derived from stored records. */
function shortState(idea: VideoIdea): { label: string; kind: StatusKind } {
  const stage = idea.production_status || "idea";
  if (stage === "published" || stage === "learning") return { label: "Published", kind: "done" };
  if (stage === "ready_to_publish") return { label: "Rendered", kind: "success" };
  if (stage === "editing" || stage === "review_required" || stage === "changes_requested") {
    return { label: "Rendering", kind: "running" };
  }
  if (stage === "recorded") return { label: "Footage available", kind: "accent" };
  if (stage === "ready_to_record" || stage === "approved") return { label: "Ready to record", kind: "live" };
  return { label: "Planned", kind: "planned" };
}

/**
 * The planned short-form cuts of a long-form script, each on its own card.
 * A brief is a script, not a rendered video: the state says how far the real
 * production has actually got, so a planned brief is never shown as a clip.
 */
export function ShortsBriefs({ idea }: { idea: VideoIdea }) {
  const briefs = idea.script?.shorts ?? [];
  if (!briefs.length) {
    return <Unavailable>No short-form briefs are stored for this script yet.</Unavailable>;
  }
  const state = shortState(idea);
  return (
    <div className="flex flex-col gap-4">
      <p className="max-w-[62ch] text-[0.8125rem] leading-[1.5] text-muted">
        Planned cuts of the long-form script. Each is a script, not a rendered
        video — the state is the real production state, never a promise.
      </p>
      <ol className="flex flex-col gap-3">
        {briefs.map((b, i) => (
          <li
            key={i}
            className="flex flex-col gap-2 rounded-2xl border border-border bg-surface-2 p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="folio">
                {String(i + 1).padStart(2, "0")} · {b.title || b.hook}
              </span>
              <Status kind={state.kind}>{state.label}</Status>
            </div>
            <p className="text-[0.9375rem] leading-[1.55]">{b.script || b.hook}</p>
            {b.from_beat ? (
              <p className="text-[0.8125rem] text-muted">
                From beat {b.from_beat}
                {b.source ? ` · ${b.source}` : ""}
              </p>
            ) : null}
          </li>
        ))}
      </ol>
    </div>
  );
}

export function PublishStep({ idea, onSaved }: { idea: VideoIdea; onSaved: (idea: VideoIdea) => void }) {
  const toast = useToast();
  const { save, busy } = useIdeaSave(idea.id, onSaved);
  const [pack, setPack] = useState<Record<string, unknown> | null>(null);
  const [packError, setPackError] = useState<string | null>(null);
  const [platform, setPlatform] = useState(PLATFORMS[0][0]);
  const [drafts, setDrafts] = useState(idea.platform_drafts ?? {});
  const [url, setUrl] = useState("");
  const [recording, setRecording] = useState(false);

  useEffect(() => {
    let live = true;
    api
      .publishing(idea.id)
      .then((p) => live && setPack(p))
      .catch((e) => live && setPackError(e instanceof Error ? e.message : "Could not load the publishing package"));
    return () => {
      live = false;
    };
  }, [idea.id, idea.current_version]);

  const draft = drafts[platform] ?? {};
  const edit = (field: "title" | "description", value: string) =>
    setDrafts({ ...drafts, [platform]: { ...draft, [field]: value } });
  const dirty = JSON.stringify(drafts) !== JSON.stringify(idea.platform_drafts ?? {});
  const fact = (pack?.fact_status ?? {}) as Record<string, unknown>;
  const line = (label: string, value: unknown): ReactNode =>
    value ? (
      <div className="flex flex-col gap-1.5">
        <dt className="folio">{label}</dt>
        <dd className="text-[0.9375rem] leading-[1.55]">{String(value)}</dd>
      </div>
    ) : null;

  async function record() {
    setRecording(true);
    try {
      setPack(await api.recordPublication(idea.id, { platform, url: url || undefined }));
      setUrl("");
      toast("Publication recorded", "success");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not record the publication", "danger");
    } finally {
      setRecording(false);
    }
  }

  return (
    <Split
      main={
        <>
          <Block index="Short-form" title="Shorts briefs">
            <ShortsBriefs idea={idea} />
          </Block>

          <Block rule={false} index="Per platform" title="Titles and descriptions">
            <div role="tablist" aria-label="Platform" className="flex flex-wrap gap-1 self-start rounded-[28px] bg-surface-2 p-1 ring-1 ring-border">
              {PLATFORMS.map(([id, label]) => {
                const filled = Boolean(drafts[id]?.title || drafts[id]?.description);
                return (
                  <button
                    key={id}
                    role="tab"
                    type="button"
                    aria-selected={platform === id}
                    onClick={() => setPlatform(id)}
                    className={`flex min-h-[2.75rem] items-center gap-2 rounded-full px-4 text-sm transition-colors duration-1 ease-out ${
                      platform === id ? "bg-surface text-text ring-1 ring-border" : "text-muted hover:text-text"
                    }`}
                  >
                    {label}
                    {filled ? <span aria-label="drafted" className="h-1.5 w-1.5 rounded-full bg-success" /> : null}
                  </button>
                );
              })}
            </div>
            <label className="flex flex-col gap-2">
              <span className="folio">Title</span>
              <Input value={draft.title ?? ""} placeholder={String(pack?.title ?? idea.title)} onChange={(e) => edit("title", e.target.value)} />
            </label>
            <label className="flex flex-col gap-2">
              <span className="folio">Description</span>
              <Textarea
                rows={5}
                value={draft.description ?? ""}
                placeholder={String(pack?.description ?? "What the video delivers, in two sentences")}
                onChange={(e) => edit("description", e.target.value)}
              />
            </label>
            <div className="flex flex-wrap items-center gap-3">
              <Button size="sm" variant="secondary" disabled={busy || !dirty} onClick={() => void save({ platform_drafts: drafts }, "Drafts saved")}>
                Save drafts
              </Button>
              {dirty ? <span className="text-[0.8125rem] text-muted">Unsaved changes</span> : null}
            </div>
          </Block>

          <Block index="After it is live" title="Record where it went">
            <p className="max-w-[62ch] text-[0.8125rem] leading-[1.5] text-muted">
              Clipdesk never publishes for you. Paste the link once the video is up so the idea is closed honestly.
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <Input className="max-w-sm" aria-label="Published URL" placeholder="https://…" value={url} onChange={(e) => setUrl(e.target.value)} />
              <Button size="sm" variant="ghost" disabled={recording} onClick={() => void record()}>
                Record on {PLATFORMS.find(([id]) => id === platform)?.[1]}
              </Button>
            </div>
            {Array.isArray(pack?.publications) && pack.publications.length ? (
              <Ledger label="Publications">
                {(pack.publications as Record<string, unknown>[]).map((p, i) => (
                  <LedgerRow
                    key={i}
                    title={<span className="capitalize">{words(String(p.platform ?? "published"))}</span>}
                    detail={p.url ? String(p.url) : "No link recorded"}
                    meta={p.published_at ? String(p.published_at).slice(0, 10) : null}
                  />
                ))}
              </Ledger>
            ) : null}
          </Block>
        </>
      }
      side={
        <Block
          index="The Brain's package"
          title="Suggested packaging"
          aside={pack ? <Status kind={pack.ready ? "done" : "planned"}>{pack.ready ? "Ready" : "Not ready"}</Status> : null}
        >
          {packError ? (
            <Unavailable>{packError}</Unavailable>
          ) : !pack ? (
            <p className="text-[0.8125rem] text-muted" role="status">
              Loading the package…
            </p>
          ) : (
            <dl className="flex flex-col gap-5">
              {line("Title", pack.title)}
              {line("Description", pack.description)}
              {line("Thumbnail", pack.thumbnail_concept)}
              {line("Format", pack.format ? words(String(pack.format)) : null)}
              {fact.outcome_pending ? (
                <p className="text-[0.8125rem] leading-[1.5] text-danger">
                  Outcome pending: record the real result before you publish.
                </p>
              ) : null}
              {!pack.title && !pack.description && !pack.thumbnail_concept ? (
                <Unavailable>Nothing suggested yet. The package is written with the complete script.</Unavailable>
              ) : null}
            </dl>
          )}
          <p className="text-[0.8125rem] leading-[1.5] text-muted">
            These are suggestions, not predictions. Nothing here promises views.{" "}
            <Link href={`/research/ideas/${idea.id}?tab=script`} className="underline underline-offset-4">
              Rewrite them in Script
            </Link>
          </p>
        </Block>
      }
    />
  );
}
