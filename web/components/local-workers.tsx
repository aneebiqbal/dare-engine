"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Job } from "@/lib/api";
import {
  fillSteps, runtimeApi,
  type ModelTest, type PairingTicket, type RuntimeDeviceRow, type RuntimeModelRow,
  type RuntimeModelState, type RuntimePayload,
} from "@/lib/runtime-api";
import { Badge, Button, Card, EmptyState, Input, Notice, PageState, Table, Td, Tr } from "@/components/ui";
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
};

const MODEL_TONE: Record<RuntimeModelState, "muted" | "accent" | "success" | "danger" | "needs"> = {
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

const TESTABLE: RuntimeModelState[] = ["AVAILABLE", "IDLE", "INSTALLED", "FAILED"];

function when(iso: string | null | undefined): string {
  return iso ? iso.slice(0, 16).replace("T", " ") : "never";
}

function CommandLine({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex items-start gap-2 rounded-sm bg-surface-2 px-3 py-2">
      <code className="min-w-0 flex-1 whitespace-pre-wrap break-all font-mono text-xs">{text}</code>
      <button
        type="button"
        className="shrink-0 font-mono text-[10px] uppercase tracking-[0.14em] text-muted hover:text-text"
        onClick={() => {
          void navigator.clipboard?.writeText(text.split("   #")[0]).then(() => {
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          });
        }}
      >
        {copied ? "copied" : "copy"}
      </button>
    </div>
  );
}

/** Pairing code, the real commands, and a live wait for the first heartbeat. */
function ConnectPanel({
  runtime, ticket, onTicket, onClose,
}: {
  runtime: RuntimePayload | null;
  ticket: PairingTicket | null;
  onTicket: (ticket: PairingTicket) => void;
  onClose: () => void;
}) {
  const [name, setName] = useState("This computer");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const device = ticket ? runtime?.devices.find((d) => d.id === ticket.device_id) : undefined;
  const connected = device?.status === "online";
  const paired = connected || (device && device.status !== "pending");
  const expired = ticket && !paired ? Date.parse(ticket.expires_at) < Date.now() : false;
  const steps = fillSteps(runtime?.setup.steps ?? [], ticket);

  const create = async () => {
    setBusy(true);
    try {
      onTicket(await runtimeApi.createDevice(name.trim() || "This computer"));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not create a pairing code");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-sm font-semibold">Connect this computer</h2>
          <Button variant="ghost" size="sm" onClick={onClose}>Close</Button>
        </div>
        {!ticket ? (
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex min-w-[14rem] flex-1 flex-col gap-1 text-xs text-muted">
              Device name
              <Input value={name} maxLength={60} onChange={(e) => setName(e.target.value)} />
            </label>
            <Button size="sm" disabled={busy} onClick={() => void create()}>
              {busy ? "Creating…" : "Get pairing code"}
            </Button>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-xs">
            <span className="text-muted">
              Pairing code{" "}
              <span className="ml-1 font-mono text-base font-semibold tracking-[0.2em] text-text">
                {ticket.pairing_code}
              </span>
            </span>
            <span className="text-muted">
              Device <span className="font-mono text-text">{ticket.device_id}</span>
            </span>
            <span className="text-muted">
              {paired ? "code used" : expired ? "code expired — get a new one" : `valid until ${when(ticket.expires_at).slice(11)} UTC`}
            </span>
          </div>
        )}
        {error && <Notice tone="warn">{error}</Notice>}
        {steps.length > 0 && (
          <ol className="flex flex-col gap-2">
            {steps.map((step, i) => (
              <li key={i} className="flex items-start gap-3">
                <span className="mt-2 w-4 shrink-0 font-mono text-[10px] text-muted">{i + 1}</span>
                <div className="min-w-0 flex-1"><CommandLine text={step} /></div>
              </li>
            ))}
          </ol>
        )}
        <p className="text-xs text-muted">
          Run these in the Clipdesk folder on the computer that has Ollama. The worker only makes
          outbound calls; its token stays in the system keychain.
        </p>
        {ticket && (
          <div className="flex items-center gap-3 text-xs" role="status">
            <StatusBadge
              status={connected ? "done" : paired ? "running" : "idle"}
              label={connected ? "connected" : paired ? "paired" : "waiting"}
            />
            <span className="text-muted">
              {connected
                ? `Heartbeat received ${when(device?.last_seen_at)} UTC. This computer is online.`
                : paired
                  ? "Paired. Waiting for the first heartbeat — run the last command."
                  : "Waiting for this computer to pair. Checking every 3 seconds."}
            </span>
          </div>
        )}
      </div>
    </Card>
  );
}

function deviceTools(device: RuntimeDeviceRow): string {
  const parts = (["ollama", "mlx", "ffmpeg"] as const)
    .filter((k) => device.tools[k] !== null)
    .map((k) => `${k} ${device.tools[k] ? "up" : "down"}`);
  return parts.length ? parts.join(" · ") : "no runtime report";
}

export function LocalWorkers() {
  const [runtime, setRuntime] = useState<RuntimePayload | null>(null);
  const [runtimeError, setRuntimeError] = useState<string | null>(null);
  const [connecting, setConnecting] = useState(false);
  const [ticket, setTicket] = useState<PairingTicket | null>(null);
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

  // While a pairing is in progress poll fast until the device heartbeats.
  const pairedOnline = ticket
    ? runtime?.devices.find((d) => d.id === ticket.device_id)?.status === "online"
    : false;
  const fast = connecting && !!ticket && !pairedOnline;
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
      {connecting && (
        <ConnectPanel
          runtime={runtime}
          ticket={ticket}
          onTicket={(t) => {
            setTicket(t);
            void load();
            void loadRuntime();
          }}
          onClose={() => setConnecting(false)}
        />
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
