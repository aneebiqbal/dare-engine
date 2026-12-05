"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Job } from "@/lib/api";
import {
  runtimeApi,
  type ModelTest, type RuntimeDeviceRow, type RuntimeModelRow,
  type RuntimeModelState, type RuntimePayload,
} from "@/lib/runtime-api";
import { Badge, Button, Card, EmptyState, Notice, PageState, Table, Td, Tr } from "@/components/ui";
import { ConnectFlow } from "./connect-computer";
import { Section, StatusBadge, WorkHeader } from "./work";

type Device = {
  id: string;
  name: string;
  fingerprint: string | null;
  capabilities: string[];
  status: string;
  paired_at: string | null;
  last_seen_at: string | null;
  created_at: string;
};

const STATE_LABEL: Record<string, string> = {
  WAITING_FOR_WORKER: "waiting for worker",
  queued: "queued",
  running: "running",
  done: "completed",
  failed: "failed",
  partially_completed: "partially completed",
  budget_exhausted: "budget exhausted",
};

const MODEL_TONE: Record<RuntimeModelState, "muted" | "accent" | "success" | "danger" | "needs"> = {
  LOADED_IDLE: "success",
  RUNNING: "accent",
  LOADING: "accent",
  IDLE: "success",
  AVAILABLE: "success",
  INSTALLED: "muted",
  NOT_INSTALLED: "needs",
  OFFLINE: "muted",
  FAILED: "danger",
  UNKNOWN: "muted",
};

const TESTABLE: RuntimeModelState[] = ["AVAILABLE", "LOADED_IDLE", "IDLE", "INSTALLED", "FAILED"];

function when(iso: string | null | undefined): string {
  return iso ? iso.slice(0, 16).replace("T", " ") : "never";
}

function deviceTools(device: RuntimeDeviceRow): string {
  const parts = (["ollama", "mlx", "ffmpeg"] as const)
    .filter((k) => device.tools[k] !== null)
    .map((k) => `${k} ${device.tools[k] ? "up" : "down"}`);
  return parts.length ? parts.join(" · ") : "no runtime report";
}

