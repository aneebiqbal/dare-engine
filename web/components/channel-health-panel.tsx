"use client";

/**
 * Channel health as actionable intelligence (Agent D). Replaces the
 * decorative "Channel health" card: every number is a count or an age of
 * stored rows (api/app/channel_profile.py compute_health) and every
 * recommendation has a button that does the thing.
 *
 * Props:
 *   channelId   the creator channel.
 *   onNavigate  switch the channel workspace tab. Optional: without it the
 *               panel sets location.hash, which channel-detail.tsx follows.
 *   refreshKey  bump to reload (e.g. after a research run or an approval).
 *   compact     show the four blocks and the top three recommendations only.
 */
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ago, channelApi, errorText } from "@/lib/channel-api";
import { profileApi, type ChannelHealth, type HealthRecommendation } from "@/lib/channel-profile-api";
import { Badge, Button, Card, Notice, Skeleton, useToast } from "./ui";

export type ChannelTab = "strategy" | "topics" | "research" | "ideas" | "production";

function days(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  if (n < 1) return "today";
  return `${Math.round(n)} day${Math.round(n) === 1 ? "" : "s"}`;
}

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5 rounded-md bg-surface-2 p-3">
      <span className="folio">{title}</span>
      {children}
    </div>
  );
}

export function ChannelHealthPanel({
  channelId,
  onNavigate,
  refreshKey = 0,
  compact = false,
}: {
  channelId: string;
  onNavigate?: (tab: ChannelTab) => void;
  refreshKey?: number;
  compact?: boolean;
}) {
  const toast = useToast();
  const [health, setHealth] = useState<ChannelHealth | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setHealth(await profileApi.health(channelId));
      setError(null);
    } catch (e) {
      setError(errorText(e, "Could not load channel health"));
    }
  }, [channelId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const go = useCallback(
    (tab: ChannelTab) => {
      if (onNavigate) onNavigate(tab);
      else if (typeof window !== "undefined") window.location.hash = tab;
    },
    [onNavigate],
  );

  async function run(rec: HealthRecommendation) {
    const a = rec.action;
    if (a.kind === "open_questionnaire" || a.kind === "open_strategy" || a.kind === "review_draft") return go("strategy");
    if (a.kind === "open_ideas") return go("ideas");
    if (a.kind === "open_topics") return go("topics");
    if (a.kind === "open_production") return go("production");
    setBusy(rec.id);
    try {
      if (a.kind === "generate_strategy") {
        const res = await profileApi.generate(channelId);
        toast(res.audit.limited ? res.audit.detail || "The daily limit is reached" : "Building your strategy", res.audit.limited ? "danger" : "success");
        go("strategy");
      } else if (a.kind === "add_topic") {
        await channelApi.addInterests(channelId, [{ label: a.topic.slice(0, 120), source: "health" }]);
        toast(`Added “${a.topic}” to Topics`, "success");
      } else if (a.kind === "research_topic") {
        await channelApi.research(channelId, { interest_id: a.interest_id });
        toast("Research started", "success");
      } else if (a.kind === "research_all") {
        await channelApi.researchBatch(channelId, { all: true, again: true });
        toast("Researching every topic again", "success");
      } else if (a.kind === "pause_topics") {
        const res = await profileApi.pauseTopics(channelId, a.interest_ids);
        toast(`Paused ${res.paused} topic${res.paused === 1 ? "" : "s"}`, "success");
      }
      await load();
    } catch (e) {
      toast(errorText(e, "That did not work"), "danger");
    } finally {
      setBusy(null);
    }
  }

  if (error && !health) return <Notice tone="warn">{error}</Notice>;
  if (!health) return <Skeleton className="h-40" />;
  const { strategy, research, pipeline, audience, coverage } = health;
  const recs = compact ? health.recommendations.slice(0, 3) : health.recommendations;
  const stateText = {
    none: "No strategy yet",
    draft_only: `Proposal v${strategy.draft_version} to review`,
    approved: `Approved v${strategy.approved_version}`,
    approved_with_draft: `Approved v${strategy.approved_version} · proposal v${strategy.draft_version} to review`,
  }[strategy.state];

  return (
    <Card className="flex flex-col gap-4 p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-base font-semibold">Channel health</h2>
        <span className="font-mono text-[11px] text-muted">from stored data · {ago(health.generated_at)}</span>
      </div>

      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        <Block title="Strategy">
          <span className="text-sm font-medium">{stateText}</span>
          <span className="text-xs text-muted">
            {strategy.sections_filled}/{strategy.sections_total} sections filled · questionnaire {strategy.questionnaire.answered}/
            {strategy.questionnaire.total}
            {strategy.approved_age_days !== null
              ? ` · approved ${strategy.approved_age_days < 1 ? "today" : `${days(strategy.approved_age_days)} ago`}`
              : ""}
          </span>
          {coverage.uncovered.length ? (
            <span className="text-xs text-danger">Uncovered pillars: {coverage.uncovered.join(", ")}</span>
          ) : null}
        </Block>
        <Block title="Research freshness">
          <span className="flex items-center gap-2 text-sm font-medium">
            {research.age_days === null ? "Never researched" : `Last run ${days(research.age_days)}${research.age_days >= 1 ? " ago" : ""}`}
            <Badge tone={research.freshness === "fresh" ? "success" : research.freshness === "aging" ? "needs" : "danger"}>{research.freshness}</Badge>
          </span>
          <span className="text-xs text-muted">
            {research.topics_active} active topics · {research.topics_never_researched.length} never researched ·{" "}
            {research.topics_stale.length} older than 3 weeks
          </span>
        </Block>
        <Block title="Production">
          <ul className="flex flex-col gap-0.5 text-xs">
            {pipeline.stages.map((s) => (
              <li key={s.id} className={`flex justify-between gap-2 ${pipeline.bottleneck === s.id ? "font-semibold text-danger" : ""}`} title={s.detail}>
                <span>{s.label}</span>
                <span className="font-mono">
                  {s.count}
                  {s.stuck ? ` · ${s.stuck} stuck` : ""}
                </span>
              </li>
            ))}
          </ul>
          <span className="text-[11px] text-muted">{pipeline.published} published of {pipeline.total_ideas} ideas</span>
        </Block>
        <Block title="Audience evidence">
          <span className="text-sm font-medium">
            {audience.signals} audience question{audience.signals === 1 ? "" : "s"}
          </span>
          <span className="text-xs text-muted">
            {audience.signals
              ? `newest ${days(audience.newest_age_days)}${(audience.newest_age_days ?? 0) >= 1 ? " old" : ""}, oldest ${days(audience.oldest_age_days)}`
              : "none stored"}{" "}
            · {audience.evidence_items} research results
            {audience.evidence_age_days !== null ? ` (newest ${days(audience.evidence_age_days)})` : ""}
          </span>
          {coverage.open_questions_total ? (
            <span className="text-xs text-muted">{coverage.open_questions_total} not covered by any idea or topic</span>
          ) : null}
        </Block>
      </div>

      <div className="flex flex-col gap-2">
        <h3 className="text-sm font-semibold">What to do next</h3>
        {recs.length ? (
          <ul className="flex flex-col gap-2">
            {recs.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 rounded-md p-3 ring-1 ring-border">
                <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <span className="text-sm font-medium">{r.title}</span>
                  <span className="text-xs text-muted">{r.detail}</span>
                </div>
                {r.action.kind === "open_production" && !onNavigate ? (
                  <Link href="/production" className="text-sm text-accent hover:underline">
                    {r.action.label}
                  </Link>
                ) : (
                  <Button size="sm" variant={r.priority <= 1 ? "primary" : "outline"} disabled={busy !== null} onClick={() => void run(r)}>
                    {busy === r.id ? "Working…" : r.action.label}
                  </Button>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted">Nothing needs attention right now.</p>
        )}
      </div>
    </Card>
  );
}
