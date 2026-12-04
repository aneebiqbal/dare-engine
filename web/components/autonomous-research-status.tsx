"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { runtimeApi } from "@/lib/runtime-api";
import { errorMessage } from "@/lib/research-api";
import { Button, Notice } from "./ui";

type Status = {
  strategyApproved: boolean;
  dailyEnabled: boolean;
  deviceOnline: boolean | null;
  nextAction: string | null;
  ready: boolean;
};

/**
 * Shows whether Clipdesk can research this channel without manual query/model
 * configuration, and the exact next action when something is missing.
 */
export function AutonomousResearchStatus({
  channelId,
  strategyApproved,
  onOpenStrategy,
  onOpenProfile,
}: {
  channelId: string;
  strategyApproved: boolean;
  onOpenStrategy?: () => void;
  onOpenProfile?: () => void;
}) {
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [profileRes, devicesRes] = await Promise.all([
          api.profile().catch(() => null),
          runtimeApi.myDevices().catch(() => null),
        ]);
        if (cancelled) return;
        const dailyEnabled = Boolean(profileRes?.profile?.daily_research_enabled);
        const items = devicesRes?.items ?? [];
        const deviceOnline = items.length
          ? items.some((d) => d.online || d.status === "online")
          : null;
        let nextAction: string | null = null;
        if (!strategyApproved) nextAction = "Approve a channel strategy";
        else if (!dailyEnabled) nextAction = "Enable daily research in your creator profile";
        else if (deviceOnline === false) nextAction = "Connect this Mac as a worker device";
        setStatus({
          strategyApproved,
          dailyEnabled,
          deviceOnline,
          nextAction,
          ready: strategyApproved && dailyEnabled && deviceOnline !== false,
        });
        setError(null);
      } catch (e) {
        if (!cancelled) {
          setError(errorMessage(e, "Could not load autonomous research status"));
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [channelId, strategyApproved]);

  if (error) return <Notice tone="warn">{error}</Notice>;
  if (!status) return null;

  return (
    <Notice tone={status.ready ? "info" : "warn"}>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div className="text-sm">
          {status.ready ? (
            <>
              Autonomous research is on. Clipdesk will evaluate directions, research
              favourites, and prepare scripts when this computer is available — no
              manual queries or model picking required.
            </>
          ) : (
            <>
              Autonomous research is not fully ready.
              {status.nextAction ? <> Next: {status.nextAction}.</> : null}
            </>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {!status.strategyApproved && onOpenStrategy ? (
            <Button size="sm" variant="outline" onClick={onOpenStrategy}>
              Open strategy
            </Button>
          ) : null}
          {status.strategyApproved && !status.dailyEnabled && onOpenProfile ? (
            <Button size="sm" variant="outline" onClick={onOpenProfile}>
              Creator profile
            </Button>
          ) : null}
        </div>
      </div>
    </Notice>
  );
}
