"use client";

import { useCallback, useEffect, useState } from "react";
import { channelApi, type Direction, type DirectionsView } from "@/lib/channel-api";
import { errorMessage } from "@/lib/research-api";
import { AutonomousResearchStatus } from "./autonomous-research-status";
import { Badge, Button, Skeleton, useToast } from "./ui";

const CONFIDENCE_TONE = { high: "success", medium: "accent", low: "muted" } as const;

/* The channel's research directions, built from its approved strategy. Each
   card says what the opportunity is, why it fits, what the audience needs and
   what the evidence is. Nothing here starts work unless the creator asks. */
export function ChannelDirections({
  channelId,
  onResearch,
}: {
  channelId: string;
  onResearch: () => void;
}) {
  const toast = useToast();
  const [view, setView] = useState<DirectionsView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(() => {
    channelApi
      .directions(channelId)
      .then((v) => {
        setView(v);
        setError(null);
      })
      .catch((e) => setError(errorMessage(e, "Could not load research directions")));
  }, [channelId]);

  useEffect(load, [load]);

  async function rebuild() {
    setBusy("refresh");
    try {
      setView(await channelApi.refreshDirections(channelId));
    } catch (e) {
      toast(errorMessage(e, "Could not rebuild the directions"), "danger");
    } finally {
      setBusy(null);
    }
  }

  async function toggleFavorite(d: Direction) {
    setBusy(`fav:${d.id}`);
    try {
      await channelApi.favoriteDirection(channelId, d.id, !d.favorite);
      load();
    } catch (e) {
      toast(errorMessage(e, "Could not update the favourite"), "danger");
    } finally {
      setBusy(null);
    }
  }

  async function research(ids: string[], label: string) {
    setBusy(`research:${label}`);
    try {
      if (ids.length === 1) await channelApi.research(channelId, { interest_id: ids[0] });
      else await channelApi.researchBatch(channelId, { interest_ids: ids });
      toast(`Started new research: ${label}`, "success");
      onResearch();
    } catch (e) {
      toast(errorMessage(e, "Could not start research"), "danger");
    } finally {
      setBusy(null);
    }
  }

  const directions = view?.directions ?? [];
  const favorites = directions.filter((d) => d.favorite);

  return (
    <section className="flex flex-col gap-3 rounded-md bg-surface p-5 ring-surface" aria-labelledby="directions-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="directions-title" className="text-base font-semibold">
            Research directions
          </h2>
          <p className="text-xs text-muted">
            {view?.strategy_version
              ? `From your approved strategy (version ${view.strategy_version}). ${view.count} of ${view.target}.`
              : "Built from your approved strategy."}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {favorites.length > 0 ? (
            <Button
              variant="outline"
              disabled={busy !== null}
              onClick={() => research(favorites.map((d) => d.id), `${favorites.length} favourite direction(s)`)}
            >
              Run new research on favourites
            </Button>
          ) : null}
          <Button variant="ghost" disabled={busy !== null} onClick={rebuild}>
            {busy === "refresh" ? "Rebuilding…" : "Rebuild from strategy"}
          </Button>
        </div>
      </div>

      {error ? <p className="text-sm text-danger">{error}</p> : null}
      {view === null && !error ? <Skeleton className="h-24" /> : null}
      {view ? (
        <AutonomousResearchStatus
          channelId={channelId}
          strategyApproved={Boolean(view.strategy_version)}
        />
      ) : null}
      {view?.insufficient ? <p className="text-xs text-muted">{view.insufficient}</p> : null}

      <ol className="grid gap-3 md:grid-cols-2">
        {directions.map((d) => (
          <li key={d.id} className="flex flex-col gap-2 rounded-md border border-border p-4">
            <div className="flex items-start justify-between gap-3">
              <p className="text-sm font-semibold">{d.label}</p>
              <button
                type="button"
                aria-pressed={d.favorite}
                aria-label={d.favorite ? `Remove ${d.label} from favourites` : `Favourite ${d.label}`}
                disabled={busy !== null}
                onClick={() => toggleFavorite(d)}
                className={`text-lg leading-none ${d.favorite ? "text-accent" : "text-muted hover:text-text"}`}
              >
                {d.favorite ? "★" : "☆"}
              </button>
            </div>
            <p className="text-xs">{d.opportunity}</p>
            <dl className="grid gap-1 text-xs">
              <div>
                <dt className="inline font-medium">Audience: </dt>
                <dd className="inline text-muted">{d.audience_problem}</dd>
              </div>
              <div>
                <dt className="inline font-medium">Why it fits: </dt>
                <dd className="inline text-muted">{d.fit}</dd>
              </div>
              <div>
                <dt className="inline font-medium">Feasibility: </dt>
                <dd className="inline text-muted">{d.feasibility}</dd>
              </div>
              <div>
                <dt className="inline font-medium">Effort: </dt>
                <dd className="inline text-muted">{d.effort}</dd>
              </div>
            </dl>
            <details className="text-xs">
              <summary className="cursor-pointer text-muted">
                Evidence ({d.signals.length}) and research questions ({d.research_questions.length})
              </summary>
              <ul className="mt-1 list-disc pl-4 text-muted">
                {d.signals.map((s, i) => (
                  <li key={`s${i}`}>
                    {s.text}
                    {s.at ? ` · ${s.at}` : ""}
                  </li>
                ))}
              </ul>
              <ul className="mt-1 list-decimal pl-4">
                {d.research_questions.map((q) => (
                  <li key={q}>{q}</li>
                ))}
              </ul>
            </details>
            <div className="mt-auto flex flex-wrap items-center justify-between gap-2 pt-1">
              <Badge tone={CONFIDENCE_TONE[d.confidence]}>{`${d.confidence} confidence`}</Badge>
              <Button
                variant="outline"
                disabled={busy !== null || d.status !== "active"}
                onClick={() => research([d.id], d.label)}
              >
                {d.last_researched_at ? "Run new research" : "Research this"}
              </Button>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}