/** `embedded`: rendered inside a page that already has its own h1 (Models & devices). */
export function LocalWorkers({ embedded = false }: { embedded?: boolean } = {}) {
  const [runtime, setRuntime] = useState<RuntimePayload | null>(null);
  const [runtimeError, setRuntimeError] = useState<string | null>(null);
  const [connecting, setConnecting] = useState(false);
  const [tests, setTests] = useState<Record<string, ModelTest | { error: string }>>({});
  const alive = useRef(true);

  const [devices, setDevices] = useState<Device[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [d, j] = await Promise.all([
        api.adminWorkerDevices(),
        api.adminJobs("?page_size=100"),
      ]);
      setDevices(d.items);
      // Local jobs are the ones with a capability; research/media jobs are not.
      setJobs((j.items || []).filter((job) => (job as Job & { capability?: string }).capability));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load local workers");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadRuntime = useCallback(async () => {
    try {
      const next = await runtimeApi.status();
      if (alive.current) {
        setRuntime(next);
        setRuntimeError(null);
      }
    } catch (e) {
      if (alive.current) setRuntimeError(e instanceof Error ? e.message : "Runtime status unavailable");
    }
  }, []);

  useEffect(() => {
    alive.current = true;
    void load();
    const timer = setInterval(() => void load(), 15000);
    return () => {
      alive.current = false;
      clearInterval(timer);
    };
  }, [load]);

  // While the connect panel is open, refresh faster so the new device appears.
  const fast = connecting;
  useEffect(() => {
    void loadRuntime();
    const timer = setInterval(() => void loadRuntime(), fast ? 3000 : 10000);
    return () => clearInterval(timer);
  }, [loadRuntime, fast]);

  const runTest = useCallback(async (model: RuntimeModelRow) => {
    const key = `${model.device_id}:${model.name}`;
    try {
      const { job_id } = await runtimeApi.testModel(model.name);
      setTests((t) => ({ ...t, [key]: { job_id, status: "waiting_for_worker", model: model.name, output: null, error: null, stage: null } }));
      for (let i = 0; i < 120 && alive.current; i += 1) {
        await new Promise((r) => setTimeout(r, 2000));
        const result = await runtimeApi.testResult(job_id);
        if (!alive.current) return;
        setTests((t) => ({ ...t, [key]: result }));
        if (result.status === "done" || result.status === "failed") return;
      }
    } catch (e) {
      setTests((t) => ({ ...t, [key]: { error: e instanceof Error ? e.message : "Test failed" } }));
    }
  }, []);

  const liveById = new Map((runtime?.devices ?? []).map((d) => [d.id, d]));
  const online = runtime
    ? runtime.devices.filter((d) => d.status === "online").length
    : 0;

  return (
    <div className="flex flex-col gap-6">
      {embedded ? (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="font-mono text-xs text-muted">
            {online} online · {devices.filter((d) => d.status === "paired").length} paired
          </span>
          <Button size="sm" onClick={() => setConnecting(true)}>Connect this computer</Button>
        </div>
      ) : (
        <WorkHeader
          eyebrow="System"
          title="Local AI workers"
          status={loading ? "idle" : online ? "done" : "needs"}
          actions={
            <>
              <span className="font-mono text-xs text-muted">
                {online} online · {devices.filter((d) => d.status === "paired").length} paired
              </span>
              <Button size="sm" onClick={() => setConnecting(true)}>Connect this computer</Button>
            </>
          }
        />
      )}
      {connecting && (
        <Card>
          <div className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-sm font-semibold">Connect this computer</h2>
              <Button variant="ghost" size="sm" onClick={() => setConnecting(false)}>Close</Button>
            </div>
            <ConnectFlow
              onChange={() => {
                void load();
                void loadRuntime();
              }}
            />
          </div>
        </Card>
      )}
      {runtimeError && !runtime && (
        <Notice>Live runtime status is unavailable ({runtimeError}). Devices below show pairing state only.</Notice>
      )}
      <PageState loading={loading} error={error} empty={!loading && devices.length === 0 && !connecting}
        emptyTitle="No local devices"
        emptyBody="Connect this computer to run inference, transcription and media jobs on your own hardware.">
        <Section title="Devices" count={devices.length}>
          <Card>
            <Table head={["Name", "Status", "Capabilities", "Last seen", "Fingerprint"]}>
              {devices.map((device) => (
                <Tr key={device.id}>
                  <Td>
                    <span className="font-medium">{device.name}</span>
                    <span className="block text-xs text-muted">
                      {device.status === "pending" ? "awaiting pairing" : `paired ${device.paired_at?.slice(0, 10) ?? ""}`}
                    </span>
                  </Td>
                  <Td>
                    {(() => {
                      const live = liveById.get(device.id);
                      const label = device.status === "paired" && live ? live.status : device.status;
                      return (
                        <>
                          <Badge tone={label === "online" ? "success" : label === "revoked" ? "danger" : "muted"}>
                            {label}
                          </Badge>
                          {live && live.status === "online" && (
                            <span className="mt-1 block text-xs text-muted">
                              {live.running_job
                                ? `running ${live.running_job.kind ?? "job"}${live.running_job.model ? ` · ${live.running_job.model}` : ""}`
                                : deviceTools(live)}
                              {live.memory?.total_gb != null && live.memory.used_gb != null
                                ? ` · memory ${live.memory.used_gb} / ${live.memory.total_gb} GB`
                                : ""}
                            </span>
                          )}
                        </>
                      );
                    })()}
                  </Td>
                  <Td>
                    <div className="flex flex-wrap gap-1">
                      {device.capabilities.map((c) => (
                        <Badge key={c} tone="muted">{c}</Badge>
                      ))}
                    </div>
                  </Td>
                  <Td>{device.last_seen_at?.slice(0, 16).replace("T", " ") ?? "never"}</Td>
                  <Td>
                    <span className="font-mono text-xs">{device.fingerprint ?? "—"}</span>
                  </Td>
                </Tr>
              ))}
            </Table>
          </Card>
        </Section>

        {runtime && runtime.models.length > 0 && (
          <Section title="Models and tools" count={runtime.models.length}>
            <Card>
              <Table head={["Name", "Used for", "State", "Last success", ""]}>
                {runtime.models.map((model) => {
                  const key = `${model.device_id}:${model.name}`;
                  const test = tests[key];
                  const pending = !!test && "status" in test
                    && test.status !== "done" && test.status !== "failed";
                  return (
                    <Tr key={key}>
                      <Td>
                        <span className="font-medium">{model.name}</span>
                        <span className="block text-xs text-muted">
                          {[model.device_name, model.size_gb != null ? `${model.size_gb} GB` : null, model.detail]
                            .filter(Boolean).join(" · ")}
                        </span>
                      </Td>
                      <Td>{model.purpose ?? "—"}</Td>
                      <Td>
                        <Badge tone={MODEL_TONE[model.state] ?? "muted"}>
                          {model.state.replace("_", " ").toLowerCase()}
                        </Badge>
                        {(model.running_task || model.last_error) && (
                          <span className="mt-1 block max-w-[22rem] truncate text-xs text-muted"
                            title={model.last_error ?? model.running_task ?? ""}>
                            {model.running_task ?? model.last_error}
                          </span>
                        )}
                      </Td>
                      <Td>{model.last_success_at ? when(model.last_success_at) : "—"}</Td>
                      <Td>
                        {model.runtime === "ollama" && TESTABLE.includes(model.state) && (
                          <Button variant="outline" size="sm" disabled={pending}
                            onClick={() => void runTest(model)}>
                            {pending ? "Testing…" : "Test model"}
                          </Button>
                        )}
                        {test && (
                          <span className="mt-1 block max-w-[16rem] truncate text-xs text-muted" role="status">
                            {"status" in test
                              ? test.status === "done"
                                ? `replied: ${test.output ?? ""}`
                                : test.status === "failed"
                                  ? `failed: ${test.error ?? "unknown error"}`
                                  : test.status === "running" ? (test.stage ?? "running") : "waiting for worker"
                              : test.error}
                          </span>
                        )}
                      </Td>
                    </Tr>
                  );
                })}
              </Table>
            </Card>
          </Section>
        )}

        <Section title="Local jobs" count={jobs.length}>
          {jobs.length === 0 ? (
            <Card>
              <EmptyState title="No local jobs yet"
                body="Local jobs appear here as WAITING_FOR_WORKER, then queued, running and completed." />
            </Card>
          ) : (
            <Card>
              <Table head={["Capability", "State", "Stage", "Updated"]}>
                {jobs.map((job) => {
                  const state = (job as Job & { capability?: string }).capability
                    ? (job.state === "queued" ? "WAITING_FOR_WORKER" : job.state)
                    : job.state;
                  return (
                    <Tr key={job.id}>
                      <Td>{(job as Job & { capability?: string }).capability}</Td>
                      <Td>
                        <StatusBadge
                          status={job.state === "failed" ? "failed" : job.state === "done" ? "done" : job.state === "running" ? "running" : "idle"}
                          label={STATE_LABEL[state] ?? state}
                        />
                      </Td>
                      <Td>{job.stage ?? "—"}</Td>
                      <Td>{job.updated_at?.slice(0, 16).replace("T", " ") ?? "—"}</Td>
                    </Tr>
                  );
                })}
              </Table>
            </Card>
          )}
        </Section>
      </PageState>
    </div>
  );
}
