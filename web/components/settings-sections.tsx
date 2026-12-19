"use client";

/**
 * Mission 032.2: Settings organised by what a creator is doing, not by where
 * each row lives in the database.
 *
 * Intelligence and Performance are creator-first: the provider state, the real
 * device, a connection test and the resource policy, in plain language. Source
 * adapters, quotas and integration internals stay under Advanced in the hub.
 */
import { useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { api, type Me } from "@/lib/api";
import {
  runtimeApi,
  type ModelTest,
  type MyDevice,
  type RuntimeModelRow,
} from "@/lib/runtime-api";
import { errorMessage } from "@/lib/research-api";
import { Badge, Button, Card, Notice, Skeleton, Status } from "./ui";
import { Section } from "./work";

type SystemStatus = Awaited<ReturnType<typeof api.systemStatus>>;

const CAPABILITY_LABEL: Record<string, string> = {
  TEXT_INFERENCE: "research and reasoning",
  CREATIVE_INFERENCE: "script writing",
  VISION_INFERENCE: "image understanding",
  TRANSCRIPTION: "transcription",
  MEDIA_ANALYSIS: "media analysis",
  VIDEO_RENDER: "video rendering",
};

const PERFORMANCE_MODES: { id: string; label: string; hint: string }[] = [
  { id: "battery_saver", label: "Battery saver", hint: "The least work. Best on battery." },
  { id: "balanced", label: "Balanced", hint: "Light background work when the machine is idle." },
  { id: "performance", label: "Performance", hint: "More work, faster, inside the machine's limits." },
  { id: "hybrid", label: "Hybrid", hint: "Background research now, heavy work when you ask." },
  { id: "manual", label: "Manual", hint: "Nothing starts unless you start it." },
];

function providerState(status: SystemStatus | null): {
  label: string; tone: "success" | "warn" | "muted"; detail: string;
} {
  const mode = status?.execution_mode;
  const inference = status?.inference;
  if (mode === "AUTHORIZED_CLOUD_PROVIDER") {
    return { label: "Optional remote intelligence available", tone: "success",
             detail: "An authorized provider is configured. Your footage is never uploaded without you asking." };
  }
  if (inference?.ready) {
    return { label: "Local intelligence ready", tone: "success",
             detail: inference.reason || "A paired computer is online." };
  }
  if (mode === "REMOTE_WORKER" && status?.connected_device?.status === "offline") {
    return { label: "Waiting for computer resources", tone: "warn",
             detail: inference?.reason || "Your paired computer is offline." };
  }
  if (mode === "LOCAL_DIRECT") {
    return { label: "Local intelligence not configured", tone: "warn",
             detail: inference?.reason || "No model endpoint is set." };
  }
  return { label: "Local intelligence not configured", tone: "muted",
           detail: inference?.reason || "No inference mode is configured." };
}

function DeviceRows({ devices }: { devices: MyDevice[] }) {
  if (devices.length === 0) {
    return <p className="text-sm text-muted">No computer is paired yet.</p>;
  }
  return (
    <ul className="flex flex-col">
      {devices.map((d) => (
        <li key={d.id} className="flex flex-wrap items-start justify-between gap-3 border-b border-border py-3 last:border-0">
          <div className="min-w-0">
            <span className="text-sm font-medium">{d.name}</span>
            <p className="mt-0.5 text-xs text-muted">
              {d.online ? "Online" : "Offline"}
              {d.models_available ? ` · ${d.models_available} local model${d.models_available === 1 ? "" : "s"}` : ""}
              {d.busy ? " · working now" : ""}
            </p>
            {d.capabilities.length ? (
              <p className="mt-1 text-xs text-muted">
                {d.capabilities.map((c) => CAPABILITY_LABEL[c] ?? c.toLowerCase()).join(" · ")}
              </p>
            ) : null}
          </div>
          <Status kind={d.online ? "done" : "planned"}>{d.online ? "Online" : "Offline"}</Status>
        </li>
      ))}
    </ul>
  );
}

function Intelligence({ user }: { user: Me }) {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [devices, setDevices] = useState<MyDevice[] | null>(null);
  const [models, setModels] = useState<RuntimeModelRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [model, setModel] = useState("");
  const [test, setTest] = useState<ModelTest | null>(null);
  const [testing, setTesting] = useState(false);
  const [testError, setTestError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.systemStatus(), runtimeApi.myDevices(), runtimeApi.status()])
      .then(([s, d, r]) => {
        setStatus(s);
        setDevices(d.items ?? []);
        const usable = (r.models ?? []).filter((m) =>
          ["AVAILABLE", "INSTALLED", "LOADED_IDLE", "IDLE", "RUNNING"].includes(m.state));
        setModels(usable);
        setModel((prev) => prev || usable.find((m) => m.purpose === "text reasoning")?.name
          || usable[0]?.name || "");
      })
      .catch((e) => setError(errorMessage(e, "Could not load intelligence status")));
  }, []);

  async function runTest() {
    if (!model) return;
    setTesting(true);
    setTest(null);
    setTestError(null);
    try {
      const started = await runtimeApi.testModel(model);
      const deadline = Date.now() + 120_000;
      let delay = 1200;
      while (Date.now() < deadline) {
        await new Promise((r) => setTimeout(r, delay));
        const next = await runtimeApi.testResult(started.job_id);
        setTest(next);
        if (next.status === "done" || next.status === "failed") break;
        delay = Math.min(delay * 1.4, 6000);
      }
    } catch (e) {
      setTestError(errorMessage(e, "Could not test that model"));
    } finally {
      setTesting(false);
    }
  }

  const state = providerState(status);

  return (
    <Section title="Intelligence">
      {error ? <Notice tone="warn">{error}</Notice> : null}
      <div className="grid items-start gap-4 lg:grid-cols-[2fr_1fr]">
        <Card>
          <div className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center gap-3">
              <Status kind={state.tone === "success" ? "done" : state.tone === "warn" ? "queued" : "muted"}>
                {state.label}
              </Status>
              <Badge tone="muted">Basic editing available without AI</Badge>
            </div>
            <p className="text-sm text-muted">{state.detail}</p>
            {status?.inference?.action ? (
              <p className="text-sm text-muted">{status.inference.action}</p>
            ) : null}
            <p className="text-xs text-muted">
              Footage is processed on your own computer. A remote provider is optional, never
              required, and nothing is uploaded unless you explicitly authorize it.
            </p>
            {devices === null ? <Skeleton className="h-20" /> : <DeviceRows devices={devices} />}
            <div className="flex flex-wrap gap-2">
              <Link href="/settings/devices"><Button variant="outline" size="sm">Pair a computer</Button></Link>
              {user.role === "admin" ? (
                <Link href="/admin/models"><Button variant="ghost" size="sm">Local AI models</Button></Link>
              ) : null}
            </div>
          </div>
        </Card>

        <Card>
          <div className="flex flex-col gap-3">
            <h3 className="app-h3">Test a connection</h3>
            <p className="text-xs text-muted">
              Runs one small real prompt on your computer. It creates nothing and uploads nothing.
            </p>
            <label className="flex flex-col gap-1.5 text-xs text-muted">
              Model
              <select
                className="min-h-[44px] rounded-[var(--radius)] border border-border bg-surface-2 px-3 text-sm text-text"
                value={model}
                onChange={(e) => setModel(e.target.value)}
                disabled={testing || models.length === 0}
              >
                {models.map((m) => <option key={m.name} value={m.name}>{m.name}</option>)}
              </select>
            </label>
            <Button variant="primary" size="sm" onClick={runTest} disabled={testing || !model}>
              {testing ? "Testing…" : "Run the test"}
            </Button>
            {testError ? <p className="text-xs text-danger">{testError}</p> : null}
            {test ? (
              <div className="flex flex-col gap-1 border-t border-border pt-3">
                <Status kind={test.status === "done" ? "done" : test.status === "failed" ? "failed" : "running"}>
                  {test.status === "done" ? "Answered" : test.status === "failed" ? "Failed" : "Waiting for the worker"}
                </Status>
                {test.output ? <p className="text-xs text-muted">{test.output.slice(0, 240)}</p> : null}
                {test.error ? <p className="text-xs text-danger">{test.error}</p> : null}
                <p className="text-xs text-muted">Model: {test.model ?? model}</p>
              </div>
            ) : null}
          </div>
        </Card>
      </div>
    </Section>
  );
}

