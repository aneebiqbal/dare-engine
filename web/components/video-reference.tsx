"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { api, type Discovery, type DiscoveredVideo } from "@/lib/api";
import { Badge, Button, PageState } from "@/components/ui";
import { Metric, WorkEmpty, WorkHeader } from "./work";
import { Icon } from "./icons";

function age(iso: string | null): string {
  if (!iso) return "—";
  const then = new Date(iso);
  if (Number.isNaN(then.getTime())) return "—";
  const days = Math.floor((Date.now() - then.getTime()) / 86_400_000);
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 31) return `${days}d ago`;
  const months = Math.floor(days / 30);
  return months < 12 ? `${months}mo ago` : `${Math.floor(months / 12)}y ago`;
}

function rows(n: number | null): string {
  return n == null ? "—" : n.toLocaleString();
}

/**
 * One reference, inspected. Everything here is either public metadata the
 * YouTube API returned, or a creator's own saved note — the page says which is
 * which and never implies a video was watched.
 */
export function VideoReference({
  channelId,
  videoId,
}: {
  channelId: string;
  videoId: string;
}) {
  const [data, setData] = useState<Discovery | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    api.channelDiscovery(channelId, "?limit=200")
      .then((res) => {
        if (alive) setData(res);
      })
      .catch((e) => {
        if (alive) setError(e instanceof Error ? e.message : "Could not load");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [channelId]);

  const video = useMemo(
    () => (data?.videos || []).find((v) => v.video_id === videoId) || null,
    [data, videoId],
  );
  const related = useMemo(() => {
    if (!video) return [];
    return (data?.videos || [])
      .filter((v) => v.video_id !== video.video_id
        && (v.channel_id === video.channel_id
          || v.families.some((f) => video.families.includes(f))))
      .slice(0, 4);
  }, [data, video]);

  if (loading) {
    return (
      <PageState loading empty={false} error={null} emptyTitle="" emptyBody="" />
    );
  }
  if (error) {
    return (
      <p className="rounded-md bg-danger-soft px-4 py-3 text-sm text-danger" role="alert">
        {error}
      </p>
    );
  }
  if (!video) {
    return (
      <WorkEmpty
        title="Reference not found"
        body="It may have been removed, or it belongs to a different channel."
        action={<Link href="/discover"><Button>Back to Discover</Button></Link>}
      />
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <WorkHeader
        eyebrow="Reference"
        title={video.title}
        status="idle"
        actions={
          <Link href="/discover">
            <Button variant="ghost" size="sm">
              <Icon name="arrow" className="h-3.5 w-3.5" /> All references
            </Button>
          </Link>
        }
      />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <div className="flex flex-col gap-4">
          <div className="overflow-hidden rounded-md ring-surface">
            <div className="aspect-video bg-surface-2">
              {video.thumbnail ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={video.thumbnail} alt={video.title} className="h-full w-full object-cover" />
              ) : (
                <div className="flex h-full items-center justify-center text-muted">
                  <Icon name="film" className="h-8 w-8" />
                </div>
              )}
            </div>
          </div>
          <p className="text-sm text-muted">
            {video.summary
              ? video.summary.slice(0, 600)
              : "No description was returned for this video."}
          </p>
          <a
            href={video.url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-2 text-sm text-accent underline decoration-border underline-offset-4"
          >
            <Icon name="play" className="h-4 w-4" /> Open the original on YouTube
          </a>
        </div>

        <aside className="flex flex-col gap-4">
          <section className="flex flex-col gap-3 rounded-md bg-surface p-4 ring-surface">
            <h3 className="text-base font-medium">Public metadata</h3>
            <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-sm">
              <dt className="text-muted">Channel</dt>
              <dd className="text-right">{video.channel_title || "—"}</dd>
              <dt className="text-muted">Published</dt>
              <dd className="text-right">{age(video.published_at)}</dd>
              <dt className="text-muted">Duration</dt>
              <dd className="text-right">
                {video.duration_seconds ? `${Math.round(video.duration_seconds)}s` : "—"}
              </dd>
              <dt className="text-muted">Format</dt>
              <dd className="text-right">
                <Badge tone={video.format === "unknown" ? "muted" : "accent"}>
                  {video.format}
                </Badge>
              </dd>
              <dt className="text-muted">Views</dt>
              <dd className="text-right">{rows(video.view_count)}</dd>
              <dt className="text-muted">Likes</dt>
              <dd className="text-right">{rows(video.like_count)}</dd>
              <dt className="text-muted">Comments</dt>
              <dd className="text-right">{rows(video.comment_count)}</dd>
              <dt className="text-muted">Retrieved</dt>
              <dd className="text-right">{age(video.retrieved_at)}</dd>
            </dl>
            <p className="text-xs text-muted">
              These are the fields the YouTube Data API exposes publicly. No
              private analytics are requested or shown.
            </p>
          </section>

          <section className="flex flex-col gap-3 rounded-md bg-surface p-4 ring-surface">
            <h3 className="text-base font-medium">Research context</h3>
            <div className="flex flex-wrap gap-1.5">
              {video.families.map((f) => (
                <Badge key={f} tone="muted">{f}</Badge>
              ))}
              {video.strategy && <Badge tone="accent">{video.strategy}</Badge>}
            </div>
            {video.matched_terms?.length > 0 && (
              <p className="text-sm text-muted">
                Matches this topic on:{" "}
                <span className="text-text">{video.matched_terms?.join(", ")}</span>
              </p>
            )}
            <p className="text-sm text-muted">
              Topic: {video.topic_name}
            </p>
          </section>

          <section className="flex flex-col gap-2 rounded-md bg-surface p-4 ring-surface">
            <h3 className="text-base font-medium">What this is not</h3>
            <ul className="flex flex-col gap-1.5 text-sm text-muted">
              <li>Metadata-based observation only.</li>
              <li>No scene, hook, transcript or narrative was analysed — the
                video itself was not watched.</li>
              <li>No creator note is stored for this reference yet.</li>
            </ul>
          </section>
        </aside>
      </div>

      {related?.length > 0 && (
        <section className="flex flex-col gap-3">
          <h3 className="text-base font-medium">Related references</h3>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {related.map((r: DiscoveredVideo) => (
              <Link
                key={r.video_id}
                href={`/discover/${r.video_id}`}
                className="flex flex-col gap-2 rounded-md bg-surface p-3 ring-surface transition duration-200 ease-out hover:bg-surface-2"
              >
                <span className="aspect-video overflow-hidden rounded-sm bg-surface-2">
                  {r.thumbnail ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={r.thumbnail} alt="" loading="lazy" className="h-full w-full object-cover" />
                  ) : null}
                </span>
                <span className="line-clamp-2 text-sm font-medium">{r.title}</span>
                <span className="text-xs text-muted">{r.channel_title}</span>
              </Link>
            ))}
          </div>
        </section>
      )}

      <div className="grid gap-3 sm:grid-cols-3">
        <Metric label="References for this channel" value={data?.count ?? 0} />
        <Metric label="Channels" value={data?.channels?.length ?? 0} />
        <Metric label="Searches left today" value={data?.quota?.allowed_queries ?? "—"} />
      </div>
    </div>
  );
}
