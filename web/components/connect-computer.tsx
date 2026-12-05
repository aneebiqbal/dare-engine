"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { runtimeApi, type ConnectTicket, type MyDevice } from "@/lib/runtime-api";
import { Badge, Button, Card, Input, Notice, Skeleton } from "@/components/ui";
import { Section, WorkHeader } from "./work";

function ago(iso: string | null, now: number): string {
  if (!iso) return "never";
  const seconds = Math.max(0, Math.round((now - Date.parse(iso)) / 1000));
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  return `${Math.floor(seconds / 86400)} d ago`;
}

function modelsLabel(n: number): string {
  return n === 1 ? "1 model available" : `${n} models available`;
}

const CAPABILITY_LABEL: Record<string, string> = {
  TEXT_INFERENCE: "research and reasoning",
  CREATIVE_INFERENCE: "script writing",
  VISION_INFERENCE: "image understanding",
  TRANSCRIPTION: "transcription",
  MEDIA_ANALYSIS: "media analysis",
  VIDEO_RENDER: "video rendering",
};

function Command({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex items-start gap-3 rounded-sm bg-surface-2 px-3 py-3">
      <code className="min-w-0 flex-1 select-all whitespace-pre-wrap break-all font-mono text-xs">{text}</code>
      <Button
        size="sm"
        variant="outline"
        className="shrink-0"
        onClick={() => {
          void navigator.clipboard?.writeText(text).then(() => {
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          });
        }}
      >
        {copied ? "Copied" : "Copy"}
      </Button>
    </div>
  );
}

/**
 * The whole connect flow: one button, one command, then it watches for the
 * computer to come online by itself. Used on /settings/devices and inside the
 * admin page.
 */
