"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type Me } from "@/lib/api";
import type { ActivityItem } from "@/lib/dashboard-api";
import {
  errorMessage,
  researchApi,
  type BoardCard,
  type BoardLaneId,
  type ProductionBoard as Board,
} from "@/lib/research-api";
import { Badge, Button, EmptyState, Skeleton, useToast } from "./ui";
import { DirectorToday } from "./director";
import { budgetPart, queuePart, useNow } from "./dashboard-sections";
import { LiveDot } from "./work";
import { WatchAI } from "./live-output";
import { productionApi, type BulkAction, type BulkResult, type MovableCard } from "./production-api";

/** Poll fast only while something on this page is moving. */
const FAST_MS = 6000;
const SLOW_MS = 30000;

const STAGE_LABEL: Record<string, string> = {
  planned: "Planned",
  recording: "Recording",
  imported: "Footage imported",
  analyzing: "Analysing footage",
  clips_ready: "Clips ready",
  reviewed: "Clips reviewed",
  exported: "Exported",
};

const LANE_TONE: Record<BoardLaneId, string> = {
  script: "bg-needs",
  fact_check: "bg-danger",
  ready: "bg-accent",
  editing: "bg-accent",
  done: "bg-success",
};

function shortDate(iso: string | null): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function ago(iso: string | null | undefined, now: number): string | null {
  if (!iso) return null;
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return null;
  const s = Math.max(0, Math.round((now - t) / 1000));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${s % 60}s`;
  return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
}

function cardHref(card: BoardCard): string {
  if (card.project_only && card.project) return `/production/${card.project.id}`;
  return `/research/ideas/${card.id}`;
}

/* ------------------------------------------------------------------ data */

function useBoard() {
  const [board, setBoard] = useState<Board | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const next = await researchApi.productionBoard();
      setBoard(next);
      setError(null);
      return next;
    } catch (e) {
      setError(errorMessage(e, "Could not load the production board"));
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let live = true;
    const tick = async () => {
      const next = await load();
      if (!live) return;
      const moving = !!next && (next.active.length > 0 || next.summary.running > 0);
      timer.current = setTimeout(tick, moving ? FAST_MS : SLOW_MS);
    };
    tick();
    const onFocus = () => {
      if (document.visibilityState === "visible") load();
    };
    document.addEventListener("visibilitychange", onFocus);
    return () => {
      live = false;
      if (timer.current) clearTimeout(timer.current);
      document.removeEventListener("visibilitychange", onFocus);
    };
  }, [load]);

  return { board, error, loading, reload: load, setBoard };
}

/* ------------------------------------------------------------- summary */

function SummaryStrip({ board }: { board: Board }) {
  const { worker, lanes, cards } = board;
  const counts = lanes.filter((l) => l.count > 0);
  const next = cards.find((c) => c.lane !== "done");
  const nextHref = next ? (next.project ? `/production/${next.project.id}` : `/research/ideas/${next.id}`) : null;
  return (
    <div className="flex flex-col gap-4 rounded-md bg-surface p-4 ring-surface sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-3">
        <p className="text-[0.9375rem] leading-[1.55] text-muted">
          <span className="folio mr-3 text-text">Where things stand</span>
          {counts.length
            ? counts.map((l) => `${l.count} ${l.label.toLowerCase()}`).join("  ·  ")
            : "Nothing in production yet."}
        </p>
        {next && nextHref ? (
          <Link
            href={nextHref}
            className="inline-flex min-h-[2.75rem] items-center rounded-full border-[1.5px] border-text px-4 text-sm font-[560] transition-colors duration-1 ease-out hover:bg-text hover:text-bg"
          >
            Next: {next.action.label}
          </Link>
        ) : null}
      </div>
      {next?.blockers.length ? <p className="text-xs text-danger">{next.blockers.join(" · ")}</p> : null}
      <p className="border-t border-border pt-3 text-xs text-muted">
        {worker?.online
          ? `${worker.device_name ?? "Your computer"} is online.`
          : worker?.paired
            ? "Your computer is offline — scripts and media wait until it is back."
            : "No computer connected — scripts and media wait."}{" "}
        <Link
          href="/settings/devices"
          className="inline-flex min-h-[2.75rem] items-center underline underline-offset-4 hover:text-text"
        >
          {worker?.online ? "Devices" : "Connect a computer"}
        </Link>
      </p>
    </div>
  );
}

/* ---------------------------------------------------------- live strip */

function LiveStrip({ active }: { active: ActivityItem[] }) {
  const now = useNow(active.length > 0);
  if (!active.length) return null;
  return (
    <section aria-label="Running now" className="rounded-md bg-surface p-4 ring-surface">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <LiveDot tone="accent" label="live" /> Running now
          <span className="font-mono text-xs text-muted">({active.length})</span>
        </h2>
        <Link href="/" className="text-xs text-muted hover:text-accent">
          Pause or cancel on the dashboard
        </Link>
      </div>
      <ul className="flex flex-col divide-y divide-border">
        {active.slice(0, 5).map((a) => {
          const parts = [
            a.detail,
            a.status === "waiting_for_worker" ? a.reason || "waiting for your computer" : null,
            queuePart(a.queue_ahead),
            budgetPart(a.counters, now),
            a.partial?.ideas ? `${a.partial.ideas} idea${a.partial.ideas === 1 ? "" : "s"} so far` : null,
            a.child?.model ? `model ${a.child.model}` : a.model ? `model ${a.model}` : null,
          ].filter(Boolean);
          return (
            <li key={a.id} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-2">
              <div className="min-w-0">
                <p className="truncate text-sm font-medium">
                  {a.href ? (
                    <Link href={a.href} className="hover:text-accent">
                      {a.label}
                    </Link>
                  ) : (
                    a.label
                  )}
                  {a.channel_name ? <span className="text-muted"> · {a.channel_name}</span> : null}
                </p>
                <p className="text-xs text-muted">{parts.join(" · ")}</p>
                {(a.child?.id || a.source === "job") && (
                  <div className="mt-2">
                    <WatchAI jobId={a.child?.id ?? a.id} defaultOpen={(a.child?.status ?? a.status) === "running"} />
                  </div>
                )}
              </div>
              <span className="font-mono text-xs tabular-nums text-muted">
                {ago(a.started_at, now) ?? ""}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/* --------------------------------------------------------------- cards */

function ActionButton({
  card,
  busy,
  onRun,
}: {
  card: BoardCard;
  busy: boolean;
  onRun: (card: BoardCard) => void;
}) {
  const { action } = card;
  if (action.kind === "busy") {
    return (
      <span className="inline-flex items-center gap-2 text-xs font-medium text-accent" role="status">
        <LiveDot tone="accent" label="running" /> {action.label}
      </span>
    );
  }
  if (action.kind === "link" && action.href) {
    return (
      <Link
        href={action.href}
        className="inline-flex items-center justify-center whitespace-nowrap rounded-full bg-hi px-3 py-1.5 text-xs font-medium text-hi-ink transition hover:shadow-[4px_4px_0_0_var(--text)]"
      >
        {action.label}
      </Link>
    );
  }
  return (
    <Button size="sm" className="!px-3 !py-1.5 !text-xs whitespace-nowrap" disabled={busy} onClick={() => onRun(card)}>
      {busy ? "Working…" : action.label}
    </Button>
  );
}

const BULK_LABEL: Record<BulkAction, string> = {
  start_production: "Start production",
  write_script: "Write script",
};

/** Keyboard (and pointer) alternative to drag-and-drop: every lane, with the
 *  server's verdict — a valid move, or the reason it is not possible. */
function MoveMenu({
  card,
  lanes,
  onMove,
}: {
  card: MovableCard;
  lanes: Board["lanes"];
  onMove: (card: MovableCard, lane: BoardLaneId) => void;
}) {
  const moves = card.moves ?? {};
  const targets = lanes.filter((l) => l.id !== card.lane);
  if (card.project_only || !targets.length) return null;
  const anyAllowed = targets.some((l) => moves[l.id]?.allowed);
  return (
    <details className="group/move relative">
      <summary
        className={`cursor-pointer list-none rounded px-1.5 py-0.5 text-xs hover:bg-surface-2 ${
          anyAllowed ? "text-accent" : "text-muted"
        }`}
        aria-label={`Move “${card.title || "idea"}” to another lane`}
      >
        Move…
      </summary>
      <ul
        className={`absolute z-20 mt-1 flex w-72 ${
          card.lane === "editing" || card.lane === "done" ? "right-0" : "left-0"
        } flex-col gap-1 rounded-md bg-surface p-2 shadow-[var(--shadow-float)] ring-surface`}
      >
        {targets.map((lane) => {
          const v = moves[lane.id];
          return (
            <li key={lane.id}>
              <button
                type="button"
                aria-disabled={!v?.allowed}
                onClick={(e) => {
                  (e.currentTarget.closest("details") as HTMLDetailsElement | null)?.removeAttribute("open");
                  onMove(card, lane.id);
                }}
                className={`flex w-full flex-col items-start rounded px-2 py-1.5 text-left text-xs ${
                  v?.allowed ? "hover:bg-accent/10" : "cursor-not-allowed opacity-80 hover:bg-surface-2"
                }`}
              >
                <span className={`font-medium ${v?.allowed ? "text-text" : "text-muted"}`}>
                  {v?.allowed ? "→ " : "✕ "}
                  {lane.label}
                </span>
                <span className="text-[11px] leading-snug text-muted">
                  {v?.allowed ? v.label : v?.reason ?? "Not possible from here."}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </details>
  );
}

function Card({
  card,
  busy,
  onRun,
  selected,
  onSelect,
  lanes,
  onMove,
  onDragStart,
  onDragEnd,
}: {
  card: MovableCard;
  busy: boolean;
  onRun: (card: BoardCard) => void;
  selected: boolean;
  onSelect: (card: MovableCard, on: boolean) => void;
  lanes: Board["lanes"];
  onMove: (card: MovableCard, lane: BoardLaneId) => void;
  onDragStart: (card: MovableCard) => void;
  onDragEnd: () => void;
}) {
  const due = shortDate(card.due_date);
  const p = card.project;
  const selectable = !card.project_only;
  return (
    <li
      draggable={selectable}
      onDragStart={(e) => {
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", card.id);
        onDragStart(card);
      }}
      onDragEnd={onDragEnd}
      className={`group flex flex-col gap-2.5 rounded-md bg-surface p-3 ring-surface transition hover:ring-accent/40 ${
        selected ? "ring-2 ring-accent/70" : ""
      } ${selectable ? "cursor-grab active:cursor-grabbing" : ""}`}
    >
      <div className="flex items-start gap-2">
        {selectable ? (
          <label className="flex min-h-[2.75rem] items-center">
            <input
              type="checkbox"
              checked={selected}
              onChange={(e) => onSelect(card, e.target.checked)}
              aria-label={`Select “${card.title || "idea"}”`}
              className="h-4 w-4 shrink-0 accent-[var(--accent)]"
            />
          </label>
        ) : null}
        <div className="flex flex-wrap gap-1.5">
          {card.blockers.map((b) => (
            <Badge key={b} tone="danger">
              {b}
            </Badge>
          ))}
          {card.priority === "high" && <Badge tone="needs">High</Badge>}
          {due && !card.blockers.includes("Overdue") && <Badge tone="muted">Due {due}</Badge>}
          {card.recommended && <Badge tone="muted">Recommended</Badge>}
        </div>
      </div>
      <Link
        href={cardHref(card)}
        className="-my-2 block py-2 text-sm font-medium leading-snug hover:text-accent"
        draggable={false}
      >
        {card.title || "Untitled idea"}
      </Link>
      <p className="text-xs text-muted">
        {[
          card.channel_name,
          card.evidence_count ? `${card.evidence_count} sources` : null,
          card.claims_total ? `${card.claims_total - card.open_claims}/${card.claims_total} claims clear` : null,
          card.scenes?.total ? `${card.scenes.recorded}/${card.scenes.total} scenes recorded` : null,
        ]
          .filter(Boolean)
          .join(" · ") || " "}
      </p>
      {p && (
        <div className="flex flex-col gap-1">
          <div className="flex justify-between text-[11px] text-muted">
            <span>{STAGE_LABEL[p.stage] ?? p.stage}</span>
            {p.clips.total > 0 && (
              <span>
                {p.clips.ready}/{p.clips.total} clips
              </span>
            )}
          </div>
          <div className="h-1 overflow-hidden rounded-full bg-surface-2" aria-hidden>
            <div className="h-full rounded-full bg-hi" style={{ width: `${Math.max(4, p.progress)}%` }} />
          </div>
        </div>
      )}
      <div className="flex items-center justify-between gap-2 pt-0.5">
        <ActionButton card={card} busy={busy} onRun={onRun} />
        <div className="flex items-center gap-2">
          {card.has_script && !card.project_only ? (
            <Link
              href={`/production/teleprompter/${card.id}`}
              className="text-xs text-muted hover:text-accent"
              title="Open the script in the teleprompter"
            >
              Prompter
            </Link>
          ) : null}
          {card.pdf && (
            <a
              href={api.pdfUrl(card.id)}
              className="text-xs text-muted hover:text-accent"
              target="_blank"
              rel="noreferrer"
            >
              PDF
            </a>
          )}
          <MoveMenu card={card} lanes={lanes} onMove={onMove} />
        </div>
      </div>
    </li>
  );
}

function BulkBar({
  cards,
  busy,
  onRun,
  onClear,
}: {
  cards: MovableCard[];
  busy: BulkAction | null;
  onRun: (action: BulkAction) => void;
  onClear: () => void;
}) {
  if (!cards.length) return null;
  const actions: BulkAction[] = ["start_production", "write_script"];
  return (
    <div
      role="region"
      aria-label="Bulk actions"
      className="sticky top-2 z-30 flex flex-wrap items-center gap-2 rounded-md bg-surface px-4 py-2.5 shadow-[var(--shadow-float)] ring-surface"
    >
      <span className="text-sm font-medium">{cards.length} selected</span>
      {actions.map((action) => {
        const eligible = cards.filter((c) => c.bulk?.[action] === null).length;
        return (
          <Button
            key={action}
            size="sm"
            variant={eligible ? "primary" : "outline"}
            className="!px-3 !py-1.5 !text-xs"
            disabled={!eligible || busy !== null}
            onClick={() => onRun(action)}
            title={eligible ? undefined : "None of the selected cards can do this"}
          >
            {busy === action ? "Working…" : `${BULK_LABEL[action]} (${eligible}/${cards.length})`}
          </Button>
        );
      })}
      <button type="button" onClick={onClear} className="ml-auto text-xs text-muted hover:text-text">
        Clear selection
      </button>
    </div>
  );
}

function BulkReport({ report, onClose }: { report: { action: BulkAction; results: BulkResult[] } | null; onClose: () => void }) {
  if (!report) return null;
  const skipped = report.results.filter((r) => !r.ok);
  const done = report.results.length - skipped.length;
  return (
    <div role="status" className="flex flex-col gap-1 rounded-md bg-surface p-3 text-sm ring-surface">
      <div className="flex items-center justify-between gap-2">
        <p className="font-medium">
          {BULK_LABEL[report.action]}: {done} done{skipped.length ? `, ${skipped.length} skipped` : ""}
        </p>
        <button type="button" onClick={onClose} className="text-xs text-muted hover:text-text">
          Dismiss
        </button>
      </div>
      {skipped.length ? (
        <ul className="flex flex-col gap-0.5 text-xs text-muted">
          {skipped.map((r) => (
            <li key={r.id}>
              {r.id.slice(0, 8)} — {r.reason}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

/* --------------------------------------------------------------- board */

export function ProductionBoard({ user }: { user: Me }) {
  const admin = user.role === "admin";
  const router = useRouter();
  const toast = useToast();
  const { board, error, loading, reload, setBoard } = useBoard();
  const [busy, setBusy] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [bulkBusy, setBulkBusy] = useState<BulkAction | null>(null);
  const [bulkReport, setBulkReport] = useState<{ action: BulkAction; results: BulkResult[] } | null>(null);
  const [dragging, setDragging] = useState<MovableCard | null>(null);
  const [overLane, setOverLane] = useState<BoardLaneId | null>(null);
  const [query, setQuery] = useState("");
  const [channel, setChannel] = useState("");
  const [blockedOnly, setBlockedOnly] = useState(false);
  const [teamOpen, setTeamOpen] = useState(false);

  const channels = useMemo(() => {
    const seen = new Map<string, string>();
    for (const c of board?.cards ?? []) {
      if (c.channel_id && c.channel_name) seen.set(c.channel_id, c.channel_name);
    }
    return [...seen.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  }, [board]);

  const cards = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (board?.cards ?? []).filter(
      (c) =>
        (!q || (c.title || "").toLowerCase().includes(q)) &&
        (!channel || c.channel_id === channel) &&
        (!blockedOnly || c.blockers.length > 0),
    );
  }, [board, query, channel, blockedOnly]);

  async function run(card: BoardCard) {
    setBusy(card.id);
    try {
      if (card.action.kind === "start") {
        const project = await api.createProjectFromIdea(card.id);
        toast(project.duplicate ? "Opening the existing project" : "Production started", "success");
        router.push(`/production/${project.id}`);
        return;
      }
      if (card.action.kind === "post") {
        await researchApi.retryScript(card.id);
        toast("Script queued. This card updates when it is ready.", "success");
        await reload();
      }
    } catch (e) {
      toast(errorMessage(e, `Could not ${card.action.label.toLowerCase()}`), "danger");
    } finally {
      setBusy(null);
    }
  }

  // Selection survives refreshes only for cards still on the board.
  useEffect(() => {
    if (!board) return;
    const ids = new Set(board.cards.map((c) => c.id));
    setSelected((prev) => {
      const next = new Set([...prev].filter((id) => ids.has(id)));
      return next.size === prev.size ? prev : next;
    });
  }, [board]);

  const selectedCards = useMemo(
    () => (board?.cards ?? []).filter((c) => selected.has(c.id)) as MovableCard[],
    [board, selected],
  );

  function select(card: MovableCard, on: boolean) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (on) next.add(card.id);
      else next.delete(card.id);
      return next;
    });
  }

  async function runBulk(action: BulkAction) {
    setBulkBusy(action);
    try {
      const out = await productionApi.bulk(action, selectedCards.map((c) => c.id));
      setBoard(out.board);
      setBulkReport({ action: out.action, results: out.results });
      setSelected(new Set(out.results.filter((r) => !r.ok).map((r) => r.id)));
      const done = out.results.filter((r) => r.ok).length;
      toast(`${BULK_LABEL[action]}: ${done} of ${out.results.length} done`, done ? "success" : "info");
    } catch (e) {
      toast(errorMessage(e, `Could not ${BULK_LABEL[action].toLowerCase()}`), "danger");
    } finally {
      setBulkBusy(null);
    }
  }

  async function move(card: MovableCard, lane: BoardLaneId) {
    const verdict = card.moves?.[lane];
    const label = board?.lanes.find((l) => l.id === lane)?.label ?? lane;
    if (!verdict?.allowed) {
      toast(`Can’t move to ${label}: ${verdict?.reason ?? "not possible from here."}`, "info");
      return;
    }
    if (!window.confirm(`${verdict.label}?\n\n${verdict.reason}`)) return;
    setBusy(card.id);
    try {
      const out = await productionApi.move(card.id, lane);
      setBoard(out.board);
      toast(`${verdict.label} — done`, "success");
    } catch (e) {
      toast(errorMessage(e, `Could not move to ${label}`), "danger");
      await reload();
    } finally {
      setBusy(null);
    }
  }

  const filtered = query || channel || blockedOnly;
  // Only lanes with real work are shown; the drag copy must not promise a
  // target that is not on screen.
  const visibleLanes = board
    ? board.lanes.filter((l) => cards.some((c) => c.lane === l.id))
    : [];

  return (
    <div className="flex flex-col gap-5">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1.5">
          <span className="folio">Production</span>
          <h1 className="app-h1 text-balance">
            What to do next to ship a video
          </h1>
          <p className="text-sm text-muted">
            Every approved idea, the stage it is in, and its one next step.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link
            href="/research"
            className="inline-flex min-h-[2.75rem] items-center rounded-md px-3 py-2 text-sm text-muted ring-surface hover:bg-surface-2 hover:text-text"
          >
            Approve more ideas
          </Link>
          <Button variant="outline" size="sm" onClick={() => reload()} disabled={loading}>
            {loading ? "Refreshing…" : "Refresh"}
          </Button>
        </div>
      </header>

      {board === null && !error ? (
        <div className="flex flex-col gap-4" aria-busy="true" role="status" aria-label="Loading">
          <Skeleton className="h-20" />
          <div className="grid gap-3 md:grid-cols-3 xl:grid-cols-5">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton key={i} className="h-64" />
            ))}
          </div>
        </div>
      ) : error && board === null ? (
        <div role="alert" className="flex flex-col items-start gap-3 rounded-md bg-surface p-5 ring-surface">
          <p className="text-sm text-danger">{error}</p>
          <Button size="sm" variant="outline" onClick={() => reload()}>
            Try again
          </Button>
        </div>
      ) : board ? (
        <>
          {error && <p className="text-xs text-muted">Live updates are not reaching this page right now — retrying.</p>}
          <SummaryStrip board={board} />
          <LiveStrip active={board.active} />

          {board.cards.length === 0 ? (
            <EmptyState
              title="Nothing in production yet"
              body="Production is where an approved idea becomes a recorded, edited video. Approve one in Research, or start from a script that is already ready."
              action={
                <div className="flex flex-wrap items-center gap-2">
                  <Link href="/scripts" className="inline-flex min-h-[2.75rem] items-center rounded-full bg-hi px-4 py-2 text-sm font-medium text-hi-ink">
                    Open ready scripts
                  </Link>
                  <Link href="/research" className="inline-flex min-h-[2.75rem] items-center rounded-full border border-text px-4 py-2 text-sm font-medium">
                    Approve an idea
                  </Link>
                </div>
              }
            />
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2" role="search">
                <input
                  type="search"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Find an idea"
                  aria-label="Find an idea by title"
                  className="min-h-[2.75rem] w-full rounded-md bg-surface px-3 py-2 text-sm ring-surface placeholder:text-muted sm:w-64"
                />
                {channels.length > 1 && (
                  <select
                    value={channel}
                    onChange={(e) => setChannel(e.target.value)}
                    aria-label="Filter by channel"
                    className="min-h-[2.75rem] rounded-md bg-surface px-3 py-2 text-sm ring-surface"
                  >
                    <option value="">All channels</option>
                    {channels.map(([id, name]) => (
                      <option key={id} value={id}>
                        {name}
                      </option>
                    ))}
                  </select>
                )}
                <label className="flex min-h-[2.75rem] items-center gap-2 rounded-md px-3 py-2 text-sm text-muted ring-surface">
                  <input type="checkbox" checked={blockedOnly} onChange={(e) => setBlockedOnly(e.target.checked)} />
                  Blocked only
                </label>
                {filtered && (
                  <span className="text-xs text-muted">
                    {cards.length} of {board.cards.length}
                  </span>
                )}
              </div>

              <BulkBar
                cards={selectedCards}
                busy={bulkBusy}
                onRun={runBulk}
                onClear={() => setSelected(new Set())}
              />
              <BulkReport report={bulkReport} onClose={() => setBulkReport(null)} />
              <p className="text-[11px] text-muted">
                {visibleLanes.length > 1
                  ? "Drag a card to another lane, or use its “Move…” menu. Only moves the real state allows are accepted; the others say what has to happen first."
                  : "Use a card’s “Move…” menu to change its stage. Only moves the real state allows are accepted; the others say what has to happen first."}
              </p>

              <div className="-mx-4 overflow-x-auto px-4 pb-2">
                {/* Only lanes with real work are shown: five permanently empty
                    lanes are a defect, not a board (skill v6 §AL). */}
                <div
                  className="grid gap-3"
                  style={{
                    gridTemplateColumns: `repeat(${Math.max(visibleLanes.length, 1)}, minmax(0, 1fr))`,
                  }}
                >
                  {visibleLanes
                    .map((lane) => {
                    const inLane = cards.filter((c) => c.lane === lane.id) as MovableCard[];
                    const verdict = dragging && dragging.lane !== lane.id ? dragging.moves?.[lane.id] : undefined;
                    const isOver = overLane === lane.id && !!dragging && dragging.lane !== lane.id;
                    const selectable = inLane.filter((c) => !c.project_only);
                    const allSelected = selectable.length > 0 && selectable.every((c) => selected.has(c.id));
                    return (
                      <section
                        key={lane.id}
                        aria-label={lane.label}
                        className="flex min-w-0 flex-col gap-2"
                        onDragOver={(e) => {
                          if (!dragging) return;
                          e.preventDefault();
                          e.dataTransfer.dropEffect = "move";
                          if (overLane !== lane.id) setOverLane(lane.id);
                        }}
                        onDragLeave={(e) => {
                          if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOverLane(null);
                        }}
                        onDrop={(e) => {
                          e.preventDefault();
                          const card = dragging;
                          setDragging(null);
                          setOverLane(null);
                          if (card && card.lane !== lane.id) void move(card, lane.id);
                        }}
                      >
                        <div className="flex flex-col gap-0.5 px-1">
                          <h2 className="flex items-center gap-2 text-sm font-semibold">
                            <span className={`h-2 w-2 rounded-full ${LANE_TONE[lane.id]}`} aria-hidden />
                            {lane.label}
                            <span className="font-mono text-xs text-muted">{inLane.length}</span>
                            {selectable.length > 1 ? (
                              <button
                                type="button"
                                className="ml-auto text-[11px] font-normal text-muted hover:text-text"
                                onClick={() =>
                                  setSelected((prev) => {
                                    const next = new Set(prev);
                                    for (const c of selectable) {
                                      if (allSelected) next.delete(c.id);
                                      else next.add(c.id);
                                    }
                                    return next;
                                  })
                                }
                              >
                                {allSelected ? "Clear" : "Select all"}
                              </button>
                            ) : null}
                          </h2>
                          <p className="text-[11px] leading-snug text-muted">{lane.hint}</p>
                        </div>
                        <ul
                          className={`relative flex min-h-24 flex-col gap-2 rounded-md p-1.5 ${
                            dragging && dragging.lane !== lane.id
                              ? verdict?.allowed
                                ? isOver
                                  ? "bg-success/15 ring-2 ring-success/60"
                                  : "bg-success/5 ring-1 ring-success/40"
                                : isOver
                                  ? "bg-danger/10 ring-2 ring-danger/50"
                                  : "bg-surface-2/50 opacity-70"
                              : "bg-surface-2/50"
                          }`}
                        >
                          {isOver ? (
                            <li
                              role="status"
                              className={`rounded px-2 py-1.5 text-[11px] leading-snug ${
                                verdict?.allowed ? "bg-success/15 text-success" : "bg-danger/10 text-danger"
                              }`}
                            >
                              {verdict?.allowed ? `Drop: ${verdict.label}` : `Can’t move here: ${verdict?.reason ?? "not possible."}`}
                            </li>
                          ) : null}
                          {inLane.length === 0 ? (
                            <li className="px-2 py-6 text-center text-xs text-muted">Nothing here</li>
                          ) : (
                            inLane.map((card) => (
                              <Card
                                key={card.id}
                                card={card}
                                busy={busy === card.id}
                                onRun={run}
                                selected={selected.has(card.id)}
                                onSelect={select}
                                lanes={board.lanes}
                                onMove={move}
                                onDragStart={setDragging}
                                onDragEnd={() => {
                                  setDragging(null);
                                  setOverLane(null);
                                }}
                              />
                            ))
                          )}
                        </ul>
                      </section>
                    );
                  })}
                </div>
              </div>
            </>
          )}

          <div className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-muted">
            <Link href="/clips" className="inline-flex min-h-[2.75rem] items-center hover:text-accent">
              All clips
            </Link>
            <Link href="/research" className="inline-flex min-h-[2.75rem] items-center hover:text-accent">
              Research
            </Link>
          </div>
        </>
      ) : null}

      {admin ? (
        <details
          className="rounded-md bg-surface p-4 ring-surface"
          onToggle={(e) => setTeamOpen((e.currentTarget as HTMLDetailsElement).open)}
        >
          <summary className="cursor-pointer text-sm font-medium">Team review, assignments and comparison</summary>
          {teamOpen ? (
            <div className="pt-4">
              <DirectorToday embedded />
            </div>
          ) : null}
        </details>
      ) : null}
    </div>
  );
}
