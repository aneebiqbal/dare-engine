"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button, Notice, Skeleton } from "./ui";

export type OpportunityEvidence = {
  id: string;
  title: string;
  url?: string | null;
  provider?: string | null;
  authority?: string | null;
  published_at?: string | null;
};

export type OpportunityCard = {
  id: string;
  rank: number;
  status: "open" | "saved" | "dismissed" | "researching" | "reangling" | "replaced";
  run_id?: string | null;
  run?: { status: string; ideas: number } | null;
  working_title: string;
  original_title?: string | null;
  premise?: string | null;
  hook?: string | null;
  why_now?: string | null;
  why_care?: string | null;
  why_keep_watching?: string | null;
  demonstration?: string | null;
  payoff?: string | null;
  original_contribution?: string | null;
  thumbnail_direction?: string | null;
  evidence: OpportunityEvidence[];
  existing_coverage?: { title: string; url?: string | null; published_at?: string | null }[];
  archetype?: string | null;
  archetype_name?: string | null;
  mix?: string | null;
  mix_label?: string | null;
  interest?: string | null;
  production_difficulty: "easy" | "moderate" | "hard";
  recording_effort: string;
  effort_reasons?: string[];
  needs?: string[];
  next_action: string;
  angle_note?: string | null;
  replaces?: string | null;
  assessment?: { verdict: string; codes: string[]; fixes: string[]; scores: Record<string, number> };
};

export type OpportunitiesView = {
  slate: {
    id: string;
    slate_date: string;
    state: "queued" | "generating" | "done" | "failed";
    detail?: string | null;
    reason_fewer?: string | null;
    playbook_version: string;
    notes?: string[];
    stats?: { proposed?: number; picked?: number; mix?: string[] };
  } | null;
  cards: OpportunityCard[];
  saved: OpportunityCard[];
  dismissed?: number;
  playbook_version: string;
};

export type TodaysOpportunitiesProps = {
  channelId: string;
  compact?: boolean;
  onResearch?: (runs: { id: string; run_id?: string; error?: string }[]) => void;
};

const POLL_MS = 5_000;

function effortLabel(level: OpportunityCard["production_difficulty"]): string {
  if (level === "easy") return "Quick to record";
  if (level === "hard") return "A longer session";
  return "One session";
}

