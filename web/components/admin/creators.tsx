"use client";

import { useCallback, useEffect, useState } from "react";
import { AdminInvites, AdminUsers } from "@/components/admin";
import { Figure, Figures, Ledger, LedgerRow, PageHead, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { Mark, Skeleton, Status } from "@/components/ui";
import { commandApi, type CommandData } from "@/lib/admin-command-api";
import { dashboardRequest, relativeTime } from "@/lib/dashboard-api";
import { TabbedWorkspaces } from "./tabbed";

type Org = {
  id: string;
  name: string;
  personal: boolean;
  created_at: string | null;
  members: number;
  plan: string | null;
  plan_status: string | null;
};

function Organizations() {
  const [items, setItems] = useState<Org[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    setError(null);
    dashboardRequest<{ items: Org[] }>("GET", "/admin/organizations")
      .then((r) => setItems(r.items ?? []))
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load organizations."));
  }, []);
  useEffect(load, [load]);

  if (error) return <InlineError message={error} onRetry={load} />;
  if (!items) return <Skeleton className="h-40" />;
  const teams = items.filter((o) => !o.personal);
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <span className="folio">Manage</span>
        <h2 className="app-h2">Organizations</h2>
        <p className="max-w-[62ch] text-[0.8125rem] leading-[1.5] text-muted">
          {teams.length} team {teams.length === 1 ? "organization" : "organizations"} and {items.length - teams.length}{" "}
          personal workspaces. Members and roles are managed by each organization&apos;s owner in Settings →
          Organization.
        </p>
      </div>
      {items.length === 0 ? (
        <Unavailable>No organizations yet. One is created for every account at first sign-in.</Unavailable>
      ) : (
        <Ledger label="Organizations">
          {items.map((o) => (
            <LedgerRow
              key={o.id}
              title={o.name}
              detail={`${o.members} ${o.members === 1 ? "member" : "members"}${
                o.created_at ? ` · created ${relativeTime(o.created_at) ?? ""}` : ""
              }`}
              meta={o.personal ? "Personal" : "Team"}
              actions={
                o.plan ? (
                  <Status kind={o.plan_status === "active" ? "live" : "paused"}>
                    {o.plan}
                    {o.plan_status ? ` · ${o.plan_status}` : ""}
                  </Status>
                ) : (
                  <Status kind="planned">No plan</Status>
                )
              }
            />
          ))}
        </Ledger>
      )}
    </div>
  );
}

export function AdminCreators({ initialTab }: { initialTab?: string; initialChannel?: string }) {
  const [data, setData] = useState<CommandData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    setError(null);
    commandApi
      .load()
      .then(setData)
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load the creator counts."));
  }, []);
  useEffect(load, [load]);
  const c = data?.creators;

  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="Command center · People"
        title={
          <>
            Creators and <Mark>access</Mark>
          </>
        }
        lede="Create and invite accounts, set roles, issue reset links and verify addresses. Every change is written to the audit log."
      />

      {error ? (
        <InlineError message={error} onRetry={load} />
      ) : !c ? (
        <Skeleton className="h-24" />
      ) : (
        <Figures>
          <Figure label="Accounts" value={c.total} hint="Everyone who can sign in" />
          <Figure label="Active, 7 days" value={c.active_7d} hint="Signed in this week" />
          <Figure label="Admins" value={c.admins} hint="Platform-wide access" />
          <Figure
            label="Locked"
            value={c.locked}
            tone={c.locked > 0 ? "needs" : "plain"}
            hint="Automatic lock after failed sign-ins"
          />
        </Figures>
      )}

      <TabbedWorkspaces
        label="Creator management"
        initial={initialTab}
        tabs={[
          {
            id: "people",
            label: "People",
            render: () => (
              <div className="flex flex-col gap-8">
                <AdminUsers />
                <Unavailable>
                  Suspending and restoring an account is not built. The server supports changing a role (which signs
                  the person out when they lose admin), issuing a reset link and verifying an email. &quot;Locked&quot;
                  is the automatic, temporary lock after repeated failed sign-ins.
                </Unavailable>
              </div>
            ),
          },
          { id: "invites", label: "Invites", render: () => <AdminInvites /> },
          { id: "organizations", label: "Organizations", render: () => <Organizations /> },
        ]}
      />
    </div>
  );
}
