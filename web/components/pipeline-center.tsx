"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Badge, Card, Notice, PageState, Skeleton } from "@/components/ui";
import { Section, WorkHeader } from "./work";

type PipelineItem = {
  id: string;
  label: string;
  status: string;
  trigger: string;
  input: string;
  output: string;
  required_worker: string;
  required_model: string;
  stages: string[];
  job_kinds: string[];
  dependencies: string[];
  notes?: string;
  contract_version?: number | null;
  execution?: {
    queued: number;
    running: number;
    failed_recent: number;
    done_recent: number;
    last_success_at: string | null;
    last_failure_at: string | null;
    current: { id: string; kind: string; locked_by: string | null }[];
  };
};

function tone(status: string): "success" | "danger" | "muted" | "warn" {
  if (status === "AVAILABLE" || status === "RUNNING") return "success";
  if (status === "FAILED" || status === "UNIMPLEMENTED") return "danger";
  if (status === "WAITING") return "warn";
  return "muted";
}

export function PipelineCenter() {
  const [items, setItems] = useState<PipelineItem[] | null>(null);
  const [meta, setMeta] = useState<{ contract_version?: number; research_stages?: string[] } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .pipelines()
      .then((res) => {
        if (cancelled) return;
        setItems(res.items || []);
        setMeta({
          contract_version: res.contract_version,
          research_stages: res.research_stages,
        });
        setError(null);
      })
      .catch((e) => {
        if (cancelled) return;
        setItems([]);
        setError(e instanceof Error ? e.message : "Could not load pipelines");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="flex flex-col gap-6">
      <WorkHeader eyebrow="Runtime" title="Pipeline Center" />
      <p className="text-sm text-muted">
        Real executors only. Status reflects the durable queue and measured job history — not planned features.
        {meta?.contract_version != null
          ? ` Research contract v${meta.contract_version}.`
          : ""}
        {meta?.research_stages?.length ? ` Stages: ${meta.research_stages.join(" → ")}.` : ""}
      </p>
      <PageState loading={items === null && !error} error={error} empty={!!items && items.length === 0}>
        <Section title="Pipelines">
          <ul className="flex flex-col gap-3">
            {(items || []).map((p) => (
              <li key={p.id}>
                <Card className="flex flex-col gap-2 p-4">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <h3 className="text-sm font-semibold">{p.label}</h3>
                      <p className="font-mono text-[11px] text-muted">{p.id}</p>
                    </div>
                    <Badge tone={tone(p.status)}>{p.status}</Badge>
                  </div>
                  <dl className="grid gap-2 text-xs sm:grid-cols-2">
                    <div>
                      <dt className="text-muted">Trigger</dt>
                      <dd>{p.trigger}</dd>
                    </div>
                    <div>
                      <dt className="text-muted">Worker / model</dt>
                      <dd>
                        {p.required_worker} · {p.required_model}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-muted">Input</dt>
                      <dd>{p.input}</dd>
                    </div>
                    <div>
                      <dt className="text-muted">Output</dt>
                      <dd>{p.output}</dd>
                    </div>
                  </dl>
                  {p.stages?.length ? (
                    <p className="font-mono text-[11px] text-muted">{p.stages.join(" → ")}</p>
                  ) : null}
                  {p.job_kinds?.length ? (
                    <p className="text-[11px] text-muted">Jobs: {p.job_kinds.join(", ")}</p>
                  ) : null}
                  {p.execution ? (
                    <p className="text-xs text-muted">
                      queued {p.execution.queued} · running {p.execution.running} · done 24h{" "}
                      {p.execution.done_recent} · failed 24h {p.execution.failed_recent}
                      {p.execution.current[0]
                        ? ` · live ${p.execution.current[0].kind} (${p.execution.current[0].locked_by || "—"})`
                        : ""}
                    </p>
                  ) : null}
                  {p.notes ? <Notice>{p.notes}</Notice> : null}
                </Card>
              </li>
            ))}
          </ul>
        </Section>
      </PageState>
      {items === null && !error ? <Skeleton className="h-40" /> : null}
    </div>
  );
}
