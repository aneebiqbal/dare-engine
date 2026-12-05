"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { AutonomousControls } from "@/components/autonomous-controls";
import { Block, Ledger, LedgerRow, PageHead, Unavailable } from "@/components/dash/kit";
import { InlineError } from "@/components/dashboard-sections";
import { LocalWorkers } from "@/components/local-workers";
import { AdminModels } from "@/components/models";
import { Mark, Skeleton, Tabs } from "@/components/ui";
import { duration } from "@/lib/admin-command-api";
import { humanize } from "@/lib/dashboard-api";
import { useCommand } from "./command-center";

const TABS = [
  { id: "models", label: "Models" },
  { id: "devices", label: "Devices" },
  { id: "autonomous", label: "Autonomy" },
  { id: "speed", label: "Speed" },
];

function Speed() {
  const { command, commandError, reload } = useCommand(60_000);
  if (commandError) return <InlineError message={commandError} onRetry={() => void reload()} />;
  if (!command) return <Skeleton className="h-40" />;
  return (
    <div className="flex flex-col gap-12">
      <Block index={`Measured, last ${command.window_days} days`} title="Generation speed by model" rule={false}>
        {command.models.length === 0 ? (
          <Unavailable>No model call was recorded in this window, so there is no speed to report.</Unavailable>
        ) : (
          <Ledger label="Model throughput">
            {command.models.map((m) => (
              <LedgerRow
                key={m.model}
                title={<span className="font-mono text-[0.875rem]">{m.model}</span>}
                detail={`${m.calls} call${m.calls === 1 ? "" : "s"}${m.errors ? ` · ${m.errors} failed` : ""}`}
                meta={m.tokens_per_second == null ? "not measured" : `${m.tokens_per_second} tok/s`}
              />
            ))}
          </Ledger>
        )}
        <p className="text-[0.8125rem] leading-[1.5] text-muted">
          Output tokens divided by the time the calls took, under real load. Benchmark figures on the Models tab are
          measured on an idle machine and will be higher.
        </p>
      </Block>
      <Block index="Queue to done" title="How long each job kind takes">
        {command.job_times.length === 0 ? (
          <Unavailable>No job finished in this window.</Unavailable>
        ) : (
          <Ledger label="Job durations">
            {command.job_times.map((j) => (
              <LedgerRow
                key={j.kind}
                title={humanize(j.kind)}
                detail={`${j.done} finished`}
                meta={`median ${duration(j.median_seconds)}`}
              />
            ))}
          </Ledger>
        )}
      </Block>
    </div>
  );
}

export function ModelsDevices() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const wanted = params.get("tab");
  const tab = TABS.some((t) => t.id === wanted) ? (wanted as string) : "models";

  return (
    <div className="flex flex-col gap-10">
      <PageHead
        index="Models & devices"
        title={
          <>
            The <Mark>machines</Mark> doing the thinking
          </>
        }
        lede="Installed models and what each is routed to, the paired computers, the operating mode and measured speed. Credentials are never shown here."
      />
      <Tabs
        tabs={TABS}
        active={tab}
        onChange={(id) => router.replace(id === "models" ? pathname : `${pathname}?tab=${id}`, { scroll: false })}
      />
      <div role="tabpanel" aria-label={TABS.find((t) => t.id === tab)?.label}>
        {tab === "models" ? <AdminModels embedded /> : null}
        {tab === "devices" ? <LocalWorkers embedded /> : null}
        {tab === "autonomous" ? (
          <div className="flex flex-col gap-6">
            <AutonomousControls />
            <p className="max-w-[62ch] text-[0.8125rem] leading-[1.5] text-muted">
              The mode applies to the whole deployment. Resource limits are enforced by the scheduler before a job is
              admitted; a job that does not fit is deferred, not dropped.
            </p>
          </div>
        ) : null}
        {tab === "speed" ? <Speed /> : null}
      </div>
    </div>
  );
}
