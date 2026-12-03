"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  dashboardApi,
  humanize,
  relativeTime,
  type ModelState,
  type RuntimeDevice,
  type RuntimeModel,
  type RuntimeStatus,
} from "@/lib/dashboard-api";
import { Badge, Button, Skeleton } from "./ui";
import { LiveDot, Section } from "./work";
import { EmptyRow, InlineError, LinkButton, Rows, useNow } from "./dashboard-sections";

const MODEL_STATE: Record<ModelState, { label: string; tone: "muted" | "accent" | "needs" | "success" | "danger" }> = {
  NOT_INSTALLED: { label: "Not installed", tone: "muted" },
  INSTALLED: { label: "Installed", tone: "muted" },
  AVAILABLE: { label: "Available", tone: "success" },
  LOADING: { label: "Loading", tone: "accent" },
  RUNNING: { label: "Running", tone: "accent" },
  LOADED_IDLE: { label: "Loaded · idle", tone: "success" },
  IDLE: { label: "Loaded · idle", tone: "success" },
  OFFLINE: { label: "Offline", tone: "muted" },
  FAILED: { label: "Failed", tone: "danger" },
  UNKNOWN: { label: "Unknown", tone: "muted" },
};

const DEVICE_TONE: Record<string, "success" | "danger" | "muted"> = {
  online: "success",
  offline: "muted",
  pending: "muted",
  revoked: "danger",
};

const gb = (n: number) => `${Math.round(n * 10) / 10} GB`;

function toolsLine(tools: RuntimeDevice["tools"]): string | null {
  const parts = Object.entries(tools).map(
    ([name, ok]) => `${name} ${ok === true ? "found" : ok === false ? "not found" : "unknown"}`,
  );
  return parts.length ? parts.join(" · ") : null;
}

function DeviceRow({ d, now }: { d: RuntimeDevice; now: number }) {
  const seen = relativeTime(d.last_seen_at, now);
  const mem = d.memory;
  const tools = toolsLine(d.tools);
  return (
    <li className="flex flex-col gap-1 px-4 py-2.5">
      <div className="flex items-center gap-3">
        <LiveDot tone={DEVICE_TONE[d.status] ?? "muted"} label={humanize(d.status)} />
        <span className="min-w-0 flex-1 truncate text-sm font-medium">{d.name}</span>
        <span className="shrink-0 text-xs text-muted">
          {humanize(d.status)}
          {seen ? ` · last heartbeat ${seen}` : " · no heartbeat recorded"}
        </span>
      </div>
      <div className="flex flex-col gap-0.5 pl-[18px] text-xs text-muted">
        {d.capabilities.length > 0 && <span>Can do: {d.capabilities.map((c) => humanize(c).toLowerCase()).join(", ")}</span>}
        {tools && <span>{tools}</span>}
        {d.running_job && (
          <span className="text-text">
            Running {d.running_job.kind ? humanize(d.running_job.kind).toLowerCase() : "a task"}
            {d.running_job.model && (
              <>
                {" "}
                with <span className="font-mono">{d.running_job.model}</span>
              </>
            )}
          </span>
        )}
        {/* Memory appears only when the worker actually measured it. */}
        {mem && (mem.used_gb != null || mem.total_gb != null) && (
          <span>
            Memory{" "}
            {mem.used_gb != null && mem.total_gb != null
              ? `${gb(mem.used_gb)} of ${gb(mem.total_gb)} used`
              : mem.used_gb != null
                ? `${gb(mem.used_gb)} used`
                : `${gb(mem.total_gb as number)} total`}
          </span>
        )}
      </div>
    </li>
  );
}

function ModelRow({ m, now }: { m: RuntimeModel; now: number }) {
  const state = MODEL_STATE[m.state] ?? MODEL_STATE.UNKNOWN;
  const lastOk = relativeTime(m.last_success_at, now);
  const facts = [
    m.purpose ? humanize(m.purpose) : null,
    m.runtime,
    m.device_name,
    m.size_gb != null ? gb(m.size_gb) : null,
    m.loaded === true ? "loaded" : m.loaded === false ? "not loaded" : null,
    lastOk ? `last success ${lastOk}` : null,
  ].filter(Boolean);
  return (
    <li className="flex flex-col gap-0.5 px-4 py-2.5">
      <div className="flex items-center gap-3">
        <span className="min-w-0 flex-1 truncate font-mono text-sm">{m.name}</span>
        <Badge tone={state.tone} className="shrink-0 self-center">
          {state.label}
        </Badge>
      </div>
      {facts.length > 0 && <span className="truncate text-xs text-muted">{facts.join(" · ")}</span>}
      {m.running_task && <span className="truncate text-xs text-text">Running: {m.running_task}</span>}
      {m.last_error && (
        <span className="break-words text-xs text-danger" title={m.last_error}>
          {m.last_error}
        </span>
      )}
    </li>
  );
}

