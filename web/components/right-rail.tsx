"use client";

/**
 * The right-hand context rail's layout (workstream G). The rail's activity
 * internals — your computer, pipelines, running now, recently stopped, the
 * hardware graphs and the execution panel — belong to `context-rail.tsx`,
 * `execution-center.tsx` and `hardware-monitor.tsx` (workstream B). This file
 * owns what is around them:
 *
 *  - `RailContextProvider` (mounted by the shell) and `useRailContext(...)`:
 *    a page tells the rail what is relevant on it — next actions, recent
 *    completions and a few controls — and the rail shows them under "This
 *    page". A page that registers nothing adds nothing.
 *  - `RailPageContext`: that block, plus the model and provider status, in the
 *    rail's own section style. The rail body renders it once.
 *
 * Everything shown comes from the page's real data or from `/dashboard/runtime`;
 * nothing is estimated.
 */

import Link from "next/link";
import { createContext, useContext, useEffect, useId, useMemo, useState, type ReactNode } from "react";
import { dashboardApi, humanize, relativeTime, type RuntimeStatus } from "@/lib/dashboard-api";
import { Badge } from "./ui";
import { Icon } from "./icons";
import { HardwareMonitorSlot } from "./integration-slots";

export type RailAction = {
  id: string;
  label: string;
  detail?: string | null;
  href?: string;
  onClick?: () => void;
  busy?: boolean;
};

export type RailCompletion = { id: string; title: string; detail?: string | null; at?: string | null; href?: string | null };

export type RailPageInfo = {
  /** Shown as the block's heading, e.g. the channel name. */
  title: string;
  next?: RailAction[];
  completed?: RailCompletion[];
  controls?: RailAction[];
  /** false when the page shows the hardware monitor itself (one instance per page). */
  hardware?: boolean;
};

type Ctx = { info: RailPageInfo | null; set: (info: RailPageInfo | null) => void };
const RailCtx = createContext<Ctx | null>(null);

export function RailContextProvider({ children }: { children: ReactNode }) {
  const [info, set] = useState<RailPageInfo | null>(null);
  const value = useMemo(() => ({ info, set }), [info]);
  return <RailCtx.Provider value={value}>{children}</RailCtx.Provider>;
}

/** Register what the rail should show for the current page; cleared on unmount. */
export function useRailContext(info: RailPageInfo | null) {
  const ctx = useContext(RailCtx);
  const set = ctx?.set;
  // Serialised so a re-render with equal content does not re-set state.
  const key = info
    ? JSON.stringify({ ...info, next: info.next?.map(({ onClick: _o, ...r }) => r), controls: info.controls?.map(({ onClick: _o, ...r }) => r) })
    : "";
  useEffect(() => {
    if (!set) return;
    set(info);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [set, key]);
  useEffect(() => () => set?.(null), [set]);
}

function Block({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2">
        <h2 id={id} className="folio">
          {title}
        </h2>
        {action}
      </div>
      {children}
    </section>
  );
}

const ROW = "flex items-start gap-2 px-3 py-2 text-xs";

function ActionRow({ a }: { a: RailAction }) {
  const body = (
    <>
      <span className="min-w-0 flex-1">
        <span className="block font-medium text-text">{a.label}</span>
        {a.detail ? <span className="block truncate text-muted">{a.detail}</span> : null}
      </span>
      <span aria-hidden className="mt-0.5 text-muted">
        <Icon name="arrow" size={12} />
      </span>
    </>
  );
  if (a.href) {
    return (
      <Link href={a.href} className={`${ROW} transition hover:bg-surface-2`}>
        {body}
      </Link>
    );
  }
  return (
    <button type="button" disabled={a.busy} onClick={a.onClick} className={`${ROW} w-full text-left transition hover:bg-surface-2 disabled:opacity-50`}>
      {body}
    </button>
  );
}

const MODEL_TONE: Record<string, "success" | "accent" | "needs" | "danger" | "muted"> = {
  RUNNING: "accent",
  LOADED_IDLE: "success",
  AVAILABLE: "success",
  INSTALLED: "muted",
  IDLE: "muted",
  LOADING: "accent",
  FAILED: "danger",
  OFFLINE: "danger",
  NOT_INSTALLED: "needs",
  UNKNOWN: "muted",
};

/** Models on the connected computer, compact: state, and the last error if any. */
function ModelStatus() {
  const [data, setData] = useState<RuntimeStatus | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    let live = true;
    const load = () => {
      if (document.hidden) return;
      dashboardApi
        .runtime()
        .then((d) => live && (setData(d), setError(false)))
        .catch(() => live && setError(true));
    };
    load();
    const t = setInterval(load, 30_000);
    return () => {
      live = false;
      clearInterval(t);
    };
  }, []);
  if (error && !data) return <p className="rounded-md bg-surface-2/60 px-3 py-2 text-xs text-muted">Model status unavailable.</p>;
  if (!data) return <p className="rounded-md bg-surface-2/60 px-3 py-2 text-xs text-muted">Checking…</p>;
  const models = data.models.slice(0, 4);
  if (models.length === 0) {
    return (
      <p className="rounded-md bg-surface-2/60 px-3 py-2 text-xs text-muted">
        No model reported yet.{" "}
        {/* Underlined always, not only on hover: a link inside a sentence must
            be distinguishable without relying on colour. */}
        <Link href="/settings/devices" className="text-accent underline decoration-border underline-offset-4">
          Device setup
        </Link>
      </p>
    );
  }
  return (
    <ul className="divide-y divide-border rounded-md bg-surface ring-surface">
      {models.map((m) => (
        <li key={`${m.device_id}:${m.name}`} className="flex flex-col gap-0.5 px-3 py-2 text-xs">
          <span className="flex items-center gap-2">
            <span className="min-w-0 flex-1 truncate font-mono text-text">{m.name}</span>
            <Badge tone={MODEL_TONE[m.state] ?? "muted"}>{humanize(m.state.toLowerCase())}</Badge>
          </span>
          {m.running_task ? <span className="truncate text-text">Running: {m.running_task}</span> : null}
          {m.last_error ? <span className="truncate text-danger" title={m.last_error}>{m.last_error}</span> : null}
        </li>
      ))}
    </ul>
  );
}

