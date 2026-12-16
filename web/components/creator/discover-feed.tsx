"use client";

/**
 * Mission 027 / 028 — Discover.
 *
 * The owner's feedback: the old Today dashboard was a congested admin surface
 * with one recommendation and a pile of operational cards. Discover is the
 * opposite: an editorial daily feed of a few genuinely different video
 * concepts, each with the premise, the effort, the camera need, the lane it
 * came from and one obvious way in.
 *
 * The feed never invents a concept to fill a slot. When the evidence supports
 * fewer than seven, it shows fewer and says why. Every card names whether it
 * is an evidence-backed discovery or an original experiment, and how old it is,
 * so an old idea is never presented as a fresh find.
 */
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { channelApi } from "@/lib/channel-api";
import { executionApi, type DailyPick } from "@/lib/execution-api";
import { Button, Card, Dialog, Skeleton, Status } from "@/components/ui";

const FACE: Record<string, string> = {
  required: "Face camera",
  optional: "Camera optional",
  not_needed: "No face camera",
};

const DIFFICULTY: Record<string, string> = {
  film_today: "Film today",
  film_this_week: "This week",
  future_project: "Future project",
};

const LANE: Record<string, { label: string; tone: "accent" | "success" | "muted" }> = {
  evidence: { label: "Evidence", tone: "success" },
  experiment: { label: "Original experiment", tone: "accent" },
  idea: { label: "Idea", tone: "muted" },
};

/** Fast feedback from the feed. Each maps to a bounded steer signal. */
const FEEDBACK: { label: string; decision: string; note: string }[] = [
  { label: "More like this", decision: "make_it", note: "more like this" },
  { label: "Not interesting", decision: "another", note: "not interesting" },
  { label: "Too difficult", decision: "easier", note: "too difficult" },
  { label: "Too much speaking", decision: "no_face", note: "too much speaking" },
  { label: "Already seen this", decision: "another", note: "already seen this" },
  { label: "Show something different", decision: "another", note: "show something different" },
];

function effort(pick: DailyPick) {
  return `~${pick.total_minutes} min · ${pick.format.label}`;
}

function Meta({ pick }: { pick: DailyPick }) {
  const lane = LANE[pick.lane] ?? LANE.idea;
  const fresh = pick.freshness;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className={`cd-status`} data-kind={lane.tone === "accent" ? "live" : "done"}>
        {lane.label}
      </span>
      <span className="font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted">
        {fresh?.label ?? "Earlier"}
        {fresh?.date ? ` · ${fresh.date}` : ""}
      </span>
      {pick.source_count ? (
        <span className="font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted">
          {pick.source_count} source{pick.source_count === 1 ? "" : "s"}
        </span>
      ) : null}
    </div>
  );
}

function ConceptCard({
  pick,
  lead,
  onMake,
  onPreview,
}: {
  pick: DailyPick;
  lead?: boolean;
  onMake: (id: string) => void;
  onPreview: (pick: DailyPick) => void;
}) {
  return (
    <Card className={lead ? "p-5 sm:p-6" : "p-4"}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="folio">{DIFFICULTY[pick.verdict] ?? pick.verdict}</p>
          <h3 className={`mt-1 font-medium leading-tight tracking-[-0.01em] ${lead ? "text-[1.35rem]" : "text-base"}`}>
            {pick.title}
          </h3>
        </div>
        <Status kind={pick.prep_ready ? "done" : "preview"}>
          {pick.prep_ready ? "Ready" : "Prepare"}
        </Status>
      </div>

      <div className="mt-3">
        <Meta pick={pick} />
      </div>

      {lead && pick.preview ? (
        <div className="mt-4 overflow-hidden rounded-md border border-border bg-surface-2">
          <iframe
            src={pick.preview as string}
            title={`Prepared demonstration for ${pick.title}`}
            className="h-44 w-full border-0"
            loading="lazy"
            sandbox="allow-scripts"
          />
        </div>
      ) : null}

      <p className={`mt-3 text-muted ${lead ? "text-[0.95rem]" : "text-[0.85rem]"}`}>
        {pick.why_interesting}
      </p>

      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1.5 text-[0.72rem] text-muted">
        <div>
          <dt className="folio">You show</dt>
          <dd className="mt-0.5 text-text">{pick.viewer_sees}</dd>
        </div>
        <div>
          <dt className="folio">Effort</dt>
          <dd className="mt-0.5 text-text">{effort(pick)}</dd>
        </div>
        <div>
          <dt className="folio">Camera</dt>
          <dd className="mt-0.5 text-text">{FACE[pick.face_camera] ?? pick.face_camera}</dd>
        </div>
        <div>
          <dt className="folio">Prep</dt>
          <dd className="mt-0.5 text-text">
            {pick.prep_ready ? "Ready" : `${pick.prep_minutes} min`}
          </dd>
        </div>
      </dl>

      <div className="mt-4 flex flex-wrap gap-2">
        <Button size="sm" onClick={() => onMake(pick.id as string)}>
          Make this video
        </Button>
        <Button size="sm" variant="outline" onClick={() => onPreview(pick)}>
          Preview
        </Button>
        {pick.first_action?.href ? (
          <Link href={pick.first_action.href} className="text-xs font-medium text-accent underline underline-offset-4">
            {pick.first_action.label}
          </Link>
        ) : null}
      </div>
    </Card>
  );
}

