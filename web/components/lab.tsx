"use client";

import { useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { ApiError, api } from "@/lib/api";
import type { Topic } from "@/lib/types";
import { errorText } from "@/lib/channel-api";
import { Badge, Button, Card, EmptyState, Notice, Select, Skeleton, useToast } from "./ui";
import { Icon } from "./icons";
import { LiveDot } from "./work";

/* ------------------------------------------------------------------ types */

type LabConcept = {
  id: string | null;
  title: string;
  premise: string;
  audience: string | null;
  reason: string | null;
  problem: string | null;
  originality: string | null;
  humor_mechanism: string | null;
  twist: string | null;
  visual_direction: string | null;
  payoff: string | null;
  effort: string | null;
  resources: string[] | null;
  evidence_ids: string[] | null;
  humor: string | null;
  [key: string]: unknown;
};

type LabRun = {
  id: string;
  status: string;
  stage: string | null;
  detail: string | null;
  error: string | null;
  concepts: LabConcept[];
};

/* -------------------------------------------------------------- transport */

function csrfToken(): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(/(?:^|;\s*)clipdesk_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const csrf = csrfToken();
  if (csrf) headers["X-CSRF-Token"] = csrf;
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
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

function get<T>(path: string): Promise<T> {
  return request<T>("GET", path);
}

function post<T>(path: string, body: unknown = {}): Promise<T> {
  return request<T>("POST", path, body);
}

/* -------------------------------------------------------------- normalise */

function str(v: unknown): string | null {
  return typeof v === "string" && v.trim() ? v : null;
}

function strs(v: unknown): string[] | null {
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : null;
}

function concept(raw: unknown): LabConcept | null {
  if (typeof raw !== "object" || raw === null) return null;
  const c = raw as Record<string, unknown>;
  const title = str(c.title);
  if (!title) return null;
  return {
    id: str(c.id) ?? str(c.idea_id),
    title,
    premise: str(c.premise) ?? str(c.one_liner) ?? "",
    audience: str(c.audience),
    // Both the manifest names and the lab_concepts column names are accepted.
    reason: str(c.reason) ?? str(c.reason_to_watch),
    problem: str(c.problem) ?? str(c.audience_problem),
    originality: str(c.originality) ?? str(c.originality_note),
    humor_mechanism: str(c.humor_mechanism) ?? str(c.mechanism),
    twist: str(c.twist),
    visual_direction: str(c.visual_direction),
    payoff: str(c.payoff) ?? str(c.viewer_payoff),
    effort: str(c.effort),
    resources: strs(c.resources),
    evidence_ids: strs(c.evidence_ids),
    humor: str(c.humor),
  };
}

function labRun(raw: unknown): LabRun {
  const payload = (typeof raw === "object" && raw !== null ? raw : {}) as Record<string, unknown>;
  // The endpoint may answer flat ({status, concepts}) or nested ({run, concepts}).
  const r =
    (typeof payload.run === "object" && payload.run !== null ? payload.run : payload) as Record<
      string,
      unknown
    >;
  const result = (typeof r.result === "object" && r.result !== null ? r.result : {}) as Record<
    string,
    unknown
  >;
  const list = Array.isArray(payload.concepts)
    ? payload.concepts
    : Array.isArray(r.concepts)
      ? r.concepts
      : result.concepts;
  return {
    id: str(r.id) ?? str(r.run_id) ?? "",
    status: str(r.status) ?? "unknown",
    stage: str(r.stage),
    detail: str(r.detail),
    error: str(r.error ?? r.detail),
    concepts: Array.isArray(list)
      ? list.map(concept).filter((c): c is LabConcept => c !== null)
      : [],
  };
}

/* --------------------------------------------------------------- steering */

const STEERS = [
  "A different angle on this topic",
  "Push toward more surprising combinations",
  "Lean harder into humor",
  "Make every idea easier to record",
];

const FEEDBACK: { id: string; label: string; steer: string; signal: string }[] = [
  { id: "more", label: "More like this", steer: "More like this concept", signal: "more_like_this" },
  { id: "funnier", label: "Funnier", steer: "Make it funnier", signal: "funnier" },
  { id: "surprising", label: "More surprising", steer: "Make it more surprising", signal: "more_surprising" },
  { id: "easier", label: "Easier to record", steer: "Make it easier to record", signal: "easier_to_record" },
  { id: "generic", label: "Too generic", steer: "Less generic, much more specific", signal: "too_generic" },
  { id: "direction", label: "Different direction", steer: "A completely different direction", signal: "different_direction" },
];

const TERMINAL = new Set([
  "done",
  "succeeded",
  "success",
  "complete",
  "completed",
  "failed",
  "error",
  "cancelled",
]);

const CHIP =
  "rounded-full bg-surface-2 px-2.5 py-1 text-[11px] text-muted transition duration-200 ease-out hover:text-text disabled:pointer-events-none disabled:opacity-45";

/* ------------------------------------------------------------------ cards */

function ConceptCard({
  concept,
  busy,
  onFeedback,
  onArchive,
}: {
  concept: LabConcept;
  busy: boolean;
  onFeedback: (steer: string, signal: string) => void;
  onArchive: () => void;
}) {
  const evidence = concept.evidence_ids?.length ?? 0;
  const rows: [string, string | null][] = [
    ["Mechanism", concept.humor_mechanism],
    ["Humor", concept.humor ?? concept.reason],
    ["Twist", concept.twist],
    ["Payoff", concept.payoff],
  ];
  const facts = [concept.audience, concept.problem, concept.visual_direction].filter(
    (x): x is string => !!x,
  );
  return (
    <Card as="article" className="flex flex-col gap-3">
      <div className="flex items-start justify-between gap-3">
        <h3 className="text-base font-medium leading-snug">{concept.title}</h3>
        {concept.effort ? <Badge tone="muted">{concept.effort}</Badge> : null}
      </div>
      {concept.premise ? (
        <p className="text-sm leading-relaxed text-muted">{concept.premise}</p>
      ) : null}
      <dl className="flex flex-col gap-1.5">
        {rows
          .filter(([, v]) => v)
          .map(([k, v]) => (
            <div key={k} className="flex gap-2 text-xs">
              <dt className="w-20 shrink-0 folio">{k}</dt>
              <dd className="min-w-0 flex-1 text-text">{v}</dd>
            </div>
          ))}
      </dl>
      <p className="text-xs text-muted">{[...facts, `${evidence} evidence`].join(" · ")}</p>
      <div className="mt-auto flex flex-col gap-2 border-t border-border pt-3">
        <div
          className="flex flex-wrap gap-1"
          role="group"
          aria-label={`Feedback on ${concept.title}`}
        >
          {FEEDBACK.map((f) => (
            <button
              key={f.id}
              type="button"
              disabled={busy}
              onClick={() => onFeedback(f.steer, f.signal)}
              className={CHIP}
            >
              {f.label}
            </button>
          ))}
          <button
            type="button"
            disabled={busy}
            onClick={onArchive}
            className={`${CHIP} text-danger`}
          >
            Archive
          </button>
        </div>
        {concept.id ? (
          <Link
            href={`/research/ideas/${concept.id}`}
            className="text-xs text-accent hover:underline"
          >
            Open script
            <Icon name="arrow" size={12} className="ml-0.5 inline" />
          </Link>
        ) : (
          <span className="text-xs text-muted">Script not created yet</span>
        )}
      </div>
    </Card>
  );
}

/* ------------------------------------------------------------- workspace */

export function LabWorkspace() {
  const toast = useToast();
  const [topics, setTopics] = useState<Topic[] | null>(null);
  const [topicsError, setTopicsError] = useState<string | null>(null);
  const [topicId, setTopicId] = useState("");
  const [runId, setRunId] = useState<string | null>(null);
  const [run, setRun] = useState<LabRun | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [steerIndex, setSteerIndex] = useState(0);
  const [archived, setArchived] = useState<Set<string>>(new Set());
  const [feedbackBusy, setFeedbackBusy] = useState<string | null>(null);

  // Topics you can invent against. The first one is preselected, as elsewhere.
  useEffect(() => {
    let cancel = false;
    api
      .enabledTopics()
      .then((res) => {
        if (cancel) return;
        setTopics(res.items);
        setTopicId((cur) =>
          cur && res.items.some((t) => t.id === cur) ? cur : (res.items[0]?.id ?? ""),
        );
      })
      .catch((e) => {
        if (!cancel) setTopicsError(errorText(e, "Could not load topics"));
      });
    return () => {
      cancel = true;
    };
  }, []);

  // Watch the run until it reaches a terminal status.
  useEffect(() => {
    if (!runId) return;
    let cancel = false;
    let timer: ReturnType<typeof setInterval> | null = null;
    const tick = async () => {
      try {
        const r = labRun(await get<unknown>(`/lab/runs/${encodeURIComponent(runId)}`));
        if (cancel) return;
        setRun(r);
        if (TERMINAL.has(r.status)) {
          if (timer) clearInterval(timer);
          if (r.status === "failed" || r.status === "error") {
            setError(r.error || "The invention run failed.");
          }
        }
      } catch (e) {
        if (cancel) return;
        if (timer) clearInterval(timer);
        setError(errorText(e, "Could not load the invention run"));
      }
    };
    void tick();
    timer = setInterval(() => void tick(), 2500);
    return () => {
      cancel = true;
      if (timer) clearInterval(timer);
    };
  }, [runId]);

  async function startInvent(steer?: string) {
    if (!topicId) {
      toast("Pick a topic first", "danger");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await post<{ run_id?: string }>("/lab/invent", {
        topic_id: topicId,
        ...(steer ? { steer } : {}),
      });
      if (!res.run_id) throw new Error("The server did not return a run id");
      setRunId(res.run_id);
      setRun(null);
      setArchived(new Set());
    } catch (e) {
      setError(errorText(e, "Could not start the invention run"));
    } finally {
      setBusy(false);
    }
  }

  function researchAgain() {
    const steer = STEERS[steerIndex % STEERS.length];
    setSteerIndex((n) => n + 1);
    void startInvent(steer);
  }

  function feedback(concept: LabConcept, steer: string, signal: string) {
    if (feedbackBusy) return;
    setFeedbackBusy(concept.id ?? concept.title);
    const remember = concept.id
      ? post(`/lab/concepts/${encodeURIComponent(concept.id)}/signal`, {
          signal,
          note: concept.title,
        }).catch(() => null)
      : Promise.resolve(null);
    void remember
      .then(() => startInvent(`${steer} — inspired by “${concept.title}”`))
      .finally(() => setFeedbackBusy(null));
  }

  function archive(concept: LabConcept) {
    if (!window.confirm(`Archive “${concept.title}”? It leaves this list.`)) return;
    const key = concept.id ?? concept.title;
    setArchived((prev) => new Set(prev).add(key));
    if (concept.id) {
      void post(`/lab/concepts/${encodeURIComponent(concept.id)}/signal`, {
        signal: "archived",
        note: concept.title,
      }).catch(() => null);
    }
    toast(`Archived “${concept.title}”`, "success");
  }

  const concepts = (run?.concepts ?? []).filter((c) => !archived.has(c.id ?? c.title));
  const status = run?.status ?? "";
  const running = runId != null && !TERMINAL.has(status);
  const failed = status === "failed" || status === "error";
  const topic = topics?.find((t) => t.id === topicId) ?? null;

  // The single next action, always on screen.
  let next: { title: string; body: string; action?: ReactNode };
  if (topics === null) {
    next = { title: "Loading topics", body: "Fetching the topics you can invent against." };
  } else if (!topicId) {
    next = {
      title: "Pick a topic",
      body: "Invention runs against one topic’s evidence.",
    };
  } else if (running) {
    next = {
      title: "Invention is running",
      body: `${topic?.name ?? "The topic"} · ${run?.stage ?? status}`,
    };
  } else if (failed) {
    next = {
      title: "The invention run failed",
      body: error ?? "Nothing was produced. Try again.",
      action: (
        <Button size="sm" onClick={() => void startInvent()} disabled={busy}>
          {busy ? "Starting…" : "Retry"}
        </Button>
      ),
    };
  } else if (concepts.length > 0) {
    next = {
      title: "Choose a concept",
      body: "Open a script, or research again with a different steer.",
      action: (
        <Button size="sm" variant="outline" onClick={researchAgain} disabled={busy}>
          Research again
        </Button>
      ),
    };
  } else {
    next = {
      title: "Invent concepts",
      body: `${topic?.name ?? "This topic"} · 4–5 original concepts.`,
      action: (
        <Button size="sm" onClick={() => void startInvent()} disabled={busy}>
          {busy ? "Starting…" : "Invent concepts"}
        </Button>
      ),
    };
  }

  return (
    <div className="flex flex-col gap-6">
      <section
        aria-label="Next action"
        className="signature flex flex-col gap-2 rounded-md bg-surface px-4 py-3 ring-surface"
      >
        <span className="folio">Next action</span>
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
            <span className="text-sm font-medium">{next.title}</span>
            <span className="text-xs text-muted">{next.body}</span>
          </div>
          {next.action}
        </div>
      </section>

      <section className="flex flex-col gap-3 rounded-md bg-surface p-4 ring-surface">
        <span className="folio">Topic</span>
        {topics === null ? (
          <Skeleton className="h-11" />
        ) : topicsError ? (
          <Notice tone="warn">{topicsError}</Notice>
        ) : (
          <>
            <Select
              value={topicId}
              onChange={(e) => setTopicId(e.target.value)}
              aria-label="Topic"
            >
              <option value="" disabled>
                Choose a topic
              </option>
              {topics.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </Select>
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" onClick={() => void startInvent()} disabled={busy || !topicId}>
                {busy ? "Starting…" : "Invent concepts"}
              </Button>
              {runId ? (
                <Button size="sm" variant="outline" onClick={researchAgain} disabled={busy}>
                  Research again
                </Button>
              ) : null}
            </div>
          </>
        )}
        {running ? (
          <p className="flex items-center gap-2 text-xs text-muted">
            <LiveDot tone="accent" label="Running" />
            {run?.stage ? `Stage: ${run.stage}` : "Waiting for the first concepts…"}
          </p>
        ) : null}
      </section>

      {error && !failed ? <Notice tone="warn">{error}</Notice> : null}

      {concepts.length === 0 && !running ? (
        <EmptyState
          icon="◌"
          title="No concepts yet"
          body={
            runId
              ? "The run finished without concepts. Research again with a different steer."
              : "Pick a topic and run invention to get 4–5 original concepts."
          }
          action={
            runId ? (
              <Button size="sm" variant="outline" onClick={researchAgain} disabled={busy}>
                Research again
              </Button>
            ) : undefined
          }
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {concepts.map((c, i) => (
            <ConceptCard
              key={c.id ?? `${c.title}-${i}`}
              concept={c}
              busy={feedbackBusy === (c.id ?? c.title)}
              onFeedback={(steer, signal) => feedback(c, steer, signal)}
              onArchive={() => archive(c)}
            />
          ))}
        </div>
      )}
    </div>
  );
}
