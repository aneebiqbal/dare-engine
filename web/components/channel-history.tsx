"use client";

/**
 * History: what left the active views. Archived ideas, research runs and
 * topics, each restorable (one at a time or in bulk), and research failures
 * older than the three days the workspace shows. Archiving never deletes:
 * evidence, scripts and learning signals stay stored.
 */

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ago, errorText } from "@/lib/channel-api";
import { workspaceApi, type ArchiveKind, type ChannelHistory } from "@/lib/workspace-api";
import { Button, Skeleton, useToast } from "./ui";
import { Disclosure, SelectBox, SelectionBar, StudioEmpty } from "./studio-kit";

type Row = { id: string; title: string; detail: string | null; href?: string };

function Group({
  kind,
  title,
  rows,
  busy,
  onRestore,
}: {
  kind: ArchiveKind;
  title: string;
  rows: Row[];
  busy: boolean;
  onRestore: (kind: ArchiveKind, ids: string[]) => Promise<void>;
}) {
  const [sel, setSel] = useState<Set<string>>(new Set());
  if (rows.length === 0) return null;
  return (
    <section className="card flex flex-col gap-2 p-4 sm:p-5" aria-label={title}>
      <h3 className="title-card flex items-baseline gap-2">
        {title} <span className="font-mono text-xs font-normal text-muted">{rows.length}</span>
      </h3>
      <ul className="flex flex-col divide-y divide-border">
        {rows.map((r) => (
          <li key={r.id} className="flex items-center gap-2 py-2">
            <SelectBox
              checked={sel.has(r.id)}
              label={`Select ${r.title}`}
              onChange={(on) =>
                setSel((p) => {
                  const n = new Set(p);
                  if (on) n.add(r.id);
                  else n.delete(r.id);
                  return n;
                })
              }
            />
            <div className="flex min-w-0 flex-1 flex-col">
              {r.href ? (
                <Link href={r.href} className="truncate text-sm font-medium hover:text-accent">
                  {r.title}
                </Link>
              ) : (
                <span className="truncate text-sm font-medium">{r.title}</span>
              )}
              {r.detail ? <span className="truncate text-xs text-muted">{r.detail}</span> : null}
            </div>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => void onRestore(kind, [r.id])}>
              Restore<span className="sr-only"> {r.title}</span>
            </Button>
          </li>
        ))}
      </ul>
      <SelectionBar count={sel.size} noun={kind === "run" ? "run" : kind} onClear={() => setSel(new Set())}>
        <Button
          size="sm"
          disabled={busy}
          onClick={() => void onRestore(kind, [...sel]).then(() => setSel(new Set()))}
        >
          Restore selected
        </Button>
      </SelectionBar>
    </section>
  );
}

export function ChannelHistoryView({ channelId, onChanged }: { channelId: string; onChanged: () => void }) {
  const toast = useToast();
  const [data, setData] = useState<ChannelHistory | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await workspaceApi.history(channelId));
      setError(null);
    } catch (e) {
      setError(errorText(e, "Could not load the history"));
    }
  }, [channelId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function restore(kind: ArchiveKind, ids: string[]) {
    setBusy(true);
    try {
      const res = await workspaceApi.archive(channelId, kind, ids, true);
      toast(
        res.skipped.length
          ? `Restored ${res.done.length}; ${res.skipped.length} skipped: ${res.skipped[0].reason}`
          : `Restored ${res.done.length === 1 ? "1 item" : `${res.done.length} items`}`,
        res.skipped.length ? undefined : "success",
      );
      await load();
      onChanged();
    } catch (e) {
      toast(errorText(e, "Could not restore"), "danger");
    } finally {
      setBusy(false);
    }
  }

  async function archiveRuns(ids: string[]) {
    setBusy(true);
    try {
      const res = await workspaceApi.archive(channelId, "run", ids);
      toast(`Archived ${res.done.length} old failure${res.done.length === 1 ? "" : "s"}`, "success");
      await load();
      onChanged();
    } catch (e) {
      toast(errorText(e, "Could not archive"), "danger");
    } finally {
      setBusy(false);
    }
  }

  if (error) {
    return (
      <p role="alert" className="rounded-md bg-danger-soft px-4 py-3 text-sm text-danger">
        {error}{" "}
        <button type="button" className="underline" onClick={() => void load()}>
          Retry
        </button>
      </p>
    );
  }
  if (!data) return <Skeleton className="h-48" />;
  const empty = !data.ideas.length && !data.runs.length && !data.topics.length && !data.old_failures.length;
  if (empty) {
    return (
      <StudioEmpty
        title="Nothing archived"
        body="Ideas, research runs and topics you archive come here. They stay stored, keep teaching the channel what you like, and can be restored at any time."
      />
    );
  }
  const openFailures = data.old_failures.filter((f) => !f.archived);
  return (
    <div className="flex flex-col gap-4">
      <Group
        kind="idea"
        title="Archived ideas"
        busy={busy}
        onRestore={restore}
        rows={data.ideas.map((i) => ({
          id: i.id,
          title: i.title,
          detail: i.archived_at ? `Archived ${ago(i.archived_at) ?? ""}` : null,
          href: `/research/ideas/${i.id}`,
        }))}
      />
      <Group
        kind="topic"
        title="Archived topics"
        busy={busy}
        onRestore={restore}
        rows={data.topics.map((t) => ({ id: t.id, title: t.label, detail: "Paused while archived" }))}
      />
      <Group
        kind="run"
        title="Archived research"
        busy={busy}
        onRestore={restore}
        rows={data.runs.map((r) => ({
          id: r.id,
          title: r.label,
          detail: [r.status.replace(/_/g, " "), `${r.ideas} idea${r.ideas === 1 ? "" : "s"}`, ago(r.created_at)]
            .filter(Boolean)
            .join(" · "),
        }))}
      />
      {data.old_failures.length ? (
        <Disclosure
          title="Older research failures"
          summary={`${data.old_failures.length} from more than three days ago${openFailures.length ? ` · ${openFailures.length} not archived` : ""}`}
        >
          <div className="flex flex-col gap-3">
            {openFailures.length ? (
              <Button size="sm" variant="outline" className="self-start" disabled={busy} onClick={() => void archiveRuns(openFailures.map((f) => f.id))}>
                Archive all {openFailures.length}
              </Button>
            ) : null}
            <ul className="flex flex-col divide-y divide-border">
              {data.old_failures.map((f) => (
                <li key={f.id} className="flex flex-col gap-0.5 py-2">
                  <span className="text-sm font-medium">
                    {f.label} <span className="font-normal text-muted">· {ago(f.created_at)}</span>
                  </span>
                  {f.error ? <span className="break-words text-xs text-danger">{f.error}</span> : null}
                </li>
              ))}
            </ul>
          </div>
        </Disclosure>
      ) : null}
    </div>
  );
}
