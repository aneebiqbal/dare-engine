"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, type DirectorToday, type VideoIdea } from "@/lib/api";
import { Badge, Button, Card, EmptyState, PageState, useToast } from "@/components/ui";
import { Section, WorkHeader } from "./work";

function Queue({
  title,
  count,
  children,
  href,
}: {
  title: string;
  count: number;
  children: React.ReactNode;
  href?: string;
}) {
  return (
    <Section title={title} count={count}>
      <Card className="flex flex-col gap-2">
        {count === 0 ? (
          <p className="text-sm text-muted">Nothing here right now.</p>
        ) : (
          children
        )}
        {href && count > 0 ? (
          <Link href={href} className="text-sm text-accent hover:underline">
            Open {title.toLowerCase()}
          </Link>
        ) : null}
      </Card>
    </Section>
  );
}

function IdeaRow({ idea, channel }: { idea: VideoIdea; channel?: string }) {
  const qual = idea.qualification || {};
  const defects = qual.creative?.defects || [];
  const score = idea.editorial?.score;
  return (
    <div className="flex flex-col gap-1 border-b border-border py-2 last:border-0">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <Link
            href={`/create?idea=${idea.id}`}
            className="text-sm font-medium leading-snug hover:text-accent"
          >
            {idea.title}
          </Link>
          <p className="text-xs text-muted">
            {channel || "No channel"} · {idea.opportunity_type || "opportunity"}
            {idea.concept?.experiment_status ? ` · ${idea.concept.experiment_status}` : ""}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {qual.outcome_pending ? <Badge tone="danger">outcome pending</Badge> : null}
          {score != null ? <Badge tone="muted">{score.toFixed(0)}</Badge> : null}
        </div>
      </div>
      {defects.length ? (
        <p className="text-[11px] text-muted">
          critic: {defects.join(", ").toLowerCase()}
        </p>
      ) : null}
      {qual.gates?.length ? (
        <p className="text-[11px] text-muted">gates: {qual.gates.join(", ")}</p>
      ) : null}
    </div>
  );
}

function ReviewRow({ idea, onDone }: { idea: VideoIdea; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  async function decide(decision: string) {
    setBusy(true);
    try {
      await api.reviewProduction(idea.id, decision, note);
      toast(`Review: ${decision}`, "success");
      onDone();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Review failed", "danger");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-1 border-b border-border py-2 last:border-0">
      <Link href={`/create?idea=${idea.id}`} className="text-sm font-medium leading-snug hover:text-accent">
        {idea.title}
      </Link>
      <p className="text-xs text-muted">
        {idea.production_status?.replace(/_/g, " ")} · {idea.priority}
      </p>
      {idea.production_notes ? (
        <p className="text-xs text-muted">{idea.production_notes}</p>
      ) : null}
      <div className="flex flex-wrap items-center gap-2 pt-1">
        <Button size="sm" variant="outline" disabled={busy} onClick={() => decide("approve")}>
          Approve
        </Button>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => decide("request_changes")}>
          Request changes
        </Button>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => decide("reject")}>
          Reject
        </Button>
        <input
          className="max-w-xs rounded-md bg-surface px-2 py-1 text-xs ring-surface"
          placeholder="note for the creator"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      </div>
    </div>
  );
}

