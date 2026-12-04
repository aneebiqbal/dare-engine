"use client";

import { useEffect, useState } from "react";
import { api, type PipelineRun } from "@/lib/api";
import { Badge, Card, PageState, Skeleton } from "@/components/ui";
import { Section, WorkHeader } from "./work";
import { Rows } from "./dashboard-sections";

type SkillRow = {
  id: string;
  name: string;
  version: string;
  status: string;
  model: string | null;
  stats?: { runs_24h?: number; failures_24h?: number; last_success_at?: string | null };
};

function tone(status: string): "success" | "danger" | "muted" | "needs" {
  if (status === "done" || status === "running") return "success";
  if (status === "failed") return "danger";
  if (status === "paused") return "needs";
  return "muted";
}

const SKILL_TONE: Record<string, "success" | "danger" | "muted" | "needs"> = {
  ACTIVE: "success",
  NO_CODE_TARGET: "needs",
  NO_SKILL_FILE: "needs",
  MISSING: "danger",
};

export function PipelineCenter() {
  const [items, setItems] = useState<PipelineRun[] | null>(null);
  const [skills, setSkills] = useState<SkillRow[] | null>(null);
  const [skillCounts, setSkillCounts] = useState<{ total: number; active: number; missing: number } | null>(null);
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
    fetch("/api/skills/registry", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (cancelled || !data) return;
        setSkills(data.items || []);
        setSkillCounts(data.counts || null);
      })
      .catch(() => {});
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

      <Section title="Skills" count={skillCounts?.active ?? undefined}>
        {!skills ? (
          <Skeleton className="h-16" />
        ) : skills.length === 0 ? (
          <p className="text-sm text-muted">No skills are registered on this server.</p>
        ) : (
          <Rows>
            {skills.map((s) => (
              <li key={s.id} className="flex items-center gap-2 px-4 py-2 text-xs">
                <span className="min-w-0 flex-1 truncate text-sm">{s.name}</span>
                <span className="font-mono text-[11px] text-muted">v{s.version}</span>
                <Badge tone={SKILL_TONE[s.status] ?? "muted"}>{s.status}</Badge>
                <span className="text-muted">
                  {s.stats?.runs_24h != null
                    ? `${s.stats.runs_24h} run${s.stats.runs_24h === 1 ? "" : "s"}/24h${
                        s.stats.failures_24h ? ` · ${s.stats.failures_24h} failed` : ""
                      }`
                    : "no queue activity"}
                </span>
              </li>
            ))}
          </Rows>
        )}
        {skillCounts && skillCounts.missing > 0 ? (
          <p className="text-xs text-danger">
            {skillCounts.missing} registered skill{skillCounts.missing === 1 ? "" : "s"} point at code that does not
            exist. They are listed, not hidden.
          </p>
        ) : null}
      </Section>
    </div>
  );
}
