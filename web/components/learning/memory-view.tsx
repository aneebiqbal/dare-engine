"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, Notice, Skeleton } from "@/components/ui";
import { Section } from "@/components/work";
import { KIND_LABEL, learningApi, type MemoryItem, type MemoryKind, type MemoryOverview } from "./learning-api";

function ItemRow({ item, onChanged }: { item: MemoryItem; onChanged: () => void }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(item.text);
  const [busy, setBusy] = useState(false);

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await fn();
      onChanged();
    } finally {
      setBusy(false);
    }
  };

  return (
    <li className="flex flex-col gap-1 rounded-md bg-surface-2 px-3 py-2 text-sm">
      {editing ? (
        <div className="flex flex-col gap-2">
          <textarea
            className="w-full rounded-md bg-surface p-2 text-sm ring-1 ring-border"
            value={text}
            maxLength={200}
            onChange={(e) => setText(e.target.value)}
            aria-label="Memory text"
          />
          <div className="flex gap-2">
            <Button size="sm" disabled={busy || !text.trim()} onClick={() => run(() => learningApi.edit(item.id, { text }))}>
              Save
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <p>{item.text}</p>
      )}
      <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted">
        <span className="font-mono">weight {item.weight.toFixed(2)}</span>
        {item.evidence_count > 1 ? <span>· seen {item.evidence_count}×</span> : null}
        <span>· {item.source.replace("signal:", "from ").replaceAll("_", " ")}</span>
        {item.edited ? <Badge tone="muted">edited</Badge> : null}
        {!editing ? (
          <>
            <button type="button" className="underline" onClick={() => setEditing(true)}>
              Edit
            </button>
            <button type="button" className="underline" disabled={busy} onClick={() => run(() => learningApi.remove(item.id))}>
              Delete
            </button>
          </>
        ) : null}
      </div>
    </li>
  );
}

/**
 * Everything ClipDesk learned from this creator's explicit feedback for one
 * channel (or the account when `channelId` is omitted): learned preferences
 * (bounded weights), memory items by kind, recent signals and versions.
 * Every change is versioned; any version can be restored. Learning can be
 * turned off (signals are then logged but nothing is learned or used).
 */
export function MemoryView({ channelId = null }: { channelId?: string | null }) {
  const [data, setData] = useState<MemoryOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await learningApi.overview(channelId));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load creative memory");
    }
  }, [channelId]);

  useEffect(() => {
    void load();
  }, [load]);

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await fn();
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Request failed");
    } finally {
      setBusy(false);
    }
  };

  if (error && !data) return <Notice tone="warn">{error}</Notice>;
  if (!data) return <Skeleton className="h-40" />;

  const byKind = new Map<MemoryKind, MemoryItem[]>();
  for (const item of data.items) byKind.set(item.kind, [...(byKind.get(item.kind) ?? []), item]);
  const empty = data.items.length === 0 && data.weights.length === 0;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-muted">
          Learned only from your explicit feedback · version {data.version} · weights bounded to ±{data.bounds.weight}, fading
          by half every {data.bounds.half_life_days} days.
        </p>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => act(() => learningApi.setLearning(!data.learning_enabled, channelId))}>
          {data.learning_enabled ? "Pause learning" : "Resume learning"}
        </Button>
      </div>
      {!data.learning_enabled ? <Notice>Learning is paused: feedback is kept but nothing new is learned or used.</Notice> : null}
      {error ? <Notice tone="warn">{error}</Notice> : null}
      {empty ? (
        <Card className="p-4 text-sm text-muted">
          Nothing learned yet. Use the quick feedback on an idea (More like this, Funnier, Too generic…) and it shows up
          here.
        </Card>
      ) : null}

      {data.weights.length > 0 ? (
        <Section title="Learned preferences" count={data.weights.length}>
          <ul className="flex flex-col gap-1">
            {data.weights.slice(0, 20).map((w) => (
              <li key={w.key} className="flex items-center justify-between gap-2 text-sm">
                <span>
                  {w.text ?? w.key}{" "}
                  <span className={`font-mono text-[11px] ${w.value >= 0 ? "text-success" : "text-danger"}`}>
                    {w.value > 0 ? "+" : ""}
                    {w.value.toFixed(2)}
                  </span>
                </span>
                <button type="button" className="text-xs text-muted underline" disabled={busy} onClick={() => act(() => learningApi.forgetWeight(w.key, channelId))}>
                  Forget
                </button>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      {(Object.keys(KIND_LABEL) as MemoryKind[])
        .filter((k) => byKind.has(k))
        .map((kind) => (
          <Section key={kind} title={KIND_LABEL[kind]} count={byKind.get(kind)?.length}>
            <ul className="flex flex-col gap-2">
              {(byKind.get(kind) ?? []).map((item) => (
                <ItemRow key={item.id} item={item} onChanged={() => void load()} />
              ))}
            </ul>
          </Section>
        ))}

      {data.versions.length > 1 ? (
        <Section title="History" count={data.versions.length}>
          <ul className="flex flex-col gap-1 text-xs">
            {data.versions.map((v, i) => (
              <li key={v.version} className="flex items-center justify-between gap-2">
                <span>
                  <span className="font-mono">v{v.version}</span> · {v.reason}
                  {v.created_at ? <span className="text-muted"> · {new Date(v.created_at).toLocaleString()}</span> : null}
                </span>
                {i > 0 ? (
                  <button type="button" className="text-muted underline" disabled={busy} onClick={() => act(() => learningApi.rollback(v.version, channelId))}>
                    Restore
                  </button>
                ) : (
                  <Badge tone="success">current</Badge>
                )}
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
    </div>
  );
}
