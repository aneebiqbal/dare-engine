"use client";

/**
 * Reference creators and their evidence-backed editorial profiles (round 4, agent B).
 *
 * Every claim lists the public videos behind it. Caveats are always shown:
 * view counts do not prove causation, and CTR / retention / revenue /
 * audience overlap are never stated. Profiles built from recorded fixtures
 * are labelled as such.
 *
 * Props:
 *   channelId      the creator channel.
 *   allowFixtures  optional; show "Load recorded fixtures" (development stacks only;
 *                  the server refuses it elsewhere).
 *   onChanged      optional; called after discovery or dismissal (e.g. reload a playbook).
 */
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, Notice, Skeleton, useToast } from "../ui";
import { errorMessage, personaApi, type Claim, type CompetitorProfile, type CompetitorView, type DiscoverResult, type VideoRef } from "./api";

const SECTIONS: [keyof NonNullable<CompetitorProfile["profile"]["claims"]>, string][] = [
  ["topic_selection", "Topic selection"],
  ["premise_patterns", "Premise patterns"],
  ["humor", "Humour"],
  ["formats", "Formats and cadence"],
  ["title_patterns", "Title patterns"],
  ["hooks", "Hooks (from title framing)"],
  ["thumbnail_composition", "Thumbnails"],
  ["production_complexity", "Production complexity"],
];

function VideoLinks({ refs }: { refs: VideoRef[] }) {
  if (!refs?.length) return null;
  return (
    <ul className="mt-0.5 flex flex-col gap-0.5 border-l border-border pl-3 text-[11px] text-muted">
      {refs.map((v) => (
        <li key={v.id}>
          <a href={v.url} target="_blank" rel="noreferrer noopener" className="underline">
            {v.title}
          </a>
          {typeof v.views === "number" ? ` · ${v.views.toLocaleString()} public views` : ""}
          {typeof v.relative === "number" ? ` · ${v.relative}× channel median/day` : ""}
        </li>
      ))}
    </ul>
  );
}

function ClaimItem({ c }: { c: Claim }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="py-1">
      <button className="text-left text-sm hover:underline" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        {c.claim}
      </button>
      {open ? <VideoLinks refs={c.evidence} /> : null}
    </li>
  );
}

