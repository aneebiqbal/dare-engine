"use client";

import { useEffect, useId, useState } from "react";
import { channelApi, errorText } from "@/lib/channel-api";
import { useToast } from "./ui";

/** A research run that is executing or waiting to execute. */
export const LIVE_RUN = new Set(["running", "waiting", "queued", "pending", "waiting_for_worker"]);
/** Stopped before finishing: the resume route continues it from its last checkpoint. */
const RESUMABLE = new Set(["paused", "failed", "interrupted", "cancelled", "budget_exhausted"]);
const FINISHED = new Set(["done", "partially_completed", "completed"]);

const BTN =
  "inline-flex items-center rounded px-2 py-1 text-xs font-medium transition hover:bg-surface-2 disabled:pointer-events-none disabled:opacity-40";
const ICON_BTN =
  "inline-flex h-8 w-8 items-center justify-center rounded-full text-muted ring-1 ring-border transition hover:bg-surface-2 hover:text-text disabled:pointer-events-none disabled:opacity-40";

function Glyph({ d, fill = false }: { d: string; fill?: boolean }) {
  return (
    <svg viewBox="0 0 24 24" width={14} height={14} fill={fill ? "currentColor" : "none"} stroke={fill ? "none" : "currentColor"} strokeWidth={1.5} aria-hidden>
      <path d={d} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

type Pending = "pause" | "resume" | "cancel" | "again" | null;

/**
 * Keep the last non-null id of something that blinks between polls — a
 * research run's current model call is null for the 7-8 s between two calls,
 * which used to unmount the "Watch the AI write" panel every few polls.
 * `key` is the stable owner (the run id); the id survives up to `holdMs`.
 */
const sticky = new Map<string, { id: string; at: number }>();
export function useStickyId(key: string, id: string | null | undefined, holdMs = 120_000): string | null {
  const now = Date.now();
  if (id) {
    sticky.set(key, { id, at: now });
    return id;
  }
  const kept = sticky.get(key);
  if (kept && now - kept.at < holdMs) return kept.id;
  return null;
}

/** Open/closed state that survives a remount (keyed by the run, not the job). */
const openState = new Map<string, boolean>();
export function useStickyOpen(key: string, initial = false): [boolean, (v: boolean | ((o: boolean) => boolean)) => void] {
  const [open, setOpenState] = useState<boolean>(() => openState.get(key) ?? initial);
  const setOpen = (v: boolean | ((o: boolean) => boolean)) =>
    setOpenState((prev) => {
      const next = typeof v === "function" ? v(prev) : v;
      openState.set(key, next);
      return next;
    });
  return [open, setOpen];
}

/**
 * Pause / Resume / Cancel / Retry / Guide for one research run, each wired
 * to its real route (`/me/research-runs/{id}/…`). "Research again" appears on
 * a finished run only when the caller passes `onAgain` (a new batch pass for
 * the run's interest). A requested change shows until the next status the
 * caller passes in.
 */
export function RunControls({
  runId,
  status,
  label,
  onChanged,
  onAgain,
  pauseRequested = false,
  appearance = "text",
}: {
  runId: string;
  status: string;
  /** Server-side `pause_requested`: survives a refresh (Execution Center passes it). */
  pauseRequested?: boolean;
  /** For screen readers: what the buttons act on. */
  label?: string;
  onChanged?: () => void;
  onAgain?: () => Promise<void>;
  /** `icons` is the overview's pause / cancel pair. The routes are the same. */
  appearance?: "text" | "icons";
}) {
  const toast = useToast();
  const inputId = useId();
  const [pending, setPending] = useState<Pending>(null);
  const [requested, setRequested] = useState<string | null>(null);
  const [guideOpen, setGuideOpen] = useState(false);
  const [guide, setGuide] = useState("");
  const [sending, setSending] = useState(false);

  // A new status from the server ends a "requested" note.
  useEffect(() => setRequested(null), [status]);

  const live = LIVE_RUN.has(status);
  const paused = status === "paused";
  const resumable = RESUMABLE.has(status);
  const finished = FINISHED.has(status);
  const sr = label ? <span className="sr-only"> {label}</span> : null;

  async function act(kind: Exclude<Pending, null>) {
    setPending(kind);
    try {
      if (kind === "pause") {
        const r = await channelApi.pauseRun(runId);
        if (r.ok === false) toast(`Cannot pause — it is ${r.status.replace(/_/g, " ")}`);
        else if (r.status === "paused") {
          // It was waiting for the computer: paused at once (D4).
          toast("Paused. Resume continues from the last checkpoint.", "success");
        } else {
          setRequested("Pause requested — the current stage finishes first");
          toast("Pausing at the next checkpoint");
        }
      } else if (kind === "cancel") {
        const r = await channelApi.cancelRun(runId);
        if (r.ok === false) toast(`Nothing to stop — it is ${r.status.replace(/_/g, " ")}`);
        else if (r.status === "cancelled") toast("Cancelled. Anything already finished is kept.");
        else {
          setRequested("Stopping — finished ideas are kept");
          toast("Stopping the run. Anything already finished is kept.");
        }
      } else if (kind === "resume") {
        const r = await channelApi.resumeRun(runId);
        toast(r.duplicate ? "Already running" : paused ? "Resumed from its last checkpoint" : "Retrying from its last checkpoint", "success");
      } else if (kind === "again" && onAgain) {
        await onAgain();
      }
      onChanged?.();
    } catch (e) {
      toast(errorText(e, `Could not ${kind === "again" ? "research again" : kind}`), "danger");
    } finally {
      setPending(null);
    }
  }

  async function sendGuide(event: React.FormEvent) {
    event.preventDefault();
    const text = guide.trim();
    if (!text) return;
    setSending(true);
    try {
      const r = await channelApi.instructRun(runId, text);
      if (r.ok === false) {
        // D10: the run ended before the guidance arrived; not an error.
        toast(`Not added — the run is already ${(r.status ?? "finished").replace(/_/g, " ")}`);
        setGuideOpen(false);
        onChanged?.();
        return;
      }
      toast("Guidance added — applied at the next checkpoint", "success");
      setGuide("");
      setGuideOpen(false);
      onChanged?.();
    } catch (e) {
      toast(errorText(e, "Could not add the guidance"), "danger");
    } finally {
      setSending(false);
    }
  }

  if (!live && !paused && !resumable && !(finished && onAgain)) return null;
  const icons = appearance === "icons";
  const cls = icons ? ICON_BTN : BTN;
  const named = (action: string) => (label ? `${action} ${label}` : action);
  return (
    <div className={icons ? "flex flex-col items-end gap-1.5" : "flex flex-col gap-1.5"}>
      <div className={icons ? "flex items-center gap-1.5" : "flex flex-wrap items-center gap-1"}>
        {live ? (
          <button
            type="button"
            className={icons ? cls : `${cls} text-muted hover:text-text`}
            disabled={!!pending || !!requested || pauseRequested}
            title={pending === "pause" ? "Pausing…" : pauseRequested ? "Pause requested" : "Pause"}
            aria-label={named(pauseRequested ? "Pause requested for" : "Pause")}
            onClick={() => void act("pause")}
          >
            {icons ? (
              <Glyph d="M9 6v12M15 6v12" />
            ) : (
              <>
                {pending === "pause" ? "Pausing…" : pauseRequested ? "Pause requested" : "Pause"}
                {sr}
              </>
            )}
          </button>
        ) : null}
        {resumable ? (
          <button
            type="button"
            className={icons ? `${cls} text-accent` : `${cls} text-accent`}
            disabled={!!pending}
            title={paused ? "Resume" : "Retry failed steps (keeps finished work)"}
            aria-label={named(paused ? "Resume" : "Retry failed steps")}
            onClick={() => void act("resume")}
          >
            {icons ? (
              <Glyph d="M8 5v14l11-7-11-7Z" fill />
            ) : (
              <>
                {pending === "resume"
                  ? "Starting…"
                  : paused
                    ? "Resume"
                    : status === "budget_exhausted"
                      ? "Continue"
                      : "Retry failed steps"}
                {sr}
              </>
            )}
          </button>
        ) : null}
        {live || paused ? (
          // D4: a pending pause never blocks Cancel (it used to, until reload).
          <button
            type="button"
            className={icons ? cls : `${cls} text-muted hover:text-danger`}
            disabled={!!pending || requested?.startsWith("Stopping") === true}
            title={pending === "cancel" ? "Stopping…" : "Cancel"}
            aria-label={named("Cancel")}
            onClick={() => void act("cancel")}
          >
            {icons ? (
              <Glyph d="M8 8h8v8H8z" fill />
            ) : (
              <>
                {pending === "cancel" ? "Stopping…" : "Cancel"}
                {sr}
              </>
            )}
          </button>
        ) : null}
        {live || paused ? (
          <button
            type="button"
            className={icons ? cls : `${cls} text-muted hover:text-text`}
            aria-expanded={guideOpen}
            aria-controls={inputId}
            aria-label={named("Guide")}
            title="Guide"
            onClick={() => setGuideOpen((v) => !v)}
          >
            {icons ? (
              <Glyph d="M12 11.5V17M12 8h.01" />
            ) : (
              <>
                Guide
                {sr}
              </>
            )}
          </button>
        ) : null}
        {finished && onAgain ? (
          <button type="button" className={`${BTN} text-accent`} disabled={!!pending} onClick={() => void act("again")}>
            {pending === "again" ? "Starting…" : "Run new research"}
            {sr}
          </button>
        ) : null}
      </div>
      {requested ? <p className="text-[11px] text-muted" role="status">{requested}</p> : null}
      {guideOpen ? (
        <form id={inputId} onSubmit={sendGuide} className={`flex flex-wrap items-center gap-1.5 ${icons ? "w-56" : ""}`}>
          <label className="sr-only" htmlFor={`${inputId}-text`}>
            Guidance for the next checkpoint
          </label>
          <input
            id={`${inputId}-text`}
            value={guide}
            maxLength={300}
            onChange={(e) => setGuide(e.target.value)}
            placeholder="e.g. focus on recipes under $5"
            className="min-w-0 flex-1 rounded bg-surface-2 px-2 py-1 text-xs text-text ring-surface outline-none"
          />
          <button type="submit" className={`${BTN} text-accent`} disabled={sending || !guide.trim()}>
            {sending ? "Sending…" : "Send"}
          </button>
        </form>
      ) : null}
    </div>
  );
}
