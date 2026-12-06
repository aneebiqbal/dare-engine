"use client";

import { useEffect, useRef, useState } from "react";
import { LiveDot } from "./work";

/** What `/me/jobs/{id}/live` returns: the model's text as it is written. */
export type LiveJob = {
  id: string;
  state: "queued" | "running" | "done" | "failed" | string;
  stage: string | null;
  task: string | null;
  /** False for render/transcription jobs: there is no text to stream. */
  inference?: boolean;
  model: string | null;
  error: string | null;
  age_seconds: number;
  quiet_seconds: number;
  queue_ahead: number | null;
  live: {
    text: string | null;
    chars?: number | null;
    tokens: number | null;
    elapsed_ms: number | null;
    first_token_ms: number | null;
    tokens_per_second: number | null;
    model: string | null;
    phase: "waiting" | "writing" | "done" | string;
  } | null;
};

const TASK_LABEL: Record<string, string> = {
  topic_candidates: "Writing video ideas",
  topic_candidates_legacy: "Writing video ideas (retry)",
  script_write: "Writing the script",
  video_script: "Writing the script outline",
  video_script_part: "Writing the spoken script",
  production_package: "Writing titles, shots and B-roll",
  original_angles: "Writing competing angles",
  evidence_plan: "Checking facts",
  claim_review: "Reviewing claims",
};

const POLL_MS = 1500;

function seconds(ms: number | null | undefined): string | null {
  if (ms == null) return null;
  const s = ms / 1000;
  return s < 60 ? `${s.toFixed(s < 10 ? 1 : 0)}s` : `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`;
}

async function fetchLive(jobId: string, signal: AbortSignal): Promise<LiveJob | null> {
  const res = await fetch(`/api/me/jobs/${encodeURIComponent(jobId)}/live`, {
    cache: "no-store",
    signal,
  });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as LiveJob;
}

/**
 * Streams one inference job's output. JSON answers are shown as written (the
 * model is asked for JSON), so the owner sees the real words as they arrive,
 * how long the model took to start, and the speed.
 */
export function LiveOutput({
  jobId,
  compact = false,
  onFinished,
}: {
  jobId: string;
  compact?: boolean;
  onFinished?: (job: LiveJob) => void;
}) {
  const [job, setJob] = useState<LiveJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const box = useRef<HTMLPreElement | null>(null);
  const finished = useRef(false);

  useEffect(() => {
    finished.current = false;
    const ctrl = new AbortController();
    let timer: ReturnType<typeof setTimeout> | null = null;
    const tick = async () => {
      try {
        const next = await fetchLive(jobId, ctrl.signal);
        if (ctrl.signal.aborted) return;
        if (next === null) {
          setError("This task has ended. Nothing is being written right now — the result appears in the idea or production.");
          return;
        }
        setJob(next);
        setError(null);
        if (next.state === "done" || next.state === "failed") {
          if (!finished.current) {
            finished.current = true;
            onFinished?.(next);
          }
          return;
        }
      } catch (e) {
        if (ctrl.signal.aborted) return;
        setError("Live output is not reaching this page — retrying.");
      }
      timer = setTimeout(tick, POLL_MS);
    };
    void tick();
    return () => {
      ctrl.abort();
      if (timer) clearTimeout(timer);
    };
    // onFinished is a notification; re-subscribing on its identity would restart the stream.
  }, [jobId]); // eslint-disable-line react-hooks/exhaustive-deps

  // Keep the newest words in view while the model writes.
  useEffect(() => {
    const el = box.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [job?.live?.text]);

  if (!job) {
    return (
      <p className="text-xs text-muted" role="status">
        {error ?? "Connecting to the model…"}
      </p>
    );
  }

  if (job.inference === false) return null;
  const live = job.live;
  const text = live?.text ?? "";
  const label = (job.task && TASK_LABEL[job.task]) || "AI task";
  let status: string;
  if (job.state === "queued") {
    status = job.queue_ahead
      ? `Waiting — ${job.queue_ahead} AI task${job.queue_ahead === 1 ? "" : "s"} ahead on your computer`
      : "Waiting for your computer to pick it up";
  } else if (job.state === "failed") {
    status = job.error ?? "Failed";
  } else if (job.state === "done") {
    status = "Finished";
  } else if (!live || live.phase === "waiting") {
    const waited = seconds(live?.elapsed_ms ?? null);
    status = `Model is starting${waited ? ` (${waited})` : ""} — loading or finishing another task`;
  } else {
    status = "Writing";
  }
  const facts = [
    live?.model || job.model,
    live?.tokens ? `${live.tokens} tokens` : null,
    live?.tokens_per_second ? `${live.tokens_per_second} tok/s` : null,
    live?.first_token_ms != null ? `first word after ${seconds(live.first_token_ms)}` : null,
    live?.elapsed_ms != null ? `${seconds(live.elapsed_ms)} total` : null,
  ].filter(Boolean);
  const writing = job.state === "running" && live?.phase === "writing";

  return (
    <div className="flex flex-col gap-1.5" aria-live="polite">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs">
        {job.state === "running" || job.state === "queued" ? (
          <LiveDot tone="accent" label="live" />
        ) : (
          <LiveDot tone={job.state === "failed" ? "danger" : "success"} label={job.state} />
        )}
        <span className="font-medium text-text">{label}</span>
        <span className={job.state === "failed" ? "text-danger" : "text-muted"}>· {status}</span>
      </div>
      {facts.length > 0 && <p className="font-mono text-[11px] text-muted">{facts.join(" · ")}</p>}
      {text ? (
        <pre
          ref={box}
          className={`overflow-auto whitespace-pre-wrap break-words rounded-md bg-surface-2 p-3 font-mono text-[11.5px] leading-relaxed text-text ${
            compact ? "max-h-32" : "max-h-72"
          }`}
        >
          {text}
          {writing && <span className="ml-0.5 inline-block h-3 w-1.5 animate-pulse bg-accent align-middle" aria-hidden />}
        </pre>
      ) : job.state === "running" ? (
        <p className="text-xs text-muted">No words yet. The first ones appear here as soon as the model starts.</p>
      ) : null}
      {error && <p className="text-xs text-muted">{error}</p>}
    </div>
  );
}

/** A one-line toggle that opens the live view for a running AI task. */
export function WatchAI({ jobId, defaultOpen = false }: { jobId: string; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="flex flex-col gap-2">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="self-start text-xs font-medium text-accent hover:underline"
        aria-expanded={open}
      >
        {open ? "Hide what the AI is writing" : "Watch the AI write"}
      </button>
      {open && <LiveOutput jobId={jobId} />}
    </div>
  );
}
