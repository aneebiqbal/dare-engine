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

  return { board, error, loading, reload: load };
}

/* ------------------------------------------------------------- summary */

function SummaryStrip({ board }: { board: Board }) {
  const { summary, worker } = board;
  const items = [
    { label: "In production", value: summary.total, tone: "text-text" },
    { label: "Blocked", value: summary.blocked, tone: summary.blocked ? "text-danger" : "text-text" },
    { label: "Due this week", value: summary.due_soon, tone: summary.due_soon ? "text-needs" : "text-text" },
    { label: "Writing now", value: summary.running, tone: summary.running ? "text-accent" : "text-text" },
  ];
  return (
    <div className="grid grid-cols-2 gap-px overflow-hidden rounded-md bg-border ring-surface sm:grid-cols-5">
      {items.map((it) => (
        <div key={it.label} className="flex flex-col gap-1 bg-surface px-4 py-3">
          <span className="folio">{it.label}</span>
          <span className={`text-2xl font-semibold tabular-nums tracking-tight ${it.tone}`}>{it.value}</span>
        </div>
      ))}
      <div className="col-span-2 flex flex-col gap-1 bg-surface px-4 py-3 sm:col-span-1">
        <span className="folio">Your computer</span>
        <span className="flex items-center gap-2 text-sm font-medium">
          <LiveDot tone={worker?.online ? "success" : "muted"} label={worker?.online ? "online" : "offline"} />
          {!worker?.paired ? "Not connected" : worker.online ? worker.device_name || "Online" : "Offline"}
        </span>
        {!worker?.online && (
          <Link href="/settings" className="text-xs text-muted hover:text-accent">
            {worker?.paired ? "Start ClipDesk on it to run scripts" : "Connect a computer"}
          </Link>
        )}
      </div>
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
        className="inline-flex items-center justify-center rounded-md bg-accent px-3 py-1.5 text-xs font-medium text-accent-ink transition hover:bg-accent/90"
      >
        {action.label}
      </Link>
    );
  }
  return (
    <Button size="sm" className="!px-3 !py-1.5 !text-xs" disabled={busy} onClick={() => onRun(card)}>
      {busy ? "Working…" : action.label}
    </Button>
  );
}

function Card({
  card,
  busy,
  onRun,
}: {
  card: BoardCard;
  busy: boolean;
  onRun: (card: BoardCard) => void;
}) {
  const due = shortDate(card.due_date);
  const p = card.project;
  return (
    <li className="group flex flex-col gap-2.5 rounded-md bg-surface p-3 ring-surface transition hover:ring-accent/40">
      <div className="flex flex-wrap gap-1.5">
        {card.blockers.map((b) => (
          <Badge key={b} tone="danger">
            {b}
          </Badge>
        ))}
        {card.priority === "high" && <Badge tone="needs">High</Badge>}
        {due && !card.blockers.includes("Overdue") && <Badge tone="muted">Due {due}</Badge>}
        {card.recommended && <Badge tone="accent">Recommended</Badge>}
      </div>
      <Link href={cardHref(card)} className="text-sm font-medium leading-snug hover:text-accent">
        {card.title || "Untitled idea"}
      </Link>
      <p className="text-xs text-muted">
        {[
          card.channel_name,
          card.evidence_count ? `${card.evidence_count} sources` : null,
          card.claims_total ? `${card.claims_total - card.open_claims}/${card.claims_total} claims clear` : null,
        ]
          .filter(Boolean)
          .join(" · ") || " "}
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
            <div className="h-full rounded-full bg-accent" style={{ width: `${Math.max(4, p.progress)}%` }} />
          </div>
        </div>
      )}
      <div className="flex items-center justify-between gap-2 pt-0.5">
        <ActionButton card={card} busy={busy} onRun={onRun} />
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
      </div>
    </li>
  );
}

/* --------------------------------------------------------------- board */

export function ProductionBoard({ user }: { user: Me }) {
  const admin = user.role === "admin";
  const router = useRouter();
  const toast = useToast();
  const { board, error, loading, reload } = useBoard();
  const [busy, setBusy] = useState<string | null>(null);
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

  const filtered = query || channel || blockedOnly;

  return (
    <div className="flex flex-col gap-5">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1.5">
          <span className="folio">Production</span>
          <h1 className="text-balance text-[clamp(1.75rem,3.4vw,2.5rem)] font-semibold leading-[1.05] tracking-[-0.02em]">
            What to do next to ship a video
          </h1>
          <p className="text-sm text-muted">
            Every approved idea, the stage it is in, and its one next step.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link
            href="/research"
            className="rounded-md px-3 py-2 text-sm text-muted ring-surface hover:bg-surface-2 hover:text-text"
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
              body="Approve an idea in Research. It appears here with its script, fact-check and recording steps."
              action={
                <Link href="/research" className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-accent-ink">
                  Open Research
                </Link>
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
                  className="w-full rounded-md bg-surface px-3 py-2 text-sm ring-surface placeholder:text-muted sm:w-64"
                />
                {channels.length > 1 && (
                  <select
                    value={channel}
                    onChange={(e) => setChannel(e.target.value)}
                    aria-label="Filter by channel"
                    className="rounded-md bg-surface px-3 py-2 text-sm ring-surface"
                  >
                    <option value="">All channels</option>
                    {channels.map(([id, name]) => (
                      <option key={id} value={id}>
                        {name}
                      </option>
                    ))}
                  </select>
                )}
                <label className="flex items-center gap-2 rounded-md px-3 py-2 text-sm text-muted ring-surface">
                  <input type="checkbox" checked={blockedOnly} onChange={(e) => setBlockedOnly(e.target.checked)} />
                  Blocked only
                </label>
                {filtered && (
                  <span className="text-xs text-muted">
                    {cards.length} of {board.cards.length}
                  </span>
                )}
              </div>

              <div className="-mx-4 overflow-x-auto px-4 pb-2">
                <div className="grid min-w-[880px] grid-cols-5 gap-3">
                  {board.lanes.map((lane) => {
                    const inLane = cards.filter((c) => c.lane === lane.id);
                    return (
                      <section key={lane.id} aria-label={lane.label} className="flex min-w-0 flex-col gap-2">
                        <div className="flex flex-col gap-0.5 px-1">
                          <h2 className="flex items-center gap-2 text-sm font-semibold">
                            <span className={`h-2 w-2 rounded-full ${LANE_TONE[lane.id]}`} aria-hidden />
                            {lane.label}
                            <span className="font-mono text-xs text-muted">{inLane.length}</span>
                          </h2>
                          <p className="text-[11px] leading-snug text-muted">{lane.hint}</p>
                        </div>
                        <ul className="flex min-h-24 flex-col gap-2 rounded-md bg-surface-2/50 p-1.5">
                          {inLane.length === 0 ? (
                            <li className="px-2 py-6 text-center text-xs text-muted">Nothing here</li>
                          ) : (
                            inLane.map((card) => (
                              <Card key={card.id} card={card} busy={busy === card.id} onRun={run} />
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
            <Link href="/clips" className="hover:text-accent">
              All clips
            </Link>
            <Link href="/research" className="hover:text-accent">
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
