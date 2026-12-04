"use client";

import Link from "next/link";
import type { IdeaBuckets, WorkspaceIdea } from "@/lib/workspace-api";

/** Scripts that can be recorded now. Claims still open stay out of this list. */
export function readyToRecord(ideas: IdeaBuckets): WorkspaceIdea[] {
  const seen = new Set<string>();
  const out: WorkspaceIdea[] = [];
  for (const idea of [
    ...ideas.candidates.filter((item) => (item.open_claims ?? 0) === 0 && item.script_state === "ready"),
    ...ideas.approved.filter((item) => item.production_status === "ready_to_record"),
  ]) {
    if (seen.has(idea.id)) continue;
    seen.add(idea.id);
    out.push(idea);
  }
  return out;
}

export function ReadyToRecord({ ideas }: { ideas: WorkspaceIdea[] }) {
  return (
    <section className="flex flex-col gap-3" aria-labelledby="ready-to-record">
      <h2 id="ready-to-record" className="text-[15px] font-semibold">
        Ready to record
      </h2>
      {ideas.length === 0 ? (
        <p className="text-sm text-muted">Nothing is ready to record yet. Research a concept above to get a script.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {ideas.slice(0, 5).map((idea) => (
            <li key={idea.id} className="flex flex-col gap-2 rounded-md bg-surface px-4 py-3 ring-surface">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <span className="min-w-0 flex-1 text-sm font-medium">{idea.title}</span>
                <Link
                  href={`/production/teleprompter/${idea.id}`}
                  className="shrink-0 rounded bg-accent px-3 py-1.5 text-sm font-medium text-accent-ink"
                >
                  Record<span className="sr-only"> {idea.title}</span>
                </Link>
              </div>
              {idea.premise ? <p className="text-sm leading-relaxed text-muted">{idea.premise}</p> : null}
              <details className="text-xs text-muted">
                <summary className="cursor-pointer">Research details</summary>
                <p className="mt-1">
                  {idea.evidence_count != null ? `${idea.evidence_count} sources` : "Sources not counted"}
                  {(idea.open_claims ?? 0) > 0 ? ` · ${idea.open_claims} claims to check` : ""}
                </p>
              </details>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
