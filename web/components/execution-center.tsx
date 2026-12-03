"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { HardwareMonitor } from "./hardware-monitor";
import { RunControls } from "./run-controls";
import { Badge, useToast } from "./ui";
import { LiveDot } from "./work";

/**
 * Execution Center: every research workflow (parent) with its child tasks —
 * the server's research job and each model call it sent to your computer.
 *
 * Data: SSE `GET /me/execution/stream` (events `snapshot`, `execution`,
 * `narration`; the browser resends Last-Event-ID on reconnect and the server
 * replays what was missed). After repeated stream failures it falls back to
 * polling `GET /me/execution` every 3 s. Entries never vanish when a child
 * finishes or changes stage: finished children stay listed, finished parents
 * stay under "Recent" for the history window, and each model call's generated
 * text is stored server-side, so a refresh shows it again.
 *
 * Props:
 *  - `historyMinutes?` how long finished workflows stay listed (default 180).
 *  - `showHardware?`   also render <HardwareMonitor /> above the list.
 *  - `compact?`        denser layout for a side panel.
 */

type Child = {
  id: string;
  parent_id: string | null;
  type: "model_call" | "research_job";
  agent: string;
  skill: string;
  task?: string | null;
  model: string | null;
  model_confirmed: boolean;
  device: string | null;
  state: string;
  stage: string | null;
  created_at: string | null;
  finished_at: string | null;
  elapsed_seconds: number | null;
  remaining_seconds: number | null;
  queue_ahead: number | null;
  attempts: number;
  load_ms: number | null;
  wall_ms: number | null;
  tokens: number | null;
  tokens_per_second: number | null;
  chars: number;
  error: string | null;
  controls: { cancel: boolean };
};

type Workflow = {
  id: string;
  label: string;
  topic: string | null;
  channel_id: string | null;
  channel_name: string | null;
  status: string;
  display_status: string;
  stage: string | null;
  stage_label: string | null;
  detail: string | null;
  error: string | null;
  created_at: string | null;
  finished_at: string | null;
  elapsed_seconds: number | null;
  budget_seconds: number | null;
  remaining_seconds: number | null;
  queue_ahead: number | null;
  provider_calls: number | null;
  provider_calls_ok: number | null;
  artifacts: { ideas: number; scripts: number | null; evidence: number | null; model_calls_done: number; model_calls_failed: number };
  pause_requested: boolean;
  cancel_requested: boolean;
  controls: { pause: boolean; resume: boolean; cancel: boolean; retry: boolean; guide: boolean };
  current_child_id: string | null;
  children: Child[];
};

type Snapshot = {
  now: string;
  history_minutes: number;
  workflows: Workflow[];
  unlinked: Child[];
  summary: { active: number; running: number; waiting_for_device: number; paused: number; model_calls_running: number };
};

type TimelineEvent = { id: string; run_id?: string; event_type: string; message: string; severity: string; created_at: string | null; stage: string | null };
type Narration = { job_id: string; run_id: string | null; state: string; phase: string; text: string; chars: number; tokens_per_second: number | null };

const LIVE = new Set(["running", "waiting", "paused"]);
const STATUS: Record<string, { label: string; tone: "accent" | "muted" | "needs" | "success" | "danger" }> = {
  running: { label: "Running", tone: "accent" },
  waiting_for_device: { label: "Waiting for your computer", tone: "needs" },
  paused: { label: "Paused", tone: "muted" },
  done: { label: "Done", tone: "success" },
  partially_completed: { label: "Partly done", tone: "success" },
  budget_exhausted: { label: "Time budget used", tone: "needs" },
  failed: { label: "Failed", tone: "danger" },
  interrupted: { label: "Interrupted", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "muted" },
  queued: { label: "Queued", tone: "muted" },
};
const POLL_MS = 3000;
const EVENTS_KEPT = 300;

function dur(s: number | null | undefined): string | null {
  if (s == null || !isFinite(s)) return null;
  const v = Math.max(0, Math.round(s));
  if (v < 60) return `${v}s`;
  if (v < 3600) return `${Math.floor(v / 60)}m ${String(v % 60).padStart(2, "0")}s`;
  return `${Math.floor(v / 3600)}h ${Math.floor((v % 3600) / 60)}m`;
}

