"use client";

/**
 * Mission 027 — Discover.
 *
 * The owner's feedback: the old Today dashboard was a congested admin surface
 * with one recommendation and a pile of operational cards. Discover is the
 * opposite: an editorial daily feed of a few genuinely different video
 * concepts, each with a real preview, the premise, the effort and the camera
 * need, and one obvious way in.
 *
 * The feed never invents a concept to fill a slot. When the evidence supports
 * fewer than seven, it shows fewer and says why.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { executionApi, type DailyPick } from "@/lib/execution-api";
import { Button, Card, Skeleton, Status } from "@/components/ui";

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

function effort(pick: DailyPick) {
  return `~${pick.total_minutes} min · ${pick.format.label}`;
}

function ConceptCard({
  pick,
  lead,
  onMake,
}: {
  pick: DailyPick;
  lead?: boolean;
  onMake: (id: string) => void;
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

      <p className={`mt-2 text-muted ${lead ? "text-[0.95rem]" : "text-[0.85rem]"}`}>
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
      await fetch(`/api/me/channels/${channelId}/daily/run`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: "{}",
      });
      // The pipeline is durable; the feed catches up when it lands.
      setTimeout(() => void load(), 4000);
    } finally {
      setBusy(false);
    }
  };

  const make = (id: string) => {
    window.location.href = `/create?idea=${id}`;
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
            discovery, or open the Library to continue an saved idea.
          </p>
        </Card>
      ) : null}

      {concepts.length ? (
        <div className="grid gap-4 md:grid-cols-2">
          {concepts.map((pick, i) => (
            <ConceptCard key={pick.id} pick={pick} lead={i === 0} onMake={make} />
          ))}
        </div>
      ) : null}
    </div>
  );
}