"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, type Clip } from "@/lib/api";
import { NextStep } from "./next-step";
import { Card, Notice, PageState, Progress } from "@/components/ui";
import { Metric, StatusBadge, WorkHeader } from "./work";
import { Thumb } from "./media";

export function Clips({ initial }: { initial: Clip[] }) {
  const [clips, setClips] = useState(initial);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const res = await api.clips("?page_size=50");
      setClips(res.items);
      return res.items;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load clips");
      return [];
    }
  }, []);

  // Poll while anything is rendering.
  useEffect(() => {
    if (!clips.some((c) => !["ready", "approved", "posted", "discarded"].includes(c.state))) return;
    const timer = setInterval(() => void refresh(), 3000);
    return () => clearInterval(timer);
  }, [clips, refresh]);

  const needsCommentary = clips.find((c) => c.state === "ready" && !c.commentary);
  const firstReady = clips.find((c) => c.state === "ready" || c.state === "approved");

  const emptyAction = (
    <div className="flex flex-wrap gap-2">
      <Link
        href="/production"
        className="rounded-full bg-hi px-4 py-2 text-sm font-medium text-hi-ink"
      >
        Open Production
      </Link>
      <Link
        href="/research/ideas"
        className="rounded-full border border-text px-4 py-2 text-sm font-[560] text-text transition hover:bg-surface-2"
      >
        Browse ideas
      </Link>
    </div>
  );

  return (
    <div className="flex flex-col gap-6">
      <WorkHeader
        eyebrow="Library"
        title="Finished Shorts"
        status={clips.some((c) => !["ready", "approved", "posted", "discarded"].includes(c.state)) ? "running" : "idle"}
        actions={
          <div className="flex items-center gap-4">
            <Metric label="Total" value={clips.length} />
            <Metric label="Ready" value={clips.filter((c) => c.state === "ready" || c.state === "approved").length} />
          </div>
        }
      />

      <PageState
        loading={false}
        error={error}
        empty={clips.length === 0}
        emptyTitle="Nothing in your library yet"
        emptyBody="Record from Production after you approve an idea, or open Research to pick a script worth filming."
        emptyAction={emptyAction}
      >
        <Card>
          <ul className="flex flex-col">
            {clips.map((clip) => (
              <li
                key={clip.id}
                className="flex flex-col gap-4 border-b border-border py-4 last:border-0 sm:flex-row"
              >
                <Thumb
                  src={api.thumbnailUrl(clip.id)}
                  alt={`Frame from ${clip.title ?? "this Short"}`}
                  className="aspect-[9/16] h-44 w-full shrink-0 rounded-md object-contain ring-surface sm:w-auto"
                />
                <div className="flex min-w-0 flex-1 flex-col gap-2">
                  <div className="flex items-center justify-between gap-3">
                    <StatusBadge
                      status={
                        clip.state === "ready" || clip.state === "approved" || clip.state === "posted"
                          ? "done"
                          : clip.state === "failed"
                            ? "failed"
                            : "running"
                      }
                      label={clip.state}
                    />
                    <span className="font-mono text-xs text-muted">{clip.stage ?? ""}</span>
                  </div>
                  <h2 className="app-h3 leading-snug">{clip.title ?? "Untitled"}</h2>
                  {clip.state !== "ready" && clip.progress > 0 && (
                    <Progress value={clip.progress} label={`Render progress for ${clip.title ?? "this clip"}`} />
                  )}
                  {clip.error && <Notice tone="warn">{clip.error}</Notice>}
                  <p className="text-xs text-muted">
                    {clip.duration_seconds ? `${clip.duration_seconds.toFixed(1)}s` : "—"}
                    {clip.layout ? ` · ${clip.layout}` : ""}
                    {clip.voice_over ? " · voice-over" : ""}
                  </p>
                  <div className="mt-auto flex flex-wrap gap-2 pt-2">
                    <a
                      href={`/clips/${clip.id}`}
                      className="inline-flex items-center rounded-full border border-text px-4 py-2 text-sm font-[560] text-text transition hover:bg-surface-2"
                    >
                      Review
                    </a>
                    {clip.download_url && (
                      <a
                        href={api.downloadClipUrl(clip.id)}
                        className="inline-flex items-center rounded-full border border-text px-4 py-2 text-sm font-[560] text-muted hover:text-text transition hover:bg-surface-2 hover:text-text"
                      >
                        Download
                      </a>
                    )}
                  </div>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      </PageState>

      {needsCommentary ? (
        <NextStep
          href={`/clips/${needsCommentary.id}`}
          title="Add commentary for monetisation"
          body="Tell viewers what you were doing — a silent re-upload is not enough."
        />
      ) : firstReady ? (
        <NextStep
          href={`/clips/${firstReady.id}`}
          title="Review and export"
          body="Watch the Short, approve it, then schedule it."
        />
      ) : (
        <NextStep
          href="/production"
          title="Start in Production"
          body="Approve an idea, record with the teleprompter, and finished Shorts land here."
        />
      )}
    </div>
  );
}