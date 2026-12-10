"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, type DirectorToday, type VideoIdea } from "@/lib/api";
import { researchApi, type IdeaSummary } from "@/lib/research-api";
import { Badge, Button, Card, EmptyState, Notice, PageState, useToast } from "@/components/ui";
import { Icon } from "@/components/icons";

/**
 * `/director`: the creator's project destination.
 *
 * Mission 008 replaced the operations "director today" board that used to sit
 * here. This surface answers one question — *which of my videos is next, and
 * what do I do in it?* — from the same canonical projection the per-video
 * Director (`/director/[ideaId]`) reads. Nothing is invented: an idea with no
 * script links to the idea, not to a Director that would have nothing to show.
 */

const STAGE: Record<string, string> = {
  approved: "Ready to prepare",
  preparing: "Preparing",
  ready_to_record: "Ready to record",
  recorded: "Recorded",
  editing: "Editing",
  review_required: "Needs your review",
  changes_requested: "Changes requested",
  ready_to_publish: "Ready to publish",
  published: "Published",
};

function stageOf(idea: VideoIdea): string {
  return STAGE[idea.production_status] ?? idea.production_status.replace(/_/g, " ");
}

/** Only a recognised production phase is labelled; anything else is omitted. */
function knownStage(idea: VideoIdea): string | null {
  return STAGE[idea.production_status] ?? null;
}

/** Internal enums are shown as plain words, never raw (skill v5 §Z). */
function humanize(value: string | null | undefined): string | null {
  if (!value) return null;
  return value.replace(/_/g, " ").toLowerCase();
}

/** The one next thing for a project, derived from its real stored state. */
function nextOf(idea: VideoIdea): { label: string; href: string } {
  const director = `/director/${idea.id}`;
  const ideaPage = `/research/ideas/${idea.id}`;
  switch (idea.production_status) {
    case "review_required":
    case "changes_requested":
      return { label: "Review the cut", href: `${ideaPage}?tab=production` };
    case "ready_to_record":
      return { label: "Open Director", href: director };
    case "recorded":
    case "editing":
      return { label: "Continue editing", href: director };
    case "ready_to_publish":
      return { label: "Prepare to publish", href: director };
    case "published":
      return { label: "View the publish package", href: director };
    default:
      // No script yet: the honest next step is the idea, not an empty Director.
      return idea.script
        ? { label: "Open Director", href: director }
        : { label: "Develop the script", href: ideaPage };
  }
}

function ProjectRow({ idea }: { idea: VideoIdea }) {
  const next = nextOf(idea);
  const pending = idea.qualification?.outcome_pending;
  return (
    <li className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-center">
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <Link
          href={next.href}
          className="min-w-0 truncate text-sm font-medium leading-snug hover:text-accent hover:underline hover:underline-offset-4"
        >
          {idea.title}
        </Link>
        <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-muted">
          {knownStage(idea) ? (
            <Badge tone={idea.production_status === "ready_to_record" ? "accent" : "muted"}>{knownStage(idea)}</Badge>
          ) : null}
          {idea.priority ? <span>priority {idea.priority}</span> : null}
          {pending ? <span className="text-danger">outcome pending</span> : null}
        </span>
      </div>
      <Link
        href={next.href}
        className="inline-flex min-h-[2.75rem] shrink-0 items-center gap-1.5 text-xs font-medium text-accent hover:underline"
      >
        {next.label}
        <Icon name="arrow" size={12} />
      </Link>
    </li>
  );
}

function ReviewRow({ idea, onDone }: { idea: VideoIdea; onDone: () => void }) {
  const toast = useToast();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<string | null>(null);

  async function decide(decision: string) {
    setBusy(decision);
    try {
      await api.reviewProduction(idea.id, decision, note);
      toast(`Review: ${decision}`, "success");
      onDone();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Review failed", "danger");
    } finally {
      setBusy(null);
    }
  }

  return (
    <li className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0">
      <Link href={`/research/ideas/${idea.id}?tab=production`} className="min-w-0 text-sm font-medium leading-snug hover:text-accent">
        {idea.title}
      </Link>
      <p className="text-[11px] text-muted">{stageOf(idea)}</p>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="outline" disabled={busy !== null} onClick={() => decide("approve")}>
          {busy === "approve" ? "Saving…" : "Approve"}
        </Button>
        <Button size="sm" variant="outline" disabled={busy !== null} onClick={() => decide("request_changes")}>
          Request changes
        </Button>
        <Button size="sm" variant="danger" disabled={busy !== null} onClick={() => decide("reject")}>
          Reject
        </Button>
        <input
          className="min-w-0 flex-1 basis-40 rounded-md bg-surface-2 px-3 py-1.5 text-xs ring-surface focus:outline-none focus:ring-2 focus:ring-text"
          placeholder="Note for the record (optional)"
          aria-label={`Note for ${idea.title}`}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      </div>
    </li>
  );
}

