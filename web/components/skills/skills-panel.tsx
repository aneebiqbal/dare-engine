"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, Notice, Skeleton } from "@/components/ui";
import { Section } from "@/components/work";
import { skillsApi, type ImprovementItem, type Proposal, type SkillCatalog, type SkillItem, type SkillStats } from "./skills-api";

function ms(v: number | null): string {
  if (v == null) return "—";
  return v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${Math.round(v)} ms`;
}

function pct(v: number | null): string {
  return v == null ? "—" : `${Math.round(v * 100)}%`;
}

function StatsRow({ label, s }: { label: string; s: SkillStats | undefined }) {
  if (!s || s.count === 0) {
    return (
      <div className="text-xs text-muted">
        <span className="font-medium text-text">{label}:</span> no executions recorded yet
      </div>
    );
  }
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-6">
      <div className="col-span-2 sm:col-span-1">
        <dt className="text-muted">{label}</dt>
        <dd className="font-mono">{s.count} runs</dd>
      </div>
      <div>
        <dt className="text-muted">Success</dt>
        <dd className="font-mono">{pct(s.success_rate)}</dd>
      </div>
      <div>
        <dt className="text-muted">p50</dt>
        <dd className="font-mono">{ms(s.p50_ms)}</dd>
      </div>
      <div>
        <dt className="text-muted">p95</dt>
        <dd className="font-mono">{ms(s.p95_ms)}</dd>
      </div>
      <div>
        <dt className="text-muted">Failed</dt>
        <dd className="font-mono">{s.failed}</dd>
      </div>
      <div>
        <dt className="text-muted">Last run</dt>
        <dd className="font-mono">{s.last_run_at ? new Date(s.last_run_at).toLocaleString() : "—"}</dd>
      </div>
    </dl>
  );
}

function SkillCard({ skill, admin, onChanged }: { skill: SkillItem; admin: boolean; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [error, setError] = useState<string | null>(null);
  const tunable = Object.keys(skill.params?.bounds ?? {}).length > 0;
  const candidate = skill.versions.find((v) => v.status === "candidate");

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Request failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card as="article" className="flex flex-col gap-3 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="text-sm font-semibold">{skill.name}</h3>
          <p className="text-xs text-muted">{skill.description}</p>
        </div>
        <div className="flex flex-wrap gap-1">
          <Badge tone="success">operational</Badge>
          <Badge tone="muted">v{skill.active_version}</Badge>
          {skill.runtime !== "api" ? <Badge tone="muted">{skill.runtime.replace("_", " ")}</Badge> : null}
          {skill.model?.required ? <Badge tone="accent">model</Badge> : <Badge tone="muted">deterministic</Badge>}
        </div>
      </div>
      <StatsRow label="Production" s={skill.stats.production} />
      <StatsRow label="Benchmark" s={skill.stats.evaluation} />
      {skill.last_error ? (
        <p className="text-xs text-danger">
          Last error ({skill.last_error.outcome}, v{skill.last_error.version}): {skill.last_error.error ?? "—"}
        </p>
      ) : null}
      <p className="font-mono text-[11px] text-muted">
        {skill.implementation} · budget {skill.budget.max_seconds}s / {skill.budget.max_provider_calls} calls
        {skill.allowed_tools.length ? ` · tools: ${skill.allowed_tools.join(", ")}` : ""}
      </p>
      {skill.versions.length > 0 ? (
        <ul className="flex flex-wrap gap-2 text-xs">
          {skill.versions.slice(0, 6).map((v) => (
            <li key={v.version}>
              <Badge tone={v.status === "active" ? "success" : v.status === "candidate" ? "needs" : "muted"}>
                {v.version} · {v.status}
              </Badge>
            </li>
          ))}
        </ul>
      ) : null}
      {admin && tunable ? (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" disabled={busy} onClick={() => act(async () => setProposal(await skillsApi.propose(skill.name)))}>
            Propose improvement
          </Button>
          {candidate ? (
            <>
              <Button size="sm" disabled={busy} onClick={() => act(() => skillsApi.activate(skill.name, candidate.version))}>
                Approve {candidate.version}
              </Button>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => act(() => skillsApi.reject(skill.name, candidate.version))}>
                Reject
              </Button>
            </>
          ) : null}
          {skill.versions.some((v) => v.status === "active") ? (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => act(() => skillsApi.rollback(skill.name))}>
              Roll back
            </Button>
          ) : null}
        </div>
      ) : null}
      {proposal ? <ProposalView p={proposal} /> : null}
      {error ? <Notice tone="warn">{error}</Notice> : null}
    </Card>
  );
}

function ProposalView({ p }: { p: Proposal }) {
  if (!p.proposed) return <Notice>No candidate: {p.reason}</Notice>;
  return (
    <div className="flex flex-col gap-2 rounded-md bg-surface-2 p-3 text-xs">
      <p>
        <span className="font-semibold">{p.version}</span> ({p.status}) — held-out accuracy{" "}
        {pct(p.summary?.active_eval_accuracy ?? null)} → {pct(p.summary?.candidate_eval_accuracy ?? null)} on{" "}
        {p.summary?.eval_cases} eval cases (train {p.summary?.train_cases}, of which {p.summary?.feedback_cases} from
        your feedback).
      </p>
      {p.changed ? (
        <ul className="font-mono">
          {Object.entries(p.changed).map(([k, v]) => (
            <li key={k}>
              {k}: {JSON.stringify(v.from)} → {JSON.stringify(v.to)}
            </li>
          ))}
        </ul>
      ) : null}
      <ul className="flex flex-col gap-1">
        {(p.review?.checks ?? []).map((c) => (
          <li key={c.check} className={c.passed ? "text-success" : "text-danger"}>
            {c.passed ? "✓" : "✗"} {c.check}
            {c.detail ? <span className="text-muted"> — {c.detail}</span> : null}
          </li>
        ))}
      </ul>
      <p className="text-muted">Nothing changes until you approve it.</p>
    </div>
  );
}

/**
 * Registered executable skills with their measured execution statistics,
 * from `GET /skills`. `admin` adds the improvement pipeline (propose →
 * review → approve/reject/roll back). Planned skills appear only as
 * "not built".
 */
export function SkillsPanel({ admin = false }: { admin?: boolean }) {
  const [data, setData] = useState<SkillCatalog | null>(null);
  const [improve, setImprove] = useState<ImprovementItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await skillsApi.catalog());
      setError(null);
      if (admin) setImprove((await skillsApi.improvement()).items);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load skills");
    }
  }, [admin]);

  useEffect(() => {
    void load();
  }, [load]);

  if (error) return <Notice tone="warn">{error}</Notice>;
  if (!data) return <Skeleton className="h-40" />;
  const flagged = (improve ?? []).filter((i) => i.needs_improvement);

  return (
    <div className="flex flex-col gap-6">
      <Section title="Skills" count={data.items.length}>
        <p className="text-xs text-muted">
          Measured over the last {data.window_days} days ({data.stats_source === "database" ? "recorded executions" : "this server process only"}).
        </p>
        {flagged.length > 0 ? (
          <Notice>
            Needs improvement: {flagged.map((f) => `${f.skill} (${f.reasons.join("; ")})`).join(" · ")}
          </Notice>
        ) : null}
        <ul className="grid gap-3 lg:grid-cols-2">
          {data.items.map((s) => (
            <li key={s.name}>
              <SkillCard skill={s} admin={admin} onChanged={() => void load()} />
            </li>
          ))}
        </ul>
      </Section>
      {data.not_built.length > 0 ? (
        <Section title="Not built" count={data.not_built.length}>
          <ul className="flex flex-col gap-1 text-xs text-muted">
            {data.not_built.map((n) => (
              <li key={n.name}>
                {n.name} — {n.reason}
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
    </div>
  );
}
