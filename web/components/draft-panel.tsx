"use client";

/**
 * The automatic first draft (Mission 015).
 *
 * The plan is derived on the server from the stored recording plan and the real
 * recording. The creator can remove a clip or fix a caption, then render. The
 * result is a real playable file — never a placeholder — and its state comes
 * from the persisted draft row.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { errorMessage } from "@/lib/research-api";
import { Badge, Card, Notice, Skeleton, useToast } from "./ui";
import {
  draftApi,
  type DraftItem,
  type DraftPlan,
  type DraftStatus,
} from "@/lib/draft-api";

function Label({ children }: { children: React.ReactNode }) {
  return (
    <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
      {children}
    </span>
  );
}

export function DraftPanel({ ideaId }: { ideaId: string }) {
  const toast = useToast();
  const [status, setStatus] = useState<DraftStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [items, setItems] = useState<DraftItem[] | null>(null);
  const [historyCount, setHistoryCount] = useState(0);

  const load = useCallback(async () => {
    try {
      const next = await draftApi.status(ideaId);
      setStatus(next);
      setItems((prev) => (prev === null ? next.plan.items : prev));
      setError(null);
    } catch (e) {
      setError(errorMessage(e, "Could not load the draft plan"));
    }
    try {
      const history = await draftApi.history(ideaId);
      setHistoryCount(history.history.length);
    } catch {
      setHistoryCount(0);
    }
  }, [ideaId]);

  useEffect(() => {
    void load();
  }, [load]);

  const dirty = useMemo(
    () => (status && items ? JSON.stringify(items) !== JSON.stringify(status.plan.items) : false),
    [items, status],
  );

  function update(index: number, patch: Partial<DraftItem>) {
    setItems((prev) => (prev ? prev.map((it) => (it.index === index ? { ...it, ...patch } : it)) : prev));
  }

  function remove(index: number) {
    setItems((prev) => (prev ? prev.filter((it) => it.index !== index) : prev));
  }

  function move(index: number, dir: -1 | 1) {
    setItems((prev) => {
      if (!prev) return prev;
      const list = [...prev];
      const i = list.findIndex((it) => it.index === index);
      const j = i + dir;
      if (i < 0 || j < 0 || j >= list.length) return prev;
      [list[i], list[j]] = [list[j], list[i]];
      return list.map((it, n) => ({ ...it, index: n + 1 }));
    });
  }

  function trim(index: number, edge: "start" | "end", delta: number) {
    setItems((prev) => (prev ? prev.map((it) => {
      if (it.index !== index) return it;
      let start = it.source_start;
      let end = it.source_end;
      if (edge === "start") start = Math.min(start + delta, end - 0.5);
      else end = Math.max(end + delta, start + 0.5);
      return { ...it, source_start: Math.round(start * 100) / 100,
               source_end: Math.round(end * 100) / 100 };
    }) : prev));
  }

  async function render() {
    if (!status || !items || items.length === 0) return;
    setBusy(true);
    try {
      const plan: DraftPlan = { ...status.plan, items };
      const res = await draftApi.create(ideaId, plan);
      setStatus((prev) => (prev ? { ...prev, draft: res.draft } : prev));
      toast("First draft ready", "success");
      setError(null);
    } catch (e) {
      const message = errorMessage(e, "The draft could not be rendered");
      setError(message);
      toast(message, "danger");
    } finally {
      setBusy(false);
    }
  }

  async function undo() {
    setBusy(true);
    try {
      const res = await draftApi.undo(ideaId);
      setStatus((prev) => (prev ? { ...prev, draft: res.draft } : prev));
      setItems(res.draft.plan.items);
      toast("Undone. The previous plan is restored.", "success");
      setError(null);
      await load();
    } catch (e) {
      const message = errorMessage(e, "Nothing to undo");
      setError(message);
      toast(message, "danger");
    } finally {
      setBusy(false);
    }
  }

  if (!status) {
    return error ? <Notice tone="warn">{error}</Notice> : <Skeleton className="h-64" />;
  }

  const { plan, draft } = status;
  const missing = plan.missing ?? [];

  return (
    <div className="flex flex-col gap-4">
      {error ? <Notice tone="warn">{error}</Notice> : null}

      <Card>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex min-w-0 flex-col gap-1">
            <h2 className="text-sm font-semibold">First draft · automatic assembly</h2>
            <p className="text-xs text-muted">
              {plan.source
                ? `${plan.source.filename} · ${Math.round(plan.source.duration_seconds)}s source`
                : "No recording attached to this idea yet"}
              {" · "}
              <Label>{plan.basis}</Label>
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={draft?.state === "ready" ? "success" : draft?.state === "failed" ? "danger" : "muted"}>
              {draft?.state === "ready" ? "Ready" : draft?.state === "failed" ? "Failed" : "Not rendered"}
            </Badge>
            <button
              type="button"
              onClick={() => void render()}
              disabled={busy || !plan.source || !items || items.length === 0}
              className="min-h-[2.75rem] rounded-full bg-hi px-4 py-2 text-sm font-medium text-hi-ink transition-transform hover:shadow-[4px_4px_0_0_var(--text)] active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {busy
                ? "Assembling…"
                : dirty
                  ? "Render this plan"
                  : draft?.state === "ready"
                    ? "Render again"
                    : "Create first draft"}
            </button>
            <button
              type="button"
              onClick={() => void undo()}
              disabled={busy || historyCount < 2}
              title={historyCount < 2 ? "No earlier plan yet" : "Restore the previous plan"}
              className="min-h-[2.75rem] rounded-full border-[1.5px] border-text px-4 py-2 text-sm font-medium transition-transform hover:bg-surface-2 active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-50"
            >
              Undo
            </button>
          </div>
        </div>

        {!plan.source ? (
          <p className="mt-3 text-sm text-muted">
            Attach the source recording on the Recording tab first. The draft is assembled from real footage —
            with no recording there is nothing to assemble.
          </p>
        ) : (
          <p className="mt-3 text-sm text-muted">
            {items?.length ?? 0} clips · planned {Math.round(plan.planned_duration_seconds)}s ·{" "}
            {plan.captions ? "captions on" : "no captions"}. Reorder, trim, caption or remove, then render.
          </p>
        )}
      </Card>

      {missing.length ? (
        <Notice tone="warn">
          {missing.length} planned shot{missing.length === 1 ? "" : "s"} had no usable footage:{" "}
          {missing.map((m) => m.scene).join(", ")}.
        </Notice>
      ) : null}

      {plan.source && items && items.length ? (
        <Card>
          <h3 className="mb-2 text-sm font-semibold">Editing plan</h3>
          <ul className="flex flex-col divide-y divide-border">
            {items.map((it) => (
              <li key={it.index} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-start sm:gap-4">
                <div className="flex min-w-0 flex-1 flex-col gap-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted">
                      {String(it.index).padStart(2, "0")}
                    </span>
                    <span className="text-sm font-medium">{it.scene}</span>
                    {it.clamped ? <Badge tone="needs">clamped</Badge> : null}
                    <span className="font-mono text-xs text-muted">
                      {it.source_start.toFixed(1)}s–{it.source_end.toFixed(1)}s
                    </span>
                  </div>
                  <input
                    type="text"
                    value={it.caption}
                    onChange={(e) => update(it.index, { caption: e.target.value })}
                    aria-label={`Caption for ${it.scene}`}
                    placeholder="Caption (the spoken line)"
                    className="min-h-[2.75rem] rounded-[10px] bg-surface-2 px-3 py-2 text-sm ring-1 ring-border focus:outline-none focus:ring-2 focus:ring-text"
                  />
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => move(it.index, -1)}
                    disabled={it.index === items[0]?.index}
                    className="min-h-[2.5rem] rounded-md px-2.5 py-1.5 text-xs text-muted ring-1 ring-border hover:text-text disabled:opacity-40"
                  >
                    ↑
                  </button>
                  <button
                    type="button"
                    onClick={() => move(it.index, 1)}
                    disabled={it.index === items[items.length - 1]?.index}
                    className="min-h-[2.5rem] rounded-md px-2.5 py-1.5 text-xs text-muted ring-1 ring-border hover:text-text disabled:opacity-40"
                  >
                    ↓
                  </button>
                  <button
                    type="button"
                    onClick={() => trim(it.index, "start", 0.5)}
                    className="min-h-[2.5rem] rounded-md px-2.5 py-1.5 text-xs text-muted ring-1 ring-border hover:text-text"
                  >
                    Trim start
                  </button>
                  <button
                    type="button"
                    onClick={() => trim(it.index, "end", -0.5)}
                    className="min-h-[2.5rem] rounded-md px-2.5 py-1.5 text-xs text-muted ring-1 ring-border hover:text-text"
                  >
                    Trim end
                  </button>
                  <button
                    type="button"
                    onClick={() => remove(it.index)}
                    className="min-h-[2.5rem] rounded-md px-3 py-1.5 text-sm text-muted ring-1 ring-border hover:text-danger hover:ring-danger"
                  >
                    Remove
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      {draft?.state === "ready" ? (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className="text-sm font-semibold">Playable draft</h3>
            <a
              href={draftApi.url(ideaId)}
              className="rounded-md px-3 py-2 text-sm text-accent ring-1 ring-surface hover:bg-surface-2"
            >
              Download mp4
            </a>
            <a
              href={`/api/execution/ideas/${ideaId}/interchange`}
              className="rounded-md px-3 py-2 text-sm text-accent ring-1 ring-surface hover:bg-surface-2"
            >
              DaVinci package
            </a>
          </div>
          {/* The file is real and persisted; the browser plays it directly. */}
          <div className="mt-3 flex justify-center">
            <video
              controls
              playsInline
              preload="metadata"
              src={draftApi.url(ideaId)}
              style={{ aspectRatio: "9 / 16", height: "min(62vh, 560px)", width: "auto" }}
              className="rounded-[14px] bg-black ring-1 ring-border"
            />
          </div>
          <p className="mt-2 text-xs text-muted">
            {draft.duration_seconds != null ? `${draft.duration_seconds.toFixed(1)}s` : ""} · 1080×1920 ·
            assembled from the real recording · not a colour-graded finish.
          </p>
        </Card>
      ) : null}

      {draft?.state === "failed" ? (
        <Notice tone="warn">The last render failed: {draft.error ?? "unknown error"}.</Notice>
      ) : null}
    </div>
  );
}