export function DirectorHome() {
  const [data, setData] = useState<DirectorToday | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [queue, setQueue] = useState<IdeaSummary[] | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await api.directorToday());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load your projects");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  // The idea queue: the strongest open ideas that are not yet in production,
  // so the page still has somewhere to go when the project ledger is empty.
  useEffect(() => {
    researchApi
      .feed({ filter: "latest", limit: 8 })
      .then((r) => setQueue(r.items))
      .catch(() => setQueue([]));
  }, []);

  const leading = data?.leading_overall ?? null;
  // One ordered ledger of real projects: what is in production, then what is
  // ready to publish, then what is approved and not yet assigned.
  const projects = [
    ...(data?.active_assignments ?? []),
    ...(data?.publish_ready ?? []),
    ...(data?.unassigned_approved ?? []),
  ].filter((idea, i, all) => all.findIndex((x) => x.id === idea.id) === i);
  const queued = (queue ?? [])
    .filter((i) => !projects.some((p) => p.id === i.id) && i.status !== "rejected" && i.status !== "archived")
    .slice(0, 4);

  return (
    <div className="flex flex-col gap-10">
      <h1 className="sr-only">Director — your videos, from plan to publish</h1>
      <PageState loading={loading} error={data ? null : error} empty={false}>
        {data && error ? <Notice tone="warn">{error}</Notice> : null}

        {leading ? (
          <section className="flex flex-col gap-4 rounded-md bg-surface p-5 ring-surface sm:p-6">
            <span className="folio">Next up</span>
            <div className="flex flex-col gap-1">
              <h2 className="app-h2 max-w-[28ch]">{leading.title}</h2>
              {leading.promise ? <p className="max-w-[62ch] text-sm leading-relaxed text-muted">{leading.promise}</p> : null}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="muted">{humanize(leading.opportunity_type ?? null) ?? "opportunity"}</Badge>
              {knownStage(leading) ? <Badge tone="muted">{knownStage(leading)}</Badge> : null}
              {leading.qualification?.outcome_pending ? (
                <Badge tone="danger">outcome pending</Badge>
              ) : null}
            </div>
            <div className="flex flex-wrap gap-2 pt-1">
              <Link href={nextOf(leading).href}>
                <Button size="sm">{nextOf(leading).label}</Button>
              </Link>
              <Link href="/research">
                <Button size="sm" variant="ghost">
                  All ideas
                </Button>
              </Link>
            </div>
          </section>
        ) : (
          <Card>
            <EmptyState
              title="No video in the pipeline yet"
              body="Run research for a channel, develop the best idea into a script, and it will appear here with its Director."
              action={
                <Link href="/research" className="text-sm text-accent hover:underline">
                  Run research
                </Link>
              }
            />
          </Card>
        )}

        <section className="flex flex-col gap-3" aria-labelledby="projects-title">
          <div className="flex items-baseline justify-between gap-3">
            <h2 id="projects-title" className="app-h3">
              Your videos
            </h2>
            <span className="font-mono text-xs text-muted">{projects.length}</span>
          </div>
          {projects.length === 0 ? (
            <p className="text-sm text-muted">Nothing is in production yet. Saved ideas appear here once they have a script.</p>
          ) : (
            <ul className="flex flex-col divide-y divide-border border-y border-border">
              {projects.map((idea) => (
                <ProjectRow key={idea.id} idea={idea} />
              ))}
            </ul>
          )}
        </section>

        {queued.length > 0 ? (
          <section className="flex flex-col gap-3" aria-labelledby="queue-title">
            <div className="flex items-baseline justify-between gap-3">
              <h2 id="queue-title" className="app-h3">
                Your idea queue
              </h2>
              <Link href="/ideas" className="text-xs font-medium text-accent hover:underline">
                All ideas
              </Link>
            </div>
            <ul className="flex flex-col divide-y divide-border border-y border-border">
              {queued.map((idea) => (
                <li key={idea.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-3 first:pt-0 last:pb-0">
                  <Link
                    href={`/research/ideas/${idea.id}`}
                    className="min-w-0 flex-1 basis-48 truncate text-sm font-medium hover:text-accent"
                  >
                    {idea.title}
                  </Link>
                  {idea.recommended ? <Badge tone="success">Qualified</Badge> : <Badge tone="muted">Exploratory</Badge>}
                  <Link
                    href={`/research/ideas/${idea.id}`}
                    className="shrink-0 text-xs font-medium text-accent hover:underline"
                  >
                    Develop this
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        {data?.review_queue?.length ? (
          <section className="flex flex-col gap-3" aria-labelledby="review-title">
            <h2 id="review-title" className="app-h3">
              Needs your decision
            </h2>
            <ul className="flex flex-col divide-y divide-border border-y border-border">
              {data.review_queue.map((idea) => (
                <ReviewRow key={idea.id} idea={idea} onDone={load} />
              ))}
            </ul>
          </section>
        ) : null}

        {data?.running_research?.length ? (
          <section className="flex flex-col gap-2" aria-labelledby="research-title">
            <h2 id="research-title" className="app-h3">
              Research running
            </h2>
            <ul className="flex flex-col divide-y divide-border">
              {data.running_research.slice(0, 5).map((run) => (
                <li key={run.id} className="flex items-center gap-2 py-2 text-sm first:pt-0 last:pb-0">
                  <span className="min-w-0 flex-1 truncate text-muted">{run.stage || run.status}</span>
                  <Badge tone={run.status === "running" ? "accent" : "muted"}>{run.status}</Badge>
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        <p className="flex flex-wrap items-center gap-2 text-xs text-muted">
          <Icon name="chip" size={13} />
          {data?.worker?.state === "ONLINE"
            ? "A local worker is connected."
            : "No local worker paired. Research and scripts will wait until one connects."}
          <Link href="/settings/devices" className="text-accent hover:underline">
            Device setup
          </Link>
        </p>
      </PageState>
    </div>
  );
}
