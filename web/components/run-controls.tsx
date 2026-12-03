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

type Pending = "pause" | "resume" | "cancel" | "again" | null;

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
}: {
  runId: string;
  status: string;
  /** For screen readers: what the buttons act on. */
  label?: string;
  onChanged?: () => void;
  onAgain?: () => Promise<void>;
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
        else {
          setRequested("Pause requested — the current stage finishes first");
          toast("Pausing at the next checkpoint");
        }
      } else if (kind === "cancel") {
        const r = await channelApi.cancelRun(runId);
        if (r.ok === false) toast(`Nothing to stop — it is ${r.status.replace(/_/g, " ")}`);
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
      await channelApi.instructRun(runId, text);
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
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex flex-wrap items-center gap-1">
        {live ? (
          <button type="button" className={`${BTN} text-muted hover:text-text`} disabled={!!pending || !!requested} onClick={() => void act("pause")}>
            {pending === "pause" ? "Pausing…" : "Pause"}
            {sr}
          </button>
        ) : null}
        {resumable ? (
          <button type="button" className={`${BTN} text-accent`} disabled={!!pending} onClick={() => void act("resume")}>
            {pending === "resume"
              ? "Starting…"
              : paused
                ? "Resume"
                : status === "budget_exhausted"
                  ? "Continue"
                  : "Retry"}
            {sr}
          </button>
        ) : null}
        {live || paused ? (
          <button type="button" className={`${BTN} text-muted hover:text-danger`} disabled={!!pending || !!requested} onClick={() => void act("cancel")}>
            {pending === "cancel" ? "Stopping…" : "Cancel"}
            {sr}
          </button>
        ) : null}
        {live || paused ? (
          <button
            type="button"
            className={`${BTN} text-muted hover:text-text`}
            aria-expanded={guideOpen}
            aria-controls={inputId}
            onClick={() => setGuideOpen((v) => !v)}
          >
            Guide
            {sr}
          </button>
        ) : null}
        {finished && onAgain ? (
          <button type="button" className={`${BTN} text-accent`} disabled={!!pending} onClick={() => void act("again")}>
            {pending === "again" ? "Starting…" : "Research again"}
            {sr}
          </button>
        ) : null}
      </div>
      {requested ? <p className="text-[11px] text-muted" role="status">{requested}</p> : null}
      {guideOpen ? (
        <form id={inputId} onSubmit={sendGuide} className="flex flex-wrap items-center gap-1.5">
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
