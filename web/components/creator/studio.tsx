"use client";

import { useCallback, useEffect, useState } from "react";
import { Block, Go, Ledger, LedgerRow, PageHead, Split, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { Button, Mark, Skeleton, Status, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { errorText } from "@/lib/channel-api";
import { dashboardRequest, relativeTime, type IdeaSummary } from "@/lib/dashboard-api";

/**
 * Script Studio hub: every idea that has, or is getting, a script. Rows open
 * the idea's own Script Studio; this page only says where each script stands.
 */

export const FEED_PAGE = 50;
export type FeedFilter = "all" | "approved" | "rejected" | "in_production";
export type Feed = { items: IdeaSummary[]; more: boolean };

const s = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v : null);

/** One page of the creator's own idea feed (`GET /ideas/feed`), newest first. */
export async function loadIdeas(filter: FeedFilter = "all"): Promise<Feed> {
  const r = await dashboardRequest<{ items?: unknown[]; next_before?: string | null }>(
    "GET",
    `/ideas/feed?filter=${filter}&limit=${FEED_PAGE}`,
  );
  const items = (Array.isArray(r.items) ? r.items : [])
    .map((raw): IdeaSummary | null => {
      const i = (raw ?? {}) as Record<string, unknown>;
      const id = s(i.id);
      if (!id) return null;
      const retry = (i.retry ?? null) as { method?: unknown; path?: unknown } | null;
      const path = retry ? s(retry.path) : null;
      return {
        id,
        title: s(i.title) ?? "Untitled idea",
        channel_id: s(i.channel_id),
        channel_name: s(i.channel_name),
        created_at: s(i.created_at),
        status: s(i.status),
        display_status: s(i.display_status),
        evidence_count: typeof i.evidence_count === "number" ? i.evidence_count : null,
        has_script: i.has_script === true,
        script_state: s(i.script_state),
        package_state: s(i.package_state),
        recovery: i.recovery === true,
        approved: i.approved === true,
        score: typeof i.score === "number" ? i.score : null,
        verdict: s(i.verdict),
        is_new: i.is_new === true,
        run_id: s(i.run_id),
        recommended: i.recommended === true,
        updated_at: s(i.updated_at),
        // Only in-app idea routes are ever called back.
        retry: path && /^\/ideas\/[^/]+\/[a-z-]+$/.test(path) ? { method: s(retry?.method) ?? "POST", path } : null,
      };
    })
    .filter((i): i is IdeaSummary => i !== null);
  return { items, more: !!r.next_before && items.length >= FEED_PAGE };
}

export const isWriting = (i: IdeaSummary) => i.script_state === "generating";
export const isReady = (i: IdeaSummary) => i.script_state === "ready";
export const isFailed = (i: IdeaSummary) => i.script_state === "failed";

function where(i: IdeaSummary): string {
  return [i.channel_name, relativeTime(i.updated_at ?? i.created_at)].filter(Boolean).join(" · ");
}

export function StudioHub() {
  const toast = useToast();
  const [feed, setFeed] = useState<Feed | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setFeed(await loadIdeas("all"));
      setError(null);
    } catch (e) {
      setError(errorText(e, "Your scripts could not be loaded."));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  // While a script is being written, look again every 2 s: a completed script
  // must appear without a manual refresh (acceptance target: visible < 2 s).
  const writingNow = (feed?.items ?? []).some((i) => i.status !== "rejected" && isWriting(i));
  useEffect(() => {
    if (!writingNow) return;
    const id = setInterval(() => void load(), 2_000);
    return () => clearInterval(id);
  }, [writingNow, load]);

  const retry = async (i: IdeaSummary) => {
    if (!i.retry) return;
    setRetrying(i.id);
    try {
      await dashboardRequest<unknown>(i.retry.method, i.retry.path, {});
      toast("Writing the script again", "success");
      await load();
    } catch (e) {
      toast(errorText(e, "The script could not be restarted."), "danger");
    } finally {
      setRetrying(null);
    }
  };

  // A rejected idea is out of the studio, whatever state its script was left in.
  const items = (feed?.items ?? []).filter((i) => i.status !== "rejected");
  const writing = items.filter(isWriting);
  const ready = items.filter(isReady);
  const failed = items.filter(isFailed);
  const none = feed !== null && writing.length + ready.length + failed.length === 0;

  const main = (
    <>
      {error ? <InlineError message={error} onRetry={() => void load()} /> : null}
      {feed === null && !error ? (
        <div className="flex flex-col gap-3" role="status" aria-busy="true" aria-label="Loading scripts">
          <Skeleton className="h-20" />
          <Skeleton className="h-20" />
        </div>
      ) : null}

      {none ? (
        <Block index="Scripts" title="No finished videos yet">
          <p className="max-w-[52ch] text-[0.9375rem] leading-[1.55] text-muted">
            The Brain selects the strongest concepts and writes complete scripts automatically.
            When a video is ready, it appears here first — not buried in ideas.
          </p>
          <div>
            <Go href="/" variant="primary" size="lg">
              Back to Today
            </Go>
          </div>
        </Block>
      ) : null}

      {ready.length > 0 ? (
        <Block index="Ready" title="Ready to record" aside={<span>{ready.length}</span>}>
          <Ledger label="Scripts ready to record">
            {ready.map((i) => (
              <LedgerRow
                key={i.id}
                href={`/research/ideas/${i.id}`}
                lead={
                  <Status kind={i.package_state === "pending" ? "running" : "done"}>
                    {i.package_state === "pending" ? "Packaging" : "Package ready"}
                  </Status>
                }
                title={i.title}
                detail={where(i)}
                actions={
                  <>
                    <Go href={`/research/ideas/${i.id}`} variant="secondary">
                      Open script
                    </Go>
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
        </Block>
      ) : null}

      {writing.length > 0 ? (
        <Block index="In progress" title="Writing now" aside={<span>{writing.length}</span>}>
          <Ledger label="Scripts being written">
            {writing.map((i) => (
              <LedgerRow
                key={i.id}
                href={`/research/ideas/${i.id}`}
                lead={<Status kind="running">Writing</Status>}
                title={i.title}
                detail={where(i)}
                actions={<Go href={`/research/ideas/${i.id}`}>Watch it</Go>}
              />
            ))}
          </Ledger>
        </Block>
      ) : null}

      {failed.length > 0 ? (
        <Block index="Stopped" title="Needs a retry" aside={<span>{failed.length}</span>}>
          <Ledger label="Scripts that stopped">
            {failed.map((i) => (
              <LedgerRow
                key={i.id}
                href={`/research/ideas/${i.id}`}
                lead={<Status kind="failed">Stopped</Status>}
                title={i.title}
                detail={where(i)}
                actions={
                  i.retry ? (
                    <Button variant="secondary" size="sm" disabled={retrying === i.id} onClick={() => void retry(i)}>
                      {retrying === i.id ? "Starting…" : "Write it again"}
                    </Button>
                  ) : (
                    <Go href={`/research/ideas/${i.id}`}>Open idea</Go>
                  )
                }
              />
            ))}
          </Ledger>
        </Block>
      ) : null}

      {feed?.more ? (
        <Unavailable>Showing your {FEED_PAGE} most recent ideas. Older scripts are in the Library.</Unavailable>
      ) : null}
    </>
  );

  const side = (
    <>
      <Block index="Invent" title="Creative Lab">
        <p className="text-[0.9375rem] leading-[1.55] text-muted">
          No idea worth writing yet? The Lab is the invention workspace: mix a mechanism, a twist and a payoff until
          one is.
        </p>
        <div>
          <Go href="/lab">Open the Lab</Go>
        </div>
      </Block>
      <Block index="Next" title="After the script">
        <Ledger label="What comes after a script">
          <LedgerRow title="Plan the shoot" detail="Shot list, checklist and what is still missing." href="/production" />
          <LedgerRow title="Keep what is finished" detail="Scripts, recordings and Shorts in one place." href="/library" />
        </Ledger>
      </Block>
    </>
  );

  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="Scripts"
        title={
          <>
            Finished videos, ready to <Mark>record</Mark>
          </>
        }
        lede="Open a complete script, read the narration, start the teleprompter, or download the production PDF. Weak ideas stay in Research — this page is only for videos worth making."
        actions={<Go href="/ideas">Idea archive</Go>}
      />
      <Split main={main} side={side} />
    </div>
  );
}
