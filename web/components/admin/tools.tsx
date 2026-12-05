"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { AdminSetup } from "@/components/admin";
import { Block, Figure, Figures, Ledger, LedgerRow, PageHead, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { Mark, Skeleton, Status } from "@/components/ui";
import { Embedded } from "@/components/work";
import { adminOpsApi, dashboardRequest, humanize, type AdminOps } from "@/lib/dashboard-api";

type GatewayProvider = {
  id: string;
  category: string | null;
  capabilities: string[];
  access: string | null;
  terms: string | null;
  quota: string | null;
  available: boolean;
  reason: string | null;
};
type Gateway = { providers: GatewayProvider[]; paid_enabled: boolean; categories: string[] };

function ProviderState({ p }: { p: GatewayProvider }) {
  if (!p.available) return <Status kind="failed">Unavailable</Status>;
  // No key involved: the capability ships with the deployment.
  if (!p.access || p.access === "none") return <Status kind="done">Installed</Status>;
  return <Status kind="live">Connected</Status>;
}

export function AdminTools(_: { initialTab?: string; initialChannel?: string }) {
  const [ops, setOps] = useState<AdminOps | null>(null);
  const [gateway, setGateway] = useState<Gateway | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [gatewayError, setGatewayError] = useState<string | null>(null);

  const load = useCallback(() => {
    setError(null);
    setGatewayError(null);
    adminOpsApi
      .load()
      .then(setOps)
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load integrations."));
    dashboardRequest<Gateway>("GET", "/research/gateway/providers")
      .then((g) => setGateway({ ...g, providers: g.providers ?? [], categories: g.categories ?? [] }))
      .catch((e) => setGatewayError(e instanceof Error ? e.message : "Could not load the research gateway."));
  }, []);
  useEffect(load, [load]);

  const keys = ops?.integrations.keys ?? [];
  const groups = [...new Set(keys.map((k) => k.group ?? "Other"))];
  const connected = keys.filter((k) => k.configured).length;
  const providers = gateway?.providers ?? [];
  const usage = ops?.budgets.providers ?? [];
  const sc = ops?.budgets.socialcrawl;

  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="Command center · Platform"
        title={
          <>
            Tools and <Mark>integrations</Mark>
          </>
        }
        lede="What the Brain can reach: research providers, search and video sources, and the keys behind them. Key values are never shown, only whether one is stored and whether it last worked."
      />

      {error ? <InlineError message={error} onRetry={load} /> : null}
      {!ops && !error ? (
        <Skeleton className="h-24" />
      ) : ops ? (
        <Figures>
          <Figure label="Keys stored" value={`${connected}/${keys.length}`} hint="Optional providers with a key" />
          <Figure
            label="Gateway tools"
            value={gateway ? `${providers.filter((p) => p.available).length}/${providers.length}` : "—"}
            hint="Available right now"
          />
          <Figure
            label="Paid providers"
            value={gateway ? (gateway.paid_enabled ? "On" : "Off") : "—"}
            hint={gateway?.paid_enabled ? "Capped per run and per day" : "Research uses free sources only"}
          />
          <Figure
            label="Requests today"
            value={usage.reduce((n, u) => n + u.requests_today, 0)}
            hint="Across every provider"
          />
        </Figures>
      ) : null}

      <Block index="01 · Tool harness" title="Research gateway" aside={gateway ? gateway.categories.join(" · ") : undefined}>
        {gatewayError ? (
          <InlineError message={gatewayError} onRetry={load} />
        ) : !gateway ? (
          <Skeleton className="h-40" />
        ) : providers.length === 0 ? (
          <Unavailable>The research gateway reported no tools.</Unavailable>
        ) : (
          <Ledger label="Research gateway tools">
            {providers.map((p) => (
              <LedgerRow
                key={p.id}
                title={humanize(p.id)}
                detail={
                  <>
                    {p.reason ? `${p.reason}. ` : ""}
                    {p.capabilities.join(", ")}
                    {p.quota ? ` · quota: ${p.quota}` : ""}
                  </>
                }
                meta={p.category ?? undefined}
                actions={<ProviderState p={p} />}
              />
            ))}
          </Ledger>
        )}
      </Block>

      <Block
        index="02 · Quotas"
        title="Budgets and usage"
        aside={<Link href="/admin/research" className="underline underline-offset-4 hover:text-text">Source health</Link>}
      >
          {!ops ? (
            error ? null : <Skeleton className="h-40" />
          ) : (
            <>
              {usage.length === 0 ? (
                <Unavailable>No provider requests were recorded in the last 7 days.</Unavailable>
              ) : (
                <Ledger label="Provider usage">
                  {usage.map((u) => (
                    <LedgerRow
                      key={u.provider}
                      title={humanize(u.provider)}
                      detail={`${u.requests_7d} requests in 7 days`}
                      meta={`${u.requests_today} today${u.daily_cap != null ? ` / ${u.daily_cap}` : ""}`}
                    />
                  ))}
                </Ledger>
              )}
              {sc?.settings ? (
                <p className="text-[0.8125rem] leading-[1.5] text-muted">
                  SocialCrawl is {sc.settings.enabled ? "on" : "off"}. Budget: {sc.settings.daily_budget ?? "—"} credits
                  a day, {sc.settings.per_run_budget ?? "—"} per run. Used today: {sc.today.credits_used}.
                  {sc.failed_24h > 0 ? ` ${sc.failed_24h} failed requests in 24 hours.` : ""}
                </p>
              ) : null}
            </>
          )}
      </Block>

      <Block index="03 · Keys" title="Provider keys" aside="Stored encrypted. Values are never displayed.">
        {!ops ? (
          error ? null : <Skeleton className="h-16" />
        ) : (
          <p className="max-w-[62ch] text-[0.9375rem] leading-[1.55] text-muted">
            {connected} of {keys.length} optional keys are stored
            {groups.length ? ` across ${groups.join(" and ").toLowerCase()}` : ""}
            {keys.some((k) => k.configured && !/^(ok|valid|passed|success)$/i.test(k.status))
              ? ". At least one stored key has not passed a test yet"
              : ""}
            . Add, replace or test a key in the setup panel below.
          </p>
        )}
        <Unavailable>
          MCP integrations and per-tool permissions are not built: the tool harness today is the research gateway and
          the sources above. Fallback order is fixed in the gateway code and is not editable here.
        </Unavailable>
      </Block>

      <section aria-label="Add or test a key, and setup checks" className="min-w-0 overflow-x-auto border-t-[1.5px] border-text pt-8">
        <Embedded>
          <AdminSetup />
        </Embedded>
      </section>
    </div>
  );
}