function Recording() {
  return (
    <Section title="Recording">
      <div className="grid items-start gap-4 lg:grid-cols-[2fr_1fr]">
        <Card>
          <div className="flex flex-col gap-3">
            <h3 className="app-h3">Where recording happens</h3>
            <p className="text-sm text-muted">
              Record or import from <Link className="text-accent underline" href="/create">Create</Link>.
              A take is saved to that idea and kept if you retake, so an interrupted session survives a refresh.
            </p>
            <p className="text-sm text-muted">
              Editing an imported video needs no Screen Recording permission. Pair a computer for
              transcription and scripts under <Link className="text-accent underline" href="/settings/devices">Your computers</Link>.
            </p>
          </div>
        </Card>
        <Card>
          <div className="flex flex-col gap-2">
            <h3 className="app-h3">Good to know</h3>
            <ul className="flex flex-col gap-1.5 text-xs text-muted">
              <li>· Marks you press during a take are real timestamps in that recording.</li>
              <li>· A silent take is reported as silent, never as a failure.</li>
              <li>· Import accepts MP4, WebM, MOV, MKV, M4A and WAV.</li>
            </ul>
          </div>
        </Card>
      </div>
    </Section>
  );
}

function Performance() {
  const [status, setStatus] = useState<Awaited<ReturnType<typeof api.goldenTime>> | null>(null);
  const [mode, setMode] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.goldenTime()
      .then((s) => { setStatus(s); setMode(s.mode); })
      .catch((e) => setError(errorMessage(e, "Could not load performance settings")));
  }, []);

  async function save(next: string) {
    setMode(next);
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      await api.setGoldenTimeMode(next);
      setNotice("Performance mode saved.");
    } catch (e) {
      setError(errorMessage(e, "Only an administrator can change the performance mode"));
    } finally {
      setBusy(false);
    }
  }

  const active = PERFORMANCE_MODES.find((m) => m.id === mode);

  return (
    <Section title="Performance">
      {error ? <Notice tone="warn">{error}</Notice> : null}
      {notice ? <Notice>{notice}</Notice> : null}
      {status === null ? <Skeleton className="h-24" /> : (
        <div className="grid items-start gap-4 lg:grid-cols-[2fr_1fr]">
          <Card>
            <div className="flex flex-col gap-3">
              <h3 className="app-h3">How hard the machine works</h3>
              <div className="grid gap-2 sm:grid-cols-2">
                {PERFORMANCE_MODES.map((m) => (
                  <label key={m.id} className="flex cursor-pointer flex-col gap-1 rounded-[var(--radius)] border border-border bg-surface-2 px-3 py-2.5">
                    <span className="flex items-center gap-2 text-sm font-medium">
                      <input
                        type="radio"
                        name="performance-mode"
                        className="h-4 w-4 accent-[var(--accent)]"
                        checked={mode === m.id}
                        disabled={busy}
                        onChange={() => void save(m.id)}
                      />
                      {m.label}
                    </span>
                    <span className="text-xs text-muted">{m.hint}</span>
                  </label>
                ))}
              </div>
              <div className="flex flex-wrap gap-4 border-t border-border pt-3 text-xs text-muted">
                <span>Free memory: {status.resources.available_gb ?? "—"} GB</span>
                <span>Load: {status.resources.load ?? "—"}</span>
                <span>Power: {status.resources.power === "ac" ? "AC" : status.resources.power === "battery" ? "Battery" : "—"}</span>
                {status.last_defer ? <span>Last deferral: {status.last_defer.reason}</span> : null}
              </div>
            </div>
          </Card>
          <Card>
            <div className="flex flex-col gap-2">
              <h3 className="app-h3">Why work waits</h3>
              <p className="text-xs text-muted">
                The machine protects itself. When memory is tight it defers heavy work and resumes
                it later; nothing is forced past a safe limit.
              </p>
              <p className="text-xs text-muted">
                Current mode: {active?.label ?? status.mode}. Queued jobs resume by themselves.
              </p>
            </div>
          </Card>
        </div>
      )}
    </Section>
  );
}

function DailyDiscovery() {
  return (
    <Section title="Daily discovery">
      <Card>
        <div className="flex flex-col gap-3">
          <h3 className="app-h3">What you see each day</h3>
          <p className="text-sm text-muted">
            Discover shows a small set of ideas chosen for your channel, with the evidence behind each.
            It runs on a schedule and can also run when you ask.
          </p>
          <div className="flex flex-wrap gap-2">
            <Link href="/"><Button variant="outline" size="sm">Open Discover</Button></Link>
          </div>
          <p className="text-xs text-muted">
            Source adapters, quotas and integration internals are under Advanced, so they never get
            in the way of making something.
          </p>
        </div>
      </Card>
    </Section>
  );
}

export function SettingsSections({ user }: { user: Me }) {
  return (
    <>
      <Intelligence user={user} />
      <Recording />
      <Performance />
      <DailyDiscovery />
    </>
  );
}
