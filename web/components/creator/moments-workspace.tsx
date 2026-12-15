"use client";

/**
 * Mission 023 — the moments workspace.
 *
 * The detector already found real windows in the real take. This is the surface
 * the creator was missing: a frame to recognise, a decision to record, a range
 * to adjust, and a way to turn a window into an opening without watching the
 * whole recording. Every card is a real source range; a take with no detected
 * moment says so instead of showing invented cards.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { momentsApi, type Moment, type Opening } from "@/lib/execution-api";
import { Button, Card, Skeleton, Status } from "@/components/ui";

const DECISIONS: { id: string; label: string }[] = [
  { id: "useful", label: "Useful" },
  { id: "surprising", label: "Surprising" },
  { id: "important", label: "Result" },
  { id: "failed", label: "Failed take" },
  { id: "uninteresting", label: "Not for me" },
];

function clock(seconds: number) {
  const s = Math.max(0, seconds);
  return `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
}

export function MomentsWorkspace({
  ideaId,
  recordingId,
  onOpenStudio,
}: {
  ideaId: string;
  recordingId: string | null;
  onOpenStudio?: () => void;
}) {
  const [moments, setMoments] = useState<Moment[] | null>(null);
  const [openings, setOpenings] = useState<Opening[]>([]);
  const [duration, setDuration] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [selected, setSelected] = useState<Moment | null>(null);
  const [range, setRange] = useState<{ start: number; end: number } | null>(null);
  const [proposing, setProposing] = useState(false);

  const load = useCallback(async () => {
    if (!recordingId) {
      setMoments([]);
      return;
    }
    try {
      const data = await momentsApi.list(recordingId);
      setMoments(data.moments);
      setDuration(data.recording.duration_seconds);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "unavailable");
    }
  }, [recordingId]);

  const loadOpenings = useCallback(async () => {
    try {
      const data = await momentsApi.openings(ideaId);
      setOpenings(data.items);
    } catch {
      setOpenings([]);
    }
  }, [ideaId]);

  useEffect(() => {
    void load();
    void loadOpenings();
  }, [load, loadOpenings]);

  const decide = async (moment: Moment, decision: string) => {
    setBusy(moment.id + decision);
    try {
      await momentsApi.decide(moment.id, decision);
      // The choice is a real signal: useful/surprising/result teach the model
      // what this creator keeps; a rejection teaches what they do not.
      await momentsApi.learn(
        ideaId,
        decision === "uninteresting" || decision === "failed"
          ? "moment_rejected" : "moment_useful",
      ).catch(() => null);
      setMoments((prev) =>
        (prev ?? []).map((m) => (m.id === moment.id ? { ...m, decision } : m)),
      );
      setSelected((prev) => (prev?.id === moment.id ? { ...prev, decision } : prev));
    } finally {
      setBusy(null);
    }
  };

  const propose = async () => {
    setProposing(true);
    try {
      const data = await momentsApi.propose(ideaId);
      setOpenings(data.items);
    } finally {
      setProposing(false);
    }
  };

  const choose = async (opening: Opening) => {
    const data = await momentsApi.choose(opening.id);
    setOpenings(data.items);
    await momentsApi.learn(ideaId, "opening_chosen").catch(() => null);
  };

  const play = (moment: Moment) => {
    setSelected(moment);
    setRange({ start: moment.start, end: moment.end });
  };

  const source = recordingId ? momentsApi.recordingFile(recordingId) : null;
  const playable = useMemo(
    () => (selected && range && source ? `${source}#t=${range.start},${range.end}` : null),
    [selected, range, source],
  );

  if (!recordingId) {
    return (
      <Card>
        <h2 className="text-sm font-semibold">Moments</h2>
        <p className="mt-1 text-xs text-muted">
          No recording yet. Record the demonstration or import a take, then the
          Brain can find the real moments in it.
        </p>
        <div className="mt-4">
          <Button size="sm" onClick={onOpenStudio}>
            Go to Record
          </Button>
        </div>
      </Card>
    );
  }

  if (moments === null) return <Skeleton className="h-64" />;

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold">Moments</h2>
            <p className="mt-1 text-xs text-muted">
              {moments.length
                ? `${moments.length} real windows detected in ${clock(duration)} of footage.`
                : "No moments detected yet. Analyse the footage first."}
            </p>
          </div>
          <Status kind={moments.length ? "live" : "muted"}>
            {moments.length ? "Ready to review" : "Waiting for analysis"}
          </Status>
        </div>
        {error ? <p className="mt-2 text-xs text-danger">{error}</p> : null}
      </Card>

      {moments.length === 0 ? (
        <Card>
          <p className="text-xs text-muted">
            The detector found nothing yet. Run the analysis, then come back —
            the moments will be real windows from this take.
          </p>
        </Card>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {moments.map((moment) => (
            <Card key={moment.id} className="p-3">
              <div className="flex gap-3">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={momentsApi.frame(moment.id)}
                  alt={`Frame at ${clock(moment.start)}`}
                  className="h-20 w-32 flex-none rounded-lg object-cover ring-1 ring-border"
                />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[0.7rem] text-muted">
                      {clock(moment.start)}–{clock(moment.end)}
                    </span>
                    <span className="text-[0.65rem] uppercase tracking-[0.14em] text-muted">
                      {moment.source}
                    </span>
                  </div>
                  <p className="mt-1 line-clamp-2 text-xs text-text">
                    {(moment.reasons ?? []).join(" · ") || "A detected window."}
                  </p>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    <Button size="sm" variant="outline" onClick={() => play(moment)}>
                      Play
                    </Button>
                    {DECISIONS.slice(0, 3).map((d) => (
                      <Button
                        key={d.id}
                        size="sm"
                        variant={moment.decision === d.id ? "primary" : "ghost"}
                        disabled={busy === moment.id + d.id}
                        onClick={() => decide(moment, d.id)}
                      >
                        {d.label}
                      </Button>
                    ))}
                  </div>
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      {selected && playable ? (
        <Card>
          <div className="flex items-center justify-between gap-3">
            <h3 className="text-xs font-semibold">Selected range</h3>
            <span className="font-mono text-[0.7rem] text-muted">
              {clock(range?.start ?? 0)}–{clock(range?.end ?? 0)}
            </span>
          </div>
          <video
            key={playable}
            src={playable}
            controls
            className="mt-2 max-h-64 w-full rounded-lg bg-bg"
          />
          <div className="mt-3 flex flex-wrap items-end gap-2">
            <label className="text-[0.65rem] uppercase tracking-[0.14em] text-muted">
              Start
              <input
                type="number"
                step="0.1"
                min={0}
                max={duration}
                value={range?.start ?? 0}
                onChange={(e) =>
                  setRange((r) => ({ start: Number(e.target.value), end: r?.end ?? 0 }))
                }
                className="mt-1 block w-20 rounded-lg border border-border bg-surface px-2 py-1.5 font-mono text-xs text-text"
              />
            </label>
            <label className="text-[0.65rem] uppercase tracking-[0.14em] text-muted">
              End
              <input
                type="number"
                step="0.1"
                min={0}
                max={duration}
                value={range?.end ?? 0}
                onChange={(e) =>
                  setRange((r) => ({ start: r?.start ?? 0, end: Number(e.target.value) }))
                }
                className="mt-1 block w-20 rounded-lg border border-border bg-surface px-2 py-1.5 font-mono text-xs text-text"
              />
            </label>
            <Button size="sm" variant="outline" onClick={() => play(selected)}>
              Play range
            </Button>
            <Button size="sm" onClick={propose} disabled={proposing}>
              {proposing ? "Proposing…" : "Propose openings"}
            </Button>
          </div>
        </Card>
      ) : null}

      {openings.length ? (
        <Card>
          <div className="flex items-center justify-between gap-3">
            <h3 className="text-xs font-semibold">Alternative openings</h3>
            <span className="text-[0.65rem] uppercase tracking-[0.14em] text-muted">
              real ranges · original plan untouched
            </span>
          </div>
          <div className="mt-3 grid gap-3 md:grid-cols-3">
            {openings.map((opening) => (
              <div
                key={opening.id}
                className={`rounded-xl p-2 ring-1 ${
                  opening.chosen ? "ring-hi" : "ring-border"
                }`}
              >
                <video
                  src={`${source}#t=${opening.start},${opening.end}`}
                  controls
                  preload="metadata"
                  className="h-28 w-full rounded-lg bg-bg object-cover"
                />
                <p className="mt-2 text-xs font-medium">{opening.label}</p>
                <p className="mt-0.5 text-[0.68rem] text-muted">
                  {clock(opening.start)}–{clock(opening.end)} · {opening.rationale}
                </p>
                <Button
                  size="sm"
                  variant={opening.chosen ? "primary" : "outline"}
                  className="mt-2 w-full"
                  onClick={() => choose(opening)}
                >
                  {opening.chosen ? "Chosen" : "Use this opening"}
                </Button>
              </div>
            ))}
          </div>
        </Card>
      ) : null}
    </div>
  );
}