/**
 * The page's own block in the rail, then the model status. Rendered once by
 * the rail body, above or below the activity sections as the rail decides.
 */
export function RailPageContext() {
  const info = useContext(RailCtx)?.info ?? null;
  const now = Date.now();
  const [advOpen, setAdvOpen] = useState(false);
  return (
    <>
      {info && (info.next?.length || info.completed?.length || info.controls?.length) ? (
        <Block title={`This page · ${info.title}`}>
          {info.controls?.length ? (
            <div className="flex flex-wrap gap-1.5">
              {info.controls.map((c) =>
                c.href ? (
                  <Link key={c.id} href={c.href} className="rounded-md bg-surface px-2.5 py-1 text-xs font-medium ring-surface hover:bg-surface-2">
                    {c.label}
                  </Link>
                ) : (
                  <button
                    key={c.id}
                    type="button"
                    disabled={c.busy}
                    onClick={c.onClick}
                    className="rounded-md bg-surface px-2.5 py-1 text-xs font-medium ring-surface hover:bg-surface-2 disabled:opacity-50"
                  >
                    {c.busy ? "Starting…" : c.label}
                  </button>
                ),
              )}
            </div>
          ) : null}
          {info.next?.length ? (
            <div className="flex flex-col divide-y divide-border overflow-hidden rounded-md bg-surface ring-surface">
              {info.next.map((a) => (
                <ActionRow key={a.id} a={a} />
              ))}
            </div>
          ) : null}
          {info.completed?.length ? (
            <ul className="flex flex-col gap-1 px-1">
              {info.completed.slice(0, 4).map((c) => (
                <li key={c.id} className="flex items-center gap-2 text-xs">
                  <span aria-hidden className="text-success">
                    <Icon name="check" size={11} />
                  </span>
                  {c.href ? (
                    <Link href={c.href} className="min-w-0 flex-1 truncate hover:text-accent">
                      {c.title}
                    </Link>
                  ) : (
                    <span className="min-w-0 flex-1 truncate">{c.title}</span>
                  )}
                  <span className="shrink-0 text-[11px] text-muted">{relativeTime(c.at ?? null, now)}</span>
                </li>
              ))}
            </ul>
          ) : null}
        </Block>
      ) : null}
      {info?.hardware === false ? null : (
        <details
          className="group"
          onToggle={(e) => setAdvOpen((e.currentTarget as HTMLDetailsElement).open)}
        >
          <summary className="flex cursor-pointer list-none items-center justify-between gap-2 py-2 text-xs font-medium text-muted hover:text-text">
            Advanced · hardware and models
            <Icon name="arrow" size={12} className="transition-transform duration-2 ease-out group-open:-rotate-90" />
          </summary>
          {advOpen ? (
            <div className="flex flex-col gap-5 pb-1">
              <Block title="Hardware">
                <HardwareMonitorSlot compact />
              </Block>
              <Block
                title="Models"
                action={
                  <Link href="/settings/devices" className="text-[11px] text-muted hover:text-text">
                    Devices
                  </Link>
                }
              >
                <ModelStatus />
              </Block>
            </div>
          ) : null}
        </details>
      )}
    </>
  );
}
