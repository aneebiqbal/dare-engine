"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ago,
  channelApi,
  errorText,
  type DiscoveredVideo,
  type DiscoveryView,
} from "@/lib/channel-api";
import { Badge, EmptyState, Notice, Skeleton } from "./ui";

/* ------------------------------------------------------------------ types */

export type DiscoveredChannel = DiscoveryView["channels"][number];

const FORMAT_LABEL: Record<string, string> = {
  long: "Long",
  shorts: "Shorts",
  unknown: "Unknown length",
};

function views(n: number | null): string | null {
  if (n == null) return null;
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(n);
}

function minutes(s: number | null): string | null {
  if (s == null) return null;
  const m = Math.floor(s / 60);
  const sec = Math.round(s % 60);
  return m ? `${m}:${String(sec).padStart(2, "0")}` : `${sec}s`;
}

/* ------------------------------------------------------------- the tab */

/**
 * The real videos and channels this channel's research has actually found.
 *
 * Video-first evidence (mandate §6): every reference is something YouTube
 * returned, carrying the query family that found it and its public metadata.
 * Nothing here is predicted, invented or downloaded — when a run has not found
 * videos yet, the tab says so instead of showing placeholders.
 */
export function ChannelDiscoverTab({ channelId }: { channelId: string }) {
  const [data, setData] = useState<DiscoveryView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [topic, setTopic] = useState<string>("all");
  const [format, setFormat] = useState<string>("all");
  const [family, setFamily] = useState<string>("all");

  const load = useCallback(async () => {
    try {
      setData(await channelApi.discovery(channelId));
      setError(null);
    } catch (e) {
      setError(errorText(e, "Could not load discovered videos"));
    }
  }, [channelId]);

  useEffect(() => {
    void load();
    const t = setInterval(() => {
      if (!document.hidden) void load();
    }, 60_000);
    return () => clearInterval(t);
  }, [load]);

  const topics = useMemo(() => {
    const map = new Map<string, string>();
    for (const v of data?.videos ?? []) {
      if (v.topic_id && !map.has(v.topic_id)) map.set(v.topic_id, v.topic_name);
    }
    return [...map.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  }, [data]);

  const families = useMemo(() => {
    const set = new Set<string>();
    for (const v of data?.videos ?? []) for (const f of v.families ?? []) set.add(f);
    return [...set].sort();
  }, [data]);

  const videos = useMemo(() => {
    return (data?.videos ?? []).filter(
      (v) =>
        (topic === "all" || v.topic_id === topic) &&
        (format === "all" || (v.format ?? "unknown") === format) &&
        (family === "all" || (v.families ?? []).includes(family)),
    );
  }, [data, topic, format, family]);

  // The landscape is computed from the whole set, not the filtered slice: it is
  // the answer to "which channels keep showing up for this channel's subjects".
  const channels = data?.channels ?? [];

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-1">
        <h2 className="text-base font-semibold">Discover</h2>
        <p className="text-xs text-muted">
          Real videos and channels this channel&apos;s research has found, with the query family that found
          each one. Public metadata only — no predicted numbers.
        </p>
      </div>

      {error ? <Notice tone="warn">{error}</Notice> : null}

      {!data && !error ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-40" />
          ))}
        </div>
      ) : null}

      {data && data.count === 0 ? (
        <EmptyState
          icon="◉"
          title="No video references yet"
          body="Run research on a topic and the real videos it finds will appear here, with their channels and the angle that found them."
        />
      ) : null}

      {data && data.count > 0 ? (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <Filter label="Topic" value={topic} onChange={setTopic}>
              <option value="all">All topics</option>
              {topics.map(([id, name]) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
            </Filter>
            <Filter label="Format" value={format} onChange={setFormat}>
              <option value="all">Any length</option>
              {Object.entries(FORMAT_LABEL).map(([id, label]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
            </Filter>
            <Filter label="Angle" value={family} onChange={setFamily}>
              <option value="all">Every angle</option>
              {families.map((f) => (
                <option key={f} value={f}>
                  {f}
                </option>
              ))}
            </Filter>
            <span className="ml-auto font-mono text-[11px] text-muted">
              {videos.length} of {data.count} video{data.count === 1 ? "" : "s"} · {channels.length} channel
              {channels.length === 1 ? "" : "s"}
            </span>
          </div>

          {channels.length ? (
            <section className="flex flex-col gap-2">
              <h3 className="text-sm font-semibold">Channels showing up most</h3>
              <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {channels.slice(0, 6).map((c, i) => (
                  <li
                    key={`${c.channel_id ?? c.channel_title ?? i}`}
                    className="flex flex-col gap-1 rounded-md bg-surface p-3 ring-surface"
                  >
                    <span className="truncate text-sm font-medium">{c.channel_title || "Unknown channel"}</span>
                    <span className="font-mono text-[11px] text-muted">
                      {c.videos} video{c.videos === 1 ? "" : "s"}
                      {c.latest ? ` · latest ${ago(c.latest)}` : ""}
                    </span>
                    {c.families.length ? (
                      <span className="truncate text-[11px] text-muted" title={c.families.join(", ")}>
                        {c.families.slice(0, 4).join(" · ")}
                      </span>
                    ) : null}
                  </li>
                ))}
              </ul>
            </section>
          ) : null}

          {videos.length === 0 ? (
            <p className="text-sm text-muted">No videos match these filters.</p>
          ) : (
            <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {videos.map((v) => (
                <VideoCard key={v.video_id} v={v} />
              ))}
            </ul>
          )}
        </>
      ) : null}
    </div>
  );
}

function Filter({
  label,
  value,
  onChange,
  children,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  children: React.ReactNode;
}) {
  return (
    <label className="flex items-center gap-2 text-xs text-muted">
      <span className="font-mono text-[10px] uppercase tracking-[0.14em]">{label}</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="appearance-none rounded bg-surface px-3 py-1.5 text-xs text-text ring-surface outline-none transition duration-200 ease-out focus:bg-surface-2"
      >
        {children}
      </select>
    </label>
  );
}

function VideoCard({ v }: { v: DiscoveredVideo }) {
  const duration = minutes(v.duration_seconds);
  const viewed = views(v.view_count);
  return (
    <li className="flex flex-col gap-2 rounded-md bg-surface p-3 ring-surface">
      <a
        href={v.url}
        target="_blank"
        rel="noreferrer"
        className="relative block overflow-hidden rounded bg-surface-2"
      >
        {v.thumbnail ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={v.thumbnail} alt="" loading="lazy" className="aspect-video w-full object-cover" />
        ) : (
          <div className="aspect-video w-full" />
        )}
        {duration ? (
          <span className="absolute bottom-1.5 right-1.5 rounded-sm bg-black/70 px-1.5 py-0.5 font-mono text-[10px] text-white">
            {duration}
          </span>
        ) : null}
      </a>
      <div className="flex flex-col gap-1">
        <a
          href={v.url}
          target="_blank"
          rel="noreferrer"
          className="line-clamp-2 text-sm font-medium leading-snug hover:text-accent"
        >
          {v.title || "Untitled video"}
        </a>
        <span className="truncate text-xs text-muted">{v.channel_title || "Unknown channel"}</span>
        <span className="font-mono text-[11px] text-muted">
          {[viewed ? `${viewed} views` : null, v.published_at ? ago(v.published_at) : null]
            .filter(Boolean)
            .join(" · ")}
        </span>
        <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
          <Badge tone={v.format === "shorts" ? "accent" : "muted"}>{FORMAT_LABEL[v.format ?? "unknown"]}</Badge>
          {v.families.slice(0, 3).map((f) => (
            <Badge key={f}>{f}</Badge>
          ))}
        </div>
        <span className="text-[11px] text-muted">
          {v.topic_name}
          {v.retrieved_at ? ` · found ${ago(v.retrieved_at)}` : ""}
        </span>
      </div>
    </li>
  );
}
