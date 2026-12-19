"use client";

/**
 * The unified Creative Studio (Mission 016 §11–§12).
 *
 * One workspace for one idea: Invent → Prepare → Record → Understand → Narrate →
 * Edit → Finish. It reuses the canonical components (Creative Workshop,
 * Recording, Draft) and the Director line is derived from the real project
 * state, not from generic advice.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { executionApi, type ActionPlan, type RecordingDetail, type Voiceover, type WorkshopStatus } from "@/lib/execution-api";
import { draftApi, type DraftStatus } from "@/lib/draft-api";
import { Button, Card, Skeleton, Status } from "@/components/ui";
import { CreativeWorkshop } from "./creative-workshop";
import { RecordingCapture } from "./recording-capture";
import { VoiceoverStudio } from "./voiceover-studio";
import { MomentsWorkspace } from "./moments-workspace";


const STEPS = ["Invent", "Prepare", "Record", "Understand", "Moments", "Narrate", "Edit", "Finish"] as const;

/** One practical instruction at a time, derived from the real action plan. */
function Director({ plan }: { plan: ActionPlan }) {
  const rows: [string, string][] = [
    ["What to open", plan.tools.join(" · ")],
    ["What to show", plan.capture[0] ?? ""],
    ["What to do", plan.build_or_try ?? plan.objective ?? ""],
    ["What to capture", plan.outcome ?? ""],
    ["When to stop", plan.moments[0]
      ? `after ${plan.moments[0].label.toLowerCase()}`
      : plan.outcome
        ? "when the result is on screen"
        : ""],
  ].filter(([, v]) => Boolean(v.trim())) as [string, string][];
  if (!rows.length) return null;
  return (
    <Card>
      <h2 className="text-sm font-semibold">The director</h2>
      <p className="mt-1 text-xs text-muted">One thing at a time. Nothing to memorize.</p>
      <dl className="mt-3 flex flex-col gap-2">
        {rows.map(([k, v]) => (
          <div key={k} className="flex gap-3">
            <dt className="w-28 shrink-0 pt-0.5 text-xs text-muted">{k}</dt>
            <dd className="min-w-0 text-sm">{v}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

export function StudioWorkspace({
  ideaId,
  title,
  initialStep = null,
}: {
  ideaId: string;
  title?: string | null;
  /** Open on a specific step (e.g. Record from "Record something"), once. */
  initialStep?: (typeof STEPS)[number] | null;
}) {
  const [step, setStep] = useState<(typeof STEPS)[number]>(initialStep ?? "Invent");
  const [workshop, setWorkshop] = useState<WorkshopStatus | null>(null);
  const [recordingId, setRecordingId] = useState<string | null>(null);
  const [detail, setDetail] = useState<RecordingDetail | null>(null);
  const [draft, setDraft] = useState<DraftStatus | null>(null);
  const [voiceovers, setVoiceovers] = useState<Voiceover[]>([]);
  const [plan, setPlan] = useState<ActionPlan | null>(null);
  const [loading, setLoading] = useState(true);
  // Open on the next real action, not always on Invent: a prepared idea starts
  // at Prepare, a demonstrated one at Record.
  // An explicit entry step wins once; otherwise the studio opens on the next
  // real action derived from state.
  const placed = useRef(initialStep !== null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [ws, rec, dr, vo, fb] = await Promise.all([
        executionApi.workshopStatus(ideaId).catch(() => null),
        executionApi.recordings(ideaId).catch(() => null),
        draftApi.status(ideaId).catch(() => null),
        executionApi.voiceovers(ideaId).catch(() => null),
        executionApi.filmability(ideaId).catch(() => null),
      ]);
      setWorkshop(ws);
      setRecordingId(rec?.current_id ?? null);
      setDraft(dr);
      setVoiceovers(vo?.voiceovers ?? []);
      setPlan(fb?.action_plan ?? null);
      if (rec?.current_id) {
        setDetail(await executionApi.recordingDetail(rec.current_id).catch(() => null));
      }
    } finally {
      setLoading(false);
    }
  }, [ideaId]);

  useEffect(() => {
    void load();
  }, [load]);

  // The next action, from real state only. A recording that exists (captured or
  // imported, with or without a prepared demonstration) is ahead of preparation:
  // the creator's next step is to understand that footage, not to prepare again.
  const next = recordingId
    ? !detail?.transcript
      ? detail?.analysis?.state === "connect_intelligence"
        ? { step: "Edit" as const,
            line: "Connect a computer to transcribe — or edit this footage now." }
        : detail?.analysis?.state === "waiting"
          ? { step: "Understand" as const,
              line: "Transcription is queued and resumes when a computer is available." }
          : { step: "Understand" as const,
              line: "Understand the footage — transcribe what actually happened." }
      : voiceovers.length === 0
        ? { step: "Narrate" as const, line: "Record one line of narration per clip." }
        : !draft?.draft || draft.draft.state === "failed"
          ? { step: "Edit" as const, line: "Create your first draft." }
          : { step: "Finish" as const, line: "Your draft is ready to review." }
    : !(workshop?.versions?.length ?? 0)
      ? { step: "Prepare" as const, line: "Prepare your demonstration." }
      : !workshop?.current
        ? { step: "Prepare" as const,
            line: "Review the prepared demonstration, then record it." }
        : { step: "Record" as const, line: "Record the demonstration." };

  useEffect(() => {
    if (!loading && !placed.current) {
      placed.current = true;
      setStep(next.step);
    }
  }, [loading, next.step]);

  if (loading) return <Skeleton className="h-96" />;

  const editing = step === "Edit" || step === "Finish";

  return (
    <div className={editing ? "flex flex-col gap-2" : "flex flex-col gap-6"}>
      {editing ? (
        /* The editor has its own toolbar; a second page header would push the
           timeline below the fold. One compact step row is enough. */
        <div className="flex flex-wrap items-center gap-1.5">
          {STEPS.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setStep(s)}
              aria-current={step === s}
              className={`min-h-[2.25rem] rounded-full px-3 text-xs font-medium transition-colors ${
                step === s ? "bg-text text-bg" : "text-muted hover:text-text"
              }`}
            >
              {s}
            </button>
          ))}
        </div>
      ) : (
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-sm font-semibold">Creative Studio</h1>
            <p className="mt-1 text-xs text-muted">{title ?? "One idea, start to finish."}</p>
          </div>
          <Status kind="live">Next: {next.line}</Status>
        </div>
        <ol className="mt-4 flex flex-wrap gap-1.5">
          {STEPS.map((s) => (
            <li key={s}>
              <button
                type="button"
                onClick={() => setStep(s)}
                className={`min-h-[2.5rem] rounded-full px-3.5 text-xs font-medium transition-colors ${
                  step === s ? "bg-text text-bg" : "ring-1 ring-border hover:bg-surface-2"
                }`}
              >
                {s}
              </button>
            </li>
          ))}
        </ol>
      </Card>
      )}

      {(step === "Invent" || step === "Prepare") ? (
        <CreativeWorkshop ideaId={ideaId} title={title} />
      ) : null}

      {step === "Record" ? (
        plan ? <Director plan={plan} /> : null
      ) : null}
      {step === "Record" ? (
        <RecordingCapture
          ideaId={ideaId}
          onRecorded={load}
          onUnderstood={async () => {
            if (recordingId) {
              setDetail(await executionApi.recordingDetail(recordingId).catch(() => null));
            }
          }}
        />
      ) : null}

      {step === "Moments" ? (
        <MomentsWorkspace
          ideaId={ideaId}
          recordingId={recordingId}
          onOpenStudio={() => setStep("Record")}
        />
      ) : null}

      {step === "Narrate" ? (
        <VoiceoverStudio ideaId={ideaId} />
      ) : null}

      {step === "Edit" || step === "Finish" ? (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h2 className="text-sm font-semibold">The editor is its own workspace</h2>
              <p className="mt-1 text-xs text-muted">
                Editing opens a dedicated focus mode: the canvas owns the viewport and the timeline
                stays on screen. Nothing here is lost when you leave.
              </p>
            </div>
            <Link href={`/studio/${ideaId}/edit`}>
              <Button variant="primary" size="sm">Open the editor</Button>
            </Link>
          </div>
        </Card>
      ) : null}

      {step === "Understand" ? (
        <Card>
          <h2 className="text-sm font-semibold">Understand the footage</h2>
          {detail?.grounded_lines?.length ? (
            <ul className="mt-2 flex flex-col gap-1 text-sm">
              {detail.grounded_lines.map((line, i) => (
                <li key={i}>• {line}</li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-xs text-muted">
              {recordingId
                ? "This recording has not been transcribed yet. Open the recording view and choose “Understand this recording”."
                : "Record the demonstration first."}
            </p>
          )}
          <div className="mt-3">
            <Link href={`/record/${ideaId}`}>
              <Button variant="ghost" size="sm">Open the recording view</Button>
            </Link>
          </div>
        </Card>
      ) : null}
    </div>
  );
}
