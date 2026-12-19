"use client";

/**
 * Mission 029 — Discover.
 *
 * The owner's feedback: the old feed was a congested grid of text-heavy cards
 * with a narrow preview dialog. This is the opposite: one large, real visual
 * preview for the lead idea, then a calm list of the rest. Metadata appears
 * once, in readable type; the repeated mono label rows are gone.
 *
 * A preview is never invented. When a concept has an approved, certified
 * demonstration it is shown large; when it does not, the panel says so and
 * offers to prepare it. An idea is only "Ready" when its script and
 * demonstration actually exist (see `ready_blockers` in the API).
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
  return `${pick.total_minutes} min · ${pick.format.label}`;
}

/** One quiet line: lane, freshness, sources. No mono label stack. */
function Meta({ pick }: { pick: DailyPick }) {
  const lane = LANE[pick.lane] ?? LANE.idea;
  const fresh = pick.freshness;
  return (
    <p className="text-sm text-muted">
      <span className="font-medium text-text">{lane.label}</span>
      <span aria-hidden="true"> · </span>
      {fresh?.label ?? "Earlier"}
      {fresh?.date ? ` · ${fresh.date}` : ""}
      {pick.source_count ? (
        <>
          <span aria-hidden="true"> · </span>
          {pick.source_count} source{pick.source_count === 1 ? "" : "s"}
        </>
      ) : null}
    </p>
  );
}

/** The large visual area. A real demonstration when one is approved; an honest
 *  illustrated treatment when one is not. Never a fabricated thumbnail. */
function Visual({ pick, prepare, busy, compact = false }: { pick: DailyPick; prepare?: () => void; busy?: boolean; compact?: boolean }) {
  if (pick.preview) {
    return (
      <iframe
        src={pick.preview as string}
        title={`Prepared demonstration for ${pick.title}`}
        className="h-full w-full border-0"
        loading="lazy"
        sandbox="allow-scripts"
      />
    );
  }
  if (compact) {
    return (
      <div className="flex h-full w-full flex-col justify-between bg-surface-2 p-3 text-text">
        <span className="h-1.5 w-1.5 rounded-full bg-hi" aria-hidden="true" />
        <p className="text-[0.6875rem] leading-[1.3] text-text/60">Demonstration not prepared</p>
      </div>
    );
  }
  return (
    <div className="flex h-full w-full flex-col justify-between bg-surface-2 p-6 text-text sm:p-8">
      <div className="flex items-center gap-3">
        <span className="h-2 w-2 rounded-full bg-hi" aria-hidden="true" />
        <p className="text-sm text-text/70">{pick.format.label}</p>
      </div>
      <div>
        <p className="max-w-[22ch] text-2xl font-medium leading-[1.1] tracking-[-0.02em] sm:text-3xl">
          {pick.viewer_sees ?? pick.title}
        </p>
        <p className="mt-4 text-sm text-text/60">Demonstration not prepared yet.</p>
        {prepare ? (
          // The card's own action row already carries this on every viewport;
          // inside the panel it only fits at sm and up.
          <div className="mt-4 hidden sm:block">
            <Button onClick={prepare} disabled={busy}>
              {busy ? "Preparing…" : "Prepare demonstration"}
            </Button>
          </div>
        ) : null}
      </div>
    </div>
  );
}

/** An unavailable model is a connection state, not a creator error. */
function prepareErrorText(e: unknown): string {
  const msg = e instanceof Error ? e.message : "";
  if (/model.*unavailable|unavailable.*model|no inference|not configured|could not be reached/i.test(msg)) {
    return "Preparing a demonstration needs your computer's AI, which is not connected right now. You can record it yourself, or connect a device in Settings.";
  }
  return msg || "Could not prepare the demonstration";
}