function csrf(): string {
  const m = typeof document !== "undefined" ? document.cookie.match(/(?:^|; )clipdesk_csrf=([^;]+)/) : null;
  return m ? decodeURIComponent(m[1]) : "";
}

/** Snapshot plus the seconds elapsed since it was taken, for live counters. */
function useTicker(active: boolean): number {
  const [t, setT] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const id = setInterval(() => setT(Date.now()), 1000);
    return () => clearInterval(id);
  }, [active]);
  return t;
}

function useExecution(historyMinutes: number) {
  const [snap, setSnap] = useState<Snapshot | null>(null);
  const [receivedAt, setReceivedAt] = useState(0);
  const [events, setEvents] = useState<TimelineEvent[]>([]);
  const [texts, setTexts] = useState<Record<string, Narration>>({});
  const [mode, setMode] = useState<"connecting" | "stream" | "poll">("connecting");
  const [error, setError] = useState<string | null>(null);
  const cursor = useRef<string | null>(null);
  const seen = useRef(new Set<string>());
  const snapRef = useRef<Snapshot | null>(null);
  const modeRef = useRef<"connecting" | "stream" | "poll">("connecting");

  const addEvents = useCallback((items: TimelineEvent[]) => {
    const fresh = items.filter((e) => !seen.current.has(e.id));
    if (!fresh.length) return;
    fresh.forEach((e) => seen.current.add(e.id));
    setEvents((prev) => [...prev, ...fresh].slice(-EVENTS_KEPT));
  }, []);

  const addText = useCallback((n: Narration) => {
    // Never replace stored words with an empty read (a reconnect mid-call).
    setTexts((prev) => (n.text || !prev[n.job_id] ? { ...prev, [n.job_id]: n } : prev));
  }, []);

  const applySnap = useCallback((s: Snapshot) => {
    snapRef.current = s;
    setSnap(s);
    setReceivedAt(Date.now());
    setError(null);
  }, []);

  const refresh = useRef<() => void>(() => {});

  useEffect(() => {
    let stopped = false;
    let es: EventSource | null = null;
    let pollTimer: ReturnType<typeof setTimeout> | undefined;
    let failures = 0;
    let gotMessage = false;

    const poll = async () => {
      if (stopped) return;
      try {
        const qs = new URLSearchParams({ history: String(historyMinutes) });
        if (cursor.current) qs.set("after", cursor.current);
        const want = new Set<string>();
        const cur = snapRef.current;
        cur?.workflows.forEach((w) =>
          w.children.forEach((c) => {
            if (c.type === "model_call" && (c.state === "running" || (LIVE.has(w.status) && c.chars))) want.add(c.id);
          }),
        );
        cur?.unlinked.forEach((c) => {
          if (c.state === "running") want.add(c.id);
        });
        if (want.size) qs.set("narration_for", [...want].slice(0, 20).join(","));
        const res = await fetch(`/api/me/execution?${qs}`, { cache: "no-store" });
        if (!res.ok) throw new Error(res.status === 404 ? "not available on this server" : `HTTP ${res.status}`);
        const body = (await res.json()) as Snapshot & { events: TimelineEvent[]; cursor: string | null; narration: Narration[] };
        if (stopped) return;
        applySnap(body);
        addEvents(body.events);
        body.narration.forEach(addText);
        cursor.current = body.cursor ?? cursor.current;
      } catch (e) {
        if (!stopped) setError(e instanceof Error ? e.message : "request failed");
      }
      if (!stopped) pollTimer = setTimeout(poll, document.hidden ? POLL_MS * 4 : POLL_MS);
    };

    const startPolling = () => {
      es?.close();
      es = null;
      modeRef.current = "poll";
      setMode("poll");
      clearTimeout(pollTimer);
      void poll();
    };

    const connect = () => {
      if (typeof EventSource === "undefined") return startPolling();
      es = new EventSource(`/api/me/execution/stream?history=${historyMinutes}`);
      es.addEventListener("snapshot", (ev) => {
        gotMessage = true;
        failures = 0;
        modeRef.current = "stream";
        setMode("stream");
        applySnap(JSON.parse((ev as MessageEvent).data) as Snapshot);
      });
      es.addEventListener("execution", (ev) => {
        const m = ev as MessageEvent;
        if (m.lastEventId) cursor.current = m.lastEventId;
        addEvents([JSON.parse(m.data) as TimelineEvent]);
      });
      es.addEventListener("narration", (ev) => addText(JSON.parse((ev as MessageEvent).data) as Narration));
      es.onerror = () => {
        failures += 1;
        // The browser reconnects by itself with Last-Event-ID. A proxy that
        // never delivers a single event (buffering) is not a stream: poll.
        if (failures >= 3 && !gotMessage) startPolling();
        else if (failures >= 6) startPolling();
      };
    };

    refresh.current = () => {
      if (es && modeRef.current !== "poll") return; // the stream sends the change within ~2 s
      clearTimeout(pollTimer);
      void poll();
    };
    connect();
    return () => {
      stopped = true;
      es?.close();
      clearTimeout(pollTimer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [historyMinutes, addEvents, addText, applySnap]);

  return { snap, receivedAt, events, texts, mode, error, refresh: () => refresh.current() };
}

function Facts({ items }: { items: (string | null | false | undefined)[] }) {
  const list = items.filter(Boolean) as string[];
  return list.length ? <p className="break-words text-xs leading-relaxed text-muted">{list.join(" · ")}</p> : null;
}

function NarrationBox({ n: pushed, child, compact }: { n: Narration | undefined; child: Child; compact: boolean }) {
  const box = useRef<HTMLPreElement | null>(null);
  // Finished calls are not pushed by the stream: read the stored text once.
  const [own, setOwn] = useState<Narration | null>(null);
  const n = pushed?.text ? pushed : own ?? pushed;
  useEffect(() => {
    if (pushed?.text || own || !child.chars || child.state === "running") return;
    let gone = false;
    fetch(`/api/me/execution/jobs/${encodeURIComponent(child.id)}/narration`, { cache: "no-store" })
      .then((r) => (r.ok ? (r.json() as Promise<Narration>) : null))
      .then((body) => {
        if (!gone && body) setOwn(body);
      })
      .catch(() => {});
    return () => {
      gone = true;
    };
  }, [child.id, child.chars, child.state, pushed?.text, own]);
  useEffect(() => {
    const el = box.current;
    if (el && child.state === "running") el.scrollTop = el.scrollHeight;
  }, [n?.text, child.state]);
  if (!n?.text) {
    return (
      <p className="text-xs text-muted">
        {child.state === "queued"
          ? "Not started yet — the text appears here as soon as your computer starts writing."
          : child.state === "running"
            ? "No words yet — the model is starting."
            : child.chars
              ? "Loading the stored text…"
              : "This call produced no text."}
      </p>
    );
  }
  return (
    <pre
      ref={box}
      className={`overflow-auto whitespace-pre-wrap break-words rounded-md bg-surface-2 p-3 font-mono text-[11.5px] leading-relaxed text-text ${compact ? "max-h-40" : "max-h-72"}`}
      aria-live={child.state === "running" ? "polite" : undefined}
    >
      {n.text}
      {child.state === "running" ? <span className="ml-0.5 inline-block h-3 w-1.5 animate-pulse bg-accent align-middle" aria-hidden /> : null}
    </pre>
  );
}

function ChildRow({
  c,
  n,
  open,
  onToggle,
  age,
  parent,
  onChanged,
  compact,
}: {
  c: Child;
  n: Narration | undefined;
  open: boolean;
  onToggle: () => void;
  age: number;
  parent: Workflow | null;
  onChanged: () => void;
  compact: boolean;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const live = c.state === "running" || c.state === "queued";
  const elapsed = c.elapsed_seconds != null ? c.elapsed_seconds + (live ? age : 0) : null;
  const remaining = c.remaining_seconds != null ? c.remaining_seconds - age : null;
  const tone = c.state === "failed" ? "danger" : c.state === "done" ? "success" : c.state === "running" ? "accent" : "muted";
  async function cancel() {
    setBusy(true);
    try {
      const res = await fetch(`/api/dashboard/jobs/${encodeURIComponent(c.id)}/cancel`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf() },
        body: "{}",
      });
      const body = (await res.json().catch(() => ({}))) as { ok?: boolean; status?: string };
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      toast(body.ok === false ? `Nothing to stop — it is ${body.status ?? "finished"}` : "Model call cancelled");
      onChanged();
    } catch (e) {
      toast(`Could not cancel: ${e instanceof Error ? e.message : "request failed"}`, "danger");
    } finally {
      setBusy(false);
    }
  }
  return (
    <li className="flex flex-col gap-1 border-l border-border py-1.5 pl-3">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs">
        <LiveDot tone={tone} label={c.state} />
        <span className="font-medium text-text">{c.agent}</span>
        <span className="text-muted">· {c.skill}</span>
        <span className={`ml-auto font-mono text-[11px] tabular-nums ${c.state === "failed" ? "text-danger" : "text-muted"}`}>
          {c.stage}
          {elapsed != null ? ` · ${dur(elapsed)}` : ""}
        </span>
      </div>
      <Facts
        items={[
          c.model ? `${c.model}${c.model_confirmed ? "" : " (requested)"}` : null,
          c.device ? `on ${c.device}` : c.type === "model_call" && c.state === "queued" ? "not claimed yet" : null,
          c.queue_ahead != null && c.state === "queued" ? (c.queue_ahead ? `${c.queue_ahead} ahead in the queue` : "next in the queue") : null,
          remaining != null && live ? `${dur(remaining)} left of its deadline` : null,
          c.load_ms != null && c.load_ms >= 1000 ? `model load ${dur(c.load_ms / 1000)}` : null,
          c.tokens ? `${c.tokens} tokens` : null,
          c.tokens_per_second ? `${c.tokens_per_second} tok/s` : null,
          c.attempts > 1 ? `attempt ${c.attempts}` : null,
        ]}
      />
      {c.error ? <p className="break-words text-xs text-danger">{c.error}</p> : null}
      <div className="flex flex-wrap items-center gap-2">
        {c.type === "model_call" ? (
          <button type="button" className="text-[11px] font-medium text-accent hover:underline" aria-expanded={open} onClick={onToggle}>
            {open ? "Hide output" : c.state === "running" ? "Watch the AI write" : "Show output"}
          </button>
        ) : null}
        {c.controls.cancel ? (
          <button type="button" className="text-[11px] text-muted hover:text-danger disabled:opacity-40" disabled={busy} onClick={() => void cancel()}>
            {busy ? "Cancelling…" : "Cancel this call"}
          </button>
        ) : null}
        {parent && c.state === "failed" && parent.controls.retry ? (
          <span className="text-[11px] text-muted">Retry the run below to repeat this step from its checkpoint.</span>
        ) : null}
      </div>
      {open ? <NarrationBox n={n} child={c} compact={compact} /> : null}
    </li>
  );
}

function WorkflowCard({
  w,
  age,
  texts,
  events,
  onChanged,
  compact,
}: {
  w: Workflow;
  age: number;
  texts: Record<string, Narration>;
  events: TimelineEvent[];
  onChanged: () => void;
  compact: boolean;
}) {
  const live = LIVE.has(w.status);
  // Which child outputs are open. The current call opens by itself and stays
  // open when it finishes; a closed one stays closed.
  const [openIds, setOpenIds] = useState<Record<string, boolean>>({});
  const [showAll, setShowAll] = useState(false);
  const [showTimeline, setShowTimeline] = useState(false);
  const status = STATUS[w.display_status] ?? STATUS[w.status] ?? { label: w.status.replace(/_/g, " "), tone: "muted" as const };
  const elapsed = w.elapsed_seconds != null ? w.elapsed_seconds + (live ? age : 0) : null;
  const remaining = w.remaining_seconds != null && w.status === "running" ? w.remaining_seconds - age : w.remaining_seconds;
  const lastWithText = [...w.children].reverse().find((c) => c.type === "model_call" && (c.chars || texts[c.id]?.text));
  const focus = w.current_child_id ?? (live ? lastWithText?.id : null) ?? null;
  const isOpen = (c: Child) => openIds[c.id] ?? (c.id === focus);
  const kids = showAll || w.children.length <= 6 ? w.children : [...w.children.slice(0, 1), ...w.children.slice(-5)];
  const myEvents = events.filter((e) => e.run_id === w.id).slice(-8);
  return (
    <li className="flex flex-col gap-2 rounded-md bg-surface px-3 py-3 ring-surface">
      <div className="flex flex-wrap items-start gap-2">
        <span className="mt-1.5">
          <LiveDot tone={w.display_status === "running" ? "accent" : status.tone === "danger" ? "danger" : "muted"} label={status.label} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium text-text">{w.label}</p>
          {w.channel_name ? <p className="truncate text-xs text-muted">{w.channel_name}</p> : null}
        </div>
        <Badge tone={status.tone}>{status.label}</Badge>
        {elapsed != null ? <span className="font-mono text-[11px] tabular-nums text-muted" title="Elapsed">{dur(elapsed)}</span> : null}
      </div>
      <Facts
        items={[
          live ? (w.stage_label ?? w.stage) : null,
          remaining != null && live ? `${dur(remaining)} of ${dur(w.budget_seconds)} budget left` : w.budget_seconds ? `budget ${dur(w.budget_seconds)}` : null,
          w.queue_ahead != null && live ? (w.queue_ahead ? `${w.queue_ahead} research run${w.queue_ahead === 1 ? "" : "s"} ahead` : "next to start") : null,
          w.provider_calls != null ? `${w.provider_calls} provider call${w.provider_calls === 1 ? "" : "s"}${w.provider_calls_ok != null ? ` (${w.provider_calls_ok} ok)` : ""}` : null,
          `${w.artifacts.ideas} idea${w.artifacts.ideas === 1 ? "" : "s"}`,
          w.artifacts.scripts != null ? `${w.artifacts.scripts} script${w.artifacts.scripts === 1 ? "" : "s"}` : null,
          w.artifacts.evidence != null ? `${w.artifacts.evidence} evidence` : null,
          `${w.artifacts.model_calls_done} model call${w.artifacts.model_calls_done === 1 ? "" : "s"} done${w.artifacts.model_calls_failed ? `, ${w.artifacts.model_calls_failed} failed` : ""}`,
        ]}
      />
      {w.detail && live ? <p className="break-words text-xs text-muted">{w.detail}</p> : null}
      {w.error ? <p className="break-words text-xs text-danger">{w.error}</p> : null}
      {w.pause_requested ? <p className="text-[11px] text-muted" role="status">Pause requested — it lands when the current step finishes.</p> : null}
      <RunControls runId={w.id} status={w.status} label={w.label} onChanged={onChanged} pauseRequested={w.pause_requested} />
      {w.children.length ? (
        <ul className="flex flex-col gap-0.5" aria-label={`Tasks of ${w.label}`}>
          {kids.map((c) => (
            <ChildRow
              key={c.id}
              c={c}
              n={texts[c.id]}
              open={isOpen(c)}
              onToggle={() => setOpenIds((o) => ({ ...o, [c.id]: !isOpen(c) }))}
              age={age}
              parent={w}
              onChanged={onChanged}
              compact={compact}
            />
          ))}
        </ul>
      ) : null}
      <div className="flex flex-wrap gap-3">
        {w.children.length > kids.length || showAll ? (
          <button type="button" className="text-[11px] text-muted hover:text-text" onClick={() => setShowAll((v) => !v)}>
            {showAll ? "Show fewer tasks" : `Show all ${w.children.length} tasks`}
          </button>
        ) : null}
        {myEvents.length ? (
          <button type="button" className="text-[11px] text-muted hover:text-text" aria-expanded={showTimeline} onClick={() => setShowTimeline((v) => !v)}>
            {showTimeline ? "Hide timeline" : "Timeline"}
          </button>
        ) : null}
      </div>
      {showTimeline ? (
        <ol className="flex flex-col gap-0.5 text-[11px] text-muted">
          {myEvents.map((e) => (
            <li key={e.id} className={e.severity === "error" ? "text-danger" : e.severity === "warn" ? "text-needs" : undefined}>
              <span className="font-mono tabular-nums">{e.created_at ? new Date(e.created_at).toLocaleTimeString() : ""}</span> {e.message}
            </li>
          ))}
        </ol>
      ) : null}
    </li>
  );
}

export function ExecutionCenter({
  historyMinutes = 180,
  showHardware = false,
  compact = false,
}: {
  historyMinutes?: number;
  showHardware?: boolean;
  compact?: boolean;
}) {
  const { snap, receivedAt, events, texts, mode, error, refresh } = useExecution(historyMinutes);
  const anyLive = !!snap?.workflows.some((w) => LIVE.has(w.status)) || !!snap?.unlinked.some((c) => c.state === "running" || c.state === "queued");
  const tick = useTicker(anyLive);
  const age = receivedAt ? Math.max(0, (tick - receivedAt) / 1000) : 0;
  const [openOther, setOpenOther] = useState<Record<string, boolean>>({});
  const active = useMemo(() => snap?.workflows.filter((w) => LIVE.has(w.status)) ?? [], [snap]);
  const recent = useMemo(() => snap?.workflows.filter((w) => !LIVE.has(w.status)) ?? [], [snap]);
  const s = snap?.summary;

  return (
    <section className="flex flex-col gap-4" aria-label="Execution Center">
      {showHardware ? <HardwareMonitor compact={compact} /> : null}
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h2 className="text-sm font-medium text-text">What ClipDesk is doing</h2>
        <span className="text-xs text-muted" role="status">
          {s
            ? [
                `${s.active} active`,
                s.running ? `${s.running} running` : null,
                s.waiting_for_device ? `${s.waiting_for_device} waiting for your computer` : null,
                s.paused ? `${s.paused} paused` : null,
                s.model_calls_running ? `${s.model_calls_running} model call${s.model_calls_running === 1 ? "" : "s"} writing` : null,
              ]
                .filter(Boolean)
                .join(" · ")
            : error
              ? `Not reaching the server (${error})`
              : "Connecting…"}
        </span>
        <span className="ml-auto font-mono text-[10px] uppercase tracking-[0.14em] text-muted" title="How this page receives updates">
          {mode === "stream" ? "live stream" : mode === "poll" ? "polling every 3 s" : "connecting"}
        </span>
      </header>
      {snap && !active.length && !snap.unlinked.length ? (
        <p className="rounded-md bg-surface-2/60 px-3 py-2 text-xs text-muted">Nothing is running. Finished work stays listed below for {Math.round(snap.history_minutes / 60)} h.</p>
      ) : null}
      {active.length ? (
        <ul className="flex flex-col gap-2" aria-label="Active workflows">
          {active.map((w) => (
            <WorkflowCard key={w.id} w={w} age={age} texts={texts} events={events} onChanged={refresh} compact={compact} />
          ))}
        </ul>
      ) : null}
      {snap?.unlinked.length ? (
        <div className="flex flex-col gap-1">
          <h3 className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">Other model calls (not part of a research run)</h3>
          <ul className="flex flex-col gap-0.5 rounded-md bg-surface px-3 py-2 ring-surface">
            {snap.unlinked.map((c) => (
              <ChildRow
                key={c.id}
                c={c}
                n={texts[c.id]}
                open={openOther[c.id] ?? c.state === "running"}
                onToggle={() => setOpenOther((o) => ({ ...o, [c.id]: !(o[c.id] ?? c.state === "running") }))}
                age={age}
                parent={null}
                onChanged={refresh}
                compact={compact}
              />
            ))}
          </ul>
        </div>
      ) : null}
      {recent.length ? (
        <div className="flex flex-col gap-1">
          <h3 className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">Recent — finished, failed and stopped</h3>
          <ul className="flex flex-col gap-2">
            {recent.map((w) => (
              <WorkflowCard key={w.id} w={w} age={age} texts={texts} events={events} onChanged={refresh} compact={compact} />
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
