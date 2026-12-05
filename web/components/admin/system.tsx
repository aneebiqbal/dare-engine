"use client";

import { useCallback, useEffect, useState } from "react";
import { AdminAudit, AdminTemplates } from "@/components/admin";
import { Figure, Figures, PageHead, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { PlatformRules } from "@/components/platform-rules";
import { Mark, Skeleton } from "@/components/ui";
import { SetupWizard } from "@/components/wizard";
import { api } from "@/lib/api";
import { TabbedWorkspaces } from "./tabbed";

function Storage() {
  const [data, setData] = useState<{ driver: string; bytes: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    setError(null);
    api
      .adminStorage()
      .then(setData)
      .catch((e) => setError(e instanceof Error ? e.message : "Could not read storage."));
  }, []);
  useEffect(load, [load]);
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <span className="folio">Manage</span>
        <h2 className="app-h2">Storage</h2>
      </div>
      {error ? (
        <InlineError message={error} onRetry={load} />
      ) : !data ? (
        <Skeleton className="h-24" />
      ) : (
        <>
          <Figures>
            <Figure label="Driver" value={data.driver} hint="Where recordings, clips and exports are kept" />
            <Figure
              label="In use"
              value={
                data.bytes >= 1_000_000_000
                  ? `${(data.bytes / 1_000_000_000).toFixed(1)} GB`
                  : `${(data.bytes / 1_000_000).toFixed(1)} MB`
              }
              hint="Measured by the server just now"
            />
          </Figures>
          <Unavailable>
            Retention and cleanup rules are not configurable from here. Setup checks for storage are under Tools &amp;
            integrations.
          </Unavailable>
        </>
      )}
    </div>
  );
}

export function AdminSystem({ initialTab }: { initialTab?: string; initialChannel?: string }) {
  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="Command center · Insight"
        title={
          <>
            System <Mark>settings</Mark>
          </>
        }
        lede="The rules the platform writes by, the templates it renders with, the record of who changed what, and first-time setup."
      />
      <TabbedWorkspaces
        label="System settings"
        initial={initialTab}
        tabs={[
          { id: "rules", label: "Platform rules", render: () => <PlatformRules /> },
          { id: "templates", label: "Templates", render: () => <AdminTemplates /> },
          { id: "audit", label: "Audit log", render: () => <AdminAudit /> },
          {
            id: "wizard",
            label: "Setup wizard",
            render: () => (
              <div className="flex flex-col gap-6">
                <div className="flex flex-col gap-2">
                  <span className="folio">Manage</span>
                  <h2 className="app-h2">Setup wizard</h2>
                </div>
                <SetupWizard />
              </div>
            ),
          },
          { id: "storage", label: "Storage", render: () => <Storage /> },
        ]}
      />
    </div>
  );
}
