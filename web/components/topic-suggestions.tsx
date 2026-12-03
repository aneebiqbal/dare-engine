"use client";

/**
 * Today's topic suggestions for one channel (daily topic discovery, Agent C).
 *
 * Mount:  <TopicSuggestions channelId={id} onResearchStarted={(runs) => ...} />
 *
 * Props
 *   channelId          required. The channel whose local day is scanned.
 *   limit              optional. Cards shown (default: all returned, at most 10).
 *   onResearchStarted  optional. Called with the started runs after Research,
 *                      Research selected or Research all.
 *   onInterestSaved    optional. Called with the interest a Save / Customize created.
 *   compact            optional. Hide the coverage and rejected sections.
 *
 * API (api/app/channel_research.py):
 *   GET  /me/channels/{id}/topic-suggestions?tz=<IANA zone>      stored answer (<1 s)
 *   POST /me/channels/{id}/topic-suggestions/refresh {tz, wait}   one scan (<=25 s)
 *   POST /me/channels/{id}/topic-suggestions/actions
 *        {action: research|save|dismiss|customize|explore, ids?, all?, label?, question?}
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Badge, Button, Input, Notice, Skeleton, useToast } from "./ui";

export type SuggestionSource = {
  title: string;
  url: string | null;
  provider: string | null;
  publisher: string | null;
  published_at: string | null;
  retrieved_at: string | null;
  reused: boolean;
  kind: string | null;
};

export type TopicSuggestion = {
  id?: string;
  key: string;
  topic: string;
  kind: "release" | "changelog" | "news" | "issue" | "video" | "discussion" | string;
  project?: string | null;
  why_today: string;
  why_fits: string | null;
  audience_need: string;
  angles: string[];
  sources: SuggestionSource[];
  freshness: { label: string; age_hours: number | null; local_date: string | null; published_at: string | null };
  uncertainty: string[];
  score: number;
  research_question: string;
  state?: "new" | "saved" | "dismissed" | "researched";
  interest_id?: string | null;
};

export type CoverageRow = {
  source: string;
  outcome: "ok" | "empty" | "failed" | "unavailable" | "deadline" | "absent" | string;
  requests?: number | null;
  items?: number | null;
  detail?: string | null;
  resets_at?: string | null;
};

export type SuggestionsView = {
  local_day: string;
  timezone: string;
  status: "fresh" | "stale_refreshing" | "refreshing" | "ok" | "partial" | "failed" | string;
  refreshing: boolean;
  generated_at?: string | null;
  items: TopicSuggestion[];
  rejected: { topic: string; reason: string; source: string | null }[];
  coverage: CoverageRow[];
  actions?: string[];
  max_research_per_request?: number;
};

type ResearchRun = { suggestion_id: string; run_id: string | null; status: string; reason?: string; duplicate?: boolean };

function csrf(): string {
  if (typeof document === "undefined") return "";
  const m = document.cookie.match(/(?:^|;\s*)clipdesk_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

async function call<T>(method: "GET" | "POST", path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-CSRF-Token"] = csrf();
  const res = await fetch(`/api${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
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
    throw new Error(detail || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

function browserZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

function shortDate(iso: string | null | undefined): string {
  if (!iso) return "undated";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

const OUTCOME_TONE: Record<string, "success" | "muted" | "danger" | "needs"> = {
  ok: "success",
  empty: "muted",
  absent: "muted",
  unavailable: "needs",
  failed: "danger",
  deadline: "danger",
};

export function TopicSuggestions({
  channelId,
  limit,
  onResearchStarted,
  onInterestSaved,
  compact = false,
}: {
  channelId: string;
  limit?: number;
  onResearchStarted?: (runs: ResearchRun[]) => void;
  onInterestSaved?: (interest: { id: string; label: string }) => void;
  compact?: boolean;
}) {
  const toast = useToast();
  const zone = useMemo(browserZone, []);
  const [view, setView] = useState<SuggestionsView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [related, setRelated] = useState<Record<string, TopicSuggestion[]>>({});
  const polls = useRef(0);

  const base = `/me/channels/${encodeURIComponent(channelId)}/topic-suggestions`;

  const load = useCallback(async () => {
    try {
      const v = await call<SuggestionsView>("GET", `${base}?tz=${encodeURIComponent(zone)}`);
      setView(v);
      setError(null);
      return v;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load today's topics.");
      return null;
    }
  }, [base, zone]);

  // Stored answer at once; while a background scan runs, poll every 4 s (max ~1 min).
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stop = false;
    polls.current = 0;
    const tick = async () => {
      const v = await load();
      if (stop) return;
      if (v?.refreshing && polls.current < 15) {
        polls.current += 1;
        timer = setTimeout(tick, 4000);
      }
    };
    tick();
    return () => {
      stop = true;
      if (timer) clearTimeout(timer);
    };
  }, [load]);

  const items = (view?.items ?? []).slice(0, limit ?? 10);
  const actionable = items.filter((i) => i.id && i.state !== "researched");
  const maxRuns = view?.max_research_per_request ?? 5;

  async function refresh() {
    setBusy("refresh");
    try {
      const v = await call<SuggestionsView>("POST", `${base}/refresh`, { tz: zone, wait: true });
      setView(v);
      setSelected(new Set());
    } catch (e) {
      toast(e instanceof Error ? e.message : "Refresh failed.", "danger");
    } finally {
      setBusy(null);
    }
  }

  async function act(action: string, body: Record<string, unknown>, label: string) {
    setBusy(label);
    try {
      const out = await call<{ runs?: ResearchRun[]; started?: number; items?: { id: string; state: string; interest?: { id: string; label: string } }[]; related?: TopicSuggestion[]; id?: string }>(
        "POST",
        `${base}/actions`,
        { action, ...body },
      );
      if (action === "research") {
        const started = out.started ?? 0;
        toast(started ? `Research started for ${started} topic${started === 1 ? "" : "s"}.` : "Nothing new was started.", started ? "success" : undefined);
        onResearchStarted?.(out.runs ?? []);
      } else if (action === "save" || action === "customize") {
        toast("Saved to this channel's interests.", "success");
        out.items?.forEach((i) => i.interest && onInterestSaved?.(i.interest));
      } else if (action === "explore" && out.id) {
        setRelated((r) => ({ ...r, [out.id as string]: out.related ?? [] }));
        return;
      }
      setSelected(new Set());
      setEditing(null);
      await load();
    } catch (e) {
      toast(e instanceof Error ? e.message : "That did not work.", "danger");
    } finally {
      setBusy(null);
    }
  }

  function toggle(id: string) {
    setSelected((s) => {
      const next = new Set(s);
      if (next.has(id)) next.delete(id);
      else if (next.size < maxRuns) next.add(id);
      return next;
    });
  }

  if (!view && !error) {
    return (
      <section aria-busy="true" aria-label="Today's topics" className="flex flex-col gap-3">
        <Skeleton className="h-6 w-48" />
        <Skeleton className="h-28 w-full" />
        <Skeleton className="h-28 w-full" />
      </section>
    );
  }

  return (
    <section aria-label="Today's topics" className="flex flex-col gap-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-text">Today&apos;s topics</h2>
          <p className="text-xs text-muted">
            {view ? `${view.local_day} (${view.timezone})` : ""}
            {view?.generated_at ? ` · checked ${shortDate(view.generated_at)}` : ""}
            {view?.refreshing ? " · checking sources…" : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            disabled={!selected.size || !!busy}
            onClick={() => act("research", { ids: [...selected] }, "research-selected")}
          >
            Research selected{selected.size ? ` (${selected.size})` : ""}
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={!actionable.length || !!busy}
            onClick={() => act("research", { all: true }, "research-all")}
            title={`Researches the top ${maxRuns} new or saved topics`}
          >
            Research all
          </Button>
          <Button size="sm" variant="ghost" disabled={!!busy} onClick={refresh}>
            {busy === "refresh" ? "Checking…" : "Refresh"}
          </Button>
        </div>
      </header>

      {error ? <Notice tone="warn">{error}</Notice> : null}
      {view && !items.length && !view.refreshing ? (
        <Notice>No specific topic from today matched this channel. The sources checked are listed below.</Notice>
      ) : null}

      <ul className="flex flex-col gap-3">
        {items.map((s) => {
          const id = s.id ?? s.key;
          const canAct = !!s.id;
          return (
            <li key={id} className="rounded-md bg-surface p-4 ring-surface">
              <div className="flex items-start gap-3">
                <input
                  type="checkbox"
                  className="mt-1"
                  aria-label={`Select ${s.topic}`}
                  disabled={!canAct || s.state === "researched"}
                  checked={selected.has(id)}
                  onChange={() => toggle(id)}
                />
                <div className="flex min-w-0 flex-1 flex-col gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-sm font-semibold text-text">{s.topic}</h3>
                    <Badge tone={s.freshness.label === "today" ? "accent" : "muted"}>{s.freshness.label}</Badge>
                    <Badge>{s.kind}</Badge>
                    {s.state && s.state !== "new" ? <Badge tone="success">{s.state}</Badge> : null}
                  </div>
                  <p className="text-xs text-text"><span className="text-muted">Why today: </span>{s.why_today}</p>
                  {s.why_fits ? <p className="text-xs text-text"><span className="text-muted">Why it fits: </span>{s.why_fits}</p> : null}
                  <p className="text-xs text-text"><span className="text-muted">Audience need: </span>{s.audience_need}</p>
                  <div className="text-xs">
                    <span className="text-muted">Angles:</span>
                    <ul className="ml-4 list-disc">
                      {s.angles.map((a) => <li key={a}>{a}</li>)}
                    </ul>
                  </div>
                  <div className="text-xs">
                    <span className="text-muted">Sources:</span>
                    <ul className="ml-4 list-disc">
                      {s.sources.map((src) => (
                        <li key={`${src.url}-${src.published_at}`}>
                          {src.url ? (
                            <a className="underline" href={src.url} target="_blank" rel="noopener noreferrer">
                              {src.publisher || src.title}
                            </a>
                          ) : (
                            src.publisher || src.title
                          )}
                          {` · published ${shortDate(src.published_at)} · retrieved ${shortDate(src.retrieved_at)}`}
                          {src.reused ? " · reused" : ""}
                        </li>
                      ))}
                    </ul>
                  </div>
                  {s.uncertainty.length ? (
                    <p className="text-xs text-muted">Uncertainty: {s.uncertainty.join("; ")}.</p>
                  ) : null}

                  {editing === id ? (
                    <form
                      className="flex gap-2"
                      onSubmit={(e) => {
                        e.preventDefault();
                        act("customize", { ids: [id], label: draft, question: s.research_question }, "customize");
                      }}
                    >
                      <Input value={draft} onChange={(e) => setDraft(e.target.value)} aria-label="Topic to research" maxLength={120} />
                      <Button size="sm" type="submit" disabled={!draft.trim() || !!busy}>Save</Button>
                      <Button size="sm" variant="ghost" type="button" onClick={() => setEditing(null)}>Cancel</Button>
                    </form>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      <Button size="sm" disabled={!canAct || !!busy || s.state === "researched"} onClick={() => act("research", { ids: [id] }, `research-${id}`)}>
                        Research
                      </Button>
                      <Button size="sm" variant="outline" disabled={!canAct || !!busy} onClick={() => { setEditing(id); setDraft(s.topic); }}>
                        Customize
                      </Button>
                      <Button size="sm" variant="outline" disabled={!canAct || !!busy || s.state === "saved"} onClick={() => act("save", { ids: [id] }, `save-${id}`)}>
                        Save
                      </Button>
                      <Button size="sm" variant="ghost" disabled={!canAct || !!busy} onClick={() => act("dismiss", { ids: [id] }, `dismiss-${id}`)}>
                        Dismiss
                      </Button>
                      <Button size="sm" variant="ghost" disabled={!canAct || !!busy} onClick={() => act("explore", { ids: [id] }, `explore-${id}`)}>
                        Explore related
                      </Button>
                    </div>
                  )}
                  {related[id] ? (
                    <div className="text-xs">
                      <span className="text-muted">Related:</span>{" "}
                      {related[id].length ? related[id].map((r) => r.topic).join(" · ") : "nothing related in today's scan"}
                    </div>
                  ) : null}
                </div>
              </div>
            </li>
          );
        })}
      </ul>

      {!compact && view ? (
        <details className="text-xs text-muted">
          <summary>Sources checked ({view.coverage.length}) and topics left out ({view.rejected.length})</summary>
          <ul className="mt-2 flex flex-col gap-1">
            {view.coverage.map((c) => (
              <li key={c.source} className="flex flex-wrap items-center gap-2">
                <Badge tone={OUTCOME_TONE[c.outcome] ?? "muted"}>{c.outcome}</Badge>
                <span className="text-text">{c.source}</span>
                {typeof c.items === "number" ? <span>{c.items} items</span> : null}
                {c.detail ? <span>{c.detail}</span> : null}
                {c.resets_at ? <span>(resets {shortDate(c.resets_at)})</span> : null}
              </li>
            ))}
          </ul>
          <ul className="mt-2 flex flex-col gap-1">
            {view.rejected.map((r, i) => (
              <li key={`${r.topic}-${i}`}>
                <span className="text-text">{r.topic}</span> — {r.reason}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}

export default TopicSuggestions;