/**
 * Section C. Fetches `/dashboard/runtime` on its own so a slow or missing
 * runtime endpoint never blocks the rest of the dashboard. Refreshes every
 * 30 s (10 s while a job is active), paused while the tab is hidden.
 */
export function RuntimePanel({ jobActive }: { jobActive: boolean }) {
  const [status, setStatus] = useState<RuntimeStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [retrying, setRetrying] = useState(false);
  const busy = useRef(false);
  const now = useNow(true, 30_000);

  const load = useCallback(async () => {
    if (busy.current) return;
    busy.current = true;
    try {
      setStatus(await dashboardApi.runtime());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load device status");
    } finally {
      busy.current = false;
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let timer: ReturnType<typeof setInterval> | undefined;
    const start = () => {
      clearInterval(timer);
      if (document.hidden) return;
      timer = setInterval(() => void load(), jobActive ? 10_000 : 30_000);
    };
    const onVisibility = () => {
      if (!document.hidden) void load();
      start();
    };
    void load();
    start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [load, jobActive]);

  const refresh = async () => {
    setRetrying(true);
    await load();
    setRetrying(false);
  };

  const pairHref = status?.setup.pair_href ?? "/settings/devices";
  // Connected means a device is actually online right now, not merely that one
  // was paired once: a paired computer that is switched off cannot run work.
  const connected = status
    ? status.setup.connected === true || status.devices.some((d) => d.status === "online")
    : null;
  const paired = status ? status.devices.some((d) => d.status === "offline" || d.status === "online") : false;
  const checked = relativeTime(status?.generated_at, now);

  return (
    <Section
      title="Local AI and devices"
      action={
        <div className="flex flex-wrap items-center gap-1">
          {status?.mode && <span className="mr-2 font-mono text-[10px] uppercase tracking-[0.14em] text-muted">{humanize(status.mode.toLowerCase())}</span>}
          {checked && !retrying && <span className="mr-1 text-xs text-muted">Checked {checked}</span>}
          <Button
            variant="ghost"
            size="sm"
            className="!px-2 !py-1"
            onClick={() => void refresh()}
            disabled={retrying}
          >
            {retrying ? "Checking…" : "Check again"}
            <span className="sr-only"> device and model status</span>
          </Button>
        </div>
      }
    >
      {loading && !status ? (
        <Skeleton className="h-24" />
      ) : (
        <>
          {error && (
            <InlineError
              message={
                status
                  ? `Device status could not be refreshed (${error}). Showing the last known state.`
                  : `Device and model status is unavailable: ${error}`
              }
              onRetry={() => void refresh()}
            />
          )}
          {status && (
            <>
              {status.devices.length === 0 ? (
                <EmptyRow>No computer is connected. Local AI cannot run until one is paired.</EmptyRow>
              ) : (
                <Rows>
                  {status.devices.map((d) => (
                    <DeviceRow key={d.id || d.name} d={d} now={now} />
                  ))}
                </Rows>
              )}
              {status.models.length === 0 ? (
                <EmptyRow>No models reported. A connected computer reports its models on heartbeat.</EmptyRow>
              ) : (
                <Rows>
                  {status.models.map((m) => (
                    <ModelRow key={`${m.device_id ?? ""}:${m.runtime ?? ""}:${m.name}`} m={m} now={now} />
                  ))}
                </Rows>
              )}
              {connected === false && status.setup.steps.length > 0 && (
                <ol className="list-decimal pl-5 text-xs text-muted">
                  {status.setup.steps.map((s, i) => (
                    <li key={i}>{s}</li>
                  ))}
                </ol>
              )}
            </>
          )}
          {/* Pairing is offered only while no computer is online; once one is,
              the same page manages devices instead of re-pairing. */}
          <div className="flex flex-wrap gap-2">
            {connected ? (
              <LinkButton href={pairHref}>Manage devices</LinkButton>
            ) : (
              <LinkButton href={pairHref} variant={paired ? "outline" : "primary"}>
                {paired ? "Reconnect this computer" : "Connect this computer"}
              </LinkButton>
            )}
          </div>
        </>
      )}
    </Section>
  );
}
