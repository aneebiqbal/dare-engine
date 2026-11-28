"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { api, type PlatformRule } from "@/lib/api";
import {
  Badge,
  Card,
  EmptyState,
  Notice,
  PageState,
} from "@/components/ui";
import { Section, WorkHeader } from "./work";

const ENFORCEMENT_TONE: Record<string, "danger" | "accent" | "muted" | "needs"> = {
  POLICY_GATE: "danger",
  EDITORIAL_GUIDELINE: "accent",
  RANKING_FEATURE: "muted",
  EXPERIMENTAL_HYPOTHESIS: "needs",
};

function toneFor(rule: PlatformRule): "danger" | "accent" | "muted" | "needs" {
  if (rule.status === "review_required") return "needs";
  return ENFORCEMENT_TONE[rule.enforcement_type] ?? "muted";
}

export function PlatformRules() {
  const [items, setItems] = useState<PlatformRule[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setItems((await api.adminPlatformRules()).items);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load rules");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  // One entry per rule: the newest version, whatever its state.
  const rules = useMemo(() => {
    const bySlug = new Map<string, PlatformRule>();
    for (const rule of items) {
      const current = bySlug.get(rule.slug);
      if (!current || rule.version > current.version) bySlug.set(rule.slug, rule);
    }
    return [...bySlug.values()].sort(
      (a, b) =>
        a.platform.localeCompare(b.platform) ||
        a.format.localeCompare(b.format) ||
        a.category.localeCompare(b.category),
    );
  }, [items]);

  const groups = useMemo(() => {
    const out: Record<string, PlatformRule[]> = {};
    for (const rule of rules) {
      const key = `${rule.platform} · ${rule.format}`;
      out[key] = [...(out[key] ?? []), rule];
    }
    return Object.entries(out);
  }, [rules]);

  return (
    <div className="flex flex-col gap-6">
      <WorkHeader
        eyebrow="Platform Intelligence"
        title="Documented rules, not secret weights"
        status={loading ? "idle" : rules.length ? "done" : "needs"}
        actions={
          <span className="font-mono text-xs text-muted">
            {rules.length} rules · evidence-backed
          </span>
        }
      />

      <Notice tone="info">
        Clipdesk&apos;s recommendation engine is independent. It uses publicly
        documented signals and your editorial preferences; it does not reproduce
        any platform&apos;s proprietary ranking system.
      </Notice>

      <PageState loading={loading} error={error} empty={rules.length === 0}>
        {groups.map(([group, groupRules]) => (
          <Section key={group} title={group} count={groupRules.length}>
            <div className="flex flex-col gap-3">
              {groupRules.map((rule) => (
                <Card key={`${rule.slug}-${rule.version}`}>
                  <div className="flex flex-col gap-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-base font-medium leading-snug">{rule.category.replace(/_/g, " ")}</h3>
                      <div className="flex items-center gap-2">
                        <Badge tone={toneFor(rule)}>{rule.status}</Badge>
                        <Badge tone="muted">v{rule.version}</Badge>
                        <Badge tone="muted">{rule.evidence_level}</Badge>
                      </div>
                    </div>
                    <p className="text-sm">{rule.statement}</p>
                    <p className="text-xs text-muted">
                      Weight {rule.configurable_weight.toFixed(1)} · verified{" "}
                      {rule.verified_at?.slice(0, 10) ?? "unknown"} · review due{" "}
                      {rule.review_due_at?.slice(0, 10) ?? "unknown"}
                    </p>
                    {rule.limitations ? (
                      <p className="text-xs text-muted">Limitation: {rule.limitations}</p>
                    ) : null}
                    {rule.source_urls.length ? (
                      <ul className="flex flex-col gap-1">
                        {rule.source_urls.map((url) => (
                          <li key={url}>
                            <a
                              href={url}
                              target="_blank"
                              rel="noreferrer"
                              className="text-xs text-accent hover:underline"
                            >
                              {url}
                            </a>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="text-xs text-muted">
                        No external source — internal hypothesis, not a documented fact.
                      </p>
                    )}
                  </div>
                </Card>
              ))}
            </div>
          </Section>
        ))}
      </PageState>
    </div>
  );
}