function Lead({
  pick,
  onMake,
  onPreview,
  onPrepare,
  preparing,
}: {
  pick: DailyPick;
  onMake: (id: string) => void;
  onPreview: (pick: DailyPick) => void;
  onPrepare?: () => void;
  preparing?: boolean;
}) {
  const ready = pick.prep_ready && !(pick.ready_blockers?.length);
  return (
    <article className="overflow-hidden rounded-lg border border-border bg-surface">
      <div className="grid gap-6 p-5 sm:p-8 lg:grid-cols-[1.5fr_1fr] lg:gap-10">
        <div className="relative aspect-video self-start overflow-hidden rounded-md border border-border bg-surface-2">
          <Visual pick={pick} prepare={onPrepare} busy={preparing} />
        </div>
        <div className="flex flex-col justify-center gap-5">
          <div>
            <Meta pick={pick} />
            <h3 className="mt-3 text-2xl font-medium leading-[1.1] tracking-[-0.02em] sm:text-[2rem]">
              {pick.title}
            </h3>
          </div>
          <p className="max-w-[52ch] text-[0.9375rem] leading-[1.55] text-muted">
            {pick.why_interesting}
          </p>
          <p className="text-sm text-muted">
            <span className="text-text">{effort(pick)}</span>
            <span aria-hidden="true"> · </span>
            {FACE[pick.face_camera] ?? pick.face_camera}
          </p>
          <div className="flex flex-wrap items-center gap-3">
            <Button onClick={() => onMake(pick.id as string)}>Make this video</Button>
            {!ready ? (
              <Button variant="outline" onClick={onPrepare} disabled={preparing}>
                {preparing ? "Preparing…" : "Prepare demonstration"}
              </Button>
            ) : null}
            <Button variant="ghost" onClick={() => onPreview(pick)}>
              Preview
            </Button>
            <Status kind={ready ? "done" : "preview"}>{ready ? "Ready" : "Prepare"}</Status>
          </div>
        </div>
      </div>
    </article>
  );
}

function Row({
  pick,
  onMake,
  onPreview,
  onPrepare,
  preparing,
}: {
  pick: DailyPick;
  onMake: (id: string) => void;
  onPreview: (pick: DailyPick) => void;
  onPrepare?: () => void;
  preparing?: boolean;
}) {
  const ready = pick.prep_ready && !(pick.ready_blockers?.length);
  return (
    <li className="flex flex-col gap-4 border-b border-border py-5 first:pt-0 last:border-b-0 sm:flex-row sm:gap-5">
      <div className="relative aspect-video w-full shrink-0 self-start overflow-hidden rounded-md border border-border bg-surface-2 sm:w-40 lg:w-52">
        <Visual pick={pick} prepare={onPrepare} busy={preparing} compact />
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <Meta pick={pick} />
            <h3 className="mt-1.5 text-lg font-medium leading-tight tracking-[-0.01em]">
              {pick.title}
            </h3>
          </div>
          <Status kind={ready ? "done" : "preview"}>{ready ? "Ready" : "Prepare"}</Status>
        </div>
        <p className="max-w-[62ch] text-sm leading-[1.5] text-muted">{pick.why_interesting}</p>
        <div className="mt-auto flex flex-wrap items-center gap-3 pt-1">
          {ready ? (
            <Button size="sm" onClick={() => onMake(pick.id as string)}>
              Make this video
            </Button>
          ) : (
            <Button size="sm" onClick={onPrepare} disabled={preparing}>
              {preparing ? "Preparing…" : "Prepare"}
            </Button>
          )}
          <Button size="sm" variant="outline" onClick={() => onPreview(pick)}>
            Preview
          </Button>
          {!ready ? (
            <button
              type="button"
              onClick={() => onMake(pick.id as string)}
              className="text-sm font-medium text-muted underline underline-offset-4 transition-colors hover:text-text"
            >
              Make this video
            </button>
          ) : null}
          <span className="text-sm text-muted">{effort(pick)}</span>
        </div>
      </div>
    </li>
  );
}