function csrf(): string {
  if (typeof document === "undefined") return "";
  const m = document.cookie.match(/(?:^|;\s*)clipdesk_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

async function call<T>(method: "GET" | "POST", path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET" && csrf()) headers["X-CSRF-Token"] = csrf();
  const res = await fetch(`/api${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      const raw = data?.error?.message ?? data?.detail ?? data;
      detail = typeof raw === "string" ? raw : JSON.stringify(raw);
    } catch {
      /* keep statusText */
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

function day(iso?: string | null): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d.toISOString().slice(0, 10);
}

export function TodaysOpportunities({ channelId, compact = false, onResearch }: TodaysOpportunitiesProps) {
  const base = `/me/channels/${encodeURIComponent(channelId)}/opportunities`;
  const [view, setView] = useState<OpportunitiesView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const alive = useRef(true);

  const load = useCallback(async () => {
    try {
      const v = await call<OpportunitiesView>("GET", base);
      if (alive.current) {
        setView(v);
        setError(null);
      }
    } catch (e) {
      if (alive.current) setError(e instanceof Error ? e.message : "Could not load opportunities");
    }
  }, [base]);

  useEffect(() => {
    alive.current = true;
    load();
    return () => {
      alive.current = false;
    };
  }, [load]);

  const pending = useMemo(
    () =>
      !!view &&
      ((view.slate && (view.slate.state === "queued" || view.slate.state === "generating")) ||
        view.cards.some((c) => c.status === "reangling" || (c.status === "researching" && c.run?.status !== "done"))),
    [view],
  );

  useEffect(() => {
    if (!pending) return;
    const t = setInterval(load, POLL_MS);
    return () => clearInterval(t);
  }, [pending, load]);

  async function act(key: string, method: "POST", path: string, body?: unknown) {
    setBusy(key);
    try {
      const out = await call<OpportunitiesView & { started?: { id: string; run_id?: string; error?: string }[] }>(
        method,
        path,
        body,
      );
      setView(out);
      setError(null);
      if (out.started) onResearch?.(out.started);
    } catch (e) {
      setError(e instanceof Error ? e.message : "That did not work");
    } finally {
      setBusy(null);
    }
  }

  if (!view && !error) {
    return (
      <section aria-busy="true" aria-label="Today's best opportunities" className="flex flex-col gap-3">
        <Skeleton className="h-6 w-56" />
        <Skeleton className="h-40 w-full" />
      </section>
    );
  }

  const slate = view?.slate ?? null;
  const cards = view?.cards ?? [];
  const actionable = cards.filter((c) => c.status === "open" || c.status === "saved");
  const writing = slate?.state === "queued" || slate?.state === "generating";

  return (
    <section aria-labelledby="todays-opportunities" className="flex flex-col gap-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 id="todays-opportunities" className="app-h2">
            Today&rsquo;s opportunities
          </h2>
          <p className="text-xs text-muted">
            {writing
              ? "Writing today's concepts."
              : cards.length
                ? `${cards.length} concepts from your interests.`
                : "Fresh concepts from the interests you approved."}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {actionable.length > 1 && (
            <Button size="sm" variant="outline" disabled={!!busy} onClick={() => act("all", "POST", `${base}/research`, { all: true })}>
              Research all
            </Button>
          )}
          <Button
            size="sm"
            variant={slate ? "ghost" : "outline"}
            disabled={!!busy || pending}
            onClick={() => act("generate", "POST", `${base}/generate`)}
          >
            {slate ? "Find new concepts" : "Find today's concepts"}
          </Button>
        </div>
      </header>

      {error && <Notice tone="warn">{error}</Notice>}
      {writing && <Notice>Your computer is writing today's concepts. This usually takes one to two minutes.</Notice>}
      {slate?.state === "failed" && <Notice tone="warn">{slate.detail ?? "Generating failed."}</Notice>}
      {slate?.reason_fewer ? <p className="text-xs text-muted">{slate.reason_fewer}</p> : null}
      {/* The server can put the same sentence in `reason_fewer` and `notes`;
          show it once. */}
      {(slate?.notes ?? [])
        .filter((n) => n !== slate?.reason_fewer)
        .map((n) => (
          <p key={n} className="text-xs text-muted">
            {n}
          </p>
        ))}

      <ol className="flex flex-col gap-3" aria-label="Opportunities">
        {cards.map((c) => {
          const working = c.status === "researching" || c.status === "reangling";
          const researched = c.status === "researching" && c.run?.status === "done" && (c.run.ideas ?? 0) > 0;
          const facts = [
            c.interest,
            effortLabel(c.production_difficulty),
            c.status === "saved" ? "Saved" : null,
            working ? (researched ? `${c.run?.ideas} ideas` : "Researching") : null,
          ].filter(Boolean);
          return (
            <li key={c.id} className="flex flex-col gap-3 rounded-md bg-surface p-4 ring-surface">
              <div className="flex flex-col gap-1">
                <h3 className="app-h3 leading-snug">{c.working_title}</h3>
                {c.premise ? <p className="text-sm leading-relaxed">{c.premise}</p> : null}
                {facts.length ? <p className="text-xs text-muted">{facts.join(" · ")}</p> : null}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {researched ? (
                  <a href={`/channels/${channelId}#ideas`} className="inline-flex items-center rounded bg-hi px-4 py-2 text-sm font-medium text-hi-ink">
                    Open ideas
                  </a>
                ) : (
                  <Button size="sm" disabled={!!busy || working} onClick={() => act(`r-${c.id}`, "POST", `${base}/${c.id}/research`)}>
                    {working ? "Researching…" : "Research this"}
                  </Button>
                )}
                <Button size="sm" variant="ghost" disabled={!!busy || working} onClick={() => act(`d-${c.id}`, "POST", `${base}/${c.id}/dismiss`)}>
                  Dismiss
                </Button>
              </div>
              <details className="text-sm" open={!compact}>
                <summary className="cursor-pointer text-xs text-muted">Research details</summary>
                <div className="mt-2 flex flex-col gap-2 text-sm">
                  {c.hook ? <p><span className="text-muted">Opens with. </span>{c.hook}</p> : null}
                  {c.why_now ? <p><span className="text-muted">Why now. </span>{c.why_now}</p> : null}
                  {c.why_care ? <p><span className="text-muted">Why people watch. </span>{c.why_care}</p> : null}
                  {c.original_contribution ? <p><span className="text-muted">What you add. </span>{c.original_contribution}</p> : null}
                  {c.recording_effort ? (
                    <p>
                      <span className="text-muted">Recording. </span>
                      {c.recording_effort}
                      {c.needs && c.needs.length > 0 ? ` Check you have ${c.needs.join(", ")}.` : ""}
                    </p>
                  ) : null}
                  {c.evidence.length > 0 ? (
                    <ul className="flex flex-col gap-1 text-xs">
                      {c.evidence.map((e) => (
                        <li key={e.id}>
                          {e.url ? (
                            <a className="underline" href={e.url} target="_blank" rel="noreferrer noopener">
                              {e.title}
                            </a>
                          ) : (
                            e.title
                          )}
                          <span className="text-muted">
                            {" "}
                            · {e.authority ?? "source"}
                            {day(e.published_at) ? ` · ${day(e.published_at)}` : ""}
                          </span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-xs text-muted">No sources stored for this concept.</p>
                  )}
                  {c.angle_note ? <p className="text-xs text-muted">{c.angle_note}</p> : null}
                  <div className="flex flex-wrap gap-2">
                    <Button size="sm" variant="outline" disabled={!!busy || working} onClick={() => act(`a-${c.id}`, "POST", `${base}/${c.id}/angle`)}>
                      Find a different angle
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={!!busy}
                      onClick={() => act(`s-${c.id}`, "POST", `${base}/${c.id}/save`, { saved: c.status !== "saved" })}
                    >
                      {c.status === "saved" ? "Unsave" : "Save for later"}
                    </Button>
                  </div>
                </div>
              </details>
            </li>
          );
        })}
      </ol>

      {slate?.state === "done" && cards.length === 0 && (
        <p className="text-sm text-muted">No concept passed the checks today. Research an interest, then find new concepts.</p>
      )}
      {(view?.saved ?? []).filter((s) => !cards.some((c) => c.id === s.id)).length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-muted">Saved for later</summary>
          <ul className="mt-2 flex flex-col gap-1">
            {(view?.saved ?? [])
              .filter((s) => !cards.some((c) => c.id === s.id))
              .map((s) => (
                <li key={s.id} className="flex flex-wrap items-center gap-2">
                  <span>{s.working_title}</span>
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={!!busy}
                    onClick={() => act(`r-${s.id}`, "POST", `${base}/${s.id}/research`)}
                  >
                    Research this
                  </Button>
                </li>
              ))}
          </ul>
        </details>
      )}
    </section>
  );
}

export default TodaysOpportunities;
