"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { FEEDBACK, ago, channelApi, errorText, type Feedback } from "@/lib/channel-api";
import { workspaceApi, type Workspace, type WorkspaceIdea } from "@/lib/workspace-api";
import { Badge, Button, Skeleton, useToast } from "./ui";
import { Chip } from "./channel-chip";
import { LiveDot } from "./work";
import { Facts, Panel, Quiet } from "./channel-overview";

const FIRST = 5;
const ROW_BTN =
  "shrink-0 rounded px-2 py-1 text-xs transition hover:bg-surface-2 disabled:pointer-events-none disabled:opacity-40";

/* --------------------------------------------------------------- actions */

function useIdeaActions(onChanged: () => void) {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);

  async function act(key: string, fn: () => Promise<unknown>, ok: string, fail: string) {
    setBusy(key);
    try {
      await fn();
      toast(ok, "success");
      onChanged();
    } catch (e) {
      toast(errorText(e, fail), "danger");
    } finally {
      setBusy(null);
    }
  }

  return {
    busy,
    /** A new script version from the stored evidence (or the first one). */
    rebuild: (i: WorkspaceIdea) => {
      const ready = i.script_state === "ready";
      if (ready && !window.confirm(`Rebuild “${i.title}”? A new script version is written from the stored evidence; your title and hook edits are kept.`)) return;
      void act(
        `rebuild:${i.id}`,
        () => workspaceApi.regenerate(i.id),
        ready ? "Rebuilding on your computer — the new version appears in a few minutes" : "Writing the script on your computer — about 2–4 minutes",
        ready ? "Rebuild failed" : "Could not write the script",
      );
    },
    /** More evidence for this one idea: the durable deepen run. */
    refine: (i: WorkspaceIdea) =>
      void act(`refine:${i.id}`, () => workspaceApi.deepen(i.id), `Researching “${i.title}” further`, "Could not research further"),
    retryAll: (ids: string[]) =>
      void act(
        "retry-all",
        async () => {
          for (const id of ids) await workspaceApi.regenerate(id);
        },
        `Writing ${ids.length} script${ids.length === 1 ? "" : "s"} again`,
        "Could not retry the scripts",
      ),
    /** Hide an idea you do not want — it stays out of research and the feed. */
    archive: (i: WorkspaceIdea) => {
      if (!window.confirm(`Archive “${i.title}”? It leaves this list. Open Archived to see it.`)) return;
      void act(`archive:${i.id}`, () => api.updateIdea(i.id, { status: "archived" }), `Archived “${i.title}”`, "Could not archive");
    },
  };
}

type Actions = ReturnType<typeof useIdeaActions>;

/* ------------------------------------------------------------------ rows */

function IdeaLine({ i, children, extra }: { i: WorkspaceIdea; children?: ReactNode; extra?: ReactNode }) {
  return (
    <li className="flex flex-col gap-1 py-2.5 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:gap-3">
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <Link href={`/research/ideas/${i.id}`} className="flex min-w-0 items-center gap-2 hover:text-accent">
          <span className="truncate text-sm font-medium">{i.title}</span>
          {i.is_new ? <Badge tone="accent">New</Badge> : null}
        </Link>
        <Facts
          parts={[
            i.score != null ? `score ${Math.round(i.score * 10) / 10}` : null,
            `${i.evidence_count} evidence`,
            i.open_claims ? <span className="text-needs">{i.open_claims} claims to check</span> : null,
            i.in_production ? "in production" : null,
            ago(i.created_at),
          ]}
        />
        {extra}
      </div>
      {children ? <div className="flex shrink-0 flex-wrap items-center gap-1">{children}</div> : null}
    </li>
  );
}

