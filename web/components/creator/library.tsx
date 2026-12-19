"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Block, Go, Ledger, LedgerRow, PageHead, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { Input, Mark, Skeleton, Tabs } from "@/components/ui";
import { api } from "@/lib/api";
import { errorText } from "@/lib/channel-api";
import { pipelinesApi, relativeTime, type IdeaSummary } from "@/lib/dashboard-api";
import type { Clip } from "@/lib/types";
import { FEED_PAGE, isReady, loadIdeas } from "./studio";
import { readinessOf } from "./idea-parts";

/**
 * Everything finished and reusable: scripts, recordings, Shorts and videos at
 * the publishing step. The idea feed reports "ready to publish" and
 * "published" as one state, so this page does not pretend to tell them apart.
 */

type Recording = {
  id: string;
  filename: string;
  duration_seconds: number;
  created_at: string | null;
  idea_id: string | null;
  idea_kind: string | null;
  idea_title: string | null;
  idea_status: string | null;
};
type Kind = "all" | "scripts" | "recordings" | "shorts" | "published";
type Part<T> = { items: T[]; error: string | null; loaded: boolean };

const FINISHED_CLIP = new Set(["ready", "approved", "posted"]);
const empty = <T,>(): Part<T> => ({ items: [], error: null, loaded: false });

function clock(seconds: number | null | undefined): string | null {
  if (seconds == null || !Number.isFinite(seconds) || seconds <= 0) return null;
  const m = Math.floor(seconds / 60);
  const sec = Math.round(seconds % 60);
  return `${m}:${String(sec).padStart(2, "0")}`;
}

function Group({
  title,
  index,
  part,
  count,
  onRetry,
  emptyText,
  action,
  children,
}: {
  title: string;
  index: string;
  part: Part<unknown>;
  count: number;
  onRetry: () => void;
  emptyText: string;
  action?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <Block index={index} title={title} aside={part.loaded && !part.error ? <span>{count}</span> : null}>
      {part.error ? (
        <InlineError message={part.error} onRetry={onRetry} />
      ) : !part.loaded ? (
        <div role="status" aria-busy="true" aria-label={`Loading ${title.toLowerCase()}`}>
          <Skeleton className="h-16" />
        </div>
      ) : count === 0 ? (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="max-w-[52ch] text-[0.9375rem] leading-[1.55] text-muted">{emptyText}</p>
          {action}
        </div>
      ) : (
        children
      )}
    </Block>
  );
}