export function ConnectFlow({ onChange }: { onChange?: () => void }) {
  const [name, setName] = useState("");
  const [ticket, setTicket] = useState<ConnectTicket | null>(null);
  const [device, setDevice] = useState<MyDevice | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const notify = useRef(onChange);
  notify.current = onChange;

  const online = device?.online === true;
  const paired = !!device && device.status !== "pending";
  const expired = !!ticket && !paired && Date.parse(ticket.expires_at) < now;

  // After a command has been issued, check every 3 seconds until the computer
  // is online. Nothing to do before that or after it connected.
  useEffect(() => {
    if (!ticket || online || expired) return;
    let alive = true;
    const check = async () => {
      try {
        const { items } = await runtimeApi.myDevices();
        if (!alive) return;
        const found = items.find((d) => d.id === ticket.device_id) ?? null;
        setDevice(found);
        setNow(Date.now());
        if (found && found.status !== "pending") notify.current?.();
      } catch {
        /* a failed poll is retried on the next tick */
      }
    };
    void check();
    const timer = setInterval(() => void check(), 3000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [ticket, online, expired]);

  const start = async () => {
    setBusy(true);
    try {
      const next = await runtimeApi.connectDevice(name.trim() || undefined);
      setDevice(null);
      setTicket(next);
      setNow(Date.now());
      setError(null);
      notify.current?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not prepare the connection");
    } finally {
      setBusy(false);
    }
  };

  if (ticket && online && device) {
    return (
      <div className="flex flex-col gap-3" role="status">
        <div className="flex flex-wrap items-center gap-3">
          <Badge tone="success">Connected</Badge>
          <span className="text-sm">
            <span className="font-medium">{device.name}</span> online, {modelsLabel(device.models_available)}
          </span>
        </div>
        {device.models_available === 0 && (
          <Notice tone="warn">
            This computer is connected but reported no local models yet. Install one with{" "}
            <code className="font-mono">ollama pull qwen2.5-coder:14b</code>; it appears here within a
            few seconds.
          </Notice>
        )}
        <div className="flex flex-wrap gap-2">
          <Link
            href="/channels"
            className="inline-flex items-center justify-center rounded-full bg-hi px-4 py-2 text-sm font-medium text-hi-ink hover:shadow-[4px_4px_0_0_var(--text)]"
          >
            Choose a channel to research
          </Link>
          <Button variant="ghost" size="sm" onClick={() => { setTicket(null); setDevice(null); }}>
            Connect another computer
          </Button>
        </div>
        <p className="text-xs text-muted">
          Keep that terminal window open: the computer stays connected while the command is running.
        </p>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted">
        Research and writing run on your own computer with Ollama. A web page cannot start software
        on your computer, so you run one command once (or open the Clipdesk desktop app). After that
        this page notices the computer by itself.
      </p>
      {!ticket || expired ? (
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex min-w-[14rem] flex-1 flex-col gap-1 text-xs text-muted">
            Name for this computer (optional)
            <Input value={name} maxLength={60} placeholder="My computer"
              onChange={(e) => setName(e.target.value)} />
          </label>
          <Button size="sm" disabled={busy} onClick={() => void start()}>
            {busy ? "Preparing…" : expired ? "Get a new command" : "Connect this computer"}
          </Button>
        </div>
      ) : (
        <>
          <ol className="flex list-decimal flex-col gap-1 pl-5 text-sm">
            <li>Open Terminal in the Clipdesk folder on the computer that has Ollama.</li>
            <li>Paste this command and press Enter. Leave the window open.</li>
          </ol>
          <Command text={ticket.command} />
          <div className="flex flex-wrap items-center gap-3 text-xs text-muted" role="status">
            <Badge tone={paired ? "accent" : "muted"}>{paired ? "Almost there" : "Waiting"}</Badge>
            <span>
              {paired
                ? "The computer answered. Waiting for it to report its models…"
                : "Waiting for the computer to answer. This page updates by itself."}
            </span>
          </div>
          <p className="text-xs text-muted">
            The command works once and for the next 10 minutes. It contains a one-time code, so do
            not share it.
          </p>
        </>
      )}
      {expired && <Notice tone="warn">That command expired before it was used. Get a new one.</Notice>}
      {error && <Notice tone="warn">{error}</Notice>}
    </div>
  );
}

function DeviceCard({
  d, now, onRevoke, onShare, pending,
}: {
  d: MyDevice;
  now: number;
  onRevoke: () => void;
  onShare: (shared: boolean) => void;
  pending: boolean;
}) {
  const [confirm, setConfirm] = useState(false);
  const can = d.capabilities.map((c) => CAPABILITY_LABEL[c] ?? c.toLowerCase().replaceAll("_", " "));
  return (
    <li className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-3">
        <Badge tone={d.online ? "success" : "muted"}>
          {d.online ? "Online" : d.status === "pending" ? "Waiting to connect" : "Offline"}
        </Badge>
        <span className="min-w-0 flex-1 truncate text-sm font-medium">{d.name}</span>
        <span className="text-xs text-muted">
          {d.status === "pending" ? "command not run yet" : `last heartbeat ${ago(d.last_seen_at, now)}`}
        </span>
      </div>
      {d.status !== "pending" && (
        <div className="flex flex-col gap-0.5 text-xs text-muted">
          <span>
            {d.online
              ? d.models.length > 0
                ? <>Models: <span className="font-mono text-text">{d.models.join(", ")}</span></>
                : "No local models reported yet"
              : "Models are shown while the computer is online"}
          </span>
          {can.length > 0 && <span>Can do: {can.join(", ")}</span>}
          {d.online && d.busy && <span className="text-text">Working on a task right now</span>}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
        {d.status !== "pending" && (
          <label className="flex items-center gap-2 text-xs">
            <input
              type="checkbox"
              checked={d.shared}
              disabled={pending}
              onChange={(e) => onShare(e.target.checked)}
            />
            <span>
              Let other people in this workspace use this computer for their work
              <span className="text-muted"> (off by default)</span>
            </span>
          </label>
        )}
        <span className="flex-1" />
        {confirm ? (
          <span className="flex items-center gap-2 text-xs">
            Disconnect {d.name}?
            <Button variant="danger" size="sm" disabled={pending} onClick={onRevoke}>Disconnect</Button>
            <Button variant="ghost" size="sm" onClick={() => setConfirm(false)}>Keep</Button>
          </span>
        ) : (
          <Button variant="ghost" size="sm" onClick={() => setConfirm(true)}>
            {d.status === "pending" ? "Cancel" : "Disconnect"}
          </Button>
        )}
      </div>
    </li>
  );
}

/** /settings/devices: connect a computer and manage the ones already connected. */
export function ConnectComputer() {
  const [devices, setDevices] = useState<MyDevice[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());

  const load = useCallback(async () => {
    try {
      const { items } = await runtimeApi.myDevices();
      setDevices(items);
      setNow(Date.now());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load your computers");
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = setInterval(() => {
      if (!document.hidden) void load();
    }, 10_000);
    return () => clearInterval(timer);
  }, [load]);

  const act = async (id: string, fn: () => Promise<unknown>) => {
    setPending(id);
    try {
      await fn();
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "That did not work");
    } finally {
      setPending(null);
      void load();
    }
  };

  const online = (devices ?? []).filter((d) => d.online).length;

  return (
    <div className="flex flex-col gap-6">
      <WorkHeader
        eyebrow="Settings"
        title="Your computers"
        status={devices === null ? "idle" : online ? "done" : "needs"}
        actions={
          <span className="font-mono text-xs text-muted">
            {devices === null ? "checking…" : online ? `${online} online` : "none online"}
          </span>
        }
      />
      <Section title="Connect a computer">
        <Card>
          <ConnectFlow onChange={() => void load()} />
        </Card>
      </Section>
      <Section title="Connected computers" count={devices?.length}>
        {error && <Notice tone="warn">{error}</Notice>}
        {devices === null ? (
          <Skeleton className="h-20" />
        ) : devices.length === 0 ? (
          <Card>
            <p className="text-sm text-muted">
              No computer is connected yet. Research cannot run until one is online.
            </p>
          </Card>
        ) : (
          <Card>
            <ul className="divide-y divide-border">
              {devices.map((d) => (
                <DeviceCard
                  key={d.id}
                  d={d}
                  now={now}
                  pending={pending === d.id}
                  onRevoke={() => void act(d.id, () => runtimeApi.revokeDevice(d.id))}
                  onShare={(shared) => void act(d.id, () => runtimeApi.shareDevice(d.id, shared))}
                />
              ))}
            </ul>
          </Card>
        )}
        <p className="text-xs text-muted">
          A computer is private to you unless you switch sharing on. Sharing lets other signed-in
          people in this workspace run their research on it; you can switch it off at any time.
        </p>
      </Section>
    </div>
  );
}
