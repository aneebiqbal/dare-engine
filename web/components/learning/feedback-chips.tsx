"use client";

import { useState } from "react";
import { FEEDBACK_CHIPS, learningApi, type FeedbackSignal, type SignalResult } from "./learning-api";

/**
 * The nine lightweight feedback actions for one idea ("More like this",
 * "Funnier", "Too generic", …). Each click is one explicit signal sent to
 * `POST /ideas/{id}/feedback`; the idea's status does not change. Reusable by
 * the ideas tab (H) and the creative lab (D).
 *
 * Props: `ideaId`; `onRecorded(result)` after a signal is stored (result says
 * whether anything was learned and the new memory version); `compact` for a
 * single tight row.
 */
export function FeedbackChips({
  ideaId,
  onRecorded,
  compact = false,
}: {
  ideaId: string;
  onRecorded?: (result: SignalResult) => void;
  compact?: boolean;
}) {
  const [sent, setSent] = useState<Partial<Record<FeedbackSignal, "saving" | "saved">>>({});
  const [error, setError] = useState<string | null>(null);

  const send = async (signal: FeedbackSignal) => {
    if (sent[signal]) return;
    setSent((s) => ({ ...s, [signal]: "saving" }));
    setError(null);
    try {
      const res = await learningApi.signal(ideaId, signal);
      setSent((s) => ({ ...s, [signal]: "saved" }));
      onRecorded?.(res.memory);
    } catch (e) {
      setSent((s) => {
        const next = { ...s };
        delete next[signal];
        return next;
      });
      setError(e instanceof Error ? e.message : "Feedback was not saved");
    }
  };

  return (
    <div className="flex flex-col gap-1">
      <ul className={`flex flex-wrap ${compact ? "gap-1" : "gap-2"}`} aria-label="Quick feedback">
        {FEEDBACK_CHIPS.map((chip) => {
          const state = sent[chip.signal];
          const tone =
            chip.tone === "positive"
              ? "ring-success/30 hover:bg-success-soft"
              : chip.tone === "negative"
                ? "ring-danger/25 hover:bg-danger-soft"
                : "ring-border hover:bg-surface-2";
          return (
            <li key={chip.signal}>
              <button
                type="button"
                onClick={() => void send(chip.signal)}
                disabled={!!state}
                aria-pressed={state === "saved"}
                className={`rounded-full px-3 py-1 text-xs ring-1 transition ${tone} ${
                  state === "saved" ? "bg-surface-2 font-medium text-text" : "text-muted"
                } disabled:cursor-default`}
              >
                {state === "saved" ? "✓ " : ""}
                {chip.label}
              </button>
            </li>
          );
        })}
      </ul>
      {error ? (
        <p className="text-xs text-danger" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
}
