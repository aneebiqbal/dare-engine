"use client";

/**
 * The one recommended first video (Mission 014.1 §4).
 *
 * One title, one demonstration, one sentence, the time it takes, the working
 * demonstration and the exact first action. No alternatives, no approval: it is
 * a recommendation awaiting the owner's selection.
 */
import { executionApi, type FirstVideo } from "@/lib/execution-api";
import { Button, Card, Notice, Status, useToast } from "@/components/ui";
import { Go } from "@/components/dash/kit";

export function FirstVideoCard({ data }: { data: FirstVideo }) {
  const toast = useToast();

  return (
    <div className="flex flex-col gap-8">
      <article
        aria-labelledby="first-video-title"
        className="flex flex-col gap-6 rounded-[20px] border border-border bg-surface p-6 shadow-float animate-pop sm:p-8"
      >
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-2">
            <Status kind="live">Your first video</Status>
            <Status kind="planned">Awaiting your selection</Status>
            <span className="folio">{data.format.label}</span>
          </div>
          <h3 id="first-video-title" className="app-h2 max-w-[26ch] !text-[clamp(1.6rem,2.6vw,2.25rem)]">
            {data.title}
          </h3>
          <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
            {data.premise}
          </p>
        </div>

        <dl className="grid grid-cols-2 gap-4 border-y border-border py-5 sm:grid-cols-4">
          <div>
            <dt className="folio">Prepare</dt>
            <dd className="mt-1 text-[0.9375rem] font-medium">~{data.prep_minutes} min</dd>
          </div>
          <div>
            <dt className="folio">Record</dt>
            <dd className="mt-1 text-[0.9375rem] font-medium">~{data.record_minutes} min</dd>
          </div>
          <div>
            <dt className="folio">Edit</dt>
            <dd className="mt-1 text-[0.9375rem] font-medium">~{data.edit_minutes} min</dd>
          </div>
          <div>
            <dt className="folio">Camera</dt>
            <dd className="mt-1 text-[0.9375rem] font-medium">
              {data.face_camera === "not_needed" ? "No face camera" : "Your choice of camera"}
            </dd>
          </div>
        </dl>

        <section className="rounded-[var(--radius-md)] bg-surface-2 p-4">
          <h4 className="folio">The demonstration</h4>
          <p className="mt-1 text-[0.9375rem] leading-[1.55]">{data.demonstration}</p>
          <p className="mt-2 text-[0.8125rem] text-muted">
            The viewer sees: {data.visible_result}
          </p>
        </section>

        <div className="flex flex-wrap items-center gap-2">
          {data.demo.preview_path ? (
            <a
              href={data.demo.preview_path}
              target="_blank"
              rel="noreferrer"
              className="rounded-full border-[1.5px] border-text px-4 py-2.5 text-sm font-medium hover:bg-surface-2"
            >
              Open the working demonstration
            </a>
          ) : null}
          <Go href={`/record/${data.idea_id}`} variant="primary" size="lg">
            {data.first_action?.label ?? "Start recording"}
          </Go>
          <span className="text-[0.8125rem] text-muted">
            First action: {data.first_action?.label ?? "Open the recording coach"}
          </span>
        </div>

        {data.narration.length > 0 ? (
          <section>
            <h4 className="folio">What to say — short lines, in order</h4>
            <ol className="mt-2 flex flex-col gap-1.5">
              {data.narration.map((line, i) => (
                <li key={i} dir="auto" className="flex gap-2 text-[0.9375rem] leading-[1.5]">
                  <span className="folio shrink-0 text-muted">{i + 1}.</span>
                  <span>{line}</span>
                </li>
              ))}
            </ol>
            <p className="mt-2 text-[0.8125rem] text-muted">
              Read them naturally. You can switch any line to a simpler one in the recording coach.
            </p>
          </section>
        ) : null}

        {data.segments.length > 0 ? (
          <section>
            <h4 className="folio">The recording sequence — {data.segments.length} short segments</h4>
            <ol className="mt-2 flex flex-col divide-y divide-border border-y border-border">
              {data.segments.map((s, i) => (
                <li key={i} className="grid gap-1 py-2.5 sm:grid-cols-[3.5rem_minmax(0,1fr)]">
                  <span className="folio text-muted">Shot {i + 1}</span>
                  <span className="flex flex-col gap-1 text-[0.9375rem] leading-[1.5]">
                    <span dir="auto"><span className="folio mr-1.5">Say</span>{s.say}</span>
                    <span><span className="folio mr-1.5">Show</span>{s.show}</span>
                    <span><span className="folio mr-1.5">Do</span>{s.do}</span>
                    <span className="text-muted"><span className="folio mr-1.5">Done when</span>{s.done_when}</span>
                  </span>
                </li>
              ))}
            </ol>
          </section>
        ) : null}

        <p className="text-[0.8125rem] text-muted">
          This is a recommendation, not an approval. Choose it when you are ready; nothing is published.
        </p>
      </article>
    </div>
  );
}