export function DirectorToday() {
  const [data, setData] = useState<DirectorToday | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [comparison, setComparison] = useState<{
    ranking: { id: string; title: string | null; wins?: number; points?: number; source: string }[];
    comparisons: { a: string | null; b: string | null; winner: string | null; reason: string; source: string }[];
    fallback: boolean;
    source: string;
  } | null>(null);
  const [comparing, setComparing] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await api.directorToday());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the director workspace");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  function toggle(id: string) {
    setSelected((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id].slice(-5),
    );
  }

  async function runCompare() {
    setComparing(true);
    try {
      setComparison(await api.compareIdeas(selected));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Comparison failed");
    } finally {
      setComparing(false);
    }
  }

  const leading = data?.leading_overall ?? null;

  return (
    <div className="flex flex-col gap-6" data-tour="director-today">
      <WorkHeader
        eyebrow="Director"
        title="Today"
        status={loading ? "idle" : error ? "failed" : "done"}
        actions={
          <Button variant="outline" size="sm" onClick={load}>
            Refresh
          </Button>
        }
      />
      <PageState loading={loading} error={error} empty={false}>
        {leading ? (
          <Card className="flex flex-col gap-3 border-accent/30 bg-surface-2 p-5 ring-surface">
            <span className="font-mono text-[10px] uppercase tracking-[0.2em] text-accent">
              Create this next
            </span>
            <h2 className="text-xl font-semibold leading-snug">{leading.title}</h2>
            <p className="text-sm text-muted">{leading.promise}</p>
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="accent">{leading.opportunity_type || "opportunity"}</Badge>
              {leading.concept?.experiment_status ? (
                <Badge tone="muted">{leading.concept.experiment_status}</Badge>
              ) : null}
              {leading.qualification?.outcome_pending ? (
                <Badge tone="danger">outcome pending — not a completed result</Badge>
              ) : null}
              {leading.editorial?.score != null ? (
                <Badge tone="muted">editorial {leading.editorial.score.toFixed(0)}</Badge>
              ) : null}
            </div>
            <div className="flex flex-wrap gap-2 pt-1">
              <Link href={`/create?idea=${leading.id}`}>
                <Button size="sm">Open opportunity</Button>
              </Link>
              <Link href={`/channels`}>
                <Button size="sm" variant="outline">Channels</Button>
              </Link>
            </div>
          </Card>
        ) : (
          <Card>
            <EmptyState
              title="No qualified opportunity yet"
              body="Run research for a channel to get a leading, evidence-backed recommendation."
              action={
                <Link href="/channels" className="text-sm text-accent hover:underline">
                  Open channels
                </Link>
              }
            />
          </Card>
        )}

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[
            { label: "Channels needing attention", n: data?.channels_requiring_attention?.length ?? 0, href: "/channels" },
            { label: "Needs review", n: data?.needs_review?.length ?? 0, href: "/create" },
            { label: "Unassigned approved", n: data?.unassigned_approved?.length ?? 0, href: "/create" },
            { label: "Overdue production", n: data?.overdue?.length ?? 0, href: "/create" },
          ].map((item) => (
            <Link key={item.label} href={item.href}>
              <Card className="flex flex-col gap-1 p-4 transition hover:bg-surface-2">
                <span className="text-2xl font-semibold tabular-nums">{item.n}</span>
                <span className="text-xs text-muted">{item.label}</span>
              </Card>
            </Link>
          ))}
        </div>

        <div className="grid gap-4 lg:grid-cols-2">
          <Queue title="Leading by channel" count={data?.leading_by_channel?.length ?? 0}>
            {data?.leading_by_channel?.map((row) => (
              <div key={row.channel_id} className="flex items-center justify-between gap-2 border-b border-border py-2 last:border-0">
                <span className="text-sm">{row.channel || "Channel"}</span>
                <Badge
                  tone={row.state === "VIABLE" ? "success" : row.state === "NEEDS_MORE_RESEARCH" ? "danger" : "muted"}
                >
                  {row.state.replace(/_/g, " ").toLowerCase()}
                </Badge>
              </div>
            ))}
          </Queue>

          <Queue title="Active assignments" count={data?.active_assignments?.length ?? 0} href="/create">
            {data?.active_assignments?.map((idea) => (
              <IdeaRow key={idea.id} idea={idea} />
            ))}
          </Queue>

          <Queue title="Review queue" count={data?.review_queue?.length ?? 0} href="/create">
            {data?.review_queue?.map((idea) => (
              <IdeaRow key={idea.id} idea={idea} />
            ))}
          </Queue>

          <Queue title="Running research" count={data?.running_research?.length ?? 0}>
            {data?.running_research?.map((run) => (
              <div key={run.id} className="flex items-center justify-between gap-2 border-b border-border py-2 text-sm last:border-0">
                <span className="text-muted">{run.stage || run.status}</span>
                <Badge tone={run.status === "running" ? "accent" : "muted"}>{run.status}</Badge>
              </div>
            ))}
          </Queue>

          <Queue title="Publish ready" count={data?.publish_ready?.length ?? 0} href="/create">
            {data?.publish_ready?.map((idea) => (
              <IdeaRow key={idea.id} idea={idea} />
            ))}
          </Queue>

          <Queue title="Review queue" count={data?.review_queue?.length ?? 0}>
            {data?.review_queue?.map((idea) => (
              <ReviewRow key={idea.id} idea={idea} onDone={load} />
            ))}
          </Queue>

          {data?.review_queue?.length ? (
            <Queue title="Compare opportunities" count={data.review_queue.length}>
              <div className="flex flex-col gap-1">
                {data.review_queue.map((idea) => (
                  <label key={idea.id} className="flex items-start gap-2 text-sm">
                    <input
                      type="checkbox"
                      className="mt-1"
                      checked={selected.includes(idea.id)}
                      onChange={() => toggle(idea.id)}
                    />
                    <span className="min-w-0">{idea.title}</span>
                  </label>
                ))}
              </div>
              <Button size="sm" disabled={selected.length < 2 || comparing} onClick={runCompare}>
                Compare selected
              </Button>
              {comparison ? (
                <div className="flex flex-col gap-1 border-t border-border pt-2">
                  <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">
                    {comparison.source === "model_pairwise" ? "Model comparison" : "Deterministic comparison"}
                  </span>
                  {comparison.ranking.map((row, i) => (
                    <p key={row.id} className="text-xs">
                      <strong>{i + 1}.</strong> {row.title}
                      {row.wins != null ? <span className="text-muted"> · {row.wins} wins</span> : null}
                    </p>
                  ))}
                  {comparison.comparisons.map((c, i) => (
                    <p key={i} className="text-[11px] text-muted">
                      {c.a} vs {c.b} → {c.winner}: {c.reason}
                    </p>
                  ))}
                </div>
              ) : null}
            </Queue>
          ) : null}

          <Queue title="Recordings awaiting processing" count={data?.recordings_awaiting_processing?.length ?? 0} href="/clips">
            {data?.recordings_awaiting_processing?.map((rec) => (
              <div key={rec.id} className="flex items-center justify-between gap-2 border-b border-border py-2 text-sm last:border-0">
                <span className="truncate">{rec.filename}</span>
                <Badge tone="muted">{rec.duration_seconds ? `${Math.round(rec.duration_seconds)}s` : "—"}</Badge>
              </div>
            ))}
          </Queue>
        </div>

        <Card className="flex flex-wrap items-center justify-between gap-2 p-4">
          <div>
            <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
              Local worker
            </span>
            <p className="text-sm">
              {data?.worker?.state === "ONLINE" ? "A local worker is connected." : "No local worker paired. AI and media jobs will wait."}
            </p>
          </div>
          <Badge tone={data?.worker?.state === "ONLINE" ? "success" : "muted"}>
            {data?.worker?.state || "OFFLINE"}
          </Badge>
        </Card>
      </PageState>
    </div>
  );
}
