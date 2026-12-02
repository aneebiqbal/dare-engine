"use client";

import { useEffect, useState } from "react";
import { api, type PipelineRun } from "@/lib/api";
import { Badge, Card, PageState, Skeleton } from "@/components/ui";
import { Section, WorkHeader } from "./work";

function tone(status: string): "success" | "danger" | "muted" | "needs" {
  if (status === "done" || status === "running") return "success";
  if (status === "failed") return "danger";
  if (status === "paused") return "needs";
  return "muted";
}

export function PipelineCenter() {
  const [items, setItems] = useState<PipelineRun[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .pipelines()
      .then((res) => {
        if (cancelled) return;
        setItems(res.items || []);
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
        Real executors only. Status reflects the durable queue and measured job history — not
        planned features.
      </p>
      <PageState loading={items === null && !error} error={error} empty={!!items && items.length === 0}>
        <Section title="Pipelines">
          <ul className="flex flex-col gap-3">
            {(items || []).map((p) => (
              <li key={p.id}>
                <Card className="flex flex-col gap-2 p-4">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <h3 className="text-sm font-semibold">{p.name || p.action}</h3>
                      <p className="font-mono text-[11px] text-muted">{p.id}</p>
                    </div>
                    <Badge tone={tone(p.state)}>{p.state}</Badge>
                  </div>
                  <dl className="grid gap-2 text-xs sm:grid-cols-2">
                    <div>
                      <dt className="text-muted">Stage</dt>
                      <dd>{p.stage}</dd>
                    </div>
                    <div>
                      <dt className="text-muted">Progress</dt>
                      <dd>{p.progress}%</dd>
                    </div>
                    <div>
                      <dt className="text-muted">Model</dt>
                      <dd>{p.model_loaded}</dd>
                    </div>
                    <div>
                      <dt className="text-muted">Platform</dt>
                      <dd>{p.platform || "—"}</dd>
                    </div>
                  </dl>
                  {p.error ? <p className="text-xs text-danger">{p.error}</p> : null}
                  {p.no_speech ? (
                    <p className="text-xs text-muted">No speech detected in this run.</p>
                  ) : null}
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
