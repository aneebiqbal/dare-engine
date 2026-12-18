"use client";

import { useEffect, useState } from "react";
import { Block, Figure, Figures, Ledger, LedgerRow, PageHead, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { Button, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { errorMessage } from "@/lib/research-api";

interface Summary {
  window_days: number;
  signups: { total: number; per_day: { day: string; count: number }[] };
  users: { total: number; per_day: { day: string; count: number }[] };
  activation: { active_users: number; rate: number | null };
  retention: { day: string; active_users: number }[];
  revenue: { billing_events: number; by_type: Record<string, number> };
  landing_events: { day: string; name: string; count: number }[];
}

function latest(rows: { day: string; [key: string]: unknown }[]) {
  return [...rows].sort((a, b) => b.day.localeCompare(a.day)).slice(0, 8);
}

export function AdminGrowth() {
  const [data, setData] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    setError(null);
    api
      .adminGrowthSummary()
      .then(setData)
      .catch((exc) => setError(errorMessage(exc, "Could not load the growth summary.")));
  };

  useEffect(() => {
    void load();
  }, []);

  if (error) return <InlineError message={error} onRetry={() => void load()} />;
  if (!data) return <Skeleton className="h-64" />;

  const topEvents = [...data.landing_events]
    .sort((a, b) => b.count - a.count)
    .slice(0, 8);
  const revenueTypes = Object.entries(data.revenue.by_type);

  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="Growth"
        title={<>Organic growth, from real usage</>}
        lede={`Counts from the last ${data.window_days} days, read from the canonical Clipdesk tables. A dash means it has not been recorded, not that it was estimated.`}
        actions={
          <Button variant="ghost" size="sm" onClick={() => void load()}>
            Refresh
          </Button>
        }
      />

      <Figures>
        <Figure label="Email signups" value={data.signups.total} hint="Landing list" />
        <Figure label="Accounts" value={data.users.total} hint="Created all time" />
        <Figure
          label="Activated users"
          value={data.activation.active_users}
          hint={data.activation.rate === null ? "No accounts yet" : `${data.activation.rate}% of accounts`}
        />
        <Figure
          label="Billing events"
          value={data.revenue.billing_events}
          hint={revenueTypes.length ? revenueTypes.map(([t, n]) => `${t} ${n}`).join(" · ") : "None recorded"}
        />
      </Figures>

      <div className="grid gap-8 lg:grid-cols-2">
        <Block title="Signups per day" aside="Public landing list">
          {data.signups.per_day.length === 0 ? (
            <Unavailable>No signups in the window.</Unavailable>
          ) : (
            <Ledger label="Signups per day">
              {latest(data.signups.per_day).map((row) => (
                <LedgerRow key={row.day} title={row.day} detail={`${row.count} signup${row.count === 1 ? "" : "s"}`} />
              ))}
            </Ledger>
          )}
        </Block>

        <Block title="Active users per day" aside="Distinct users with recorded activity">
          {data.retention.length === 0 ? (
            <Unavailable>No activity in the window.</Unavailable>
          ) : (
            <Ledger label="Active users per day">
              {latest(data.retention).map((row) => (
                <LedgerRow key={row.day} title={row.day} detail={`${row.active_users} active`} />
              ))}
            </Ledger>
          )}
        </Block>
      </div>

      <Block title="Landing engagement" aside="Anonymous click counters — no cookies, no identifiers">
        {topEvents.length === 0 ? (
          <Unavailable>No landing events recorded.</Unavailable>
        ) : (
          <Ledger label="Top landing events">
            {topEvents.map((row) => (
              <LedgerRow
                key={`${row.day}-${row.name}`}
                title={row.name}
                detail={row.day}
                meta={`${row.count}`}
              />
            ))}
          </Ledger>
        )}
      </Block>

      <p className="text-[0.8125rem] leading-[1.5] text-muted">
        Collected first-party by Clipdesk. Bot filtering and internal traffic exclusion are applied by the
        backend. No rankings, reviews or paid numbers are shown or implied.
      </p>
    </div>
  );
}