export function DiscoverFeed({ channelId }: { channelId: string | null }) {
  const [items, setItems] = useState<DailyPick[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<DailyPick | null>(null);
  const [sent, setSent] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!channelId) return;
    try {
      const next = await executionApi.discover(channelId);
      setItems(next.items ?? []);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Discovery is unavailable");
    }
  }, [channelId]);

  useEffect(() => {
    void load();
  }, [load]);

  const run = async () => {
    if (!channelId) return;
    setBusy(true);
    try {
      await channelApi.runDaily(channelId);
      // The pipeline is durable; the feed catches up when it lands.
      setTimeout(() => void load(), 4000);
    } catch {
      /* the feed stays as it is; the Brain reports the failure elsewhere */
    } finally {
      setBusy(false);
    }
  };

  const make = (id: string) => {
    window.location.href = `/create?idea=${id}`;
  };

  const feedback = async (label: string) => {
    if (!open || !channelId) return;
    const choice = FEEDBACK.find((f) => f.label === label);
    if (!choice) return;
    try {
      await executionApi.feedback(choice.decision, channelId, open.id ?? undefined, choice.note);
      setSent(label);
    } catch {
      /* feedback is a preference nudge, never a blocker */
    }
  };

  const concepts = items;

  if (!channelId) {
    return (
      <Card>
        <h2 className="text-sm font-semibold">Discover</h2>
        <p className="mt-1 text-xs text-muted">
          Add a channel and its interests, then the Brain can find today’s
          opportunities.
        </p>
        <div className="mt-4">
          <Link href="/channels/new" className="inline-block">
            <Button size="sm">Add a channel</Button>
          </Link>
        </div>
      </Card>
    );
  }

  if (!items.length && !error) {
    return (
      <div className="grid gap-4 md:grid-cols-2">
        <Skeleton className="h-64" />
        <Skeleton className="h-64" />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="folio">Today’s discoveries</p>
          <h1 className="app-h1 max-w-[24ch]">What is worth making today</h1>
          <p className="mt-2 max-w-[58ch] text-[0.9375rem] leading-[1.55] text-muted">
            {concepts.length
              ? `${concepts.length} ${concepts.length === 1 ? "idea" : "ideas"} checked against what you can actually film today.`
              : "No fresh ideas yet. Run today’s discovery and the Brain will look for opportunities."}
          </p>
        </div>
        <Button size="sm" variant="outline" onClick={() => void run()} disabled={busy}>
          {busy ? "Discovering…" : "Run today’s discovery"}
        </Button>
      </header>

      {error ? (
        <Card>
          <p className="text-xs text-danger">{error}</p>
          <div className="mt-3">
            <Button size="sm" variant="outline" onClick={() => void load()}>Retry</Button>
          </div>
        </Card>
      ) : null}

      {concepts.length === 0 && !error ? (
        <Card>
          <p className="text-sm text-muted">
            The Brain has not found a fresh opportunity yet. Run today’s
            discovery, or open the Library to continue a saved idea.
          </p>
        </Card>
      ) : null}

      {concepts.length ? (
        <div className="grid gap-4 md:grid-cols-2">
          {concepts.map((pick, i) => (
            <ConceptCard
              key={pick.id}
              pick={pick}
              lead={i === 0}
              onMake={make}
              onPreview={setOpen}
            />
          ))}
        </div>
      ) : null}

      <Dialog open={open !== null} onClose={() => { setOpen(null); setSent(null); }} title={open?.title ?? ""}>
        {open ? (
          <div className="flex flex-col gap-4">
            <Meta pick={open} />
            {open.preview ? (
              <div className="overflow-hidden rounded-md border border-border bg-surface-2">
                <iframe
                  src={open.preview as string}
                  title={`Prepared demonstration for ${open.title}`}
                  className="h-52 w-full border-0"
                  sandbox="allow-scripts"
                />
              </div>
            ) : null}
            <p className="text-sm leading-[1.55] text-muted">{open.why_interesting}</p>
            <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-[0.72rem] text-muted">
              <div>
                <dt className="folio">You show</dt>
                <dd className="mt-0.5 text-text">{open.viewer_sees}</dd>
              </div>
              <div>
                <dt className="folio">Effort</dt>
                <dd className="mt-0.5 text-text">{effort(open)}</dd>
              </div>
              <div>
                <dt className="folio">Camera</dt>
                <dd className="mt-0.5 text-text">{FACE[open.face_camera] ?? open.face_camera}</dd>
              </div>
              <div>
                <dt className="folio">Prep</dt>
                <dd className="mt-0.5 text-text">
                  {open.prep_ready ? "Ready" : `${open.prep_minutes} min`}
                </dd>
              </div>
            </dl>
            {open.plan?.capture?.length ? (
              <div>
                <p className="folio">Recording approach</p>
                <ul className="mt-1 list-disc pl-4 text-xs leading-[1.5] text-muted">
                  {open.plan.capture.slice(0, 3).map((line, i) => (
                    <li key={i}>{line}</li>
                  ))}
                </ul>
              </div>
            ) : null}
            <div>
              <p className="folio">Tell the Brain</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {FEEDBACK.map((f) => (
                  <button
                    key={f.label}
                    type="button"
                    onClick={() => void feedback(f.label)}
                    className="rounded-full border border-border px-2.5 py-1 font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted transition-colors hover:border-text hover:text-text"
                  >
                    {f.label}
                  </button>
                ))}
              </div>
              {sent ? (
                <p className="mt-2 text-xs text-muted">Noted — future discoveries will lean away from this.</p>
              ) : null}
            </div>
            <Button onClick={() => make(open.id as string)}>Make this video</Button>
          </div>
        ) : null}
      </Dialog>
    </div>
  );
}