export function Library() {
  const [ideas, setIdeas] = useState<Part<IdeaSummary> & { more: boolean }>({ ...empty<IdeaSummary>(), more: false });
  const [recordings, setRecordings] = useState<Part<Recording>>(empty());
  const [clips, setClips] = useState<Part<Clip>>(empty());
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState<Kind>("all");
  const [stage, setStage] = useState<"all" | "progress" | "finished" | "saved">("all");

  const loadScripts = useCallback(async () => {
    try {
      const feed = await loadIdeas("all");
      setIdeas({ items: feed.items, more: feed.more, error: null, loaded: true });
    } catch (e) {
      setIdeas((p) => ({ ...p, error: errorText(e, "Scripts could not be loaded."), loaded: true }));
    }
  }, []);
  const loadRecordings = useCallback(async () => {
    try {
      setRecordings({ items: (await pipelinesApi.myRecordings()).items ?? [], error: null, loaded: true });
    } catch (e) {
      setRecordings((p) => ({ ...p, error: errorText(e, "Recordings could not be loaded."), loaded: true }));
    }
  }, []);
  const loadClips = useCallback(async () => {
    try {
      setClips({ items: (await api.clips("?page_size=50")).items ?? [], error: null, loaded: true });
    } catch (e) {
      setClips((p) => ({ ...p, error: errorText(e, "Shorts could not be loaded."), loaded: true }));
    }
  }, []);

  useEffect(() => {
    void loadScripts();
    void loadRecordings();
    void loadClips();
  }, [loadScripts, loadRecordings, loadClips]);

  const q = query.trim().toLowerCase();
  const hit = useCallback((...texts: (string | null | undefined)[]) => !q || texts.some((t) => (t ?? "").toLowerCase().includes(q)), [q]);

  const IN_PROGRESS = new Set([
    "approved", "assigned", "preparing", "ready_to_record", "recorded",
    "editing", "review_required", "changes_requested",
  ]);
  const inProgress = useMemo(
    () => ideas.items.filter((i) => IN_PROGRESS.has(i.status ?? "") && hit(i.title, i.channel_name)),
    [ideas.items, hit],
  );
  const saved = useMemo(
    () => ideas.items.filter((i) => (i.status === "candidate" || i.status === "qualified") && hit(i.title, i.channel_name)),
    [ideas.items, hit],
  );
  const scripts = useMemo(() => ideas.items.filter((i) => isReady(i) && hit(i.title, i.channel_name)), [ideas.items, hit]);
  const published = useMemo(
    () => ideas.items.filter((i) => i.display_status === "ready_to_publish" && hit(i.title, i.channel_name)),
    [ideas.items, hit],
  );
  const recs = useMemo(
    () => recordings.items.filter((r) => hit(r.filename, r.idea_title)),
    [recordings.items, hit],
  );
  const shorts = useMemo(
    () => clips.items.filter((c) => FINISHED_CLIP.has(c.state) && hit(c.export_title, c.title)),
    [clips.items, hit],
  );

  const show = (k: Kind) => kind === "all" || kind === k;
  const searching = q.length > 0;
  const none = (noun: string, fallback: string) => (searching ? `No ${noun} match “${query.trim()}”.` : fallback);

  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="Library"
        title={
          <>
            Everything you are <Mark>making</Mark>
          </>
        }
        lede="Everything you are making and everything you have finished, in one place."
      />

      <div className="flex flex-col gap-4 animate-entry">
        <label htmlFor="library-search" className="sr-only">
          Search the library
        </label>
        <Input
          id="library-search"
          type="search"
          value={query}
          placeholder="Search by title or file name"
          onChange={(e) => setQuery(e.target.value)}
          className="max-w-xl"
        />
        <Tabs
          tabs={[
            { id: "all", label: "All" },
            { id: "progress", label: "In progress" },
            { id: "finished", label: "Finished" },
            { id: "saved", label: "Saved" },
          ]}
          active={stage}
          onChange={(id) => setStage(id as typeof stage)}
        />
        <Tabs
          tabs={[
            { id: "all", label: "Everything" },
            { id: "scripts", label: "Scripts" },
            { id: "recordings", label: "Recordings" },
            { id: "shorts", label: "Shorts" },
            { id: "published", label: "Publishing" },
          ]}
          active={kind}
          onChange={(id) => setKind(id as Kind)}
        />
      </div>

      <div className="flex flex-col gap-12">
        {stage === "progress" ? (
          <Group
            index="01"
            title="In progress"
            part={ideas}
            count={inProgress.length}
            onRetry={() => void loadScripts()}
            emptyText={none("projects", "Nothing is in progress. Choose an idea in Discover.")}
            action={!searching ? <Go href="/discover" variant="secondary">Discover</Go> : null}
          >
            <Ledger label="Projects in progress">
              {inProgress.map((i) => (
                <LedgerRow
                  key={i.id}
                  href={`/create?idea=${i.id}`}
                  title={i.title}
                  detail={[readinessOf(i).label, i.channel_name, relativeTime(i.updated_at ?? i.created_at)].filter(Boolean).join(" · ")}
                  actions={<Go href={`/create?idea=${i.id}`}>Continue</Go>}
                />
              ))}
            </Ledger>
          </Group>
        ) : null}

        {stage === "saved" ? (
          <Group
            index="01"
            title="Saved"
            part={ideas}
            count={saved.length}
            onRetry={() => void loadScripts()}
            emptyText={none("saved ideas", "No saved ideas yet.")}
            action={!searching ? <Go href="/discover" variant="secondary">Discover</Go> : null}
          >
            <Ledger label="Saved ideas">
              {saved.map((i) => (
                <LedgerRow
                  key={i.id}
                  href={`/research/ideas/${i.id}`}
                  title={i.title}
                  detail={[i.channel_name, relativeTime(i.updated_at ?? i.created_at)].filter(Boolean).join(" · ")}
                  actions={<Go href={`/create?idea=${i.id}`}>Make it</Go>}
                />
              ))}
            </Ledger>
          </Group>
        ) : null}

        {stage === "all" || stage === "finished" ? (
        <>
        {show("scripts") ? (
          <Group
            index="01"
            title="Scripts"
            part={ideas}
            count={scripts.length}
            onRetry={() => void loadScripts()}
            emptyText={none("scripts", "No finished scripts yet. Pick an idea and the Brain writes one.")}
            action={!searching ? <Go href="/ideas" variant="secondary">Choose an idea</Go> : null}
          >
            <Ledger label="Finished scripts">
              {scripts.map((i) => (
                <LedgerRow
                  key={i.id}
                  href={`/research/ideas/${i.id}`}
                  title={i.title}
                  detail={[i.channel_name, relativeTime(i.updated_at ?? i.created_at)].filter(Boolean).join(" · ")}
                  actions={
                    <>
                      <Go href={`/production/teleprompter/${i.id}`}>Teleprompter</Go>
                      <a
                        href={api.pdfUrl(i.id)}
                        download
                        className="inline-flex min-h-[2.75rem] items-center rounded-full px-2 text-[0.8125rem] font-medium text-text underline decoration-border underline-offset-4 hover:decoration-text"
                      >
                        PDF<span className="sr-only"> of {i.title}</span>
                      </a>
                    </>
                  }
                />
              ))}
            </Ledger>
            {ideas.more ? <Unavailable>Showing scripts from your {FEED_PAGE} most recent ideas.</Unavailable> : null}
          </Group>
        ) : null}

        {show("recordings") ? (
          <Group
            index="02"
            title="Recordings"
            part={recordings}
            count={recs.length}
            onRetry={() => void loadRecordings()}
            emptyText={none("recordings", "No recordings yet. Record a script, or upload a take, from the Record step.")}
            action={!searching ? <Go href="/create?step=Record">Record or import</Go> : null}
          >
            <Ledger label="Recordings">
              {recs.map((r) => {
                const attached = Boolean(r.idea_id);
                const status = attached
                  ? readinessOf({ status: r.idea_status ?? undefined }).label
                  : "Not attached to a project";
                return (
                  <LedgerRow
                    key={r.id}
                    href={attached ? `/create?idea=${r.idea_id}` : undefined}
                    title={<span className="break-all">{r.filename}</span>}
                    detail={[
                      attached ? r.idea_title ?? "Project" : "Import candidate",
                      status,
                      relativeTime(r.created_at) ?? undefined,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                    meta={clock(r.duration_seconds) ?? undefined}
                    actions={
                      attached ? (
                        <Go href={`/create?idea=${r.idea_id}`}>Open project</Go>
                      ) : (
                        <Go href="/production">Import into a project</Go>
                      )
                    }
                  />
                );
              })}
            </Ledger>
          </Group>
        ) : null}

        {show("shorts") ? (
          <Group
            index="03"
            title="Shorts"
            part={clips}
            count={shorts.length}
            onRetry={() => void loadClips()}
            emptyText={none("Shorts", "No finished Shorts yet. They are cut from a recording.")}
            action={!searching ? <Go href="/clips">Open Shorts</Go> : null}
          >
            <Ledger label="Finished Shorts">
              {shorts.map((c) => (
                <LedgerRow
                  key={c.id}
                  href={`/clips/${c.id}`}
                  title={c.export_title ?? c.title ?? "Untitled Short"}
                  detail={c.state === "posted" ? "Posted" : c.state === "approved" ? "Approved" : "Ready to review"}
                  meta={clock(c.duration_seconds) ?? undefined}
                  actions={<Go href={`/clips/${c.id}`}>Open</Go>}
                />
              ))}
            </Ledger>
          </Group>
        ) : null}

        {show("published") ? (
          <Group
            index="04"
            title="Publishing"
            part={ideas}
            count={published.length}
            onRetry={() => void loadScripts()}
            emptyText={none(
              "published videos",
              "Nothing is ready to publish. Clipdesk does not publish for you: a video lands here once its Production steps are done.",
            )}
            action={!searching ? <Go href="/production">Open Production</Go> : null}
          >
            <Ledger label="Published videos">
              {published.map((i) => (
                <LedgerRow
                  key={i.id}
                  href={`/research/ideas/${i.id}`}
                  title={i.title}
                  detail={["Ready to publish or published", i.channel_name, relativeTime(i.updated_at)].filter(Boolean).join(" · ")}
                />
              ))}
            </Ledger>
          </Group>
        ) : null}
        </>
        ) : null}
      </div>
    </div>
  );
}