function ProfileCard({ p, onDismiss, busy }: { p: CompetitorProfile; onDismiss: () => void; busy: boolean }) {
  const [open, setOpen] = useState(false);
  const prof = p.profile;
  const perf = prof.performance_context;
  return (
    <Card className="flex flex-col gap-3" >
      <div className="flex flex-wrap items-start justify-between gap-2" data-competitor={p.external_id}>
        <div className="flex flex-col gap-1">
          <a href={p.source_url ?? "#"} target="_blank" rel="noreferrer noopener" className="text-sm font-semibold underline">
            {p.display_name ?? p.external_id}
          </a>
          <div className="flex flex-wrap gap-2">
            {p.origin === "fixture" ? <Badge tone="danger">recorded fixture — not live data</Badge> : <Badge tone="success">YouTube public metadata</Badge>}
            {p.niche ? <Badge>{p.niche} lens</Badge> : null}
            {prof.exploratory ? <Badge tone="needs">exploratory · {prof.sampled_videos} videos</Badge> : <Badge>{prof.sampled_videos} videos sampled</Badge>}
          </div>
          {p.discovered_by.queries?.length ? <p className="text-[11px] text-muted">Found by searching: {p.discovered_by.queries.join(", ")}</p> : null}
        </div>
        <div className="flex gap-2">
          <Button size="sm" variant="ghost" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
            {open ? "Hide profile" : "Editorial profile"}
          </Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={onDismiss}>
            Not relevant
          </Button>
        </div>
      </div>
      {prof.principles?.length ? (
        <div>
          <span className="folio">Principles worth learning (paraphrased, never copied)</span>
          <ul className="mt-1 flex flex-col gap-1">
            {prof.principles.map((pr, i) => (
              <li key={i} className="text-sm">
                {pr.principle}
                <span className="block text-[11px] text-muted">because: {pr.from}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {open ? (
        <div className="flex flex-col gap-3">
          {prof.unavailable ? <Notice>{prof.unavailable}</Notice> : null}
          {SECTIONS.map(([key, label]) =>
            prof.claims[key]?.length ? (
              <div key={key}>
                <span className="folio">{label}</span>
                <ul>
                  {prof.claims[key]!.map((c, i) => (
                    <ClaimItem key={i} c={c} />
                  ))}
                </ul>
              </div>
            ) : null,
          )}
          {perf ? (
            <div>
              <span className="folio">Strong, ordinary and weaker videos (against this channel&apos;s own median)</span>
              <p className="text-[11px] text-muted">{perf.note}</p>
              {perf.above_median?.length ? (
                <>
                  <p className="mt-1 text-xs">Above median</p>
                  <VideoLinks refs={perf.above_median} />
                </>
              ) : null}
              {perf.ordinary?.length ? (
                <>
                  <p className="mt-1 text-xs">Ordinary</p>
                  <VideoLinks refs={perf.ordinary} />
                </>
              ) : null}
              {perf.below_median?.length ? (
                <>
                  <p className="mt-1 text-xs">Below median</p>
                  <VideoLinks refs={perf.below_median} />
                </>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}

export function CompetitorProfiles({
  channelId,
  allowFixtures = false,
  onChanged,
}: {
  channelId: string;
  allowFixtures?: boolean;
  onChanged?: () => void;
}) {
  const toast = useToast();
  const [view, setView] = useState<CompetitorView | null>(null);
  const [last, setLast] = useState<DiscoverResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setView(await personaApi.competitors(channelId));
      setError(null);
    } catch (e) {
      setError(errorMessage(e, "Could not load reference creators"));
    }
  }, [channelId]);
  useEffect(() => {
    void load();
  }, [load]);

  const discover = async (mode: "live" | "fixture") => {
    setBusy(true);
    try {
      const res = await personaApi.discover(channelId, mode);
      setLast(res);
      await load();
      toast(res.status === "ok" ? `Profiled ${res.profiles.length} reference creators` : `Discovery: ${res.status.replace(/_/g, " ")}`);
      onChanged?.();
    } catch (e) {
      setError(errorMessage(e, "Discovery failed"));
    } finally {
      setBusy(false);
    }
  };

  if (!view && !error) return <Skeleton className="h-40" />;
  return (
    <section className="flex flex-col gap-3" aria-label="Reference creators">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold">Reference creators</h2>
          <p className="text-xs text-muted">
            Tech, education, entertainment and gaming creators near your subjects. At most {view?.limits.max_searches ?? 1} search and{" "}
            {view?.limits.max_creators ?? 3} creators per run ({view?.limits.unit_cap ?? 107} YouTube units).
          </p>
        </div>
        <div className="flex gap-2">
          <Button size="sm" disabled={busy} onClick={() => void discover("live")}>
            Find reference creators
          </Button>
          {allowFixtures ? (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => void discover("fixture")}>
              Load recorded fixtures
            </Button>
          ) : null}
        </div>
      </header>
      {error ? <Notice tone="warn">{error}</Notice> : null}
      {last && last.status !== "ok" ? (
        <Notice>
          {last.detail ?? `Discovery finished: ${last.status.replace(/_/g, " ")}.`} {last.units} YouTube units used, {last.calls} calls.
        </Notice>
      ) : null}
      <ul className="flex flex-col gap-1 text-[11px] text-muted" aria-label="Caveats">
        {(view?.caveats ?? []).map((c, i) => (
          <li key={i}>• {c}</li>
        ))}
      </ul>
      {view && !view.profiles.length ? <Notice>No reference creators yet. Nothing is shown until real public data (or a labelled fixture) is loaded.</Notice> : null}
      {view?.profiles.map((p) => (
        <ProfileCard
          key={p.id}
          p={p}
          busy={busy}
          onDismiss={() =>
            void personaApi
              .dismiss(channelId, p.id)
              .then(() => load())
              .then(() => onChanged?.())
          }
        />
      ))}
    </section>
  );
}