export function DiscoverFeed({ channelId }: { channelId: string | null }) {
  const [items, setItems] = useState<DailyPick[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<DailyPick | null>(null);
  const [sent, setSent] = useState<string | null>(null);
  const [preparing, setPreparing] = useState<string | null>(null);
  const [prepareError, setPrepareError] = useState<string | null>(null);
  const [runError, setRunError] = useState<string | null>(null);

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
    setRunError(null);
    try {
      await channelApi.runDaily(channelId);
      // The pipeline is durable; the feed catches up when it lands.
      setTimeout(() => void load(), 4000);
    } catch (e) {
      // A dead button is a defect: say what the server said, in the feed.
      setRunError(e instanceof Error ? e.message : "Discovery could not run");
    } finally {
      setBusy(false);
    }
  };

  const make = (id: string) => {
    window.location.href = `/create?idea=${id}`;
  };

  const prepare = async (pick: DailyPick) => {
    if (!pick.id) return;
    setPreparing(pick.id);
    setPrepareError(null);
    try {
      await executionApi.prepareDemo(pick.id);
      await load();
      const fresh = await executionApi.discover(channelId ?? undefined);
      const prepared = (fresh.items ?? []).find((i) => i.id === pick.id);
      if (prepared?.preview) setOpen(prepared);
    } catch (e) {
      setPrepareError(prepareErrorText(e));
    } finally {
      setPreparing(null);
    }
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
        <h2 className="text-base font-semibold">Discover</h2>
        <p className="mt-2 text-sm leading-[1.5] text-muted">
          Add a channel and its interests, then the Brain can find today’s opportunities.
        </p>
        <div className="mt-5">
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

  const [lead, ...rest] = concepts;

  return (
    <div className="flex flex-col gap-10">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="app-h1 max-w-[24ch]">What is worth making today</h1>
          <p className="mt-3 max-w-[58ch] text-[0.9375rem] leading-[1.55] text-muted">
            {concepts.length
              ? `${concepts.length} ${concepts.length === 1 ? "idea" : "ideas"} checked against what you can actually film today.`
              : "No fresh ideas yet. Run today’s discovery and the Brain will look for opportunities."}
          </p>
        </div>
        <Button size="sm" variant="outline" onClick={() => void run()} disabled={busy}>
          {busy ? "Discovering…" : "Run today’s discovery"}
        </Button>
      </header>

      {runError ? (
        <p className="text-sm text-danger" role="status">{runError}</p>
      ) : null}

      {error ? (
        <Card>
          <p className="text-sm text-danger">{error}</p>
          <div className="mt-4">
            <Button size="sm" variant="outline" onClick={() => void load()}>
              Retry
            </Button>
          </div>
        </Card>
      ) : null}

      {prepareError ? (
        <Card>
          <p className="text-sm text-danger">{prepareError}</p>
        </Card>
      ) : null}

      {concepts.length === 0 && !error ? (
        <Card>
          <p className="text-sm leading-[1.5] text-muted">
            The Brain has not found a fresh opportunity yet. Run today’s discovery, or open the
            Library to continue a saved idea.
          </p>
        </Card>
      ) : null}

      {lead ? (
        <Lead
          pick={lead}
          onMake={make}
          onPreview={setOpen}
          onPrepare={() => void prepare(lead)}
          preparing={preparing === lead.id}
        />
      ) : null}

      {rest.length ? (
        <ul className="flex flex-col" aria-label="More discoveries">
          {rest.map((pick) => (
            <Row
              key={pick.id}
              pick={pick}
              onMake={make}
              onPreview={setOpen}
              onPrepare={() => void prepare(pick)}
              preparing={preparing === pick.id}
            />
          ))}
        </ul>
      ) : null}

      <Dialog
        open={open !== null}
        onClose={() => {
          setOpen(null);
          setSent(null);
        }}
        title={open?.title ?? ""}
        wide
      >
        {open ? (
          <div className="flex flex-col gap-5">
            <div className="relative aspect-video overflow-hidden rounded-md border border-border bg-surface-2">
              <Visual pick={open} />
            </div>
            <Meta pick={open} />
            <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
              {open.why_interesting}
            </p>
            <p className="text-sm text-muted">
              <span className="text-text">{effort(open)}</span>
              <span aria-hidden="true"> · </span>
              {FACE[open.face_camera] ?? open.face_camera}
              <span aria-hidden="true"> · </span>
              {open.viewer_sees ? `You show: ${open.viewer_sees}` : null}
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <Button onClick={() => make(open.id as string)}>Make this video</Button>
              <Status kind={open.prep_ready && !open.ready_blockers?.length ? "done" : "preview"}>
                {open.prep_ready && !open.ready_blockers?.length ? "Ready" : "Prepare"}
              </Status>
            </div>
            <div>
              <p className="text-sm text-muted">Tell the Brain</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {FEEDBACK.map((f) => (
                  <button
                    key={f.label}
                    type="button"
                    onClick={() => void feedback(f.label)}
                    className="rounded-full border border-border px-3 py-1.5 text-xs text-muted transition-colors hover:border-text hover:text-text"
                  >
                    {f.label}
                  </button>
                ))}
              </div>
              {sent ? (
                <p className="mt-2 text-sm text-muted">
                  Noted — future discoveries will lean away from this.
                </p>
              ) : null}
            </div>
          </div>
        ) : null}
      </Dialog>
    </div>
  );
}
