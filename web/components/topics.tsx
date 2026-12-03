"use client";

import { useCallback, useEffect, useState } from "react";
import { api, type Topic, type TopicDetail, type TopicRun } from "@/lib/api";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Field,
  Input,
  Notice,
  PageState,
  useToast,
} from "@/components/ui";
import { Section, StatusBadge, WorkHeader } from "./work";

const EMPTY_FORM = { name: "", categories: "", keywords: "", region: "", language: "" };

type WorkStatus = "running" | "needs" | "done" | "failed" | "idle";

function runStatus(status: string): WorkStatus {
  if (status === "running") return "running";
  if (status === "failed") return "failed";
  if (status === "done" || status === "partially_completed" || status === "budget_exhausted") return "done";
  return "idle";
}

function counts(run: TopicRun): string {
  const c = run.counters ?? {};
  return `${c.evidence ?? 0} evidence · ${c.duplicates_removed ?? 0} duplicates removed · ${c.clusters ?? 0} clusters`;
}

export function Topics() {
  const [topics, setTopics] = useState<Topic[]>([]);
  const [details, setDetails] = useState<Record<string, TopicDetail>>({});
  const [open, setOpen] = useState<string | null>(null);
  const [form, setForm] = useState({ ...EMPTY_FORM });
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const toast = useToast();

  const load = useCallback(async () => {
    try {
      setTopics((await api.topics()).items);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load topics");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadDetail = useCallback(async (id: string) => {
    try {
      const detail = await api.topicDetail(id);
      setDetails((prev) => ({ ...prev, [id]: detail }));
    } catch {
      /* keep the last good detail */
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  // Live progress: poll the open topic while any of its runs is running.
  useEffect(() => {
    if (!open) return;
    const detail = details[open];
    if (!detail?.runs.some((r) => r.status === "running")) return;
    const timer = setInterval(() => void loadDetail(open), 3000);
    return () => clearInterval(timer);
  }, [open, details, loadDetail]);

  async function createTopic() {
    if (!form.name.trim()) return;
    setBusy(true);
    try {
      const topic = await api.createTopic({
        name: form.name.trim(),
        categories: form.categories.split(",").map((s) => s.trim()).filter(Boolean),
        keywords: form.keywords.split(",").map((s) => s.trim()).filter(Boolean),
        region: form.region.trim() || null,
        language: form.language.trim() || null,
      });
      setForm({ ...EMPTY_FORM });
      await load();
      setOpen(topic.id);
      await loadDetail(topic.id);
      toast("Topic added", "success");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not add topic", "danger");
    } finally {
      setBusy(false);
    }
  }

  async function runResearch(topic: Topic) {
    setBusy(true);
    try {
      await api.runTopicResearch(topic.id);
      await loadDetail(topic.id);
      toast("Research started", "success");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not start research", "danger");
    } finally {
      setBusy(false);
    }
  }

  async function toggle(topic: Topic) {
    try {
      await api.updateTopic(topic.id, { enabled: !topic.enabled });
      await load();
      if (open === topic.id) await loadDetail(topic.id);
    } catch {
      toast("Could not update topic", "danger");
    }
  }

  const totalEvidence = Object.values(details).reduce(
    (n, d) => n + (d.evidence?.length ?? 0),
    0,
  );

  return (
    <div className="flex flex-col gap-6">
      <WorkHeader
        eyebrow="Discover"
        title="Topics & live research"
        status={loading ? "idle" : topics.length ? "done" : "needs"}
        actions={
          <span className="font-mono text-xs text-muted">
            {topics.length} topics · {totalEvidence} evidence records
          </span>
        }
      />

      <PageState loading={loading} error={error} empty={topics.length === 0}>
        <Card>
          <div className="flex flex-col gap-3">
            <h2 className="text-base font-medium">Add a topic</h2>
            <p className="text-sm text-muted">
              Any subject, not just games: AI, programming, business, food, Pakistan,
              education. Research reads permitted public sources and keeps every
              record&apos;s provenance.
            </p>
            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-5">
              <Field label="Name"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Artificial intelligence" /></Field>
              <Field label="Categories"><Input value={form.categories} onChange={(e) => setForm({ ...form, categories: e.target.value })} placeholder="technology, ai" /></Field>
              <Field label="Keywords"><Input value={form.keywords} onChange={(e) => setForm({ ...form, keywords: e.target.value })} placeholder="LLM, agents" /></Field>
              <Field label="Region"><Input value={form.region} onChange={(e) => setForm({ ...form, region: e.target.value })} placeholder="Pakistan" /></Field>
              <Field label="Language"><Input value={form.language} onChange={(e) => setForm({ ...form, language: e.target.value })} placeholder="en" /></Field>
            </div>
            <div>
              <Button onClick={createTopic} disabled={busy || !form.name.trim()}>Add topic</Button>
            </div>
          </div>
        </Card>

        {topics.map((topic) => {
          const detail = details[topic.id];
          const latest: TopicRun | undefined = detail?.runs?.[0];
          const result = latest?.result;
          const candidates = result?.candidates ?? [];
          const expanded = open === topic.id;
          return (
            <Card key={topic.id}>
              <div className="flex flex-col gap-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        const next = expanded ? null : topic.id;
                        setOpen(next);
                        if (next) void loadDetail(next);
                      }}
                      className="text-left text-lg font-medium tracking-tight hover:text-accent"
                    >
                      {topic.name}
                    </button>
                    <Badge tone={topic.enabled ? "accent" : "muted"}>{topic.enabled ? "enabled" : "paused"}</Badge>
                    {(topic.categories ?? []).map((c) => <Badge key={c} tone="muted">{c}</Badge>)}
                  </div>
                  <div className="flex items-center gap-2">
                    <Button size="sm" variant="outline" onClick={() => toggle(topic)}>
                      {topic.enabled ? "Pause" : "Enable"}
                    </Button>
                    <Button size="sm" onClick={() => runResearch(topic)} disabled={busy || !topic.enabled}>
                      Research now
                    </Button>
                  </div>
                </div>

                {topic.keywords?.length ? (
                  <p className="text-xs text-muted">Keywords: {topic.keywords.join(" · ")}</p>
                ) : null}

                {latest ? (
                  <div className="flex flex-wrap items-center gap-2 text-sm" data-testid={`run-${latest.id}`}>
                    <StatusBadge status={runStatus(latest.status)} />
                    <span className="text-muted">{latest.stage ?? "queued"}</span>
                    <span className="font-mono text-xs text-muted">{counts(latest)}</span>
                    {latest.fallback && <Badge tone="needs">partial</Badge>}
                  </div>
                ) : (
                  <p className="text-sm text-muted">No research run yet.</p>
                )}

                {expanded && detail ? (
                  <div className="flex flex-col gap-5">
                    {latest?.error ? <Notice tone="warn">{latest.error}</Notice> : null}

                    <Section title="Ranked ideas">
                      {candidates.length === 0 ? (
                        <EmptyState
                          title="No qualified ideas yet"
                          body={
                            latest?.status === "running"
                              ? "Research is still running; this panel updates live."
                              : "Run research, or relax the keywords. Fewer ideas is an honest result."
                          }
                        />
                      ) : (
                        <div className="flex flex-col gap-3">
                          {candidates.map((candidate) => (
                            <Card key={candidate.title}>
                              <div className="flex flex-col gap-2">
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <h3 className="text-base font-medium leading-snug">{candidate.title}</h3>
                                  <div className="flex items-center gap-2">
                                    <span className="font-mono text-sm">{candidate.editorial.score.toFixed(1)}</span>
                                    <span className="text-xs text-muted">/ 100</span>
                                    <Badge tone={candidate.editorial.rejected ? "danger" : candidate.editorial.verdict === "PROMISING" ? "accent" : "muted"}>
                                      {candidate.editorial.verdict}
                                    </Badge>
                                  </div>
                                </div>
                                <p className="text-sm text-muted">{candidate.angle}</p>
                                <p className="text-sm"><span className="text-muted">Why now:</span> {candidate.why_now}</p>
                                <p className="text-sm"><span className="text-muted">Hook:</span> {candidate.hook}</p>
                                <p className="text-xs text-muted">
                                  Evidence coverage {(candidate.editorial.coverage * 100).toFixed(0)}% · uncertainty{" "}
                                  {(candidate.editorial.uncertainty * 100).toFixed(0)}%
                                </p>
                                <ul className="flex flex-col gap-1">
                                  {candidate.sources.map((url) => (
                                    <li key={url}>
                                      <a href={url} target="_blank" rel="noreferrer" className="text-xs text-accent hover:underline">
                                        {url}
                                      </a>
                                    </li>
                                  ))}
                                </ul>
                              </div>
                            </Card>
                          ))}
                        </div>
                      )}
                    </Section>

                    <Section title={`Evidence (${detail.evidence.length})`}>
                      {detail.evidence.length === 0 ? (
                        <EmptyState title="No evidence stored" body="Evidence appears here after a research run." />
                      ) : (
                        <ul className="flex flex-col gap-2">
                          {detail.evidence.slice(0, 15).map((item) => (
                            <li key={item.fingerprint} className="text-sm">
                              <Badge tone="muted">{item.provider}</Badge>{" "}
                              <a href={item.source_url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                                {item.title}
                              </a>
                              <span className="text-xs text-muted">
                                {" "}· {item.published_at?.slice(0, 10) ?? "no date"}
                                {item.retrieved_at ? ` · retrieved ${item.retrieved_at.slice(0, 10)}` : ""} · {item.allowed_usage}
                              </span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </Section>
                  </div>
                ) : null}
              </div>
            </Card>
          );
        })}
      </PageState>
    </div>
  );
}
