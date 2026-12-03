"use client";

// Today's Best Opportunities: 5-6 cards per channel per day (Agent E).
//
// Mount (G): <TodaysOpportunities channelId={id} />  — client component.
// Props:
//   channelId   string    the creator channel (required)
//   compact?    boolean   hide the evidence and reasons until a card is opened
//   onResearch? (runs: {id: string; run_id?: string; error?: string}[]) => void
//               called after "Research this / selected / all" starts child runs
// Endpoints (FastAPI, through the /api proxy; CSRF header on POST):
//   GET  /me/channels/{id}/opportunities                    -> OpportunitiesView
//   POST /me/channels/{id}/opportunities/generate           -> OpportunitiesView
//   POST /me/channels/{id}/opportunities/research {ids}|{all:true}
//   POST /me/channels/{id}/opportunities/{card}/research
//   POST /me/channels/{id}/opportunities/{card}/angle       (find a different angle)
//   POST /me/channels/{id}/opportunities/{card}/dismiss
//   POST /me/channels/{id}/opportunities/{card}/save        {saved?: boolean}
//   GET  /me/playbook                                        (the Creative Playbook)

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Badge, Button, Notice, Skeleton } from "./ui";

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
const DIFFICULTY_TONE = { easy: "success", moderate: "accent", hard: "needs" } as const;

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
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [open, setOpen] = useState<Set<string>>(new Set());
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
      if (out.started) {
        onResearch?.(out.started);
        setSelected(new Set());
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "That did not work");
    } finally {
      setBusy(null);
    }
  }

  const toggle = (set: Set<string>, id: string) => {
    const next = new Set(set);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    return next;
  };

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

  return (
    <section aria-labelledby="todays-opportunities" className="flex flex-col gap-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 id="todays-opportunities" className="text-lg font-medium">
            Today&rsquo;s best opportunities
          </h2>
          <p className="text-xs text-muted">
            {slate
              ? `${day(slate.slate_date) ?? "Today"} · ${slate.detail ?? slate.state} · playbook ${slate.playbook_version}`
              : "Fresh, different video ideas from what your approved interests are showing."}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {selected.size > 0 && (
            <Button
              size="sm"
              disabled={!!busy}
              onClick={() => act("selected", "POST", `${base}/research`, { ids: [...selected] })}
            >
              Research selected ({selected.size})
            </Button>
          )}
          {actionable.length > 1 && (
            <Button
              size="sm"
              variant="outline"
              disabled={!!busy}
              onClick={() => act("all", "POST", `${base}/research`, { all: true })}
            >
              Research all
            </Button>
          )}
          <Button
            size="sm"
            variant={slate ? "ghost" : "primary"}
            disabled={!!busy || pending}
            onClick={() => act("generate", "POST", `${base}/generate`)}
          >
            {slate ? "Propose again" : "Find today's opportunities"}
          </Button>
        </div>
      </header>

      {error && <Notice tone="warn">{error}</Notice>}
      {slate && (slate.state === "queued" || slate.state === "generating") && (
        <Notice>Your computer is writing today&rsquo;s opportunities. This usually takes one to two minutes.</Notice>
      )}
      {slate?.state === "failed" && <Notice tone="warn">{slate.detail ?? "Generating failed."}</Notice>}
      {slate?.reason_fewer && <Notice>{slate.reason_fewer}</Notice>}
      {(slate?.notes ?? []).map((n) => (
        <p key={n} className="text-xs text-muted">
          {n}
        </p>
      ))}

      <ol className="grid gap-3 md:grid-cols-2" aria-label="Opportunities">
        {cards.map((c) => {
          const expanded = !compact || open.has(c.id);
          const working = c.status === "researching" || c.status === "reangling";
          return (
            <li key={c.id} className="flex flex-col gap-3 rounded-md bg-surface p-4 ring-surface">
              <div className="flex flex-wrap items-center gap-2">
                {c.mix_label && <Badge tone="accent">{c.mix_label}</Badge>}
                {c.archetype_name && <Badge>{c.archetype_name}</Badge>}
                <Badge tone={DIFFICULTY_TONE[c.production_difficulty]}>{c.production_difficulty}</Badge>
                {c.status === "saved" && <Badge tone="success">saved</Badge>}
                {c.status === "researching" && (
                  <Badge tone="needs">{c.run?.status === "done" ? `researched · ${c.run.ideas} idea(s)` : "researching"}</Badge>
                )}
                {c.status === "reangling" && <Badge tone="needs">finding another angle</Badge>}
              </div>
              <label className="flex items-start gap-3">
                <input
                  type="checkbox"
                  className="mt-1"
                  aria-label={`Select ${c.working_title}`}
                  disabled={working}
                  checked={selected.has(c.id)}
                  onChange={() => setSelected((s) => toggle(s, c.id))}
                />
                <span className="flex flex-col gap-1">
                  <span className="text-base font-medium leading-snug">{c.working_title}</span>
                  {c.interest && <span className="text-xs text-muted">{c.interest}</span>}
                </span>
              </label>
              {c.premise && <p className="text-sm">{c.premise}</p>}
              <dl className="grid gap-2 text-xs">
                {c.why_now && (
                  <div>
                    <dt className="folio">Why now</dt>
                    <dd>{c.why_now}</dd>
                  </div>
                )}
                {c.why_care && (
                  <div>
                    <dt className="folio">Why viewers care</dt>
                    <dd>{c.why_care}</dd>
                  </div>
                )}
                {expanded && c.original_contribution && (
                  <div>
                    <dt className="folio">What you add</dt>
                    <dd>{c.original_contribution}</dd>
                  </div>
                )}
                {expanded && c.thumbnail_direction && (
                  <div>
                    <dt className="folio">Thumbnail</dt>
                    <dd>{c.thumbnail_direction}</dd>
                  </div>
                )}
                <div>
                  <dt className="folio">Recording</dt>
                  <dd>
                    {c.recording_effort}
                    {c.needs && c.needs.length > 0 ? ` · check you have: ${c.needs.join(", ")}` : ""}
                  </dd>
                </div>
                {expanded && c.evidence.length > 0 && (
                  <div>
                    <dt className="folio">Evidence</dt>
                    <dd>
                      <ul className="flex flex-col gap-1">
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
                              {day(e.published_at) ? ` · ${day(e.published_at)}` : " · undated"}
                            </span>
                          </li>
                        ))}
                      </ul>
                    </dd>
                  </div>
                )}
                <div>
                  <dt className="folio">Next</dt>
                  <dd>{c.next_action}</dd>
                </div>
              </dl>
              {c.angle_note && <p className="text-xs text-muted">{c.angle_note}</p>}
              <div className="flex flex-wrap gap-2">
                <Button
                  size="sm"
                  disabled={!!busy || working}
                  onClick={() => act(`r-${c.id}`, "POST", `${base}/${c.id}/research`)}
                >
                  Research this
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={!!busy || working}
                  onClick={() => act(`a-${c.id}`, "POST", `${base}/${c.id}/angle`)}
                >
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
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={!!busy}
                  onClick={() => act(`d-${c.id}`, "POST", `${base}/${c.id}/dismiss`)}
                >
                  Dismiss
                </Button>
                {compact && (
                  <Button size="sm" variant="ghost" onClick={() => setOpen((s) => toggle(s, c.id))}>
                    {expanded ? "Less" : "More"}
                  </Button>
                )}
              </div>
            </li>
          );
        })}
      </ol>

      {slate?.state === "done" && cards.length === 0 && (
        <p className="text-sm text-muted">No opportunity passed the checks today. Research an interest, then propose again.</p>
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