function Bucket({
  title,
  eyebrow,
  items,
  total,
  empty,
  row,
  action,
  channelId,
}: {
  title: string;
  eyebrow: string;
  items: WorkspaceIdea[];
  total: number;
  empty: string;
  row: (i: WorkspaceIdea) => ReactNode;
  action?: ReactNode;
  channelId: string;
}) {
  const [shown, setShown] = useState(FIRST);
  return (
    <Panel eyebrow={eyebrow} title={title} count={total} action={action}>
      {items.length === 0 ? (
        <Quiet>{empty}</Quiet>
      ) : (
        <>
          <ul className="flex flex-col divide-y divide-border">{items.slice(0, shown).map(row)}</ul>
          <div className="flex flex-wrap items-center gap-3 text-xs">
            {items.length > shown ? (
              <button type="button" className="text-accent hover:underline" onClick={() => setShown((n) => n + 10)}>
                Show {Math.min(10, items.length - shown)} more
              </button>
            ) : null}
            {total > items.length ? (
              <Link href={`/research?channel=${channelId}`} className="text-muted hover:text-text">
                {total - items.length} older in Research
              </Link>
            ) : null}
          </div>
        </>
      )}
    </Panel>
  );
}

/* ------------------------------------------------------- research more */

export function ResearchMore({ channelId, onStarted }: { channelId: string; onStarted: () => void }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [feedback, setFeedback] = useState<Feedback[]>([]);
  const [busy, setBusy] = useState(false);
  async function start() {
    setBusy(true);
    try {
      const res = await channelApi.research(channelId, { more: true, feedback: feedback.length ? feedback : undefined });
      toast(res.waiting_for_worker ? "Queued — waiting for your computer" : "Researching more ideas", "success");
      setOpen(false);
      setFeedback([]);
      onStarted();
    } catch (e) {
      toast(errorText(e, "Could not start more research"), "danger");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="flex flex-col gap-2">
      <Button size="sm" variant="outline" aria-expanded={open} onClick={() => setOpen((v) => !v)} className="self-start">
        Research more ideas
      </Button>
      {open ? (
        <div className="flex flex-col gap-2 rounded-md bg-surface-2/60 p-3">
          <p className="text-xs text-muted">What was off about the ideas so far? Optional — the next run avoids it.</p>
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Feedback on previous ideas">
            {FEEDBACK.map(([id, label]) => (
              <Chip key={id} selected={feedback.includes(id)} onClick={() => setFeedback((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]))}>
                {label}
              </Chip>
            ))}
          </div>
          <div className="flex gap-2">
            <Button size="sm" onClick={() => void start()} disabled={busy}>
              {busy ? "Starting…" : "Start a new run"}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}

/* ------------------------------------------------------------- ideas tab */

/**
 * Today’s recommendations, then ideas ready to record, ones that need a fix,
 * work still in progress, and approved ideas. Archived ideas load on demand.
 * Rebuild writes a new script version from the stored evidence; Refine
 * researches the one idea further.
 */
export function ChannelIdeasTab({ channelId, data, reload }: { channelId: string; data: Workspace | null; reload: (fresh?: boolean) => Promise<void> }) {
  const [archOpen, setArchOpen] = useState(false);
  const [archTick, setArchTick] = useState(0);
  const [archived, setArchived] = useState<{ id: string; title: string }[] | null>(null);
  const [archBusy, setArchBusy] = useState(false);
  const [archErr, setArchErr] = useState<string | null>(null);
  const a = useIdeaActions(() => {
    setArchTick((n) => n + 1);
    void reload(true);
  });
  useEffect(() => {
    if (!archOpen) return;
    let cancel = false;
    setArchBusy(true);
    setArchErr(null);
    api
      .ideas(`?status=archived&channel_id=${encodeURIComponent(channelId)}`)
      .then((res) => {
        if (!cancel) setArchived(res.items.map((i) => ({ id: i.id, title: i.title })));
      })
      .catch((e) => {
        if (!cancel) setArchErr(errorText(e, "Could not load archived ideas"));
      })
      .finally(() => {
        if (!cancel) setArchBusy(false);
      });
    return () => {
      cancel = true;
    };
  }, [archOpen, archTick, channelId]);
  if (!data) return <Skeleton className="h-64" />;
  const b = data.ideas;
  const rebuildBtn = (i: WorkspaceIdea, label = "Rebuild") => (
    <button
      type="button"
      className={`${ROW_BTN} text-muted hover:text-text`}
      disabled={a.busy === `rebuild:${i.id}` || i.script_state === "generating"}
      onClick={() => a.rebuild(i)}
      title="Write a new script version from the stored evidence"
    >
      {a.busy === `rebuild:${i.id}` ? "Starting…" : i.script_state === "generating" ? "Writing…" : label}
      <span className="sr-only"> {i.title}</span>
    </button>
  );
  const refineBtn = (i: WorkspaceIdea) => (
    <button
      type="button"
      className={`${ROW_BTN} text-accent`}
      disabled={a.busy === `refine:${i.id}`}
      onClick={() => a.refine(i)}
      title="Collect more evidence for this idea and update it"
    >
      {a.busy === `refine:${i.id}` ? "Starting…" : "Refine"}
      <span className="sr-only"> {i.title}</span>
    </button>
  );
  const archiveBtn = (i: WorkspaceIdea) => (
    <button
      type="button"
      className={`${ROW_BTN} text-muted hover:text-text`}
      disabled={a.busy === `archive:${i.id}`}
      onClick={() => a.archive(i)}
      title="Hide this idea from Ideas and future research"
    >
      {a.busy === `archive:${i.id}` ? "Archiving…" : "Archive"}
      <span className="sr-only"> {i.title}</span>
    </button>
  );
  const attention = [...b.failed, ...b.candidates.filter((i) => (i.open_claims ?? 0) > 0)];
  const ready = [
    ...b.candidates.filter((i) => (i.open_claims ?? 0) === 0 && i.script_state === "ready"),
    ...b.approved.filter((i) => i.production_status === "ready_to_record"),
  ];
  const underway = b.candidates.filter((i) => (i.open_claims ?? 0) === 0 && i.script_state !== "ready");
  const approved = b.approved.filter((i) => i.production_status !== "ready_to_record");
  const older = Math.max(0, b.counts.candidates - b.candidates.length);
  return (
    <div className="flex flex-col gap-4">
      <Bucket
        channelId={channelId}
        eyebrow="Today"
        title="Recommended"
        items={b.recommended}
        total={b.counts.recommended}
        empty="None yet. A recommendation has passed every editorial check and has a finished script."
        action={<ResearchMore channelId={channelId} onStarted={() => void reload(true)} />}
        row={(i) => (
          <IdeaLine key={i.id} i={i}>
            {refineBtn(i)}
            {rebuildBtn(i)}
            {archiveBtn(i)}
          </IdeaLine>
        )}
      />
      <div className="grid gap-4 xl:grid-cols-2">
        <Bucket
          channelId={channelId}
          eyebrow="Record"
          title="Ready to record"
          items={ready}
          total={ready.length}
          empty="No script is ready to record."
          row={(i) => (
            <IdeaLine key={i.id} i={i}>
              <Link href={`/production/teleprompter/${i.id}`} className={`${ROW_BTN} text-accent`}>
                Record<span className="sr-only"> {i.title}</span>
              </Link>
              {refineBtn(i)}
              {rebuildBtn(i)}
              {archiveBtn(i)}
            </IdeaLine>
          )}
        />
        <Bucket
          channelId={channelId}
          eyebrow="Attention"
          title="Needs attention"
          items={attention}
          total={b.counts.failed + attention.length - b.failed.length}
          empty="Nothing needs attention."
          action={
            b.failed.length > 1 ? (
              <Button size="sm" variant="outline" disabled={a.busy === "retry-all"} onClick={() => a.retryAll(b.failed.map((i) => i.id))}>
                {a.busy === "retry-all" ? "Starting…" : `Retry all ${b.failed.length}`}
              </Button>
            ) : null
          }
          row={(i) => (
            <IdeaLine
              key={i.id}
              i={i}
              extra={
                i.script_error ? (
                  <span className="break-words text-xs text-danger">{i.script_error}</span>
                ) : i.open_claims ? (
                  <span className="text-xs text-needs">{i.open_claims} claims to check</span>
                ) : null
              }
            >
              {i.script_state === "failed" ? rebuildBtn(i, "Retry script") : refineBtn(i)}
              {archiveBtn(i)}
            </IdeaLine>
          )}
        />
      </div>
      <Bucket
        channelId={channelId}
        eyebrow="Now"
        title="In progress"
        items={underway}
        total={underway.length + older}
        empty="No idea is being researched or written."
        row={(i) => (
          <IdeaLine
            key={i.id}
            i={i}
            extra={
              i.script_state === "generating" ? (
                <span className="flex items-center gap-1.5 text-xs text-muted">
                  <LiveDot tone="accent" label="Writing" /> Script being written
                </span>
              ) : (
                <span className="text-xs text-muted">No script yet</span>
              )
            }
          >
            {refineBtn(i)}
            {rebuildBtn(i, i.script_state === "ready" ? "Rebuild" : "Complete script")}
            {archiveBtn(i)}
          </IdeaLine>
        )}
      />
      <Bucket
        channelId={channelId}
        eyebrow="Approved"
        title="Approved"
        items={approved}
        total={Math.max(0, b.counts.approved - (b.approved.length - approved.length))}
        empty="Nothing approved yet. Approve a recommendation to move it into production."
        action={
          approved.length ? (
            <Link href="/production" className="text-xs text-muted hover:text-text">
              Production board
            </Link>
          ) : null
        }
        row={(i) => (
          <IdeaLine key={i.id} i={i}>
            {i.in_production ? (
              <Badge tone="success">{(i.production_status || "in production").replace(/_/g, " ")}</Badge>
            ) : (
              <Link href="/production" className={`${ROW_BTN} text-accent`}>
                Start production<span className="sr-only"> {i.title}</span>
              </Link>
            )}
          </IdeaLine>
        )}
      />
      <div className="flex flex-col gap-2">
        <button type="button" className="self-start text-sm text-accent hover:underline" aria-expanded={archOpen} onClick={() => setArchOpen((v) => !v)}>
          {archOpen ? "Hide archived" : "Archived"}
          {b.counts.archived ? <span className="font-mono text-xs"> {b.counts.archived}</span> : null}
        </button>
        {archOpen ? (
          archBusy && !archived ? (
            <Skeleton className="h-16" />
          ) : archErr ? (
            <p role="alert" className="text-sm text-danger">
              {archErr}
            </p>
          ) : archived && archived.length === 0 ? (
            <Quiet>No archived ideas.</Quiet>
          ) : (
            <ul className="flex flex-col divide-y divide-border">
              {(archived ?? []).map((i) => (
                <li key={i.id} className="py-2">
                  <Link href={`/research/ideas/${i.id}`} className="text-sm font-medium hover:text-accent">
                    {i.title}
                  </Link>
                </li>
              ))}
            </ul>
          )
        ) : null}
        {b.counts.rejected ? (
          <p className="text-xs text-muted">
            {b.counts.rejected} rejected idea{b.counts.rejected === 1 ? "" : "s"} are kept out of research.{" "}
            <Link href={`/research?channel=${channelId}`} className="text-accent underline underline-offset-2">
              Review them in Research
            </Link>
          </p>
        ) : null}
      </div>
    </div>
  );
}

/* ----------------------------------------------------------- scripts tab */

/**
 * Scripts by state — ready, being written, failed (with the recorded reason)
 * and not started — each with the action that recovers or uses it.
 */
export function ChannelScriptsTab({ channelId, data, reload }: { channelId: string; data: Workspace | null; reload: (fresh?: boolean) => Promise<void> }) {
  const a = useIdeaActions(() => void reload(true));
  if (!data) return <Skeleton className="h-64" />;
  const s = data.scripts;
  const btn = (i: WorkspaceIdea, label: string) => (
    <button
      type="button"
      className={`${ROW_BTN} ${label === "Rebuild" ? "text-muted hover:text-text" : "text-accent"}`}
      disabled={a.busy === `rebuild:${i.id}`}
      onClick={() => a.rebuild(i)}
    >
      {a.busy === `rebuild:${i.id}` ? "Starting…" : label}
      <span className="sr-only"> {i.title}</span>
    </button>
  );
  const stat = (label: string, n: number, tone: string) => (
    <div className="flex flex-col gap-0.5 rounded-md bg-surface px-4 py-3 ring-surface">
      <span className="folio">{label}</span>
      <span className={`font-mono text-2xl tabular-nums ${n ? tone : "text-muted"}`}>{n}</span>
    </div>
  );
  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {stat("Ready", s.counts.ready, "text-success")}
        {stat("Being written", s.counts.writing, "text-accent")}
        {stat("Failed", s.counts.failed, "text-danger")}
        {stat("Not started", s.counts.missing, "text-text")}
      </div>
      <Bucket
        channelId={channelId}
        eyebrow="Failed"
        title="Failed scripts"
        items={s.failed}
        total={s.counts.failed}
        empty="No script failed."
        action={
          s.failed.length > 1 ? (
            <Button size="sm" disabled={a.busy === "retry-all"} onClick={() => a.retryAll(s.failed.map((i) => i.id))}>
              {a.busy === "retry-all" ? "Starting…" : `Retry all ${s.failed.length}`}
            </Button>
          ) : null
        }
        row={(i) => (
          <IdeaLine key={i.id} i={i} extra={<span className="break-words text-xs text-danger">{i.script_error || "No reason was recorded."}</span>}>
            {btn(i, "Retry script")}
            <Link href={`/research/ideas/${i.id}`} className={`${ROW_BTN} text-muted hover:text-text`}>
              Open<span className="sr-only"> {i.title}</span>
            </Link>
          </IdeaLine>
        )}
      />
      <div className="grid gap-4 xl:grid-cols-2">
        <Bucket
          channelId={channelId}
          eyebrow="In progress"
          title="Being written"
          items={s.writing}
          total={s.counts.writing}
          empty="No script is being written."
          row={(i) => (
            <IdeaLine key={i.id} i={i} extra={<span className="flex items-center gap-1.5 text-xs text-muted"><LiveDot tone="accent" label="Writing" /> Writing on your computer</span>} />
          )}
        />
        <Bucket
          channelId={channelId}
          eyebrow="Not started"
          title="Ideas without a script"
          items={s.missing}
          total={s.counts.missing}
          empty="Every idea has a script."
          row={(i) => (
            <IdeaLine key={i.id} i={i}>
              {btn(i, "Complete script")}
            </IdeaLine>
          )}
        />
      </div>
      <Bucket
        channelId={channelId}
        eyebrow="Complete"
        title="Ready scripts"
        items={s.ready}
        total={s.counts.ready}
        empty="No finished script yet."
        row={(i) => (
          <IdeaLine key={i.id} i={i}>
            <Link href={`/research/ideas/${i.id}`} className={`${ROW_BTN} text-accent`}>
              Script Studio<span className="sr-only"> {i.title}</span>
            </Link>
            <Link href={`/production/teleprompter/${i.id}`} className={`${ROW_BTN} text-muted hover:text-text`}>
              Prompter<span className="sr-only"> {i.title}</span>
            </Link>
            {btn(i, "Rebuild")}
          </IdeaLine>
        )}
      />
    </div>
  );
}
