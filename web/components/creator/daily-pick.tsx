"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { executionApi, type DailyPick, type TodayPick } from "@/lib/execution-api";
import { Button, Notice, Skeleton, Status, useToast } from "@/components/ui";
import { Go, Ledger, LedgerRow } from "@/components/dash/kit";

/**
 * The first screen's one recommendation: what to make today, the realistic
 * format, how long it takes, whether it needs a face, and the first action.
 * At most two alternatives. Feedback is recorded, never punitive.
 */

const FACE_LABEL: Record<string, string> = {
  required: "Face camera",
  optional: "Your choice of camera",
  not_needed: "No face camera",
};

export function DailyPick({
  channelId,
  initial,
  onData,
  onOpen,
}: {
  channelId: string | null;
  initial?: TodayPick | null;
  onData?: (data: TodayPick | null) => void;
  onOpen?: (id: string) => void;
}) {
  const toast = useToast();
  const [data, setData] = useState<TodayPick | null>(initial ?? null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [dismissed, setDismissed] = useState<Set<string>>(new Set());
  const [showNoFace, setShowNoFace] = useState(false);
  const [chosenId, setChosenId] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!channelId) {
      setData(null);
      return;
    }
    try {
      const next = await executionApi.today(channelId);
      setData(next);
      onData?.(next);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "unavailable");
    }
  }, [channelId, onData]);

  useEffect(() => {
    void load();
  }, [load]);

  const options = useMemo(() => {
    if (!data?.pick) return [];
    return [data.pick, ...(data.alternatives ?? [])];
  }, [data]);

  const visible = useMemo(() => {
    const pool = options.filter((o) => o.id && !dismissed.has(o.id as string));
    const usable = showNoFace ? pool.filter((o) => o.face_camera !== "required") : pool;
    if (chosenId && usable.some((o) => o.id === chosenId)) {
      return [...usable].sort((a, b) => (a.id === chosenId ? -1 : b.id === chosenId ? 1 : 0));
    }
    return usable;
  }, [options, dismissed, showNoFace, chosenId]);

  const pick = visible[0] ?? null;
  const alternatives = visible.slice(1, 3);

  const decide = async (decision: string, target: DailyPick | null) => {
    if (!channelId || !target?.id) return;
    setBusy(decision);
    try {
      await executionApi.feedback(decision, channelId, target.id);
      setDismissed((prev) => new Set(prev).add(target.id as string));
      setChosenId(null);
      toast(
        decision === "make_it"
          ? "Good. Open the plan and start when you are ready."
          : "Noted. Showing you another option.",
        "success",
      );
      await load();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not save that", "danger");
    } finally {
      setBusy(null);
    }
  };

  if (error && !data) {
    return (
      <p className="text-[0.8125rem] text-muted">
        Today&apos;s pick could not load ({error}).{" "}
        <button
          type="button"
          className="font-medium text-text underline underline-offset-4"
          onClick={() => void load()}
        >
          Try again
        </button>
      </p>
    );
  }
  if (!data) return <Skeleton className="h-64" />;
  if (!pick) {
    return (
      <div className="flex flex-col gap-6">
        <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
          {data.why}{" "}
          {data.future_projects
            ? `${data.future_projects} idea${data.future_projects === 1 ? " is" : "s are"} saved for a day with more time or gear.`
            : ""}
        </p>
        {data.future_sample && data.future_sample.length > 0 ? (
          <Ledger label="Saved for later — not today">
            {data.future_sample.map((f) => (
              <LedgerRow
                key={f.id}
                href={`/research/ideas/${f.id}`}
                title={f.title}
                detail={[f.format.label, `total ~${f.total_minutes} min`]
                  .concat(f.hard_gates.map((g) => g.label))
                  .join(" · ")}
                lead={<Status kind="planned">Future project</Status>}
              />
            ))}
          </Ledger>
        ) : null}
      </div>
    );
  }

  const actionHref = pick.first_action?.href ?? `/research/ideas/${pick.id}`;
  const recordReady = pick.has_script && pick.script_state === "ready";
  const primaryLabel = recordReady || pick.first_action?.kind === "record"
    ? "Start recording"
    : "See the action plan";
  const primaryHref = primaryLabel === "Start recording" ? `/record/${pick.id}` : actionHref;

  return (
    <div className="flex flex-col gap-8">
      <article
        aria-labelledby={`daily-${pick.id}`}
        className="flex flex-col gap-6 rounded-[20px] border border-border bg-surface p-6 shadow-float animate-pop sm:p-8"
      >
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-2">
            <Status kind={pick.film_today ? "live" : "preview"}>
              {pick.film_today ? "Film today" : "This week"}
            </Status>
            {pick.beginner_friendly ? <Status kind="experimental">Beginner friendly</Status> : null}
            <span className="folio">{pick.format.label}</span>
          </div>
          <h3
            id={`daily-${pick.id}`}
            className="app-h2 max-w-[26ch] !text-[clamp(1.6rem,2.6vw,2.25rem)]"
          >
            {pick.title}
          </h3>
          <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">{data.why}</p>
          {pick.why_interesting ? (
            <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55]">
              <span className="folio">Why it&apos;s interesting · </span>
              {pick.why_interesting}
            </p>
          ) : null}
          {pick.viewer_sees ? (
            <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
              <span className="folio">What you&apos;ll show · </span>
              {pick.viewer_sees}
            </p>
          ) : null}
        </div>

        <dl className="grid grid-cols-2 gap-4 border-y border-border py-5 sm:grid-cols-4">
          <div>
            <dt className="folio">Prepare</dt>
            <dd className="mt-1 text-[0.9375rem] font-medium">
              ~{pick.prep_minutes} min
              {pick.prep_ready ? (
                <span className="text-muted"> · ready</span>
              ) : (
                <span className="text-muted"> · to set up</span>
              )}
            </dd>
          </div>
          <div>
            <dt className="folio">Record</dt>
            <dd className="mt-1 text-[0.9375rem] font-medium">~{pick.record_minutes} min</dd>
          </div>
          <div>
            <dt className="folio">Edit</dt>
            <dd className="mt-1 text-[0.9375rem] font-medium">~{pick.edit_minutes} min</dd>
          </div>
          <div>
            <dt className="folio">Camera</dt>
            <dd className="mt-1 text-[0.9375rem] font-medium">{FACE_LABEL[pick.face_camera]}</dd>
          </div>
        </dl>

        {pick.recording_approach ? (
          <p className="text-[0.875rem] leading-[1.55] text-muted">
            <span className="folio">Recording approach · </span>
            {pick.recording_approach.label}. {pick.recording_approach.tradeoff}
          </p>
        ) : null}

        {pick.hard_gates.length > 0 ? (
          <Notice tone="warn">Held back: {pick.hard_gates.map((g) => g.label).join("; ")}</Notice>
        ) : null}

        <div className="flex flex-wrap items-center gap-2">
          <Go href={primaryHref} variant="primary" size="lg">
            {primaryLabel}
          </Go>
          <Button
            variant="outline"
            size="lg"
            disabled={busy !== null}
            onClick={() => void decide("make_it", pick)}
          >
            {busy === "make_it" ? "Saving…" : "Let's make it"}
          </Button>
          <Go href={`/research/ideas/${pick.id}`} variant="ghost" size="lg">
            Open the idea
          </Go>
        </div>

        <div className="flex flex-wrap items-center gap-2 border-t border-border pt-5">
          <span className="folio">Not this one?</span>
          <Button variant="ghost" size="sm" disabled={busy !== null} onClick={() => void decide("easier", pick)}>
            Something easier
          </Button>
          <Button variant="ghost" size="sm" disabled={busy !== null} onClick={() => void decide("funnier", pick)}>
            Something funnier
          </Button>
          <Button variant="ghost" size="sm" disabled={busy !== null} onClick={() => setShowNoFace((v) => !v)}>
            {showNoFace ? "Any camera" : "No face camera"}
          </Button>
          <Button variant="ghost" size="sm" disabled={busy !== null} onClick={() => void decide("another", pick)}>
            Give me another idea
          </Button>
        </div>
      </article>

      {alternatives.length > 0 ? (
        <Ledger label="Two alternatives, only if useful">
          {alternatives.map((a) => (
            <LedgerRow
              key={a.id}
              href={`/research/ideas/${a.id}`}
              title={a.title}
              detail={[
                a.format.label,
                `total ~${a.total_minutes} min`,
                FACE_LABEL[a.face_camera] ?? a.face_camera,
              ].join(" · ")}
              lead={
                <Status kind={a.film_today ? "live" : "preview"}>
                  {a.film_today ? "Film today" : "This week"}
                </Status>
              }
              actions={
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={busy !== null}
                  onClick={() => setChosenId(a.id ?? null)}
                >
                  Choose this
                </Button>
              }
            />
          ))}
        </Ledger>
      ) : null}
    </div>
  );
}
